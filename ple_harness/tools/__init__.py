# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Unified tool schemas and task-container + serve-container tool dispatcher."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import json
import pathlib
import posixpath
import shlex
import tempfile
from typing import Any

import taskbridge

from ple_harness.config import HarnessConfig
from ple_harness.mcp_bridge import MCPRegistry
from ple_harness.tools.deliverable_auditor import (
    audit_single_file,
    build_container_ifc_geom_audit_cmd,
    build_container_xlsx_recalc_cmd,
)
from ple_harness.tools.dxf_xlsx_inspector import (
    build_container_pdf_search_cmd,
    inspect_dxf_bytes,
    inspect_xlsx_bytes,
)
from ple_harness.tools.ifc_inspector import inspect_ifc_text
from ple_harness.tools.pdf_spec_search import extract_pdf_pages_from_bytes, search_pages
from ple_harness.tools.physics_sandbox import (
    convert_unit,
    run_physics_script_isolated,
)
from ple_harness.tools.vision_inspector import (
    detect_image_mime,
    prepare_image_payload,
    render_pdf_page_to_png,
)

_DELIVERABLE_EXTS = {
    ".zip", ".xlsx", ".docx", ".pdf", ".dxf", ".ifc", ".csv", ".json", ".md", ".txt", ".py"
}


@dataclasses.dataclass
class ToolOutcome:
  """Result of a tool invocation: text for `role=tool` plus optional vision images."""

  text: str
  images: list[dict[str, Any]] = dataclasses.field(default_factory=list)
  audit: dict[str, Any] | None = None


def make_tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


def clip_text(text: str, limit: int = 32_000) -> str:
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut ...]\n"
      f"{text[-(limit - head):]}"
  )


def _command_json(response: dict[str, Any], stage: str) -> dict[str, Any]:
  output = (response.get("output") or "").strip()
  if response.get("exit_code") == 0 and not response.get("truncated") and not response.get("timed_out"):
    try:
      value = json.loads(output)
      if isinstance(value, dict) and isinstance(value.get("ok"), bool):
        return value
    except ValueError:
      pass
  return {"ok": False, "needs_review": True,
          "error": f"{stage} incomplete or invalid, exit={response.get('exit_code')}: {output[:300]}"}


def audit_outcome(report: dict[str, Any], limit: int) -> ToolOutcome:
  """Keep the machine-readable verdict separate from the token-limited view."""
  raw = json.dumps(report, ensure_ascii=False)
  if len(raw) > limit:
    # Summarize failed results first instead of cutting a JSON object in half.
    compact = {k: report.get(k) for k in ("ok", "needs_review", "writer_needs_export", "checked_count", "failed_count")}
    compact["details_truncated"] = True
    rows = [r for r in report.get("reports", []) if not r.get("ok") or r.get("warnings")]
    compact["attention"] = [
        {"path": row.get("path", "")[:280], "issues": str(row.get("issues", []))[:360],
         "warnings": str(row.get("warnings", []))[:160]} for row in rows[:8]
    ]
    compact["ifc_geom_audit"] = report.get("ifc_geom_audit")
    compact["excel_recalc"] = report.get("excel_recalc")
    raw = json.dumps(compact, ensure_ascii=False)
    if len(raw) > limit:
      compact.pop("ifc_geom_audit")
      compact.pop("excel_recalc")
      compact["next"] = "Inspect failing files individually, including exported geometry."
      while compact["attention"] and len(json.dumps(compact, ensure_ascii=False)) > limit:
        compact["attention"].pop()
      raw = json.dumps(compact, ensure_ascii=False)
      if len(raw) > limit:
        raw = json.dumps({"ok": report.get("ok") is True,
                          "needs_review": bool(report.get("needs_review")),
                          "details_truncated": True})
  return ToolOutcome(raw, audit=report)


CORE_READ_TOOLS = [
    make_tool(
        "bash",
        "Run a bash command in the task container and return exit code and output. "
        "Each call runs in a fresh subshell in workdir; only files persist. "
        "For verbose output >30 KB, redirect to /tmp/out.txt and inspect slices.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": "Timeout in seconds (default 120, max 600).",
        },
    ),
    make_tool(
        "read_file",
        "Read a UTF-8 text file or PNG/JPEG/GIF/WEBP image from the task container (up to 10 MB).",
        ["path"],
        path={"type": "string"},
    ),
]

CORE_WRITE_TOOLS = [
    make_tool(
        "write_file",
        "Create or overwrite a file in the task container; creates parent dirs.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={"type": "boolean", "description": "Append to end of file instead."},
    ),
    make_tool(
        "edit_file",
        "Replace exact text in a task container file.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]

VISION_TOOLS = [
    make_tool(
        "inspect_image",
        "Visually inspect an image (PNG/JPEG/WEBP) or render a 1-based page of a PDF "
        "engineering drawing/plan/plot into your multimodal vision context. Use optional "
        "normalized crop_box [x0, y0, x1, y1] (0.0..1.0) to zoom into dense callouts, "
        "electrical symbol legends, title blocks, or small dimensions.",
        ["path"],
        path={"type": "string", "description": "Path to image or .pdf file in task container."},
        page={"type": "integer", "description": "1-based page number when path is a .pdf (default 1)."},
        dpi={"type": "integer", "description": "Render DPI for PDF pages (default 150, max 300)."},
        crop_box={
            "type": "array",
            "items": {"type": "number"},
            "description": "Optional normalized [x0, y0, x1, y1] crop region in 0..1.",
        },
    ),
]

DOMAIN_TOOLS = [
    make_tool(
        "inspect_ifc",
        "Inspect an IFC4/STEP 3D building/MEP model in the task container: "
        "entity inventory or world-coordinate clearance candidates. Run a fresh "
        "export first when the deliverable is a generator. Inspect IDs, units and scan coverage.",
        ["path"],
        path={"type": "string", "description": "Path to .ifc file in task container."},
        source_path={"type": "string", "description": "For Python generators, give the path of the script that produced this fresh IFC. Requires a full unfiltered check_clashes scan."},
        check_clashes={"type": "boolean", "description": "Read real world geometry in the task when available, otherwise flag the translation-only fallback."},
        mesh={"type": "boolean", "description": "Also test triangulated solids at 5 mm tolerance on bounded models. Requires check_clashes=true."},
        min_clearance={
            "type": "number",
            "description": "Minimum required clearance in model units (default 0.0).",
        },
        group_a_types={
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional IFC type filter for group A (e.g. ['IFCPIPESEGMENT']).",
        },
        group_b_types={
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional IFC type filter for group B (e.g. ['IFCBEAM', 'IFCCOLUMN']).",
        },
    ),
    make_tool(
        "search_pdf_spec",
        "Search an engineering specification, drawing notes, or building code PDF/text "
        "file in the task container, returning page-cited clauses and tabular rows.",
        ["path", "query"],
        path={"type": "string", "description": "Path to PDF or text document in container."},
        query={"type": "string", "description": "Keywords, clause ID, or regex pattern."},
        regex={"type": "boolean", "description": "Treat query as regular expression."},
        tables_only={"type": "boolean", "description": "Only return numeric tabular rows."},
        max_hits={"type": "integer", "description": "Maximum hits (default 10)."},
    ),
    make_tool(
        "verify_physics",
        "Run a Python engineering calculation & verification script in an isolated "
        "60s sandbox with pre-imported `math`, `np`, `scipy`, `sp`, "
        "`convert_unit(val, from_u, to_u)`, and `check_safety_factor(cap, dem, sf)`.",
        ["code"],
        code={"type": "string", "description": "Python code for calculation / assertion."},
    ),
    make_tool(
        "convert_unit",
        "Dimensionally verified SI <-> USCS engineering unit conversion "
        "(rejects dimension mismatches such as force vs stress).",
        ["value", "from_unit", "to_unit"],
        value={"type": "number"},
        from_unit={"type": "string"},
        to_unit={"type": "string"},
    ),
    make_tool(
        "inspect_dxf",
        "Inspect an AutoCAD .dxf CAD drawing in the task container: layers, entity types, "
        "block INSERT counts (device takeoff), bounding extents, and TEXT/MTEXT/ATTRIB callouts.",
        ["path"],
        path={"type": "string", "description": "Path to .dxf file in task container."},
        query={"type": "string", "description": "Optional keyword filter for text/attrib callouts."},
        max_texts={"type": "integer", "description": "Maximum text callouts to return (default 80)."},
    ),
    make_tool(
        "inspect_xlsx",
        "Inspect an Excel .xlsx workbook in read-only mode: sheet names, formula counts, "
        "and structured row/cell previews or keyword row search.",
        ["path"],
        path={"type": "string", "description": "Path to .xlsx file in task container."},
        sheet={"type": "string", "description": "Optional specific sheet name to inspect."},
        query={"type": "string", "description": "Optional keyword filter returning matching rows."},
        max_rows={"type": "integer", "description": "Maximum preview rows per sheet (default 40)."},
    ),
    make_tool(
        "audit_deliverables",
        "Deterministic pre-submission deliverable gate: verifies paths exist, recursively "
        "inspects .zip archives, validates XLSX (plus container LibreOffice formula "
        "recalculation), DXF, DOCX, PDF, IFC, PY, JSON.",
        ["paths"],
        paths={
            "type": "array",
            "items": {"type": "string"},
            "description": "List of deliverable paths inside the task container.",
        },
        recalc_excel={
            "type": "boolean",
            "description": "Run LibreOffice headless formula recalculation on .xlsx/.zip (default true).",
        },
    ),
]

SUBTASK_TOOL = [
    make_tool(
        "delegate_subtask",
        "Delegate a bounded READ-ONLY reconnaissance, multi-file spec audit, or "
        "quantitative verification subtask to an isolated child context so bulky reads "
        "do not pollute your cached conversation prefix. Returns a concise cited report.",
        ["goal"],
        goal={"type": "string", "description": "Specific read-only question, files to inspect, and exact facts/numbers to return."},
        max_turns={"type": "integer", "description": "Max turns for child (default 20, max 30)."},
    ),
]

MCP_CATALOG_TOOLS = [
    make_tool(
        "mcp_find",
        "Inspect descriptions and parameter schemas of matching task MCP tools.",
        ["query"],
        query={"type": "string"},
    ),
    make_tool(
        "mcp_call",
        "Invoke a task MCP tool by its catalog name.",
        ["tool", "arguments"],
        tool={"type": "string"},
        arguments={"type": "object"},
    ),
]


class ToolRouter:
  """Routes tool calls across container primitives, vision, domain tools, and MCP."""

  def __init__(
      self,
      session: taskbridge.Session,
      config: HarnessConfig,
      mcp: MCPRegistry,
  ):
    self.session = session
    self.config = config
    self.mcp = mcp
    self.written_paths: list[str] = []
    self._marker_created: bool = False
    self._export_checks: dict[str, dict[str, Any]] = {}

  def schemas(
      self, read_only: bool = False, allow_subtasks: bool = False, *, lean: bool = False
  ) -> list[dict[str, Any]]:
    """Keep core I/O, visual inspection and MCP interfaces under a short wall-clock budget."""
    tools = list(CORE_READ_TOOLS)
    if not read_only:
      tools += CORE_WRITE_TOOLS
    if self.config.enable_vision:
      tools += VISION_TOOLS
    if not lean and self.config.enable_domain_tools:
      tools += DOMAIN_TOOLS
    if not lean and allow_subtasks and self.config.enable_subtasks:
      tools += SUBTASK_TOOL
    if self.mcp.entries:
      if self.mcp.direct_mode:
        tools += self.mcp.direct_functions
      else:
        tools += MCP_CATALOG_TOOLS
    return tools

  def builtin_tool_names(self) -> set[str]:
    names = {
        t["function"]["name"]
        for t in (
            CORE_READ_TOOLS
            + CORE_WRITE_TOOLS
            + VISION_TOOLS
            + DOMAIN_TOOLS
            + SUBTASK_TOOL
            + MCP_CATALOG_TOOLS
        )
    }
    return names

  def resolve_path(self, path: str) -> str:
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def run_preflight(self) -> str:
    """Zero-turn container reconnaissance: layout, Python libs, CLI tools, and mtime marker."""
    wd = shlex.quote(self.session.workdir)
    probe_cmd = (
        "touch /tmp/.ple_start_marker 2>/dev/null || true; "
        "echo '=== PWD ==='; pwd; "
        "echo '=== TOP FILES ==='; ls -la; "
        f"for d in {wd} /app /app/files /filesystem; do "
        "  if [ -d \"$d\" ]; then echo \"=== DIR $d ===\"; "
        "  find \"$d\" -maxdepth 3 -not -path '*/.*' 2>/dev/null | head -n 50; fi; "
        "done; "
        "echo '=== CLI TOOLS ==='; "
        "for c in python3 libreoffice soffice pdftoppm pdftotext pdfimages unzip zip; do "
        "  command -v \"$c\" >/dev/null 2>&1 && echo \"cli:$c=yes\" || echo \"cli:$c=no\"; "
        "done; "
        "echo '=== PYTHON PKGS ==='; "
        "python3 -c \"import importlib.util as u; "
        "pkgs=['numpy','scipy','sympy','pandas','openpyxl','docx','pypdf','fitz','pdfplumber','PIL','matplotlib','ezdxf','ifcopenshell','cv2']; "
        "print(' '.join(f'{p}:{\\\"Y\\\" if u.find_spec(p) else \\\"N\\\"}' for p in pkgs))\" 2>/dev/null || true"
    )
    try:
      res = await self.session.exec(probe_cmd, timeout_sec=30)
      self._marker_created = True
      return clip_text(res.get("output") or "(preflight empty)", 8_000)
    except (taskbridge.TaskError, Exception) as exc:  # pylint: disable=broad-exception-caught
      await self.session.log(f"preflight_skipped: {exc}")
      return ""

  async def discover_new_deliverables(self) -> list[str]:
    """Discovers likely deliverable files written via write_file or bash scripts."""
    paths = list(self.written_paths)
    if not self._marker_created:
      return paths
    roots = list(dict.fromkeys([self.session.workdir, "/app", "/filesystem"]))
    quoted_roots = " ".join(shlex.quote(r) for r in roots)
    safe_find_cmd = (
        f"for r in {quoted_roots}; do [ -d \"$r\" ] && find \"$r\" -type f "
        "-newer /tmp/.ple_start_marker "
        "-not -path '*/.*' -not -path '*/__pycache__/*' "
        "-not -path '*/.apps_data/*' -not -path '*/node_modules/*' "
        "-not -path '*/venv/*' -not -path '*/.venv/*' "
        "-not -name '*.log' -not -name '*.tmp' -not -name '*.pyc' "
        "-not -name '*.db' -not -name '*.sqlite*' "
        "2>/dev/null; done | sort -u | head -n 40"
    )
    try:
      res = await self.session.exec(safe_find_cmd, timeout_sec=20)
      if res.get("exit_code") == 0:
        for line in (res.get("output") or "").splitlines():
          p = line.strip()
          if not p.startswith("/") or p in paths:
            continue
          ext = posixpath.splitext(p)[1].lower()
          if ext in _DELIVERABLE_EXTS:
            paths.append(p)
    except (taskbridge.TaskError, Exception):  # pylint: disable=broad-exception-caught
      pass
    return paths[:30]

  async def dispatch(
      self,
      name: str,
      args: dict[str, Any],
      read_only: bool = False,
      finish_margin: float = 180.0,
  ) -> ToolOutcome:
    await self.session.log(f"tool:{name} {json.dumps(args)[:350]}")
    if read_only and name in ("write_file", "edit_file"):
      return ToolOutcome(f"error: {name} is disabled in read-only mode")
    try:
      if name == "mcp_call":
        target = str(args.get("tool", ""))
        raw_args = args.get("arguments") or {}
        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        txt, imgs = await self.mcp.call_outcome(target, parsed_args)
        return ToolOutcome(clip_text(txt, self.config.tool_result_chars), imgs)
      if name == "mcp_find":
        return ToolOutcome(self.mcp.find(str(args.get("query", ""))))
      if name in self.mcp.entries:
        txt, imgs = await self.mcp.call_outcome(name, args)
        return ToolOutcome(clip_text(txt, self.config.tool_result_chars), imgs)

      if name == "bash":
        return ToolOutcome(
            clip_text(
                await self._bash(
                    args["command"],
                    args.get("timeout_sec", 120),
                    finish_margin=finish_margin,
                ),
                self.config.tool_result_chars,
            )
        )
      if name == "read_file":
        return await self._read_file(args["path"])
      if name == "write_file":
        return ToolOutcome(
            await self._write_file(
                args["path"], args["content"], bool(args.get("append", False))
            )
        )
      if name == "edit_file":
        return ToolOutcome(
            await self._edit_file(
                args["path"],
                args["old_text"],
                args["new_text"],
                bool(args.get("replace_all", False)),
            )
        )
      if name == "inspect_image":
        return await self._inspect_image(args)
      if name == "inspect_ifc":
        return ToolOutcome(
            clip_text(await self._inspect_ifc(args), self.config.tool_result_chars)
        )
      if name == "search_pdf_spec":
        return ToolOutcome(
            clip_text(
                await self._search_pdf_spec(args), self.config.tool_result_chars
            )
        )
      if name == "verify_physics":
        out = await run_physics_script_isolated(str(args["code"]), timeout_sec=60.0)
        return ToolOutcome(
            clip_text(
                json.dumps(out, ensure_ascii=False, indent=2),
                self.config.tool_result_chars,
            )
        )
      if name == "convert_unit":
        return ToolOutcome(
            json.dumps(
                convert_unit(float(args["value"]), args["from_unit"], args["to_unit"]),
                ensure_ascii=False,
            )
        )
      if name == "inspect_dxf":
        return ToolOutcome(
            clip_text(await self._inspect_dxf(args), self.config.tool_result_chars)
        )
      if name == "inspect_xlsx":
        return ToolOutcome(
            clip_text(await self._inspect_xlsx(args), self.config.tool_result_chars)
        )
      if name == "audit_deliverables":
        recalc = True if args.get("recalc_excel") is None else bool(args.get("recalc_excel"))
        report = await self._audit_deliverables(args.get("paths") or [], recalc_excel=recalc)
        return audit_outcome(report, self.config.tool_result_chars)
      return ToolOutcome(f"error: unknown tool {name!r}")
    except taskbridge.TaskError as exc:
      return ToolOutcome(f"error: {exc}")
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
      return ToolOutcome(f"error: {type(exc).__name__}: {exc}")

  async def _bash(
      self, command: str, timeout_sec: Any = 120, finish_margin: float = 180.0
  ) -> str:
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - finish_margin)))
    res = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if res.get("timed_out") else ""
    trunc = (
        " (truncated at 100 KB; redirect output to /tmp/out.txt to inspect fully)"
        if res.get("truncated")
        else ""
    )
    return f"exit code {res['exit_code']}{note}{trunc}\n{res['output'] or '(no output)'}"

  async def _read_file(self, path: str) -> ToolOutcome:
    resolved = self.resolve_path(path)
    data = await self.session.read_file(resolved)
    if self.config.enable_vision and detect_image_mime(data):
      payload = await asyncio.to_thread(prepare_image_payload, data)
      if payload.get("ok"):
        meta = {
            "path": resolved,
            "mime_type": payload["mime_type"],
            "width": payload["width"],
            "height": payload["height"],
            "size_bytes": payload["size_bytes"],
            "note": "Image attached in the following multimodal user frame.",
        }
        return ToolOutcome(
            text=json.dumps(meta, ensure_ascii=False),
            images=[{"label": resolved, "data_url": payload["data_url"]}],
        )
      return ToolOutcome(f"error reading image {resolved}: {payload.get('error')}")
    if b"\0" in data[:8192]:
      return ToolOutcome(
          f"{resolved} is a binary file ({len(data)} bytes); inspect it with "
          "inspect_image (for PDFs/drawings), search_pdf_spec, inspect_ifc, "
          "or bash (python3, unzip -l, ...)."
      )
    return ToolOutcome(
        clip_text(
            data.decode("utf-8", "replace") or "(empty file)",
            self.config.tool_result_chars,
        )
    )

  async def _inspect_image(self, args: dict[str, Any]) -> ToolOutcome:
    resolved = self.resolve_path(args["path"])
    crop_box = args.get("crop_box")
    page = taskbridge.positive_int(args.get("page"), 1, 5000)
    dpi = max(72, taskbridge.positive_int(args.get("dpi"), 150, 300))

    if resolved.lower().endswith(".pdf"):
      raw = await self.session.read_result(resolved)
      if raw.get("ok") and not raw.get("truncated"):
        pdf_bytes = base64.b64decode(raw["content_b64"])
        rendered = await asyncio.to_thread(
            render_pdf_page_to_png, pdf_bytes, page, dpi, crop_box
        )
        if rendered.get("ok"):
          meta = {k: v for k, v in rendered.items() if k != "data_url"}
          meta["path"] = resolved
          return ToolOutcome(
              text=json.dumps(meta, ensure_ascii=False),
              images=[{
                  "label": f"{resolved} (page {page}/{rendered.get('total_pages')}, crop={crop_box})",
                  "data_url": rendered["data_url"],
              }],
          )
      # Fallback for >10 MB PDF or missing PDFium: render single page via container pdftoppm
      out_prefix = f"/tmp/.ple_page_{abs(hash(resolved)) % 100000}_{page}"
      qp = shlex.quote(resolved)
      qo = shlex.quote(out_prefix)
      cmd = (
          f"rm -f {qo}*.png && "
          f"pdftoppm -png -r {dpi} -f {page} -l {page} -- {qp} {qo} && "
          f"ls -1 {qo}*.png | head -n 1"
      )
      res = await self.session.exec(cmd, timeout_sec=60)
      lines = [l.strip() for l in (res.get("output") or "").splitlines() if l.strip()]
      png_path = lines[-1] if res.get("exit_code") == 0 and lines else ""
      if not png_path or not png_path.endswith(".png"):
        return ToolOutcome(
            f"error: failed to render PDF page {page} of {resolved}: {res.get('output', '')[:400]}"
        )
      try:
        png_bytes = await self.session.read_file(png_path)
      finally:
        try:
          await self.session.exec(f"rm -f {qo}*.png", timeout_sec=10)
        except Exception:  # pylint: disable=broad-exception-caught
          pass
      payload = await asyncio.to_thread(prepare_image_payload, png_bytes, crop_box=crop_box)
      if not payload.get("ok"):
        return ToolOutcome(f"error: {payload.get('error')}")
      meta = {k: v for k, v in payload.items() if k != "data_url"}
      meta.update({"path": resolved, "page": page, "dpi": dpi, "rendered_via": "pdftoppm"})
      return ToolOutcome(
          text=json.dumps(meta, ensure_ascii=False),
          images=[{"label": f"{resolved} page {page}", "data_url": payload["data_url"]}],
      )

    data = await self.session.read_file(resolved)
    payload = await asyncio.to_thread(prepare_image_payload, data, crop_box=crop_box)
    if not payload.get("ok"):
      return ToolOutcome(f"error: {payload.get('error')}")
    meta = {k: v for k, v in payload.items() if k != "data_url"}
    meta["path"] = resolved
    return ToolOutcome(
        text=json.dumps(meta, ensure_ascii=False),
        images=[{"label": f"{resolved} (crop={crop_box})", "data_url": payload["data_url"]}],
    )

  async def _write_file(self, path: str, content: str, append: bool = False) -> str:
    resolved = self.resolve_path(path)
    size = await self.session.write_file(resolved, content, append=append)
    if resolved not in self.written_paths:
      self.written_paths.append(resolved)
    return f"wrote {size} bytes to {resolved}"

  async def _edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    resolved = self.resolve_path(path)
    text = (await self.session.read_file(resolved)).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text not found in {resolved}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {resolved}; "
          "add surrounding context or set replace_all=true"
      )
    await self.session.write_file(
        resolved, text.replace(old_text, new_text, -1 if replace_all else 1)
    )
    if resolved not in self.written_paths:
      self.written_paths.append(resolved)
    return f"replaced {count if replace_all else 1} occurrence(s) in {resolved}"

  async def _inspect_ifc(self, args: dict[str, Any]) -> str:
    resolved = self.resolve_path(args["path"])
    min_clr = float(args.get("min_clearance") if args.get("min_clearance") is not None else 0.0)
    world_error = ""
    source = self.resolve_path(args["source_path"]) if args.get("source_path") else None
    if source and (not args.get("check_clashes") or args.get("group_a_types") or args.get("group_b_types")):
      return json.dumps({"ok": False, "needs_review": True,
                         "error": "Pair a generator with a full, unfiltered check_clashes scan."})
    if source:
      self._export_checks.pop(source, None)
    if args.get("check_clashes"):
      try:
        cmd = build_container_ifc_geom_audit_cmd(
            [resolved], min_clearance=min_clr, group_a_types=args.get("group_a_types"),
            group_b_types=args.get("group_b_types"), mesh=bool(args.get("mesh")),
            source_path=source,
        )
        response = await self.session.exec(cmd, timeout_sec=100)
        verdict = _command_json(response, "world geometry")
        if verdict.get("results") and not verdict["results"][0].get("skipped"):
          row = verdict["results"][0]
          if (source and verdict.get("ok") and row.get("complete_box_scan") and
              row.get("export_predates_source") is False and row.get("source_sha256") and
              row.get("export_sha256") and row.get("target") == resolved):
            self._export_checks[source] = {
                "target": resolved, "source_sha256": row["source_sha256"],
                "export_sha256": row["export_sha256"],
                "mesh_pairs": row.get("mesh_intersections", {}).get("pairs"),
            }
          return json.dumps(verdict, ensure_ascii=False)
        world_error = str(verdict.get("error") or "No usable IfcOpenShell result")[:350]
      except (taskbridge.TaskError, ValueError, TypeError) as exc:
        world_error = str(exc)[:350]
    raw = await self.session.read_result(resolved)
    if raw.get("ok") and not raw.get("truncated"):
      text = base64.b64decode(raw["content_b64"]).decode("utf-8", errors="replace")
      report = await asyncio.to_thread(
          inspect_ifc_text,
          text,
          bool(args.get("check_clashes", False)),
          min_clr,
          args.get("group_a_types"),
          args.get("group_b_types"),
      )
      report["ok"] = True
      report["path"] = resolved
      report["size_bytes"] = raw.get("size")
      if world_error:
        report = {"needs_review": True, "complete_box_scan": False,
                  "world_geometry_unavailable": world_error, **report}
      return json.dumps(report, ensure_ascii=False, indent=2)

    py_src = (
        "import collections, re, json; "
        f"p={resolved!r}; "
        "c=collections.Counter(); schema='UNKNOWN'; txt_head=''\n"
        "with open(p,'r',encoding='utf-8',errors='replace') as f:\n"
        "  for i,line in enumerate(f):\n"
        "    if i<40: txt_head+=line\n"
        "    m=re.match(r'^\\s*#\\d+\\s*=\\s*([A-Z0-9_]+)\\s*\\(', line)\n"
        "    if m: c[m.group(1)]+=1\n"
        "sm=re.search(r\"FILE_SCHEMA\\s*\\(\\s*\\(\\s*'([^']+)'\", txt_head, re.I); "
        "schema=sm.group(1) if sm else schema; "
        "print(json.dumps({'ok':True,'path':p,'schema':schema,'total_entities':sum(c.values()),'top_entity_counts':dict(c.most_common(30))}, indent=2))"
    )
    res = await self.session.exec("python3 -c " + shlex.quote(py_src), timeout_sec=120)
    report = _command_json(res, "IFC inventory")
    if world_error:
      report = {"needs_review": True, "complete_box_scan": False,
                "world_geometry_unavailable": world_error, **report}
    return json.dumps(report, ensure_ascii=False)

  async def _search_pdf_spec(self, args: dict[str, Any]) -> str:
    resolved = self.resolve_path(args["path"])
    max_hits = taskbridge.positive_int(args.get("max_hits"), 10, 40)
    raw = await self.session.read_result(resolved)
    if raw.get("ok") and not raw.get("truncated"):
      data = base64.b64decode(raw["content_b64"])

      def _run() -> dict[str, Any]:
        if resolved.lower().endswith(".pdf"):
          pages = extract_pdf_pages_from_bytes(data)
        else:
          lines = data.decode("utf-8", errors="replace").splitlines()
          pages = [
              (i // 80 + 1, "\n".join(lines[i : i + 80]))
              for i in range(0, max(1, len(lines)), 80)
          ]
        out = search_pages(
            pages,
            query=str(args["query"]),
            regex=bool(args.get("regex", False)),
            tables_only=bool(args.get("tables_only", False)),
            max_hits=max_hits,
        )
        out["path"] = resolved
        return out

      res = await asyncio.to_thread(_run)
      return json.dumps(res, ensure_ascii=False, indent=2)
    # Seamless >10 MB PDF search fallback directly inside the task container
    # (handles 56 MB UFC Foundations, 15 MB FHWA GEC13, 12 MB GSA PBS-P100, etc.)
    if raw.get("truncated") and resolved.lower().endswith(".pdf"):
      cmd = build_container_pdf_search_cmd(
          resolved,
          query=str(args["query"]),
          regex=bool(args.get("regex", False)),
          max_hits=max_hits,
      )
      exec_res = await self.session.exec(cmd, timeout_sec=120)
      if exec_res.get("exit_code") == 0 and (exec_res.get("output") or "").strip():
        return exec_res["output"].strip()
      return f"error: container >10 MB PDF search failed: {exec_res.get('output', '')[:400]}"
    return (
        f"error: {resolved} could not be read directly ({raw.get('error') or 'over 10 MB'}); "
        "use bash with pdftotext or python3 fitz/pypdf inside the task container."
    )

  async def _inspect_dxf(self, args: dict[str, Any]) -> str:
    resolved = self.resolve_path(args["path"])
    max_texts = taskbridge.positive_int(args.get("max_texts"), 80, 300)
    data = await self.session.read_file(resolved)
    res = await asyncio.to_thread(
        inspect_dxf_bytes, data, args.get("query"), max_texts
    )
    res["path"] = resolved
    return json.dumps(res, ensure_ascii=False, indent=2)

  async def _inspect_xlsx(self, args: dict[str, Any]) -> str:
    resolved = self.resolve_path(args["path"])
    max_rows = taskbridge.positive_int(args.get("max_rows"), 40, 200)
    data = await self.session.read_file(resolved)
    res = await asyncio.to_thread(
        inspect_xlsx_bytes, data, args.get("sheet"), args.get("query"), max_rows
    )
    res["path"] = resolved
    return json.dumps(res, ensure_ascii=False, indent=2)

  def export_hints(self, paths: list[str]) -> list[dict[str, Any]]:
    """Return paths to inspect again, never label older measurements as current."""
    return [{"source": path, "last_inspected_export": self._export_checks.get(path, {}).get("target")}
            for path in paths]

  async def _audit_deliverables(
      self, paths: list[str], recalc_excel: bool = True
  ) -> dict[str, Any]:
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
      return {"ok": False, "error": "expected a nonempty list of deliverable paths"}
    resolved_paths = [self.resolve_path(p) for p in paths]
    reports: list[dict[str, Any]] = []
    has_xlsx_or_zip = False
    has_ifc_or_zip = False
    with tempfile.TemporaryDirectory(prefix="ple-audit-") as tmpdir:
      for idx, resolved in enumerate(resolved_paths):
        if resolved.lower().endswith((".xlsx", ".zip")):
          has_xlsx_or_zip = True
        if resolved.lower().endswith((".ifc", ".zip")):
          has_ifc_or_zip = True
        res = await self.session.read_result(resolved)
        if not res.get("ok"):
          reports.append({
              "path": resolved,
              "ok": False,
              "issues": [res.get("error") or "file unreadable or missing"],
              "warnings": [],
          })
          continue
        if res.get("truncated"):
          chk = await self.session.exec(
              f"ls -la -- {shlex.quote(resolved)}", timeout_sec=30
          )
          reports.append({
              "path": resolved,
              "ok": chk["exit_code"] == 0,
              "meta": {"size_bytes": res.get("size"), "content_unread": True},
              "issues": [] if chk["exit_code"] == 0 else [chk["output"]],
              "warnings": ["Read truncated. Only existence checked here. Verify contents in task."],
          })
          continue
        data = base64.b64decode(res["content_b64"])
        ext = posixpath.splitext(resolved)[1] or ".bin"
        local_copy = pathlib.Path(tmpdir) / f"item_{idx}{ext}"
        try:
          local_copy.write_bytes(data)
          rep = await asyncio.to_thread(audit_single_file, local_copy)
        finally:
          # Free /tmp immediately so auditing dozens of files never hits 1 GB tmpfs cap.
          local_copy.unlink(missing_ok=True)
        rep["path"] = resolved
        reports.append(rep)

    excel_recalc: dict[str, Any] | None = None
    if recalc_excel and has_xlsx_or_zip:
      try:
        lo_res = await self.session.exec(
            build_container_xlsx_recalc_cmd(resolved_paths), timeout_sec=180
        )
        excel_recalc = _command_json(lo_res, "Excel recalculation")
      except (taskbridge.TaskError, ValueError) as exc:
        excel_recalc = {"ok": False, "error": f"excel_recalc exception: {exc}"}

    # Associate an unfiltered inspection with the declared writer by content.
    # Re-read the generated IFC on the gate, even if it lives in scratch space.
    # This checks file identity and ordering, not causality or design validity.
    writers = [r for r in reports if r.get("meta", {}).get("ifc_writer")]
    linked = {}
    for report in writers:
      path = report["path"]
      prior = self._export_checks.get(path)
      if prior and prior["source_sha256"] == report["meta"].get("ifc_writer_sha256"):
        linked[path] = prior
    targets = list(dict.fromkeys([x["target"] for x in linked.values()] + resolved_paths))
    ifc_geom_audit: dict[str, Any] | None = None
    if has_ifc_or_zip or linked:
      try:
        ifc_res = await self.session.exec(
            build_container_ifc_geom_audit_cmd(targets), timeout_sec=90
        )
        ifc_geom_audit = _command_json(ifc_res, "IFC geometry")
      except (taskbridge.TaskError, ValueError) as exc:
        ifc_geom_audit = {"ok": False, "error": f"ifc_geom_audit exception: {exc}"}

    failed = [r for r in reports if not r["ok"]]
    excel_ok = True if excel_recalc is None else bool(excel_recalc.get("ok", False))
    ifc_ok = True if ifc_geom_audit is None else bool(ifc_geom_audit.get("ok", False))
    meta = [r.get("meta", {}) for r in reports]
    ifc = ifc_geom_audit or {}
    reloaded = {r.get("target"): r for r in ifc.get("results", []) if isinstance(r, dict)}
    checks = []
    for report in writers:
      source = report["path"]
      record = linked.get(source, {})
      row = reloaded.get(record.get("target"), {})
      matching = bool(record and row.get("complete_box_scan") and
                      row.get("export_sha256") == record.get("export_sha256"))
      checks.append({"source": source, "export": record.get("target"),
                     "same_files_rechecked": matching,
                     "remaining_overlap_candidates": row.get("remaining_overlap_candidates"),
                     "mesh_pairs_on_inspection": record.get("mesh_pairs") if matching else None})
    writer_review = any(not c["same_files_rechecked"] for c in checks)
    return {
        "ok": len(failed) == 0 and excel_ok and ifc_ok,
        "needs_review": bool(ifc.get("needs_review") or writer_review
                             or any(c["mesh_pairs_on_inspection"] for c in checks) or any(
            m.get("zip_audit_truncated") or m.get("content_unread") for m in meta
        )),
        "writer_needs_export": writer_review,
        "generator_checks": checks,
        "checked_count": len(reports),
        "failed_count": len(failed),
        "reports": reports,
        "excel_recalc": excel_recalc,
        "ifc_geom_audit": ifc_geom_audit,
    }
