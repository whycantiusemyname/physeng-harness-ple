# Copyright 2026 PhysEng-Harness Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""PhysEng-Harness for multimodal physical-engineering tasks.

The solver shares one task token ledger across model calls. It preserves the
most recent visible summary if a deadline interrupts a streamed response.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import openai
import taskbridge

from ple_harness.config import HarnessConfig
from ple_harness.cost_tracker import CostTracker, PACKAGE_AT, SOFT_LIMIT
from ple_harness.llm_client import (
    CutOff,
    LLMClient,
    OutOfTime,
    TokenBudgetReached,
    StreamCut,
    UNREAD_KEEP,
    sanitize_tool_arguments,
    visible_text,
)
from ple_harness.mcp_bridge import MCPRegistry
from ple_harness.prompts import (
    COMPACTION_PROMPT,
    PLANNER_SYSTEM,
    SHORT_WORKER_SYSTEM,
    SUBTASK_SYSTEM,
    VERIFIER_SYSTEM,
    WORKER_SYSTEM,
)
from ple_harness.tools import ToolOutcome, ToolRouter, clip_text

# Batch-prune images when exceeding count OR total base64 byte budget to keep
# KV cache warm while preventing 7+ MB visual payload spikes on repeated turns.
MAX_RETAINED_IMAGES = 8
IMAGE_PRUNE_BATCH = 4
MAX_TOTAL_IMAGE_B64_BYTES = 2 * 1024 * 1024


def append_user_message(
    messages: list[dict[str, Any]], content: str | list[dict[str, Any]]
) -> None:
  """Appends a user turn, merging into `messages[-1]` if it is already `role="user"`.

  Prevents consecutive `role="user"` messages that trigger HTTP 400 errors on
  strict Gemini / Anthropic gateways.
  """
  if not messages or messages[-1].get("role") != "user":
    messages.append({"role": "user", "content": content})
    return

  prev = messages[-1].get("content")
  if isinstance(prev, str) and isinstance(content, str):
    messages[-1]["content"] = f"{prev}\n\n{content}"
    return

  prev_blocks = (
      list(prev)
      if isinstance(prev, list)
      else ([{"type": "text", "text": prev}] if prev else [])
  )
  new_blocks = (
      list(content)
      if isinstance(content, list)
      else ([{"type": "text", "text": content}] if content else [])
  )
  messages[-1]["content"] = prev_blocks + new_blocks


class PhysEngHarness:
  """Orchestrates Pre-Flight, Worker (+Subtasks/Vision), Deliverable Gate, and EOR Verifier."""

  def __init__(
      self, session: taskbridge.Session, config: HarnessConfig | None = None
  ):
    self.session = session
    self.config = config or HarnessConfig.from_env()
    self.cost = CostTracker(model_name=self.config.model_name)
    self.mcp = MCPRegistry(
        session,
        direct_mcp_chars=self.config.direct_mcp_chars,
        max_tools=self.config.max_tools,
        tool_result_chars=self.config.tool_result_chars,
    )
    self.router = ToolRouter(session, self.config, self.mcp)
    self.llm = LLMClient(session, self.config, cost_tracker=self.cost)
    self.total_time: float | None = session.time_left()
    # Below the planning/review threshold, prioritize task tools and direct work.
    # This depends only on available time and applies equally to every provider.
    self.lean = self.total_time is not None and self.total_time < 900.0
    self.finish_margin: float = (
        float(self.config.finish_margin_sec)
        if self.total_time is None
        else min(float(self.config.finish_margin_sec), max(self.total_time, 0.0) / 4.0)
    )
    self._subtasks_used: int = 0
    self._mcp_note: str = ""

  def _reserve_for_share(self, share: float) -> float:
    if self.total_time is None:
      return 0.0
    return max(self.finish_margin, self.total_time * share)

  def _has_time(self, reserve: float) -> bool:
    if self.cost.accounted_tokens >= SOFT_LIMIT:
      return False
    left = self.session.time_left()
    if left is None:
      return True
    min_needed = min(
        float(self.config.min_step_sec),
        max(10.0, (self.total_time or 0.0) * 0.1),
    )
    return (left - reserve) >= min_needed

  async def run(self) -> str:
    base_tool_count = len(self.router.schemas(read_only=False, allow_subtasks=True, lean=self.lean))
    self._mcp_note = await self.mcp.connect(
        existing_tool_count=base_tool_count,
        reserved_names=self.router.builtin_tool_names(),
    )

    if self.mcp.entries:
      self._mcp_note += (
          "\nMake the workspace call in a separate turn. Wait for the actual tool "
          "response before writing values to a file. Copy exact identifiers verbatim."
      )

    preflight_info = ""
    if self.config.enable_preflight:
      preflight_info = await self.router.run_preflight()

    left = self.session.time_left()
    minutes_str = str(int(left / 60)) if left is not None else "unlimited"
    preflight_block = (
        f"\n\n## Container Pre-Flight Environment\n```\n{preflight_info}\n```"
        if preflight_info and not self.lean
        else ""
    )

    plan_text = ""
    allow_planner = self.config.enable_planner and (
        self.total_time is None
        or self.total_time >= 900.0
    )
    if allow_planner:
      plan_reserve = self._reserve_for_share(1.0 - self.config.plan_time_share)
      if self._has_time(plan_reserve):
        plan_msgs = [
            {
                "role": "system",
                "content": PLANNER_SYSTEM.format(
                    workdir=self.session.workdir, mcp=self._mcp_note
                ),
            },
            {"role": "user", "content": self.session.instruction + preflight_block},
        ]
        try:
          plan_text = await self._run_loop(
              plan_msgs,
              read_only=True,
              allow_subtasks=False,
              reserve=plan_reserve,
              max_turns=self.config.max_turns_planner,
              update_final=False,
              role_hint="planner",
          )
          await self.session.log(f"planner_done chars={len(plan_text)}")
        except (openai.OpenAIError, StreamCut, CutOff, OutOfTime) as exc:
          await self.session.log(f"planner_degraded: {str(exc)[:200]}")
        finally:
          self.llm.forget_conversation(plan_msgs)

    worker_prompt = self.session.instruction + preflight_block
    if plan_text:
      worker_prompt += f"\n\n## Engineering Specification Ledger (Plan)\n{plan_text}"

    worker_msgs: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (SHORT_WORKER_SYSTEM if self.lean else WORKER_SYSTEM).format(
                workdir=self.session.workdir,
                mcp=self._mcp_note,
                minutes=minutes_str,
            ),
        },
        {"role": "user", "content": worker_prompt},
    ]

    # Reserve a separate review round only for tasks with enough time.
    allow_verifier = (
        self.config.enable_verifier
        and self.config.max_verify_rounds > 0
        and (
            self.total_time is None
            or self.total_time >= 900.0
        )
    )
    worker_reserve = (
        self._reserve_for_share(self.config.verify_time_share)
        if allow_verifier
        else self.finish_margin
    )

    try:
      summary = await self._run_loop(
          worker_msgs,
          read_only=False,
          allow_subtasks=True,
          reserve=worker_reserve,
          max_turns=self.config.max_turns_worker,
          update_final=True,
          role_hint="worker",
          verifier_enabled=allow_verifier,
      )
    except (openai.OpenAIError, StreamCut) as exc:
      await self.session.log(f"worker_error_fallback: {str(exc)[:300]}")
      summary = self.session.final_message or (
          f"Completed partial work before model error; written files: {self.router.written_paths}"
      )

    all_deliverables = await self.router.discover_new_deliverables()

    generator_paths: list[str] = []
    # Deterministic deliverable integrity & LibreOffice Excel recalculation gate
    if self.config.enable_deliverable_gate and all_deliverables and self._has_time(self.finish_margin):
      audit_out = await self.router.dispatch(
          "audit_deliverables",
          {"paths": all_deliverables, "recalc_excel": True},
          read_only=True,
          finish_margin=self.finish_margin,
      )
      await self.session.log(f"deliverable_gate: {audit_out.text[:450]}")
      # The view shown to the model may be shortened. Its verdict must survive.
      audit_obj = audit_out.audit or {"ok": False, "needs_review": True}
      generator_paths = [r["source"] for r in audit_obj.get("generator_checks", [])]
      if (audit_obj.get("ok") is not True or audit_obj.get("needs_review")) and self._has_time(self.finish_margin):
        append_user_message(
            worker_msgs,
            "The deliverable audit found a defect or an incomplete check. Review the "
            "evidence below. Fix confirmed errors, then rerun audit_deliverables. If "
            "you supplied a geometry generator, run your final version in a clean scratch "
            "directory using its documented interface and check the actual exported model "
            "with inspect_ifc(check_clashes=true, mesh=true, source_path=<script>) "
            "without filters. Keep that scratch export for the reviewer. Inspect same-service joints "
            "and recheck connectivity after any edit. Box or mesh intersections are "
            "candidates, not proof of a defect. Do not change intentional contact without "
            "checking the specification. If a tool was unavailable, use an independent "
            "check or state the remaining uncertainty in your summary.\n"
            + audit_out.text,
        )
        try:
          summary = (
              await self._run_loop(
                  worker_msgs,
                  read_only=False,
                  allow_subtasks=False,
                  reserve=self.finish_margin,
                  max_turns=16 if audit_obj.get("ok") else 32,
                  update_final=True,
                  role_hint="worker",
              )
              or summary
          )
        except (openai.OpenAIError, StreamCut, CutOff, OutOfTime) as exc:
          await self.session.log(f"deliverable_gate_fix_degraded: {str(exc)[:200]}")
        all_deliverables = await self.router.discover_new_deliverables()

    # Independent EOR Verifier loop (fresh context, read-only + vision + math)
    if allow_verifier:
      for round_idx in range(1, self.config.max_verify_rounds + 1):
        verify_reserve = self._reserve_for_share(self.config.verify_time_share / 2.0)
        if not self._has_time(verify_reserve):
          break
        written_list = (
            "\n".join(f"- `{p}`" for p in all_deliverables)
            or "(none auto-detected; inspect task deliverable paths directly)"
        )
        export_note = ""
        if generator_paths:
          hints = self.router.export_hints(generator_paths)
          export_note = (
              "\n\n## Export paths to check again (not proof of compliance)\n"
              + json.dumps(hints, ensure_ascii=False)[:2000]
          )
        review_prompt = (
            f"## Original Task\n{self.session.instruction}\n\n"
            f"## Engineering Specification Ledger\n{plan_text or '(built in worker)'}\n\n"
            f"## Detected Deliverable Files\n{written_list}\n\n"
            f"## Engineer's Summary\n{summary}{export_note}"
        )
        verifier_msgs = [
            {
                "role": "system",
                "content": VERIFIER_SYSTEM.format(
                    workdir=self.session.workdir, mcp=self._mcp_note
                ),
            },
            {"role": "user", "content": review_prompt},
        ]
        try:
          verdict = await self._run_loop(
              verifier_msgs,
              read_only=True,
              allow_subtasks=False,
              reserve=verify_reserve,
              max_turns=self.config.max_turns_verifier,
              update_final=False,
              role_hint="verifier",
          )
        except (openai.OpenAIError, StreamCut, CutOff, OutOfTime) as exc:
          await self.session.log(f"verifier_degraded: {str(exc)[:200]}")
          break
        finally:
          self.llm.forget_conversation(verifier_msgs)

        await self.session.log(f"verifier_round_{round_idx}: {verdict[:600]}")
        cleaned = verdict.strip("*_.` \r\n\t").upper()
        if not self._has_time(self.finish_margin):
          break
        unresolved_pass = False
        if cleaned == "PASS":
          if not generator_paths:
            break
          evidence = await self.router.dispatch(
              "audit_deliverables", {"paths": generator_paths, "recalc_excel": False},
              read_only=True, finish_margin=self.finish_margin,
          )
          current = evidence.audit or {}
          if (current.get("ok") and not current.get("needs_review")
              and len(current.get("generator_checks", [])) == len(generator_paths)):
            break
          # A verbal PASS is not a substitute for inspecting the generated file.
          unresolved_pass = True
          await self.session.log("verifier_pass_inconclusive: generated geometry still needs review")
          verdict = (
              "The reviewer said PASS, but the generator's export is unconfirmed or still has "
              "candidates. Check the latest revision via inspect_ifc(check_clashes=true, "
              "mesh=true, source_path=<script>). Explain intentional joints or limits explicitly. "
              "Make changes only for demonstrated defects.\n" + evidence.text[:3000]
          )
        if not cleaned:
          await self.session.log("verifier_inconclusive: empty reply")
          verdict = (
              "No review verdict was returned. Independently re-open each required "
              "deliverable, check its format and governing constraints, and report "
              "any residual uncertainty. Avoid speculative changes to validated files."
          )
        append_user_message(
            worker_msgs,
            f"Independent review (round {round_idx}):\n"
            f"{verdict}\n\n"
            "Resolve confirmed defects, re-run audit_deliverables, and "
            "provide your updated executive engineering summary.",
        )
        try:
          summary = (
              await self._run_loop(
                  worker_msgs,
                  read_only=False,
                  allow_subtasks=False,
                  reserve=self.finish_margin,
                  max_turns=10 if unresolved_pass else min(40, max(12, self.config.max_turns_worker // 5)),
                  update_final=True,
                  role_hint="worker",
              )
              or summary
          )
        except (openai.OpenAIError, StreamCut, CutOff, OutOfTime) as exc:
          await self.session.log(f"verifier_fix_degraded: {str(exc)[:200]}")
          break
        all_deliverables = await self.router.discover_new_deliverables()

    self.llm.forget_conversation(worker_msgs)
    await self.session.log(f"cost_summary: {json.dumps(self.cost.summary())}")
    return summary or self.session.final_message

  async def _run_subtask(self, args: dict[str, Any], reserve: float) -> ToolOutcome:
    """Runs a bounded read-only child context so bulky reads stay off parent KV cache."""
    try:
      if self._subtasks_used >= self.config.max_subtasks:
        return ToolOutcome(
            f"error: subtask limit ({self.config.max_subtasks}) reached; perform check directly."
        )
      goal = str(args.get("goal") or "").strip()
      if not goal:
        return ToolOutcome("error: delegate_subtask requires a non-empty 'goal'")
      self._subtasks_used += 1
      max_turns = max(
          4,
          taskbridge.positive_int(
              args.get("max_turns"), self.config.max_turns_subtask, 30
          ),
      )
      await self.session.log(f"subtask_{self._subtasks_used}_start: {goal[:250]}")
      sub_msgs = [
          {
              "role": "system",
              "content": SUBTASK_SYSTEM.format(
                  workdir=self.session.workdir, mcp=self._mcp_note
              ),
          },
          {"role": "user", "content": goal},
      ]
      try:
        report = await self._run_loop(
            sub_msgs,
            read_only=True,
            allow_subtasks=False,
            reserve=reserve,
            max_turns=max_turns,
            update_final=False,
            role_hint="subtask",
        )
      finally:
        self.llm.forget_conversation(sub_msgs)
      await self.session.log(f"subtask_{self._subtasks_used}_done chars={len(report)}")
      return ToolOutcome(
          clip_text(
              report or "(subtask returned empty report)",
              self.config.tool_result_chars,
          )
      )
    except (openai.OpenAIError, StreamCut, CutOff, OutOfTime, Exception) as exc:  # pylint: disable=broad-exception-caught
      await self.session.log(f"subtask_error: {type(exc).__name__}: {str(exc)[:200]}")
      return ToolOutcome(f"error: subtask failed ({type(exc).__name__}: {str(exc)[:200]})")

  async def _run_loop(
      self,
      messages: list[dict[str, Any]],
      read_only: bool,
      allow_subtasks: bool,
      reserve: float,
      max_turns: int,
      update_final: bool,
      role_hint: str,
      verifier_enabled: bool = False,
  ) -> str:
    lean = self.lean and role_hint == "worker"
    tools = self.router.schemas(read_only=read_only, allow_subtasks=allow_subtasks, lean=lean)
    nudges = 0
    consec_length_no_tool = 0
    total_length_no_tool = 0
    low_effort_cooldown = 0
    head = ""
    checkpoint_injected = False
    early_exit_nudged = False

    # Trigger packaging checkpoint well before worker_reserve (70% elapsed when
    # verifier reserves 18%, or 80% elapsed when verifier is off).
    checkpoint_share = (
        max(0.55, 1.0 - max(self.config.verify_time_share, 0.15) - 0.12)
        if verifier_enabled
        else self.config.checkpoint_elapsed_share
    )

    async def _compact(force: bool = False) -> bool:
      return await self._compact_messages(messages, tools, reserve, force=force)

    def _cut_unread() -> bool:
      return self._cut_unread_results(messages)

    for turn_idx in range(max_turns):
      left = self.session.time_left()
      if left is not None and left < reserve:
        return await self._wrap_up(
            messages, tools, "Time budget for this step is reached.", update_final, role_hint
        )

      if (
          role_hint == "worker"
          and not checkpoint_injected
          and (self.cost.accounted_tokens >= PACKAGE_AT or (
              self.total_time is not None and left is not None
              and self.total_time >= 600.0
              and (1.0 - left / self.total_time) >= checkpoint_share
          ))
      ):
        checkpoint_injected = True
        append_user_message(
            messages,
            f"[PACKAGING CHECKPOINT: {self.cost.accounted_tokens:,} tokens used or reserved, "
            f"{str(int(left // 60)) + ' min left' if left is not None else 'time unknown'}] "
            "You have reached the packaging checkpoint. Immediately write and package "
            "a complete, feasible (G=1) deliverable at the required output path(s) "
            "and run audit_deliverables NOW before doing any further optimization.",
        )

      try:
        # Cross-model sticky anti-spiral guard:
        # - After 2 consecutive empty thinking truncations, step down to "low"
        #   with a sticky 4-turn cooldown + 16k output cap so verbose models
        #   (GLM/DeepSeek/etc.) break out AND stay productive instead of
        #   immediately relapsing on the very next turn.
        # - After 6+ cumulative empty truncations in one step, permanently cap
        #   output to 16k and hold reasoning effort at "low" to stop quota burn.
        effort_override: str | None = None
        max_output_cap: int | None = None
        if consec_length_no_tool >= 2 or low_effort_cooldown > 0 or total_length_no_tool >= 6:
          effort_override = "low"
          max_output_cap = 16384
        reply = await self.llm.complete(
            messages,
            tools,
            tool_choice="auto",
            reserve=reserve,
            compact_cb=_compact,
            cut_unread_cb=_cut_unread,
            role_hint=role_hint,
            head=head if update_final else None,
            effort_override=effort_override,
            max_output_cap=max_output_cap,
        )
      except TokenBudgetReached:
        if update_final:
          return self.session.final_message or (
              f"Token reserve reached. Files written: {self.router.written_paths}. "
              "Final checks may be incomplete."
          )
        return ""
      except (OutOfTime, CutOff):
        return await self._wrap_up(
            messages, tools, "Time is almost up.", update_final, role_hint
        )

      parsed_args = [sanitize_tool_arguments(c) for c in reply.calls.values()]
      if reply.text or reply.calls:
        messages.append(reply.to_assistant_message())

      text = visible_text(head + reply.text)
      if update_final and text:
        self.session.final_message = text

      if not reply.calls:
        if reply.finish == "length":
          consec_length_no_tool += 1
          total_length_no_tool += 1
          if consec_length_no_tool >= 2:
            low_effort_cooldown = max(low_effort_cooldown, 4)
          nudges, head = 0, head + reply.text
          await self.session.log(
              f"length_truncation count={consec_length_no_tool} "
              f"total={total_length_no_tool} "
              f"text_chars={len(reply.text)} reasoning_chars={len(reply.reasoning)}"
          )
          if consec_length_no_tool >= 3 or total_length_no_tool >= 10:
            await self.session.log(
                f"thinking_spiral_aborted: consec={consec_length_no_tool} total={total_length_no_tool}"
            )
            return text or (self.session.final_message if update_final else "")
          if not visible_text(reply.text):
            append_user_message(
                messages,
                f"Your response hit the {self.llm.max_output}-token limit during internal "
                "reasoning before emitting ANY tool call or text. Stop mental planning "
                "immediately: think briefly (<200 words) and issue ONE concrete tool call "
                "(e.g. bash or read_file to inspect files or write a small script) NOW.",
            )
          else:
            append_user_message(
                messages,
                f"Your reply hit the {self.llm.max_output}-token output limit. "
                "Continue concisely where you stopped, putting long artifacts into files with write_file.",
            )
          continue
        consec_length_no_tool = 0

        if (
            role_hint == "worker"
            and not early_exit_nudged
            and turn_idx > 0
            and not self.router.written_paths
            and visible_text(reply.text)
        ):
          discovered = await self.router.discover_new_deliverables()
          if not discovered:
            early_exit_nudged = True
            append_user_message(
                messages,
                "No deliverable files have been created or modified yet. "
                "Verify whether the task requires output file deliverables "
                "(or MCP actions). If so, complete and audit them before stopping; "
                "if this task is pure-text memo only, confirm and restate your final answer.",
            )
            continue

        if visible_text(reply.text) or nudges >= 2:
          return text or (self.session.final_message if update_final else "")
        nudges += 1
        append_user_message(
            messages, "Continue and conclude with your complete structured answer."
        )
        continue

      nudges, consec_length_no_tool, head = 0, 0, ""
      if low_effort_cooldown > 0:
        low_effort_cooldown -= 1
      pending_images: list[dict[str, Any]] = []
      # Sibling calls were generated together. A file operation cannot reliably
      # reference an earlier sibling's result until the model sees that result.
      saw_workspace_call = False
      deferred = False
      for call, args in zip(reply.calls.values(), parsed_args):
        workspace_call = call["name"] == "mcp_call" or call["name"] in self.mcp.entries
        if deferred or (saw_workspace_call and call["name"] in ("write_file", "edit_file")):
          # Defer the rest of this sequence to preserve operation order. We still
          # answer every call ID so that the next request is valid on strict APIs.
          deferred = True
          outcome = ToolOutcome(
              "Not executed. Inspect the workspace result above and issue a new "
              "file operation using the returned values in a separate turn."
          )
        elif not isinstance(args, dict):
          outcome = ToolOutcome(args)
        elif call["name"] == "delegate_subtask" and allow_subtasks:
          outcome = await self._run_subtask(args, reserve=reserve)
        else:
          outcome = await self.router.dispatch(
              call["name"], args, read_only=read_only, finish_margin=reserve
          )
        saw_workspace_call |= workspace_call
        result_text = outcome.text
        if reply.finish == "length" and isinstance(args, str):
          result_text += (
              f" (output hit {self.llm.max_output} tokens; write large files in parts)"
          )
        messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result_text}
        )
        if outcome.images:
          pending_images.extend(outcome.images)

      left = self.session.time_left()
      if deferred:
        append_user_message(
            messages,
            "The file operation was deferred. Review the returned workspace data. "
            "Use it to complete the requested file now. Do not repeat successful calls.",
        )
      elif left is not None and not saw_workspace_call:
        # Keep a workspace result exact, including whitespace and single-line IDs.
        messages[-1]["content"] += f"\n[{max(0, int((left - reserve) // 60))} min left in step]"

      if pending_images:
        content_blocks: list[dict[str, Any]] = [{
            "type": "text",
            "text": (
                "Visual engineering attachment(s) returned by your tool call(s) above. "
                "Inspect every callout, dimension, legend, and value carefully:"
            ),
        }]
        for img in pending_images[:4]:
          content_blocks.append({"type": "text", "text": f"[Image: {img['label']}]"})
          content_blocks.append({
              "type": "image_url",
              "image_url": {"url": img["data_url"]},
          })
        # Trailing text block ensures Claude cache_control never lands on an image_url block.
        content_blocks.append({
            "type": "text",
            "text": "Proceed using the visual evidence above.",
        })
        append_user_message(messages, content_blocks)
        self._prune_excess_images(messages)

      if self.llm.get_prompt_tokens(messages) > self.llm.compact_threshold():
        await self._compact_messages(messages, tools, reserve, force=False)

    return await self._wrap_up(
        messages, tools, "Step turn budget reached.", update_final, role_hint
    )

  def _prune_excess_images(self, messages: list[dict[str, Any]]) -> None:
    """Batch-prunes old inline images when exceeding count or 2 MiB base64 byte cap."""
    image_frames: list[tuple[int, int]] = []
    for i, m in enumerate(messages):
      if m.get("role") != "user" or not isinstance(m.get("content"), list):
        continue
      b64_bytes = sum(
          len(str((b.get("image_url") or {}).get("url") or ""))
          for b in m["content"]
          if isinstance(b, dict) and b.get("type") == "image_url"
      )
      if b64_bytes > 0:
        image_frames.append((i, b64_bytes))

    total_bytes = sum(sz for _, sz in image_frames)
    if len(image_frames) <= MAX_RETAINED_IMAGES and total_bytes <= MAX_TOTAL_IMAGE_B64_BYTES:
      return

    # Archive oldest frames in a batch while preserving at least the newest 2 frames
    # (unless a single huge frame exceeds the cap on its own).
    drop_indices: list[int] = []
    rem_count = len(image_frames)
    rem_bytes = total_bytes
    for idx, sz in image_frames:
      if rem_count <= 2 and rem_bytes <= MAX_TOTAL_IMAGE_B64_BYTES:
        break
      if rem_count <= 1:
        break
      need_count = len(image_frames) > MAX_RETAINED_IMAGES and len(drop_indices) < max(
          IMAGE_PRUNE_BATCH, len(image_frames) - MAX_RETAINED_IMAGES
      )
      need_bytes = rem_bytes > MAX_TOTAL_IMAGE_B64_BYTES
      if not need_count and not need_bytes:
        break
      drop_indices.append(idx)
      rem_count -= 1
      rem_bytes -= sz

    for idx in drop_indices:
      labels = [
          b.get("text", "")
          for b in messages[idx]["content"]
          if isinstance(b, dict) and b.get("type") == "text"
      ]
      messages[idx] = {
          "role": "user",
          "content": (
              "[Earlier visual attachment(s) archived to bound payload size: "
              + "; ".join(labels[:4])
              + ". Re-call inspect_image if needed.]"
          ),
      }

  def _strip_all_older_images(self, messages: list[dict[str, Any]]) -> int:
    """Drops inline `image_url` blocks from older user frames during emergency 400 recovery."""
    image_indices = [
        i
        for i, m in enumerate(messages)
        if m.get("role") == "user"
        and isinstance(m.get("content"), list)
        and any(isinstance(b, dict) and b.get("type") == "image_url" for b in m["content"])
    ]
    if not image_indices:
      return 0
    # Drop all except the very newest image frame; if only 1 exists, drop it too.
    to_drop = image_indices[:-1] if len(image_indices) > 1 else image_indices
    for idx in to_drop:
      labels = [
          b.get("text", "")
          for b in messages[idx]["content"]
          if isinstance(b, dict) and b.get("type") == "text"
      ]
      messages[idx] = {
          "role": "user",
          "content": (
              "[Visual attachment stripped under emergency context-full recovery: "
              + "; ".join(labels[:4])
              + "]"
          ),
      }
    return len(to_drop)

  async def _wrap_up(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      why: str,
      update_final: bool,
      role_hint: str,
  ) -> str:
    if role_hint == "verifier":
      prompt = (
          f"{why} Stop calling tools IMMEDIATELY and emit your final EOR verdict: "
          "either the single word PASS, or a concise numbered list of concrete defects found."
      )
    else:
      prompt = (
          f"{why} Stop calling tools and provide your final structured summary "
          "of deliverables, file paths, verified key numbers, and status."
      )
    append_user_message(messages, prompt)
    left = self.session.time_left()
    wrap_budget = (
        240.0
        if left is None
        else min(240.0, max(5.0, taskbridge.time_share(left, 30)))
    )
    wrap_reserve = 0.0 if left is None else max(0.0, left - wrap_budget)
    try:
      reply = await self.llm.complete(
          messages,
          tools,
          tool_choice="none",
          reserve=wrap_reserve,
          role_hint=role_hint,
          head="" if update_final else None,
          effort_override="low" if role_hint == "verifier" else None,
      )
      text = visible_text(reply.text)
      if reply.text:
        messages.append(reply.to_assistant_message(include_tool_calls=False))
    except (CutOff, OutOfTime, openai.OpenAIError, StreamCut):
      text = ""
    if update_final and text:
      self.session.final_message = text
    return text or (self.session.final_message if update_final else "")

  def _unread_tool_msgs(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    last_asst = max(
        (i for i, m in enumerate(messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in messages[last_asst:] if m["role"] == "tool"]

  async def _compact_messages(
      self,
      messages: list[dict[str, Any]],
      tools: list[dict[str, Any]],
      reserve: float,
      force: bool = False,
  ) -> bool:
    """Cache-preserving ledger compaction with strict role alternation & image fallback."""
    cut = len(messages) - 6
    while cut > 3 and messages[cut]["role"] in ("tool", "user"):
      cut -= 1

    if cut >= 10:
      summary_req = list(messages[:cut])
      append_user_message(summary_req, COMPACTION_PROMPT)
      try:
        notes = await self.llm.complete(
            summary_req,
            tools,
            tool_choice="none",
            reserve=reserve,
            role_hint="compaction",
        )
        text = visible_text(notes.text)
        if text:
          # Preserve strict user -> assistant -> user alternation (never two user turns).
          rebuilt: list[dict[str, Any]] = [
              messages[0],
              messages[1],
              {
                  "role": "assistant",
                  "content": "Understood. Summarizing completed engineering state into the ledger.",
              },
              {
                  "role": "user",
                  "content": f"Compacted Engineering State Ledger:\n{text}",
              },
          ]
          # Ensure tail does not start with role="user" right after our user ledger.
          tail = list(messages[cut:])
          if tail and tail[0].get("role") == "user":
            rebuilt.append({
                "role": "assistant",
                "content": "Acknowledged ledger. Resuming engineering work.",
            })
          messages[:] = rebuilt + tail
          await self.session.log(
              f"compaction: summarized {cut - 2} turns into state ledger"
          )
          self.llm.set_prompt_tokens(messages, self.llm.estimate_tokens(messages))
          return True
      except (openai.OpenAIError, StreamCut, CutOff, OutOfTime) as exc:
        await self.session.log(f"compaction: summary failed ({str(exc)[:180]})")
      finally:
        self.llm.forget_conversation(summary_req)

    if not force:
      return False

    # Emergency 400 recovery: strip older inline images AND prune older read tool outputs.
    stripped_imgs = self._strip_all_older_images(messages)
    unread_ids = {id(m) for m in self._unread_tool_msgs(messages)}
    pruned = 0
    for m in messages:
      if m["role"] == "tool" and len(m["content"]) > 600 and id(m) not in unread_ids:
        m["content"] = (
            m["content"][:400]
            + "\n[... pruned under emergency context-full recovery ...]"
        )
        pruned += 1
    if stripped_imgs or pruned:
      await self.session.log(
          f"compaction: emergency recovery stripped {stripped_imgs} images and pruned {pruned} tool outputs"
      )
      self.llm.set_prompt_tokens(messages, self.llm.estimate_tokens(messages))
    return bool(stripped_imgs or pruned)

  def _cut_unread_results(self, messages: list[dict[str, Any]]) -> bool:
    unread = [
        m for m in self._unread_tool_msgs(messages) if len(m["content"]) > 2 * UNREAD_KEEP
    ]
    if not unread:
      return False
    for m in unread:
      keep = max(UNREAD_KEEP, len(m["content"]) // 2)
      m["content"] = clip_text(m["content"], keep)
    self.llm.set_prompt_tokens(messages, self.llm.estimate_tokens(messages))
    return True


async def solve(session: taskbridge.Session) -> str:
  """Main entry callback invoked by `serve.py` via `taskbridge.run(solve)`."""
  cfg = HarnessConfig.from_env()
  print(
      f"physeng-harness: model={cfg.model_name} "
      f"workdir={session.workdir} mcp_servers={len(session.mcp_servers)}",
      file=sys.stderr,
      flush=True,
  )
  return await PhysEngHarness(session, cfg).run()
