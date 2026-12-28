# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Cross-model streaming LLM client with multimodal support, per-convo tracking & cost logging."""

from __future__ import annotations

import asyncio
import json
import re
import types
from typing import Any

import httpx
import openai
import taskbridge

from ple_harness.config import HarnessConfig
from ple_harness.cost_tracker import CostTracker, SOFT_LIMIT


def _is_retryable_transport_error(exc: BaseException) -> bool:
  """Returns True for transient mid-stream transport/protocol errors."""
  if isinstance(exc, (httpx.HTTPError, ConnectionError, TimeoutError)):
    return True
  mod = type(exc).__module__ or ""
  return mod.startswith("httpcore") or mod.startswith("httpx")

RETRY_WAITS = (5, 15, 30, 60, 120)
MIN_OUTPUT = 1024
UNREAD_KEEP = 600
CONTEXT_MARGIN = 1024

RESPONSES_ONLY_RE = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
CONTEXT_FULL_RE = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many tokens"
    r"|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
UNSUPPORTED_RE = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support"
    r"|not (allowed|permitted)|extra (inputs|fields)|unexpected",
    re.I,
)
BAD_REQUEST_CODES = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})

CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}


class OutOfTime(Exception):
  """Raised when retrying a model call would exceed the deadline."""


class TokenBudgetReached(OutOfTime):
  """Insufficient task-wide token headroom for the next request."""


class CutOff(asyncio.TimeoutError):
  """Raised when a streamed model reply hits its per-call timeout."""


class StreamBadRequest(openai.OpenAIError):
  """Raised when an SSE stream reports a non-retryable 400-equivalent error."""


class StreamCut(openai.OpenAIError):
  """Raised when an SSE stream terminates without a finish reason."""


def visible_text(text: str) -> str:
  """Strips inline `<think>...</think>` blocks from model text."""
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def sanitize_tool_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses tool arguments into a dict and normalizes JSON in-place."""

  def _reject(const: str) -> None:
    raise ValueError(f"{const} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=_reject)
    if not isinstance(args, dict):
      raise ValueError("arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return f"error: invalid JSON tool arguments ({exc}); retry with valid JSON object"


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def accumulate_thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def merge_extra(old: Any, new: Any, key: str = "") -> Any:
  if key == "thinking_blocks" and isinstance(new, list):
    return accumulate_thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merge_extra(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def is_signed_thinking(block: Any) -> bool:
  return isinstance(block, dict) and bool(block.get("signature") or block.get("data"))


def filter_thinking_blocks(message: dict[str, Any]) -> dict[str, Any]:
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if is_signed_thinking(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(fields.get("thinking_blocks"), list):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [
            b for b in fields["thinking_blocks"] if is_signed_thinking(b)
        ],
    }
  return message


def apply_claude_cache_marks(
    messages: list[dict[str, Any]], enabled: bool
) -> list[dict[str, Any]]:
  """Marks system prompt and newest message with ephemeral cache breakpoints.

  Never attaches `cache_control` to `image_url` blocks (strict Claude gateway
  with `drop_params: false` expects cache breakpoints on text blocks).
  """
  if not enabled or not messages:
    return messages
  out = list(messages)
  for idx in {0, len(out) - 1}:
    msg = out[idx]
    content = msg.get("content")
    if isinstance(content, str) and content:
      out[idx] = {
          **msg,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    elif isinstance(content, list) and content:
      blocks = list(content)
      # Find the last text block so we never put cache_control on image_url.
      text_idx = next(
          (i for i in range(len(blocks) - 1, -1, -1)
           if isinstance(blocks[i], dict) and blocks[i].get("type") == "text"),
          None,
      )
      if text_idx is not None:
        blk = dict(blocks[text_idx])
        blk["cache_control"] = {"type": "ephemeral"}
        blocks[text_idx] = blk
        out[idx] = {**msg, "content": blocks}
  return out


def to_responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  items: list[dict[str, Any]] = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      content = m["content"]
      if isinstance(content, list):
        converted = []
        for part in content:
          if isinstance(part, dict) and part.get("type") == "image_url":
            url = (part.get("image_url") or {}).get("url", "")
            converted.append({"type": "input_image", "image_url": url})
          elif isinstance(part, dict) and part.get("type") == "text":
            converted.append({"type": "input_text", "text": part.get("text", "")})
          else:
            converted.append(part)
        items.append({"role": m["role"], "content": converted})
      else:
        items.append({"role": m["role"], "content": content})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = next(calls, None) if item.get("type") == "function_call" else None
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      for c in m.get("tool_calls") or []:
        items.append({
            "type": "function_call",
            "call_id": c["id"],
            "name": c["function"]["name"],
            "arguments": c["function"]["arguments"],
        })
  return items


def normalize_responses_usage(usage: Any) -> Any:
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


def classify_stream_error(error: Any) -> openai.OpenAIError:
  def _field(name: str) -> Any:
    return error.get(name) if isinstance(error, dict) else getattr(error, name, None)

  msg = str(_field("message") or "")
  named = {_field("type"), _field("code")} & BAD_REQUEST_CODES
  if named or CONTEXT_FULL_RE.search(msg):
    return StreamBadRequest(msg)
  return StreamCut(f"stream error: {msg}")


class StreamReply:
  """Accumulates streamed completion text, reasoning, tool calls, and extras."""

  def __init__(self) -> None:
    self.text: str = ""
    self.reasoning: str = ""
    self.calls: dict[int, dict[str, Any]] = {}
    self.usage: Any = None
    self.finish: str | None = None
    self.extra: dict[str, Any] = {}
    self._by_index: dict[int, int] = {}
    self._by_id: dict[str, int] = {}
    self._last: int | None = None

  def add_call_delta(self, part: Any) -> None:
    index = getattr(part, "index", None)
    call_id = getattr(part, "id", None) or ""
    fn = getattr(part, "function", None)
    name = (getattr(fn, "name", None) or "") if fn else ""
    key = self._by_index.get(index) if index is not None else None
    if key is not None and call_id and self.calls[key]["id"] not in ("", call_id):
      key = None
    if key is not None and not call_id and name and self._starts_new(self.calls[key], name):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._starts_new(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (getattr(fn, "arguments", None) or "") if fn else ""
    call["extra"] = merge_extra(call["extra"], extra_fields(part, CALL_FIELDS))
    if fn:
      call["function_extra"] = merge_extra(
          call["function_extra"], extra_fields(fn, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _starts_new(call: dict[str, Any], name: str) -> bool:
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def to_assistant_message(self, include_tool_calls: bool = True) -> dict[str, Any]:
    msg: dict[str, Any] = {
        **self.extra,
        "role": "assistant",
        "content": self.text or None,
    }
    if include_tool_calls and self.calls:
      msg["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      msg["reasoning_content"] = self.reasoning
    return filter_thinking_blocks(msg)


class LLMClient:
  """Adaptive OpenAI-compatible client."""

  def __init__(
      self,
      session: taskbridge.Session,
      config: HarnessConfig,
      cost_tracker: CostTracker | None = None,
  ):
    self.session = session
    self.config = config
    self.cost_tracker = cost_tracker or CostTracker(model_name=config.model_name)
    self.output_ceiling = config.max_output_tokens
    self.max_output = config.max_output_tokens
    self.context_window: int | None = None
    # Per-conversation prompt token counts keyed by id(messages) so Subtask/Verifier
    # never clobber Worker's token tracking or inherit Worker's high token count.
    self._prompt_tokens: dict[int, int] = {}
    self.token_limit_param: str = "max_completion_tokens"
    self.effort_kwargs: dict[str, Any] = (
        {"reasoning_effort": config.reasoning_effort}
        if config.reasoning_effort
        else {}
    )
    self.use_responses: bool = config.use_responses_default
    self._client = openai.AsyncOpenAI(
        base_url=config.model_base_url,
        api_key=config.model_api_key,
        max_retries=0,
        timeout=config.http_timeout_sec,
    )

  def get_prompt_tokens(self, messages: list[dict[str, Any]]) -> int:
    key = id(messages)
    if key not in self._prompt_tokens:
      self._prompt_tokens[key] = self.estimate_tokens(messages)
    return self._prompt_tokens[key]

  def set_prompt_tokens(self, messages: list[dict[str, Any]], count: int) -> None:
    self._prompt_tokens[id(messages)] = max(0, int(count))

  def forget_conversation(self, messages: list[dict[str, Any]]) -> None:
    self._prompt_tokens.pop(id(messages), None)

  def estimate_tokens(self, messages: list[dict[str, Any]]) -> int:
    """Estimates tokens cleanly without miscounting base64 image blobs as text."""
    total = 0
    for m in messages:
      content = m.get("content")
      if isinstance(content, list):
        for part in content:
          if isinstance(part, dict) and part.get("type") == "image_url":
            total += 1024
          else:
            total += len(json.dumps(part)) // 4
        rest = {k: v for k, v in m.items() if k not in ("content", "output_items")}
        total += len(json.dumps(rest)) // 4
      else:
        total += (
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            // 4
        )
    return total

  def room(self, messages: list[dict[str, Any]]) -> int | None:
    if not self.context_window:
      return None
    return self.context_window - self.get_prompt_tokens(messages) - CONTEXT_MARGIN

  def output_limit(self, messages: list[dict[str, Any]]) -> int:
    avail = self.room(messages)
    if avail is None:
      return self.output_ceiling
    return max(MIN_OUTPUT, min(self.output_ceiling, avail))

  def compact_threshold(self) -> int:
    if not self.context_window:
      return self.config.compact_at_tokens
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(self.config.compact_at_tokens, self.context_window - room - CONTEXT_MARGIN),
    )

  def learn_context(self, error: str, messages: list[dict[str, Any]]) -> bool:
    win = WINDOW_RE.search(error)
    prm = PROMPT_RE.search(error)
    if win:
      self.context_window = int(next(g for g in win.groups() if g))
    if prm:
      self.set_prompt_tokens(messages, int(next(g for g in prm.groups() if g)))
    return bool(prm and self.context_window)

  def apply_param_remedy(self, error: str) -> bool:
    """Adapts request parameters after a non-context 400 error."""
    if not self.use_responses and RESPONSES_ONLY_RE.search(error):
      self.use_responses = True
      return True
    if (
        self.token_limit_param == "max_completion_tokens"
        and "max_completion_tokens" in error
        and UNSUPPORTED_RE.search(error)
    ):
      self.token_limit_param = "max_tokens"
      return True
    if self.effort_kwargs and re.search(r"reasoning[._]effort", error):
      self.effort_kwargs = {}
      return True
    if not UNSUPPORTED_RE.search(error):
      lim = re.search(r"(\d+)\s*\(exclusive\)", error)
      stated = re.search(
          r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed )?"
          r"(?:number of )?(?:output|completion) tokens (?:is |of )?(\d+)",
          error,
          re.I,
      )
      new_val = None
      if lim:
        new_val = int(lim.group(1)) - 1
      elif stated:
        new_val = int(next(g for g in stated.groups() if g))
      elif re.search(
          r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
      ):
        new_val = self.max_output // 2
      if new_val is not None and MIN_OUTPUT <= new_val < self.max_output:
        self.output_ceiling = new_val
        return True
    return False

  async def report_usage(self, reply: StreamReply, phase: str = "worker") -> None:
    u = reply.usage
    if u is None:
      return
    cached = (
        getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
    )
    inp = max(0, int(u.prompt_tokens or 0))
    out = max(0, int(u.completion_tokens or 0))
    cached = min(inp, max(0, int(cached)))
    self.cost_tracker.record(inp, out, cached, phase=phase)
    await self.session.usage(self.config.model_name, inp, out, cached)

  def request_reserve(self, messages, tools, max_output_cap=None) -> int:
    """A planning allowance, never sent as measured usage to the evaluator."""
    prompt = max(self.get_prompt_tokens(messages), self.estimate_tokens(messages))
    schemas = (len(json.dumps(tools)) + 2) // 3
    output = self.output_limit(messages)
    if max_output_cap is not None and max_output_cap >= MIN_OUTPUT:
      output = min(output, max_output_cap)
    return (prompt + schemas) * 3 // 2 + 2048 + output

  async def complete(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      tool_choice: str = "auto",
      reserve: float = 180.0,
      compact_cb: Any = None,
      cut_unread_cb: Any = None,
      role_hint: str = "worker",
      head: str | None = None,
      effort_override: str | None = None,
      max_output_cap: int | None = None,
  ) -> StreamReply:
    """Streams one completion with retries, 400 recovery, and per-convo token tracking."""
    waits = iter(RETRY_WAITS)
    active_override = effort_override
    remedies_left = 5
    while True:
      # Every phase uses the same ledger. Check again after retries/compaction.
      allowance = self.request_reserve(messages, tools, max_output_cap)
      if self.cost_tracker.accounted_tokens + allowance > SOFT_LIMIT:
        await self.session.log(
            f"token_stop: used_or_reserved={self.cost_tracker.accounted_tokens} "
            f"next_allowance={allowance} soft_limit={SOFT_LIMIT}"
        )
        raise TokenBudgetReached("No task token headroom for an additional request")
      try:
        reply = await self._stream_once(
            messages,
            tools,
            tool_choice,
            reserve,
            head=head,
            effort_override=active_override,
            max_output_cap=max_output_cap,
        )
        if reply.usage is None:
          self.cost_tracker.reserve_unknown(allowance)
          self.set_prompt_tokens(messages, self.estimate_tokens(messages))
        else:
          self.set_prompt_tokens(messages, reply.usage.prompt_tokens or 0)
          await self.report_usage(reply, phase=role_hint)
        if reply.finish is None:
          # Discard incomplete text. The provider may still have billed it.
          failure = StreamCut("stream ended without finish_reason")
        else:
          return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400:
          if not remedies_left:
            raise
          remedies_left -= 1
          if active_override and re.search(r"reasoning[._]effort", str(exc)):
            active_override = None
            continue
          if await self._remedy_400(str(exc), messages, compact_cb, cut_unread_cb):
            continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure: Exception = exc
      except StreamBadRequest as exc:
        if not remedies_left:
          raise
        remedies_left -= 1
        if active_override and re.search(r"reasoning[._]effort", str(exc)):
          active_override = None
          continue
        if await self._remedy_400(str(exc), messages, compact_cb, cut_unread_cb):
          continue
        raise
      except (openai.APIError, StreamCut) as exc:
        self.cost_tracker.reserve_unknown(allowance)
        failure = exc
      except Exception as exc:
        if not _is_retryable_transport_error(exc):
          raise
        self.cost_tracker.reserve_unknown(allowance)
        failure = exc

      wait = next(waits, None)
      if wait is None:
        raise failure
      # Respect Retry-After header on 429 rate-limit responses
      resp = getattr(failure, "response", None)
      retry_after = getattr(resp, "headers", {}).get("retry-after") if resp is not None else None
      if retry_after:
        try:
          wait = max(wait, min(300, int(float(retry_after))))
        except (ValueError, OverflowError):
          pass
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"LLM call failed ({str(failure)[:250]}); out of time for {wait}s retry"
        )
        raise OutOfTime(str(failure)[:250]) from failure
      await self.session.log(
          f"LLM call failed ({str(failure)[:250]}); retrying in {wait}s"
      )
      await asyncio.sleep(wait)

  async def _remedy_400(
      self,
      error: str,
      messages: list[dict[str, Any]],
      compact_cb: Any,
      cut_unread_cb: Any,
  ) -> bool:
    if CONTEXT_FULL_RE.search(error):
      sent = self.max_output
      measured = self.learn_context(error, messages)
      if (
          measured
          and (self.room(messages) or 0) >= MIN_OUTPUT
          and self.output_limit(messages) < sent
      ):
        return True
      if compact_cb and await compact_cb(force=True):
        return True
      if not measured and self.output_limit(messages) < sent:
        return True
      if cut_unread_cb and cut_unread_cb():
        return True
      return False
    return self.apply_param_remedy(error)

  async def _stream_once(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
      effort_override: str | None = None,
      max_output_cap: int | None = None,
  ) -> StreamReply:
    assert self._client is not None
    left = self.session.time_left()
    if left is not None and left - reserve <= 0:
      raise CutOff()

    self.max_output = self.output_limit(messages)
    if max_output_cap is not None and max_output_cap >= MIN_OUTPUT:
      self.max_output = min(self.max_output, max_output_cap)
    reply = StreamReply()

    async def _read() -> None:
      if self.use_responses:
        await self._stream_responses(reply, messages, tools, tool_choice)
        return
      eff = (
          {"reasoning_effort": effort_override}
          if effort_override and not self.config.is_claude
          else self.effort_kwargs
      )
      kwargs: dict[str, Any] = {
          "model": self.config.model_name,
          "messages": apply_claude_cache_marks(messages, self.config.is_claude),
          "stream": True,
          "stream_options": {"include_usage": True},
          **eff,
          self.token_limit_param: self.max_output,
      }
      if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = tool_choice
      stream = await self._client.chat.completions.create(**kwargs)
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merge_extra(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call_delta(part)

    timeout = None if left is None else left - reserve
    try:
      await asyncio.wait_for(_read(), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      # Preserve any partially streamed final_message before CutOff or task cancel.
      if head is not None:
        partial = visible_text(head + reply.text)
        if partial:
          self.session.final_message = partial
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          classify_stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc

    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(messages)}"
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def _stream_responses(
      self,
      reply: StreamReply,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      tool_choice: str,
  ) -> None:
    assert self._client is not None
    effort = self.effort_kwargs.get("reasoning_effort")
    stream = await self._client.responses.create(
        model=self.config.model_name,
        input=to_responses_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False} for t in tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise classify_stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = normalize_responses_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"
