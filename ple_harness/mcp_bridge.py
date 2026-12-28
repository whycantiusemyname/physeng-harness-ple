# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Task-container Streamable HTTP MCP bridge with adaptive catalog routing & image passthrough."""

from __future__ import annotations

import json
import re
from typing import Any

import taskbridge


def unique_tool_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and disambiguates collisions with `_2`, `_3`."""
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def _normalize_schema(raw: Any) -> dict[str, Any]:
  schema = {k: v for k, v in (raw or {}).items() if k != "$schema"} if isinstance(raw, dict) else {}
  if schema.get("type") != "object":
    schema["type"] = "object"
  if not isinstance(schema.get("properties"), dict):
    schema["properties"] = {}
  return schema


class MCPServerClient(taskbridge.MCPClient):
  """Thin wrapper around `taskbridge.MCPClient` tracking discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="physeng-harness")
    self.name: str = str(spec["name"])
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    await self.initialize()
    self.tools = await self.list_tools()

  async def call_outcome(
      self, tool_name: str, arguments: dict[str, Any], max_chars: int = 32_000
  ) -> tuple[str, list[dict[str, Any]]]:
    """Invokes an MCP tool and returns `(text, multimodal_images)`."""
    result = await self.call_tool(tool_name, arguments)
    parts: list[str] = []
    images: list[dict[str, Any]] = []
    content = result.get("content") if isinstance(result.get("content"), list) else []
    for idx, item in enumerate(content):
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "image" and item.get("data"):
        mime = str(item.get("mimeType") or "image/png")
        b64 = str(item["data"])
        if len(b64) <= 6_000_000:
          images.append({
              "label": f"mcp:{self.name}__{tool_name}[{idx}]",
              "data_url": f"data:{mime};base64,{b64}",
          })
          parts.append(f"[MCP image attached: {mime}]")
        else:
          parts.append("[MCP image too large (>4.5 MB), omitted]")
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:max_chars])
      elif kind == "resource_link":
        parts.append(json.dumps(item)[:max_chars])
      else:
        parts.append(f"[{kind or 'unknown'} content omitted]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    if result.get("isError"):
      text = f"error: {text}"
    return text, images


class MCPRegistry:
  """Discovers and routes task-container MCP tools (direct or catalog mode)."""

  def __init__(
      self,
      session: taskbridge.Session,
      direct_mcp_chars: int = 40_000,
      max_tools: int = 128,
      tool_result_chars: int = 32_000,
  ):
    self.session = session
    self.direct_mcp_chars = direct_mcp_chars
    self.max_tools = max_tools
    self.tool_result_chars = tool_result_chars
    self.entries: dict[str, tuple[MCPServerClient, dict[str, Any]]] = {}
    self.direct_mode: bool = False
    self.direct_functions: list[dict[str, Any]] = []
    self.prompt_note: str = ""

  async def connect(
      self, existing_tool_count: int, reserved_names: set[str] | None = None
  ) -> str:
    """Connects to all task MCP servers and decides direct vs catalog mode."""
    taken: set[str] = set(reserved_names or ())
    for spec in self.session.mcp_servers:
      client = MCPServerClient(self.session, spec)
      try:
        await client.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {client.name} unavailable: {exc}")
        continue
      for t in client.tools:
        raw = re.sub(r"[^A-Za-z0-9_-]", "_", f"{client.name}__{t['name']}")
        uname = unique_tool_name(raw, taken)
        taken.add(uname)
        self.entries[uname] = (client, t)
      await self.session.log(
          f"MCP server {client.name}: discovered {len(client.tools)} tools"
      )

    if not self.entries:
      self.prompt_note = ""
      return ""

    functions = [
        {
            "type": "function",
            "function": {
                "name": full_name,
                "description": (spec.get("description") or spec["name"])[:1024],
                "parameters": _normalize_schema(spec.get("inputSchema")),
            },
        }
        for full_name, (_, spec) in self.entries.items()
    ]

    if (
        len(json.dumps(functions)) <= self.direct_mcp_chars
        and existing_tool_count + len(functions) <= self.max_tools
    ):
      self.direct_mode = True
      self.direct_functions = functions
      self.prompt_note = (
          "\n\nTask MCP tools are exposed directly as `<server>__<tool>` functions."
      )
      return self.prompt_note

    self.direct_mode = False
    self.direct_functions = []
    by_server: dict[str, list[str]] = {}
    for full_name, (server, _) in self.entries.items():
      by_server.setdefault(server.name, []).append(full_name)
    catalog = "\n".join(
        f"- {srv}: {', '.join(names)}" for srv, names in by_server.items()
    )
    self.prompt_note = (
        "\n\nTask MCP tools are available via `mcp_find` (inspect schema) "
        f"and `mcp_call` (invoke):\n{catalog}"
    )
    return self.prompt_note

  def find(self, query: str) -> str:
    """Searches registered MCP tools by name/description keywords."""
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item: tuple[str, tuple[MCPServerClient, dict[str, Any]]]) -> int:
      name, (_, spec) = item
      text = f"{name} {spec.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.entries.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return f"no MCP tool matches {query!r}; check the tool catalog in the system prompt"
    out = [
        f"{name}: {(spec.get('description') or '')[:400]}\nparameters: "
        f"{json.dumps(_normalize_schema(spec.get('inputSchema')))}"
        for name, (_, spec) in best
    ]
    while len(out) > 1 and len("\n\n".join(out)) > self.tool_result_chars:
      out.pop()
    return "\n\n".join(out)

  async def call_outcome(
      self, full_name: str, arguments: dict[str, Any]
  ) -> tuple[str, list[dict[str, Any]]]:
    if full_name not in self.entries:
      return f"error: unknown MCP tool {full_name!r}; use mcp_find first", []
    server, spec = self.entries[full_name]
    return await server.call_outcome(
        spec["name"], arguments, max_chars=self.tool_result_chars
    )

  async def call(self, full_name: str, arguments: dict[str, Any]) -> str:
    text, _ = await self.call_outcome(full_name, arguments)
    return text
