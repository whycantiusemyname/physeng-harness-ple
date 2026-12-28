# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Pure-Python ISO-10303-21 (STEP / IFC4) inspector and fast AABB pre-screener.

Runs with zero external dependencies in both serve and task containers. For
exact rotated 3D solid clash/clearance verification on production models, use
container `ifcopenshell` (`ifcopenshell.geom`) via `bash` when installed.
"""

from __future__ import annotations

import collections
import dataclasses
import math
import pathlib
import re
from typing import Any

_ENTITY_RE = re.compile(r"^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$")
_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.I)
_REF_RE = re.compile(r"#(\d+)")
_MAX_CLASH_PAIRS = 250_000


@dataclasses.dataclass
class AABB:
  """Axis-aligned 3D bounding box (translation-only approximation)."""

  entity_id: int
  ifc_type: str
  name: str
  min_xyz: tuple[float, float, float]
  max_xyz: tuple[float, float, float]

  def clearance_to(self, other: AABB) -> float:
    """Returns minimum Euclidean separation (negative means penetration)."""
    deltas = []
    penetrations = []
    for i in range(3):
      gap = max(self.min_xyz[i] - other.max_xyz[i], other.min_xyz[i] - self.max_xyz[i])
      if gap > 0:
        deltas.append(gap)
      else:
        penetrations.append(-gap)
    if deltas:
      return math.sqrt(sum(d * d for d in deltas))
    return -min(penetrations) if penetrations else 0.0


def _split_step_args(raw: str) -> list[str]:
  args: list[str] = []
  buf: list[str] = []
  depth = 0
  in_quote = False
  i = 0
  n = len(raw)
  while i < n:
    ch = raw[i]
    if ch == "'":
      if in_quote and i + 1 < n and raw[i + 1] == "'":
        buf.append("''")
        i += 2
        continue
      in_quote = not in_quote
      buf.append(ch)
    elif not in_quote:
      if ch == "(":
        depth += 1
        buf.append(ch)
      elif ch == ")":
        depth = max(0, depth - 1)
        buf.append(ch)
      elif ch == "," and depth == 0:
        args.append("".join(buf).strip())
        buf = []
      else:
        buf.append(ch)
    else:
      buf.append(ch)
    i += 1
  if buf or args:
    args.append("".join(buf).strip())
  return args


def _unquote(token: str) -> str:
  t = token.strip()
  if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
    return t[1:-1].replace("''", "'")
  return "" if t == "$" else t


def _parse_float_tuple(token: str) -> tuple[float, ...] | None:
  t = token.strip()
  if not (t.startswith("(") and t.endswith(")")):
    return None
  inner = t[1:-1].strip()
  if not inner:
    return ()
  try:
    return tuple(float(x.strip()) for x in inner.split(","))
  except ValueError:
    return None


def _parse_ref(token: str) -> int | None:
  m = _REF_RE.fullmatch(token.strip())
  return int(m.group(1)) if m else None


class StepIFCModel:
  """Pure-Python ISO-10303-21 STEP parser for IFC files."""

  def __init__(self, text: str):
    self.raw_text = text
    self.has_header = "ISO-10303-21;" in text[:1024]
    self.has_footer = "END-ISO-10303-21;" in text[-2048:]
    m = _SCHEMA_RE.search(text[:4096])
    self.schema = m.group(1) if m else "UNKNOWN"
    self.entities: dict[int, tuple[str, list[str]]] = {}
    self.by_type: dict[str, list[int]] = collections.defaultdict(list)
    self._parse_entities(text)

  def _parse_entities(self, text: str) -> None:
    in_data = False
    buf = ""
    for line in text.splitlines():
      stripped = line.strip()
      if not stripped or stripped.startswith("/*"):
        continue
      if stripped == "DATA;":
        in_data = True
        continue
      if stripped == "ENDSEC;":
        in_data = False
        buf = ""
        continue
      if not in_data:
        continue
      buf = f"{buf} {stripped}" if buf else stripped
      if not buf.endswith(";"):
        continue
      m = _ENTITY_RE.match(buf)
      buf = ""
      if not m:
        continue
      eid = int(m.group(1))
      etype = m.group(2).upper()
      args = _split_step_args(m.group(3))
      self.entities[eid] = (etype, args)
      self.by_type[etype].append(eid)

  def _point3d(self, ref_id: int | None) -> tuple[float, float, float]:
    if ref_id is None or ref_id not in self.entities:
      return (0.0, 0.0, 0.0)
    etype, args = self.entities[ref_id]
    if etype == "IFCCARTESIANPOINT" and args:
      coords = _parse_float_tuple(args[0])
      if coords:
        return (
            coords[0] if len(coords) > 0 else 0.0,
            coords[1] if len(coords) > 1 else 0.0,
            coords[2] if len(coords) > 2 else 0.0,
        )
    return (0.0, 0.0, 0.0)

  def _placement_origin(self, placement_id: int | None, depth: int = 0) -> tuple[float, float, float]:
    if placement_id is None or placement_id not in self.entities or depth > 16:
      return (0.0, 0.0, 0.0)
    etype, args = self.entities[placement_id]
    if etype == "IFCLOCALPLACEMENT" and len(args) >= 2:
      parent_origin = self._placement_origin(_parse_ref(args[0]), depth + 1)
      rel_origin = self._placement_origin(_parse_ref(args[1]), depth + 1)
      return (
          parent_origin[0] + rel_origin[0],
          parent_origin[1] + rel_origin[1],
          parent_origin[2] + rel_origin[2],
      )
    if etype in ("IFCAXIS2PLACEMENT3D", "IFCAXIS2PLACEMENT2D") and args:
      return self._point3d(_parse_ref(args[0]))
    return (0.0, 0.0, 0.0)

  def _shape_aabb(
      self, rep_id: int | None, origin: tuple[float, float, float]
  ) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    if rep_id is None or rep_id not in self.entities:
      return None
    etype, args = self.entities[rep_id]
    if etype == "IFCPRODUCTDEFINITIONSHAPE" and len(args) >= 3:
      for r in _REF_RE.findall(args[2]):
        box = self._shape_aabb(int(r), origin)
        if box is not None:
          return box
      return None
    if etype == "IFCSHAPEREPRESENTATION" and len(args) >= 4:
      for r in _REF_RE.findall(args[3]):
        box = self._shape_aabb(int(r), origin)
        if box is not None:
          return box
      return None
    if etype == "IFCBOUNDINGBOX" and len(args) >= 4:
      corner = self._point3d(_parse_ref(args[0]))
      try:
        dx, dy, dz = float(args[1]), float(args[2]), float(args[3])
      except ValueError:
        return None
      mn = (origin[0] + corner[0], origin[1] + corner[1], origin[2] + corner[2])
      mx = (mn[0] + dx, mn[1] + dy, mn[2] + dz)
      return mn, mx
    if etype == "IFCEXTRUDEDAREASOLID" and len(args) >= 4:
      prof_ref = _parse_ref(args[0])
      pos_ref = _parse_ref(args[1])
      try:
        depth_val = float(args[3])
      except ValueError:
        depth_val = 0.0
      pos_off = self._placement_origin(pos_ref)
      cx = origin[0] + pos_off[0]
      cy = origin[1] + pos_off[1]
      cz = origin[2] + pos_off[2]
      hx, hy = self._profile_half_extents(prof_ref)
      return (cx - hx, cy - hy, cz), (cx + hx, cy + hy, cz + depth_val)
    return None

  def _profile_half_extents(self, prof_id: int | None) -> tuple[float, float]:
    if prof_id is None or prof_id not in self.entities:
      return (0.0, 0.0)
    etype, args = self.entities[prof_id]
    if etype == "IFCRECTANGLEPROFILEDEF" and len(args) >= 5:
      try:
        return float(args[3]) / 2.0, float(args[4]) / 2.0
      except ValueError:
        return (0.0, 0.0)
    if etype in ("IFCCIRCLEPROFILEDEF", "IFCCIRCLEHOLLOWPROFILEDEF") and len(args) >= 4:
      try:
        r = float(args[3])
        return (r, r)
      except ValueError:
        return (0.0, 0.0)
    return (0.0, 0.0)

  def extract_aabbs(self, type_filter: set[str] | None = None) -> list[AABB]:
    boxes: list[AABB] = []
    for eid, (etype, args) in self.entities.items():
      if type_filter and etype not in type_filter:
        continue
      if len(args) < 7:
        continue
      placement_ref = _parse_ref(args[5])
      rep_ref = _parse_ref(args[6])
      if placement_ref is None or rep_ref is None:
        continue
      origin = self._placement_origin(placement_ref)
      box = self._shape_aabb(rep_ref, origin)
      if box is None:
        continue
      name = _unquote(args[2]) if len(args) > 2 else f"#{eid}"
      boxes.append(
          AABB(
              entity_id=eid,
              ifc_type=etype,
              name=name or f"#{eid}",
              min_xyz=box[0],
              max_xyz=box[1],
          )
      )
    return boxes

  def properties_summary(self, limit: int = 50) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for eid in self.by_type.get("IFCPROPERTYSINGLEVALUE", [])[:limit]:
      _, args = self.entities[eid]
      out.append({
          "id": eid,
          "name": _unquote(args[0]) if len(args) > 0 else "",
          "nominal_value": args[2] if len(args) > 2 else "",
      })
    return out


def inspect_ifc_text(
    text: str,
    check_clashes: bool = False,
    min_clearance: float = 0.0,
    group_a_types: list[str] | None = None,
    group_b_types: list[str] | None = None,
    max_clashes: int = 40,
) -> dict[str, Any]:
  """Inspects an IFC STEP string and optionally runs fast AABB clash pre-screening."""
  model = StepIFCModel(text)
  counts = {
      k: len(v)
      for k, v in sorted(model.by_type.items(), key=lambda kv: (-len(kv[1]), kv[0]))
  }
  storeys = []
  for eid in model.by_type.get("IFCBUILDINGSTOREY", []):
    _, args = model.entities[eid]
    storeys.append({
        "id": eid,
        "name": _unquote(args[2]) if len(args) > 2 else "",
        "elevation": args[9] if len(args) > 9 else "$",
    })

  result: dict[str, Any] = {
      "valid_step_envelope": model.has_header and model.has_footer,
      "schema": model.schema,
      "total_entities": len(model.entities),
      "top_entity_counts": dict(list(counts.items())[:30]),
      "storeys": storeys,
      "sample_properties": model.properties_summary(limit=25),
  }

  if check_clashes:
    set_a = {t.upper() for t in group_a_types} if group_a_types else None
    set_b = {t.upper() for t in group_b_types} if group_b_types else None
    boxes_all = model.extract_aabbs()
    boxes_a = [b for b in boxes_all if not set_a or b.ifc_type in set_a]
    boxes_b = [b for b in boxes_all if not set_b or b.ifc_type in set_b]
    clashes: list[dict[str, Any]] = []
    seen_pairs: set[tuple[int, int]] = set()
    pairs_checked = 0
    truncated_pairs = False
    for a in boxes_a:
      for b in boxes_b:
        if a.entity_id == b.entity_id:
          continue
        pairs_checked += 1
        if pairs_checked > _MAX_CLASH_PAIRS:
          truncated_pairs = True
          break
        pair = (min(a.entity_id, b.entity_id), max(a.entity_id, b.entity_id))
        if pair in seen_pairs:
          continue
        seen_pairs.add(pair)
        clr = a.clearance_to(b)
        if clr < min_clearance:
          clashes.append({
              "a": {"id": a.entity_id, "type": a.ifc_type, "name": a.name},
              "b": {"id": b.entity_id, "type": b.ifc_type, "name": b.name},
              "clearance": round(clr, 6),
              "status": "HARD_CLASH" if clr < 0 else "CLEARANCE_VIOLATION",
          })
          if len(clashes) >= max_clashes:
            break
      if len(clashes) >= max_clashes or truncated_pairs:
        break
    result["aabb_count"] = len(boxes_all)
    result["clash_check"] = {
        "min_clearance": min_clearance,
        "violations_found": len(clashes),
        "pairs_checked": pairs_checked,
        "truncated_pairs": truncated_pairs,
        "aabb_note": (
            "Translation-only AABB pre-screen (ignores local 3D rotations & non-Z "
            "extrusion axes). For exact rotated geometry clash checks, run "
            "ifcopenshell.geom inside the task container via bash."
        ),
        "violations": clashes,
    }
  return result


def inspect_ifc_file(
    path: str | pathlib.Path,
    check_clashes: bool = False,
    min_clearance: float = 0.0,
    group_a_types: list[str] | None = None,
    group_b_types: list[str] | None = None,
) -> dict[str, Any]:
  p = pathlib.Path(path)
  if not p.exists():
    return {"ok": False, "error": f"file not found: {p}"}
  text = p.read_bytes().decode("utf-8", errors="replace")
  report = inspect_ifc_text(
      text,
      check_clashes=check_clashes,
      min_clearance=min_clearance,
      group_a_types=group_a_types,
      group_b_types=group_b_types,
  )
  report["ok"] = True
  report["path"] = str(p)
  report["size_bytes"] = p.stat().st_size
  return report
