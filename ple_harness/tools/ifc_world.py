# Copyright 2026 PhysEng-Harness Contributors
# SPDX-License-Identifier: Apache-2.0
"""Standalone task-side IFC reader. Sent as source to the isolated task.

A bounding-box hit is a candidate for engineering review. Even a solid
intersection can be an intentional connection. Neither is a grading verdict.
Only standard-library modules are required unless an IFC is actually opened.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile
from typing import Any
import zipfile

EPS_M = 1e-6
MAX_PAIRS = 400_000
MAX_EXAMPLES = 6
MAX_FOOTPRINT_PAIRS = 5000
MAX_IFCS = 5
MAX_MEMBER = 64 * 1024**2
MAX_TOTAL = 96 * 1024**2
SKIP = {"IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcSpace", "IfcOpeningElement"}


@dataclass(frozen=True)
class Box:
  id: int
  kind: str
  name: str
  lo: tuple[float, ...]
  hi: tuple[float, ...]
  diagonals: tuple[tuple[float, float], ...] = ()
  footprint: tuple[tuple[float, float], ...] = ()


def directional_limits(vertices) -> tuple[tuple[float, float], ...]:
  """Six extra projections for an 18-plane bounding volume (18-DOP).

  A separated projection rules out penetration of the tessellated solids.
  Overlap in all nine directions remains inconclusive. For complex meshes
  keep the conservative axis-aligned result instead of overloading the task.
  """
  if len(vertices) > 60_000:
    return ()
  limits = []
  root2 = math.sqrt(2)
  for i, j in ((0, 1), (0, 2), (1, 2)):
    for sign in (-1, 1):
      projected = [x + sign * y for x, y in zip(vertices[i::3], vertices[j::3])]
      limits.append((min(projected) / root2, max(projected) / root2))
  return tuple(limits)


def footprint(vertices) -> tuple[tuple[float, float], ...]:
  """Convex XY outline from world vertices. Fall back on complex profiles."""
  if len(vertices) > 6000:
    return ()
  points = sorted(set(zip(vertices[0::3], vertices[1::3])))
  if len(points) < 3:
    return ()

  def chain(items):
    side = []
    for x, y in items:
      while len(side) > 1:
        px, py = side[-2]
        qx, qy = side[-1]
        if (qx-px)*(y-py) - (qy-py)*(x-px) > 0:
          break
        side.pop()
      side.append((x, y))
    return side[:-1]

  outline = chain(points) + chain(reversed(points))
  return tuple(outline) if 3 <= len(outline) <= 24 else ()


def _separated(a: Box, b: Box, clearance: float) -> bool:
  return any(max(p[0], q[0]) - min(p[1], q[1]) + EPS_M >= clearance
             for p, q in zip(a.diagonals, b.diagonals))


def _footprints_separate(first, second, clearance: float) -> bool:
  """Any separating axis suffices. Convex hulls can still hide voids or bends."""
  for polygon in (first, second):
    for i, (x, y) in enumerate(polygon):
      px, py = polygon[i - 1]
      dx, dy = y - py, px - x
      length = math.hypot(dx, dy)
      if length <= EPS_M:
        continue
      # Coordinates relative to a point on the edge, stable at large offsets.
      u = [(a-x)*dx + (b-y)*dy for a, b in first]
      v = [(a-x)*dx + (b-y)*dy for a, b in second]
      gap = max(min(u) - max(v), min(v) - max(u))
      if gap >= (clearance - EPS_M) * length:
        return True
  return False


def _pair_matches(a: Box, b: Box, left: set[str], right: set[str]) -> bool:
  ka, kb = a.kind.upper(), b.kind.upper()
  return ((not left or ka in left) and (not right or kb in right)) or (
      (not left or kb in left) and (not right or ka in right)
  )


def _describe(box: Box) -> dict[str, Any]:
  return {"id": box.id, "type": box.kind, "name": box.name[:56]}


def _example(a: Box, b: Box, overlap: list[float], gap: float) -> dict[str, Any]:
  # The dimensions of the intersection are not a repair displacement, e.g.
  # when one object is completely inside another.
  return {
      "a": _describe(a), "b": _describe(b),
      "overlap_xyz_mm": [round(1000 * max(0, x), 3) for x in overlap],
      "gap_mm": round(1000 * gap, 3),
      "overlap_center_m": [
          round((max(a.lo[i], b.lo[i]) + min(a.hi[i], b.hi[i])) / 2, 5)
          for i in range(3)
      ] if min(overlap) > EPS_M else None,
  }


def screen_boxes(boxes: list[Box], clearance_m: float = 0.0,
                 left: set[str] | None = None, right: set[str] | None = None,
                 max_pairs: int = MAX_PAIRS) -> dict[str, Any]:
  """Sweep on world X. Counts are unordered and reported even after samples fill."""
  if not math.isfinite(clearance_m) or clearance_m < 0 or max_pairs < 1:
    raise ValueError("invalid clearance or comparison limit")
  left, right = left or set(), right or set()
  counts: Counter[str] = Counter()
  examples: dict[str, dict[str, Any]] = {}
  ordered = sorted(boxes, key=lambda b: (b.lo[0], b.id))
  eligible_a = sum(not left or b.kind.upper() in left for b in boxes)
  eligible_b = sum(not right or b.kind.upper() in right for b in boxes)
  both = sum((not left or b.kind.upper() in left) and
             (not right or b.kind.upper() in right) for b in boxes)
  possible = eligible_a * eligible_b - both * (both + 1) // 2
  checked = overlaps = severe = near = separated = missing_projection = 0
  footprint_checks = footprint_separated = 0
  truncated = False
  for i, a in enumerate(ordered):
    for j in range(i + 1, len(ordered)):
      b = ordered[j]
      if b.lo[0] > a.hi[0] + clearance_m:
        break
      if not _pair_matches(a, b, left, right):
        continue
      if checked >= max_pairs:
        truncated = True
        break
      checked += 1
      ov = [min(a.hi[k], b.hi[k]) - max(a.lo[k], b.lo[k]) for k in range(3)]
      gap = math.sqrt(sum(x*x for x in ov if x < 0))
      depth = min(ov)
      if depth > EPS_M:
        overlaps += 1
        severe += int(depth > 0.005)
        if not a.diagonals or not b.diagonals:
          missing_projection += 1
        elif _separated(a, b, clearance_m):
          separated += 1
          continue
        if a.footprint and b.footprint and footprint_checks < MAX_FOOTPRINT_PAIRS:
          footprint_checks += 1
          if _footprints_separate(a.footprint, b.footprint, clearance_m):
            footprint_separated += 1
            continue
      elif gap + EPS_M < clearance_m:
        near += 1
      else:
        continue
      key = " / ".join(sorted((a.kind, b.kind)))
      counts[key] += 1
      if key not in examples:
        examples[key] = _example(a, b, ov, gap)
    if truncated:
      break
  missing_group = bool((left or right) and not possible)
  return {
      "eligible_pairs": possible, "pairs_checked_after_x_filter": checked,
      "truncated_pairs": truncated, "empty_selection": missing_group,
      "aabb_overlap_pairs": overlaps, "aabb_overlap_pairs_gt5mm": severe,
      "aabb_clearance_candidates": near, "clearance_m": clearance_m,
      "separated_by_diagonals": separated,
      "pairs_without_diagonals": missing_projection,
      "footprint_pairs_checked": footprint_checks,
      "separated_by_footprints": footprint_separated,
      "remaining_overlap_candidates": overlaps - separated - footprint_separated,
      "groups": dict(counts.most_common(10)),
      "examples": [examples[k] for k, _ in counts.most_common(MAX_EXAMPLES)],
      "needs_review": bool(overlaps > separated + footprint_separated or near or truncated or missing_group),
  }


def _mesh_review(tree, products, left, right) -> dict[str, Any]:
  """A second diagnostic on triangulations, separate from the bounding boxes."""
  a = [p for p in products if not left or p.is_a().upper() in left]
  b = [p for p in products if not right or p.is_a().upper() in right]
  hits = tree.clash_intersection_many(a, b, tolerance=0.005, check_all=True)
  unique = {}
  for hit in hits:
    key = tuple(sorted((hit.a.id(), hit.b.id())))
    if key[0] != key[1] and key not in unique:
      unique[key] = {"ids": list(key), "kind": tree.get_clash_type(hit.clash_type),
                     "distance_mm": round(float(hit.distance) * 1000, 3)}
  return {"tolerance_mm": 5, "pairs": len(unique),
          "examples": [unique[k] for k in sorted(unique)[:MAX_EXAMPLES]]}


def audit_model(path: Path, label: str, *, max_products: int = 1500,
                min_clearance: float = 0.0, group_a_types=None, group_b_types=None,
                mesh: bool = False) -> dict[str, Any]:
  """Measure reloaded geometry in metres. The caller's clearance uses model units."""
  import ifcopenshell
  import ifcopenshell.geom
  import ifcopenshell.util.unit

  model = ifcopenshell.open(str(path))
  scale = float(ifcopenshell.util.unit.calculate_unit_scale(model))
  if not math.isfinite(scale) or scale <= 0 or not 1 <= max_products <= 4000:
    raise ValueError("invalid scale or product limit")
  settings = ifcopenshell.geom.settings()
  settings.set(settings.USE_WORLD_COORDS, True)
  settings.set("convert-back-units", False)
  left = {k.upper() for k in (group_a_types or [])}
  right = {k.upper() for k in (group_b_types or [])}
  represented = [e for e in model.by_type("IfcProduct") if e.Representation is not None]
  # Some site models encode all solid footprints directly on spatial objects.
  # Prefer physical elements to avoid container-vs-contained false positives.
  products = [e for e in represented
              if e.is_a() not in SKIP or e.is_a().upper() in left | right]
  if not products:
    products = [e for e in represented if e.is_a() != "IfcOpeningElement"]
  # If both groups are specified, do not spend the cap on unrelated products.
  if left and right:
    products = [p for p in products if p.is_a().upper() in left | right]
  products.sort(key=lambda p: p.id())
  boxes: list[Box] = []
  failed: list[int] = []
  elements = []
  tree = None
  mesh_error = ""
  if mesh and len(products) <= min(750, max_products):
    try:
      tree = ifcopenshell.geom.tree()
    except Exception as exc:
      mesh_error = type(exc).__name__
  for elem in products[:max_products]:
    try:
      shape = ifcopenshell.geom.create_shape(settings, elem)
      verts = shape.geometry.verts
      if not verts or len(verts) % 3 or not all(math.isfinite(v) for v in verts):
        raise ValueError("missing or invalid vertices")
      box = Box(elem.id(), elem.is_a(), elem.Name or "",
                tuple(min(verts[i::3]) for i in range(3)),
                tuple(max(verts[i::3]) for i in range(3)), directional_limits(verts), footprint(verts))
    except Exception:
      failed.append(elem.id())
      continue
    boxes.append(box)
    elements.append(elem)
    if tree is not None:
      try:
        tree.add_element(shape)
      except Exception as exc:
        mesh_error = type(exc).__name__
        tree = None
  r = screen_boxes(boxes, float(min_clearance) * scale, left, right)
  warnings = []
  if not boxes:
    warnings.append("No geometry read. Check filters, representation and shape creation.")
  if failed or len(products) > max_products or r["truncated_pairs"]:
    warnings.append("Partial coverage. Split by class or storey and examine skipped products.")
  if r["empty_selection"]:
    warnings.append("No distinct pair matched the filters.")
  if boxes:
    span = [max(b.hi[i] for b in boxes) - min(b.lo[i] for b in boxes) for i in range(3)]
    centers = [[(b.hi[i] + b.lo[i]) / 2 for b in boxes] for i in range(3)]
    spread = [max(axis) - min(axis) for axis in centers]
    largest = max(b.hi[i] - b.lo[i] for b in boxes for i in range(3))
    r.update(world_span_m=[round(x, 5) for x in span], center_span_m=[round(x, 5) for x in spread])
    if len(boxes) >= 10 and max(spread) < 0.5 and largest > 1.0:
      warnings.append("Clustered product centers. Compare placement units with extrusion lengths.")
  if r["remaining_overlap_candidates"] or r["aabb_clearance_candidates"]:
    warnings.append("Possible penetration or clearance miss. Check listed IDs, including same-service joints. "
                    "Distinguish intended contact from penetration and re-read the exported solids.")
  if mesh:
    if tree is not None and boxes and not r["empty_selection"] and r["aabb_overlap_pairs"] <= 2500 and not r["truncated_pairs"]:
      try:
        r["mesh_intersections"] = _mesh_review(tree, elements, left, right)
      except Exception as exc:
        mesh_error = type(exc).__name__
    if "mesh_intersections" not in r:
      warnings.append("Mesh check unavailable or outside its safety limits: " + (mesh_error or "size"))
  complete = bool(boxes) and not failed and len(boxes) == len(products) and not (
      r["empty_selection"] or r["truncated_pairs"])
  return {
      "target": label, "ok": True,
      "needs_review": bool(warnings or r.get("mesh_intersections", {}).get("pairs")),
      "complete_box_scan": complete, "eligible_products": len(products),
      "products_checked": len(boxes), "unit_scale": scale,
      "schema": model.schema, "geom_errors": len(failed), "error_ids": failed[:8],
      "issues": [], "warnings": warnings, **{k: v for k, v in r.items() if k != "needs_review"},
  }


def _fingerprint(path: Path, limit: int) -> tuple[str, int]:
  if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
    raise ValueError("not a bounded regular file")
  start = path.stat()
  h = sha256()
  with path.open("rb") as stream:
    count = 0
    while chunk := stream.read(1 << 20):
      count += len(chunk)
      if count > limit:
        raise ValueError("file grew past the scan limit")
      h.update(chunk)
  end = path.stat()
  if (start.st_size, start.st_mtime_ns) != (count, end.st_mtime_ns):
    raise ValueError("file changed while reading")
  return h.hexdigest(), start.st_mtime_ns


def audit_paths(paths: list[str], source_path: str | None = None, **options) -> dict[str, Any]:
  """Read direct IFCs and bounded, untrusted ZIP members with no path extraction."""
  results = []
  total = 0
  def scan(file: Path, label: str) -> None:
    try:
      revision = _fingerprint(file, MAX_MEMBER)
      row = audit_model(file, label, **options)
      if _fingerprint(file, MAX_MEMBER) != revision:
        raise ValueError("model changed during the world scan")
      row["export_sha256"] = revision[0]
      if source_path is not None:
        source = Path(source_path)
        if source.suffix.lower() != ".py" or str(file) != str(Path(label)):
          raise ValueError("pair a Python source with a direct IFC file")
        source_hash, written = _fingerprint(source, 4 * 1024**2)
        row["source_sha256"] = source_hash
        row["export_predates_source"] = revision[1] < written
        if row["export_predates_source"]:
          row["needs_review"] = True
          row["warnings"].append("Export predates its declared source. Regenerate in a clean directory.")
      results.append(row)
    except (ImportError, ModuleNotFoundError):
      results.append({"target": label, "ok": True, "needs_review": True,
                      "complete_box_scan": False, "skipped": "IfcOpenShell unavailable"})
    except Exception as exc:
      results.append({"target": label, "ok": False, "needs_review": True,
                      "error": f"{type(exc).__name__}: {str(exc)[:240]}"})

  limited = False
  with tempfile.TemporaryDirectory(prefix="ple-geometry-") as tmp:
    for name in paths:
      path = Path(name)
      if path.suffix.lower() not in {".ifc", ".zip"}:
        continue
      if len(results) >= MAX_IFCS:
        limited = True
        break
      try:
        if path.suffix.lower() == ".ifc":
          size = path.stat().st_size
          if size > MAX_MEMBER or total + size > MAX_TOTAL:
            limited = True
            continue
          total += size
          scan(path, name)
        else:
          with zipfile.ZipFile(path) as archive:
            for item in archive.infolist():
              if item.is_dir() or not item.filename.lower().endswith(".ifc"):
                continue
              if len(results) >= MAX_IFCS:
                limited = True
                break
              if item.file_size > MAX_MEMBER or total + item.file_size > MAX_TOTAL:
                limited = True
                continue
              dest = Path(tmp) / "check.ifc"
              total += item.file_size
              with archive.open(item) as source, dest.open("wb") as out:
                while chunk := source.read(1024 * 1024):
                  out.write(chunk)
              scan(dest, f"{name}::{item.filename}")
      except Exception as exc:
        results.append({"target": name, "ok": False, "needs_review": True,
                        "error": f"{type(exc).__name__}: {str(exc)[:240]}"})
  return {"ok": all(row["ok"] for row in results),
          "needs_review": limited or any(row["needs_review"] for row in results),
          "checked": len(results), "limited": limited,
          "note": "Diagonal axes and convex XY hulls reject some box hits. Remaining candidates need review.",
          "results": results}


if __name__ == "__main__":
  print(json.dumps(audit_paths(**json.loads(sys.argv[1])), allow_nan=False))
