# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""AutoCAD DXF drawing & Excel XLSX structured read-only inspectors.

Directly targets the 48 input `.dxf` drawings and 297 `.xlsx` spreadsheets
observed across the 29 public PLE dev tasks, running cleanly in the serve
container with zero task-specific hardcoding.
"""

from __future__ import annotations

import collections
import io
import re
from typing import Any


def inspect_dxf_bytes(
    data: bytes,
    query: str | None = None,
    max_texts: int = 80,
) -> dict[str, Any]:
  """Inspects an AutoCAD DXF file: layers, entity types, blocks, extents, and text callouts."""
  q_low = (query or "").strip().lower()
  try:
    import ezdxf  # pylint: disable=import-outside-toplevel

    text_stream = io.StringIO(data.decode("utf-8", errors="replace"))
    doc = ezdxf.read(text_stream)
    msp = doc.modelspace()

    entity_types: collections.Counter[str] = collections.Counter()
    layer_counts: collections.Counter[str] = collections.Counter()
    block_inserts: collections.Counter[str] = collections.Counter()
    callouts: list[dict[str, Any]] = []

    xmin = ymin = float("inf")
    xmax = ymax = float("-inf")

    for e in msp:
      etype = e.dxftype()
      entity_types[etype] += 1
      layer = getattr(e.dxf, "layer", "0")
      layer_counts[layer] += 1

      if etype == "INSERT":
        bname = getattr(e.dxf, "name", "")
        if bname:
          block_inserts[bname] += 1
        ins = getattr(e.dxf, "insert", None)
        if ins is not None:
          xmin, ymin = min(xmin, ins.x), min(ymin, ins.y)
          xmax, ymax = max(xmax, ins.x), max(ymax, ins.y)
        for attrib in getattr(e, "attribs", []):
          val = (getattr(attrib.dxf, "text", "") or "").strip()
          tag = (getattr(attrib.dxf, "tag", "") or "").strip()
          if val and (not q_low or q_low in val.lower() or q_low in tag.lower()):
            if len(callouts) < max_texts:
              callouts.append({"type": "ATTRIB", "layer": layer, "tag": tag, "text": val[:200]})

      elif etype in ("TEXT", "MTEXT", "DIMENSION"):
        raw_txt = ""
        if etype == "MTEXT":
          raw_txt = e.plain_text() if hasattr(e, "plain_text") else getattr(e.dxf, "text", "")
        else:
          raw_txt = getattr(e.dxf, "text", "") or ""
        raw_txt = " ".join(str(raw_txt).split())
        if raw_txt and (not q_low or q_low in raw_txt.lower() or q_low in layer.lower()):
          if len(callouts) < max_texts:
            callouts.append({"type": etype, "layer": layer, "text": raw_txt[:240]})

      elif etype == "LINE":
        for pt in (getattr(e.dxf, "start", None), getattr(e.dxf, "end", None)):
          if pt is not None:
            xmin, ymin = min(xmin, pt.x), min(ymin, pt.y)
            xmax, ymax = max(xmax, pt.x), max(ymax, pt.y)

    extents = (
        {"xmin": round(xmin, 3), "ymin": round(ymin, 3), "xmax": round(xmax, 3), "ymax": round(ymax, 3)}
        if xmin < float("inf")
        else None
    )
    return {
        "ok": True,
        "parser": "ezdxf",
        "dxf_version": doc.dxfversion,
        "total_entities": sum(entity_types.values()),
        "entity_types": dict(entity_types.most_common(25)),
        "top_layers": dict(layer_counts.most_common(30)),
        "block_insert_counts": dict(block_inserts.most_common(40)),
        "extents": extents,
        "callout_count": len(callouts),
        "callouts": callouts,
    }
  except ImportError:
    pass
  except Exception as exc:  # pylint: disable=broad-exception-caught
    return {"ok": False, "error": f"ezdxf parse error: {exc}"}

  # Pure-text fallback if ezdxf is not installed locally
  txt = data.decode("utf-8", errors="replace")
  lines = [l.strip() for l in txt.splitlines()]
  entity_types_fb: collections.Counter[str] = collections.Counter()
  callouts_fb: list[dict[str, Any]] = []
  in_entities = False
  i = 0
  while i + 1 < len(lines):
    code, val = lines[i], lines[i + 1]
    if code == "2" and val == "ENTITIES":
      in_entities = True
    elif in_entities and code == "0" and val == "ENDSEC":
      in_entities = False
    elif in_entities and code == "0":
      entity_types_fb[val] += 1
    elif in_entities and code in ("1", "3") and val:
      if not q_low or q_low in val.lower():
        if len(callouts_fb) < max_texts:
          callouts_fb.append({"type": "TEXT", "text": val[:240]})
    i += 2

  return {
      "ok": sum(entity_types_fb.values()) > 0,
      "parser": "text_fallback",
      "total_entities": sum(entity_types_fb.values()),
      "entity_types": dict(entity_types_fb.most_common(25)),
      "callout_count": len(callouts_fb),
      "callouts": callouts_fb,
  }


def inspect_xlsx_bytes(
    data: bytes,
    sheet: str | None = None,
    query: str | None = None,
    max_rows: int = 40,
    max_cols: int = 20,
) -> dict[str, Any]:
  """Inspects an Excel `.xlsx` workbook in read-only mode (sheets, formulas, preview/search)."""
  import openpyxl  # pylint: disable=import-outside-toplevel

  q_low = (query or "").strip().lower()
  wb_f = openpyxl.load_workbook(io.BytesIO(data), data_only=False, read_only=True)
  wb_v = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
  try:
    sheets = list(wb_f.sheetnames)
    if sheet and sheet not in sheets:
      return {"ok": False, "error": f"sheet {sheet!r} not found; available: {sheets}"}
    targets = [sheet] if sheet else sheets[:8]
    sheet_summaries: list[dict[str, Any]] = []
    for sname in targets:
      ws_f = wb_f[sname]
      ws_v = wb_v[sname]
      rows_preview: list[dict[str, Any]] = []
      total_rows = 0
      formula_cells = 0
      for r_idx, (rf, rv) in enumerate(
          zip(ws_f.iter_rows(values_only=True), ws_v.iter_rows(values_only=True)),
          start=1,
      ):
        total_rows = r_idx
        trimmed_f = rf[:max_cols]
        trimmed_v = rv[:max_cols]
        row_has_data = False
        rendered_cells: list[Any] = []
        for vf, vv in zip(trimmed_f, trimmed_v):
          if vf is not None or vv is not None:
            row_has_data = True
          if isinstance(vf, str) and vf.startswith("="):
            formula_cells += 1
            rendered_cells.append(f"{vv} ({vf})" if vv is not None else vf)
          else:
            rendered_cells.append(vv if vv is not None else vf)
        if not row_has_data:
          continue
        # Strip trailing Nones for compact output
        while rendered_cells and rendered_cells[-1] is None:
          rendered_cells.pop()
        row_str = " ".join(str(c) for c in rendered_cells if c is not None).lower()
        if q_low and q_low not in row_str:
          continue
        if len(rows_preview) < max_rows:
          rows_preview.append({"row": r_idx, "cells": rendered_cells})
        if r_idx >= 2000 and not q_low:
          break
      sheet_summaries.append({
          "sheet": sname,
          "rows_scanned": total_rows,
          "formula_cells": formula_cells,
          "preview_rows": rows_preview,
      })
    return {
        "ok": True,
        "all_sheets": sheets,
        "inspected_sheets": sheet_summaries,
    }
  except Exception as exc:  # pylint: disable=broad-exception-caught
    return {"ok": False, "error": f"xlsx inspect error: {exc}"}
  finally:
    wb_f.close()
    wb_v.close()


def build_container_pdf_search_cmd(
    path: str, query: str, regex: bool = False, max_hits: int = 10
) -> str:
  """Builds a shell-safe container Python command to search >10 MB PDFs via fitz/pypdf/pdftotext."""
  import json  # pylint: disable=import-outside-toplevel
  import shlex  # pylint: disable=import-outside-toplevel

  py_src = f"""
import json, re, shutil, subprocess
path = {json.dumps(path)}
query = {json.dumps(query)}
use_regex = {bool(regex)!r}
max_hits = {int(max_hits)}
pages = []
try:
    import fitz
    doc = fitz.open(path)
    pages = [(i + 1, doc[i].get_text("text")) for i in range(len(doc))]
    doc.close()
except Exception:
    try:
        import pypdf
        r = pypdf.PdfReader(path)
        pages = [(i + 1, p.extract_text() or "") for i, p in enumerate(r.pages)]
    except Exception:
        pt = shutil.which("pdftotext")
        if pt:
            proc = subprocess.run([pt, path, "-"], capture_output=True, text=True, timeout=60, check=False)
            raw_pages = proc.stdout.split("\\x0c")
            pages = [(i + 1, t) for i, t in enumerate(raw_pages) if t.strip()]
if not pages:
    print(json.dumps({{"ok": False, "error": "could not extract text from >10MB PDF in container"}}))
    raise SystemExit(0)
terms = [t for t in re.split(r"[^A-Za-z0-9.\\-/]+", query.lower()) if t]
pat = re.compile(query, re.I) if use_regex else None
hits = []
for pnum, text in pages:
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        score = 0.0
        if pat:
            if pat.search(line):
                score = 10.0
        else:
            low = line.lower()
            if query.lower() in low:
                score += 12.0
            mt = sum(1 for t in terms if t in low)
            if mt:
                score += mt * 2.5 + (4.0 if mt == len(terms) else 0.0)
        if score > 0:
            lo, hi = max(0, idx - 3), min(len(lines), idx + 4)
            hits.append((score, pnum, idx + 1, "\\n".join(lines[lo:hi]).strip()[:1000]))
hits.sort(key=lambda x: (-x[0], x[1], x[2]))
out, seen = [], set()
for sc, pnum, ln, snip in hits:
    b = (pnum, ln // 4)
    if b in seen:
        continue
    seen.add(b)
    out.append({{"page": pnum, "line": ln, "score": round(sc, 2), "snippet": snip}})
    if len(out) >= max_hits:
        break
print(json.dumps({{"ok": True, "path": path, "total_pages": len(pages), "query": query, "hit_count": len(out), "hits": out, "mode": "container_fallback"}}, ensure_ascii=False, indent=2))
""".strip()
  return "python3 -c " + shlex.quote(py_src)
