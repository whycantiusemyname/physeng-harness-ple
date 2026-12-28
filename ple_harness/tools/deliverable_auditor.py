# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Deterministic pre-submission deliverable auditor (Hard-Constraint & Format Gate).

Separates HARD structural/formula defects (`issues` -> `ok=False`) from advisory
placeholder warnings (`warnings`) to eliminate false-positive fix loops. Audits
recursively inside `.zip` archives with strict zip-slip & zip-bomb guards and
per-member `/tmp` cleanup.
"""

from __future__ import annotations

from hashlib import sha256
import json
import pathlib
import re
import shlex
import tempfile
import zipfile
from typing import Any

_PLACEHOLDER_RE = re.compile(
    r"\b(?:TODO|TBD|FIXME|PLACEHOLDER)\b|\[INSERT\b"
)
_EXCEL_ERROR_TOKENS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!"}
_MAX_ZIP_EXTRACT_BYTES = 128 * 1024 * 1024
_MAX_SINGLE_ZIP_MEMBER_BYTES = 32 * 1024 * 1024
_MAX_ZIP_MEMBERS = 200


def _audit_dxf_file(p: pathlib.Path, meta: dict[str, Any], issues: list[str]) -> None:
  """Validates AutoCAD DXF drawing files (structure + optional ezdxf check)."""
  raw = p.read_bytes()
  text = raw.decode("utf-8", errors="replace")
  if "EOF" not in text[-256:]:
    issues.append("DXF missing EOF marker")
  if "ENTITIES" not in text and "SECTION" not in text:
    issues.append("DXF missing SECTION/ENTITIES structure")
  try:
    import ezdxf  # pylint: disable=import-outside-toplevel

    doc = ezdxf.readfile(str(p))
    msp = doc.modelspace()
    meta["dxf_version"] = doc.dxfversion
    meta["layers"] = len(doc.layers)
    meta["entities"] = len(msp)
    if len(msp) == 0:
      issues.append("DXF modelspace has 0 entities")
  except ImportError:
    meta["entities_approx"] = len(
        re.findall(
            r"^\s*(?:LINE|LWPOLYLINE|POLYLINE|CIRCLE|ARC|TEXT|MTEXT|INSERT)\s*$",
            text,
            re.M,
        )
    )
    if meta["entities_approx"] == 0:
      issues.append("DXF contains no recognizable drawing entities")
  except Exception as exc:  # pylint: disable=broad-exception-caught
    issues.append(f"ezdxf parse error: {exc}")


def _audit_xlsx_file(p: pathlib.Path, meta: dict[str, Any], issues: list[str]) -> None:
  import openpyxl  # pylint: disable=import-outside-toplevel

  wb_f = openpyxl.load_workbook(p, data_only=False, read_only=True)
  wb_v = openpyxl.load_workbook(p, data_only=True, read_only=True)
  try:
    meta["sheets"] = wb_f.sheetnames
    formula_errors: list[str] = []
    formula_count = 0
    non_empty_cells = 0
    for sname in wb_f.sheetnames:
      ws_f = wb_f[sname]
      ws_v = wb_v[sname]
      for row_f, row_v in zip(
          ws_f.iter_rows(values_only=True), ws_v.iter_rows(values_only=True)
      ):
        for vf, vv in zip(row_f, row_v):
          if vf is not None:
            non_empty_cells += 1
            if isinstance(vf, str) and vf.startswith("="):
              formula_count += 1
            for candidate in (vf, vv):
              if isinstance(candidate, str) and candidate.strip() in _EXCEL_ERROR_TOKENS:
                formula_errors.append(f"{sname}:{candidate.strip()}")
    meta["non_empty_cells"] = non_empty_cells
    meta["formula_cells"] = formula_count
    if non_empty_cells == 0:
      issues.append("workbook has 0 non-empty cells")
    if formula_errors:
      issues.append(f"Excel formula errors detected: {formula_errors[:10]}")
  finally:
    wb_f.close()
    wb_v.close()


def audit_single_file(
    path: str | pathlib.Path, *, _zip_depth: int = 0,
    _zip_budget: list[int] | None = None,
) -> dict[str, Any]:
  """Audits one deliverable file on disk (recursively inspecting `.zip` members)."""
  p = pathlib.Path(path)
  if p.is_symlink() and not p.exists():
    return {"path": str(p), "ok": False, "issues": ["broken symlink"], "warnings": []}
  if not p.exists():
    return {"path": str(p), "ok": False, "issues": ["file does not exist"], "warnings": []}
  if not p.is_file():
    return {"path": str(p), "ok": False, "issues": ["path is not a regular file"], "warnings": []}

  size = p.stat().st_size
  issues: list[str] = []
  warnings: list[str] = []
  meta: dict[str, Any] = {"size_bytes": size, "ext": p.suffix.lower()}
  if size == 0:
    issues.append("file is empty (0 bytes)")
    return {"path": str(p), "ok": False, "meta": meta, "issues": issues, "warnings": warnings}

  ext = p.suffix.lower()
  try:
    if ext == ".zip":
      with zipfile.ZipFile(p, "r") as zf:
        infos = zf.infolist()
        # Share one byte and entry budget across nested archives. Reading each
        # in-budget member to EOF below also checks its CRC. Avoid an unbounded
        # second pass via testzip(), including on a nested archive.
        if _zip_budget is None:
          _zip_budget = [_MAX_ZIP_EXTRACT_BYTES, _MAX_ZIP_MEMBERS]
        if (_zip_depth >= 2 or len(infos) > _zip_budget[1] or
            sum(i.file_size for i in infos) > _zip_budget[0] or
            any(i.file_size > _MAX_SINGLE_ZIP_MEMBER_BYTES for i in infos)):
          meta["zip_audit_truncated"] = True
          warnings.append("ZIP exceeds audit budget. Verify skipped contents separately.")
        else:
          _zip_budget[1] -= len(infos)
          _zip_budget[0] -= sum(i.file_size for i in infos)
        meta["member_count"] = len(infos)
        meta["members"] = [i.filename for i in infos[:50]]
        empty_members = [i.filename for i in infos if not i.is_dir() and i.file_size == 0]
        if empty_members:
          issues.append(f"empty zip members: {empty_members[:10]}")
        if not infos:
          issues.append("zip archive has 0 members")

        unsafe_names = [
            i.filename for i in infos if
            pathlib.PureWindowsPath(i.filename).anchor or
            ".." in pathlib.PureWindowsPath(i.filename).parts
        ]
        if unsafe_names:
          issues.append(f"unsafe zip path traversal: {unsafe_names[:4]}")
        if len({i.filename for i in infos}) < len(infos):
          issues.append("ZIP contains ambiguous duplicate member names")
        if not meta.get("zip_audit_truncated") and not unsafe_names and infos:
          member_failures: list[dict[str, Any]] = []
          with tempfile.TemporaryDirectory(prefix="ple-zip-audit-") as ztmp:
            ztmp_root = pathlib.Path(ztmp).resolve()
            for info in infos[:_MAX_ZIP_MEMBERS]:
              if info.is_dir() or info.file_size == 0:
                continue
              if info.filename.startswith("__MACOSX/") or pathlib.PurePosixPath(info.filename).name.startswith("._"):
                continue
              dest = (ztmp_root / info.filename).resolve()
              if not dest.is_relative_to(ztmp_root):
                issues.append(f"unsafe zip path traversal: {info.filename}")
                continue
              with zf.open(info, "r") as zfh:
                chunk = zfh.read(_MAX_SINGLE_ZIP_MEMBER_BYTES + 1)
              if len(chunk) > _MAX_SINGLE_ZIP_MEMBER_BYTES:
                warnings.append(f"skipped huge zip member >32 MiB: {info.filename}")
                continue
              dest.parent.mkdir(parents=True, exist_ok=True)
              try:
                dest.write_bytes(chunk)
                sub_rep = audit_single_file(dest, _zip_depth=_zip_depth + 1, _zip_budget=_zip_budget)
                if not sub_rep["ok"]:
                  member_failures.append({
                      "member": info.filename,
                      "issues": sub_rep["issues"],
                  })
                for marker in ("ifc_writer", "zip_audit_truncated"):
                  if sub_rep.get("meta", {}).get(marker):
                    meta[marker] = True
                for w in sub_rep.get("warnings") or []:
                  if len(warnings) < 15:
                    warnings.append(f"zip member '{info.filename}': {w}")
              finally:
                dest.unlink(missing_ok=True)
          if member_failures:
            meta["member_failures"] = member_failures[:15]
            for mf in member_failures[:10]:
              issues.append(f"zip member '{mf['member']}': {'; '.join(mf['issues'])}")

    elif ext == ".py":
      source_bytes = p.read_bytes()
      src = source_bytes.decode("utf-8", errors="replace")
      compile(src, str(p), "exec")
      # Compiling an IFC writer is not evidence about the geometry it emits.
      if re.search(r"\b(?:from|import)\s+ifcopenshell\b", src) and re.search(
          r"\.write\s*\(|\.to_string\s*\(", src
      ):
        meta["ifc_writer"] = True
        meta["ifc_writer_sha256"] = sha256(source_bytes).hexdigest()
        warnings.append("IFC generator: review a fresh exported model, not just Python syntax.")
      meta["lines"] = src.count("\n") + 1
      if _PLACEHOLDER_RE.search(src):
        warnings.append("contains TODO/TBD/PLACEHOLDER text")

    elif ext == ".json":
      text = p.read_bytes().decode("utf-8")

      def _reject_const(c: str) -> None:
        raise ValueError(f"non-standard JSON constant {c}")

      json.loads(text, parse_constant=_reject_const)
      if _PLACEHOLDER_RE.search(text):
        warnings.append("contains TODO/TBD/PLACEHOLDER text")

    elif ext == ".ifc":
      text = p.read_bytes().decode("utf-8", errors="replace")
      _audit_ifc_file(text, meta, issues, warnings)

    elif ext == ".dxf":
      _audit_dxf_file(p, meta, issues)

    elif ext == ".xlsx":
      _audit_xlsx_file(p, meta, issues)

    elif ext == ".docx":
      import docx  # pylint: disable=import-outside-toplevel

      d = docx.Document(str(p))
      text = "\n".join(par.text for par in d.paragraphs)
      table_text = "\n".join(
          cell.text for tbl in d.tables for row in tbl.rows for cell in row.cells
      )
      meta["paragraphs"] = len(d.paragraphs)
      meta["tables"] = len(d.tables)
      if not text.strip() and not d.tables:
        issues.append("docx document has no text or tables")
      if _PLACEHOLDER_RE.search(text + "\n" + table_text):
        warnings.append("docx contains TODO/TBD/PLACEHOLDER text")

    elif ext == ".pdf":
      import pypdf  # pylint: disable=import-outside-toplevel

      reader = pypdf.PdfReader(str(p))
      meta["pages"] = len(reader.pages)
      if len(reader.pages) == 0:
        issues.append("pdf has 0 pages")

    elif ext in (".md", ".txt", ".csv", ".yaml", ".yml", ".html", ".xml"):
      text = p.read_bytes().decode("utf-8", errors="replace")
      meta["chars"] = len(text)
      if not text.strip():
        issues.append("text file is whitespace-only")
      if _PLACEHOLDER_RE.search(text):
        warnings.append("contains TODO/TBD/PLACEHOLDER text")

  except Exception as exc:  # pylint: disable=broad-exception-caught
    issues.append(f"format validation error: {type(exc).__name__}: {exc}")

  return {
      "path": str(p),
      "ok": len(issues) == 0,
      "meta": meta,
      "issues": issues,
      "warnings": warnings,
  }


def _audit_ifc_file(
    text: str,
    meta: dict[str, Any],
    issues: list[str],
    warnings: list[str],
) -> None:
  """Audits STEP/IFC4 structure AND catches mixed mm/metre placement unit bugs."""
  if "ISO-10303-21;" not in text[:1024]:
    issues.append("missing ISO-10303-21; STEP header")
  if "END-ISO-10303-21;" not in text[-2048:]:
    issues.append("missing END-ISO-10303-21; STEP footer")
  if "FILE_SCHEMA" not in text[:4096]:
    issues.append("missing FILE_SCHEMA declaration")

  # Detect declared SI length unit scale (MILLI METRE vs METRE)
  is_milli = bool(
      re.search(
          r"IFCSIUNIT\s*\([^)]*\.LENGTHUNIT\.\s*,\s*\.MILLI\.\s*,\s*\.METRE\.",
          text,
          re.I,
      )
  )
  is_metre = bool(
      re.search(
          r"IFCSIUNIT\s*\([^)]*\.LENGTHUNIT\.\s*,\s*\$\s*,\s*\.METRE\.",
          text,
          re.I,
      )
  )
  meta["length_unit"] = "MILLI_METRE" if is_milli else ("METRE" if is_metre else "UNKNOWN")

  # Parse Cartesian points and Axis2Placement3D references to check placement scale
  pts: dict[str, tuple[float, float, float]] = {}
  for m in re.finditer(
      r"(#\d+)\s*=\s*IFCCARTESIANPOINT\s*\(\s*\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)(?:\s*,\s*([-+0-9.eE]+))?\s*\)\s*\)",
      text,
      re.I,
  ):
    try:
      x = float(m.group(2))
      y = float(m.group(3))
      z = float(m.group(4)) if m.group(4) is not None else 0.0
      pts[m.group(1)] = (x, y, z)
    except ValueError:
      continue

  placement_mags: list[float] = []
  for m in re.finditer(
      r"IFCAXIS2PLACEMENT3D\s*\(\s*(#\d+)\s*,", text, re.I
  ):
    pt = pts.get(m.group(1))
    if pt is None:
      continue
    mag = max(abs(pt[0]), abs(pt[1]), abs(pt[2]))
    if mag > 1e-6:
      placement_mags.append(mag)

  # Sample profile / extrusion dimensions
  geom_dims: list[float] = []
  for m in re.finditer(
      r"IFCEXTRUDEDAREASOLID\s*\([^,]+,[^,]+,[^,]+,\s*([-+0-9.eE]+)\s*\)",
      text,
      re.I,
  ):
    try:
      v = abs(float(m.group(1)))
      if v > 1e-6:
        geom_dims.append(v)
    except ValueError:
      pass
  for m in re.finditer(
      r"IFCRECTANGLEPROFILEDEF\s*\([^,]+,[^,]+,[^,]+,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)",
      text,
      re.I,
  ):
    try:
      geom_dims.extend([abs(float(m.group(1))), abs(float(m.group(2)))])
    except ValueError:
      pass

  if placement_mags:
    placement_mags.sort()
    p95_place = placement_mags[int(0.95 * (len(placement_mags) - 1))]
    meta["placement_count"] = len(placement_mags)
    meta["placement_p95_raw"] = round(p95_place, 4)
  else:
    p95_place = 0.0

  if geom_dims:
    geom_dims.sort()
    p95_dim = geom_dims[int(0.95 * (len(geom_dims) - 1))]
    meta["geom_dim_p95_raw"] = round(p95_dim, 4)
  else:
    p95_dim = 0.0

  # Classic BIM bug: MILLI METRE length unit + mm profiles/extrusions (>200)
  # combined with metre-scale local placements (<100 raw = <0.1m!).
  if is_milli and len(placement_mags) >= 10 and p95_place < 100.0 and p95_dim > 200.0:
    issues.append(
        f"IFC4 UNIT-SCALE MISMATCH: file declares MILLI METRE units and geometry "
        f"dimensions are in mm (p95={p95_dim:.1f}), but 95% of non-zero placement "
        f"coordinates are tiny (p95={p95_place:.3f}, likely written in metres instead of mm). "
        f"All objects will collapse near the origin and cause massive 3D clashes!"
    )
  elif is_metre and len(placement_mags) >= 10 and p95_place > 5000.0 and p95_dim > 0 and p95_dim < 50.0:
    warnings.append(
        f"possible IFC unit mismatch: METRE units with huge placements (p95={p95_place:.1f}) "
        f"vs small geometry dims (p95={p95_dim:.3f}); verify via ifcopenshell.geom."
    )


def build_container_ifc_geom_audit_cmd(
    paths: list[str], max_products: int = 1500, *, min_clearance: float = 0.0,
    group_a_types: list[str] | None = None, group_b_types: list[str] | None = None,
    mesh: bool = False, source_path: str | None = None,
) -> str:
  """Run the same standalone reader in the task and in offline validation."""
  script = pathlib.Path(__file__).with_name("ifc_world.py").read_text(encoding="utf-8")
  payload = json.dumps({
      "paths": paths,
      "max_products": max_products,
      "min_clearance": min_clearance,
      "group_a_types": group_a_types,
      "group_b_types": group_b_types,
      "mesh": mesh,
      "source_path": source_path,
  }, allow_nan=False)
  return "python3 -c " + shlex.quote(script) + " " + shlex.quote(payload)


def audit_deliverables(paths: list[str | pathlib.Path]) -> dict[str, Any]:
  """Audits a list of deliverable paths and summarizes pass/fail status."""
  reports = [audit_single_file(p) for p in paths]
  failed = [r for r in reports if not r["ok"]]
  return {
      "ok": len(failed) == 0 and len(reports) > 0,
      "checked_count": len(reports),
      "failed_count": len(failed),
      "reports": reports,
  }


def build_container_xlsx_recalc_cmd(paths: list[str], max_workbooks: int = 12) -> str:
  """Builds a shell-safe container command to recalculate `.xlsx` via LibreOffice headless."""
  py_script = f"""
import json, pathlib, shutil, subprocess, tempfile, zipfile
paths = {json.dumps(paths)}
MAX_WB = {int(max_workbooks)}
lo = shutil.which("libreoffice") or shutil.which("soffice")
if not lo:
    print(json.dumps({{"ok": True, "skipped": "libreoffice not installed"}}))
    raise SystemExit(0)
try:
    import openpyxl
except ImportError:
    print(json.dumps({{"ok": True, "skipped": "openpyxl not installed in container"}}))
    raise SystemExit(0)
ERRS = {{"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!"}}
results = []
with tempfile.TemporaryDirectory(prefix="ple-lo-") as tmp:
    targets = []
    remaining = 128 * 1024 * 1024
    for p in paths:
        if len(targets) >= MAX_WB:
            break
        pp = pathlib.Path(p)
        if not pp.exists():
            continue
        if pp.suffix.lower() == ".xlsx":
            targets.append((p, pp))
        elif pp.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(pp, "r") as zf:
                    for info in zf.infolist():
                        if len(targets) >= MAX_WB:
                            break
                        if info.filename.lower().endswith(".xlsx") and not info.is_dir():
                            out = pathlib.Path(tmp) / ("z_" + str(len(targets)) + ".xlsx")
                            if info.file_size > min(32 * 1024 * 1024, remaining):
                                results.append({{"target": p, "ok": False, "error": "workbook exceeds ZIP extraction budget"}})
                                continue
                            remaining -= info.file_size
                            out.write_bytes(zf.read(info))
                            targets.append((f"{{p}}::{{info.filename}}", out))
            except Exception as e:
                results.append({{"target": p, "ok": False, "error": str(e)}})
    for idx, (label, xfile) in enumerate(targets):
        conv_dir = pathlib.Path(tmp) / f"conv_{{idx}}"
        prof_dir = pathlib.Path(tmp) / f"prof_{{idx}}"
        conv_dir.mkdir(exist_ok=True)
        prof_dir.mkdir(exist_ok=True)
        try:
            proc = subprocess.run(
                [lo, f"-env:UserInstallation=file://{{prof_dir}}", "--headless", "--convert-to", "xlsx", "--outdir", str(conv_dir), str(xfile)],
                capture_output=True, text=True, timeout=45, check=False,
            )
            out_x = conv_dir / xfile.name
            if proc.returncode != 0 or not out_x.exists():
                results.append({{"target": label, "ok": False, "error": (proc.stderr or proc.stdout)[-300:] or "libreoffice failed"}})
                continue
            wb_f = openpyxl.load_workbook(out_x, data_only=False, read_only=True)
            wb_v = openpyxl.load_workbook(out_x, data_only=True, read_only=True)
            try:
                errs = []
                none_formulas = 0
                for s in wb_f.sheetnames:
                    for rf, rv in zip(wb_f[s].iter_rows(values_only=True), wb_v[s].iter_rows(values_only=True)):
                        for vf, vv in zip(rf, rv):
                            if isinstance(vf, str) and vf.startswith("=") and vv is None:
                                none_formulas += 1
                            if isinstance(vv, str) and vv.strip() in ERRS:
                                errs.append(f"{{s}}:{{vv.strip()}}")
                results.append({{"target": label, "ok": len(errs) == 0, "formula_errors": errs[:15], "unevaluated_formulas": none_formulas}})
            finally:
                wb_f.close()
                wb_v.close()
        except Exception as e:
            results.append({{"target": label, "ok": False, "error": f"{{type(e).__name__}}: {{e}}"}})
print(json.dumps({{"ok": all(r.get("ok", False) for r in results), "checked": len(results), "results": results}}))
""".strip()
  return "python3 -c " + shlex.quote(py_script)
