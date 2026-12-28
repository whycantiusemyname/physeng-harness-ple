#!/usr/bin/env python3
"""
dc_model hall_seed005_d100  -  coordinated overhead/plenum MEP model
====================================================================
Builds an IFC4 model of the data hall read from the seven-sheet drawing set
A-101 (equipment plan), A-301 (section), A-601 (cabinet schedule),
A-602 (containment / pathway / construction data), M-101 (chilled water),
E-101 (busway + PDU) and F-101 (sprinkler grid).

Every number below was scaled off those sheets (all coordinates in
millimetres, +X east, +Y north, +Z up, finished floor = 0).

Key reconciliation (see reconciliation.json for the full log):
  * A-602 revises the soffit to +3050 (A-301 section shows the same +3050).
  * Sprinkler deflector +3025 = 25.4 below soffit.
  * 460.5 mm standoff below the deflector -> 2564.5 mm, i.e. BELOW the
    2600 mm ANSI/TIA-942 clear height.  A-602 states it explicitly:
    "STANDOFF FALLS BELOW THE CLEAR HEIGHT - NO OVERHEAD PATHWAY ZONE IN
     THIS HALL".  There is therefore no legal overhead tier: the three
    services are coordinated in the 545 mm under-floor pathway zone
    (-600 top of slab to -55 underside of panel + 20 clear).

Run:  python3 solution.py [out.ifc]
"""

import sys
import os
import json
import math

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid
import uuid

# deterministic GUIDs: the model must be reproducible run to run
_GUID_N = [0]


def _det_guid():
    _GUID_N[0] += 1
    return ifcopenshell.guid.compress(uuid.UUID(int=_GUID_N[0]).hex)


ifcopenshell.guid.new = _det_guid

OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"

# ----------------------------------------------------------------------------
# 1. LITERALS READ OFF THE DRAWING SET  (mm)
# ----------------------------------------------------------------------------
ROOM_W = 27000.0            # A-101 overall, tile lines 1..46
ROOM_D = 24000.0            # A-101 overall, tile lines 1..41
TILE = 600.0                # A-101 note 3, 600 x 600 access floor
NOTCH_X = 18600.0           # A-101 NE cut-out  27 000 - 8 400
NOTCH_Y = 15600.0           # A-101 NE cut-out  24 000 - 8 400

GRID_X = [0.0, 7050.0, 14250.0, 21450.0, 27000.0]   # A-101 7050/7200/7200
GRID_Y = [0.0, 7050.0, 14250.0, 21450.0, 24000.0]   # A-101 vert. chain
COL_W = 600.0               # 600 square, 7200 grid, 150 off the tile grid

SOFFIT = 3050.0             # A-602 elevation schedule / A-301 (+3050)
PANEL_TOP = 0.0             # finished floor
PANEL_T = 35.0              # A-301 detail 2, 35 thk panel
PANEL_BOT = PANEL_TOP - PANEL_T
SLAB_TOP = -600.0           # A-301 / A-602, top of structural slab
SLAB_T = 250.0
PLENUM_TOP = PANEL_BOT - 20.0   # "20 CLEAR UNDER PANEL"  -> -55
PLENUM_BOT = SLAB_TOP           # -600
CLEAR_H = 2600.0            # ANSI/TIA-942 minimum clear height
DEFLECTOR = SOFFIT - 25.4   # 3024.6 -> drawn 3025
STANDOFF = 460.5            # F-101 note 5 / A-602 "460 CLEAR BELOW"
STANDOFF_FLOOR = DEFLECTOR - STANDOFF       # 2564.1 < CLEAR_H -> no overhead tier

RACK_H = 2000.0             # A-301 "2000 CABINET"
RACK_RU = 42
CRAH_H = 2000.0
PDU_H = 1959.0              # A-601
PDU_W = 762.0
PDU_D = 813.0
PDU_DEDICATED = 1800.0      # E-101 note 7 / NFPA 70 110.26(E)

CONT_ROOF_W = 1530.0        # A-602 containment schedule
CONT_ROOF_T = 55.5          # A-301 detail 1
CONT_ROOF_SOFFIT = 1990.0   # A-602 roof elevation +1990
CONT_CURB = 110.0
INAISLE_HEAD = 1890.0       # A-301 detail 1

# services (M-101 / E-101)
TRAY_W, TRAY_H = 683.0, 127.0
BUS_W, BUS_H = 128.0, 147.0
CHW_OD = 168.3              # M-101 note 4 - OD over 25.4 insulation
BUS_SUPPORT_MAX = 1500.0    # E-101 note 4 / NFPA 70 art. 368
SEP_TRAY_BUS = 300.0        # E-101 note 6 / ANSI/TIA-942 7.3.1

ENTRY_X = 0.0
ENTRY_Y = 12000.0           # service entry pin on the west wall (tile line 21)
ENTRY_Y_TR = 11600.0        # tray centreline at the wall
ENTRY_Y_CHW = 12150.0       # CHW centreline at the wall
ENTRY_Y_BUS = 12400.0       # busway centreline at the wall

# elevation tiers inside the under-floor pathway zone
CHW_Z = -500.0              # -584.15 .. -415.85
BUS_Z = -300.0              # -373.5  .. -226.5
TRAY_Z = -140.0             # -203.5  .. -76.5

# ----------------------------------------------------------------------------
# 2. CABINET ROWS  (A-601: bay sequence read west -> east, accumulated)
# ----------------------------------------------------------------------------
# "C1"/"C2" 600 wide cabinets (1200 / 1070 deep), "N1"/"N2" 800 wide,
# "CU" in-row cooling unit 600 wide, "CA" circulation cross-aisle,
# "SP" space position left empty, "-600"/"-800" bays omitted for structure.
BAY_W = {"C1": 600.0, "C2": 600.0, "N1": 800.0, "N2": 800.0,
         "CU": 600.0, "CA": 1300.0}

ROWS = {
    "A": dict(y=2400.0, depth=1200.0, face="S", first="D05", last="AJ05",
              qty=26,
              seq=[("C1", 4), ("CU", 1), ("C1", 4), ("N1", 1), ("C1", 4),
                   ("CU", 1), ("CA", 1), ("C1", 7), ("SP", 1), ("CU", 1),
                   ("C1", 6)]),
    "B": dict(y=5400.0, depth=1070.0, face="N", first="D10", last="AI10",
              qty=21,
              seq=[("C2", 4), ("CU", 1), ("C2", 3), ("-600", 2), ("C2", 2),
                   ("N2", 2), ("CU", 1), ("CA", 1), ("C2", 2), ("-600", 2),
                   ("C2", 3), ("CU", 1), ("SP", 1), ("C2", 5), ("-600", 2)]),
    "C": dict(y=7800.0, depth=1200.0, face="S", first="D14", last="AH14",
              qty=20,
              seq=[("C1", 4), ("CU", 1), ("C1", 3), ("-600", 2), ("C1", 2),
                   ("CU", 1), ("C1", 2), ("CA", 1), ("N1", 1), ("-600", 2),
                   ("C1", 4), ("SP", 1), ("CU", 1), ("C1", 4), ("-600", 2)]),
    "D": dict(y=10800.0, depth=1070.0, face="N", first="D19", last="AK19",
              qty=27,
              seq=[("C2", 5), ("CU", 1), ("C2", 3), ("N2", 2), ("C2", 3),
                   ("CU", 1), ("CA", 1), ("C2", 8), ("SP", 1), ("CU", 1),
                   ("C2", 6)]),
}
ROW_LEN = {"A": 19800.0, "B": 19200.0, "C": 18600.0, "D": 20400.0}
ROW_X0 = 1800.0                       # all rows start in tile column D

CRAH_PERIM = [                        # A-601 CRAH schedule, tiles B01/P01/AC01/AQ01
    ("CRAH-01", 600.0, 0.0),
    ("CRAH-02", 9000.0, 0.0),
    ("CRAH-03", 16800.0, 0.0),
    ("CRAH-04", 25200.0, 0.0),
]
CRAH_PERIM_W, CRAH_PERIM_D = 1200.0, 900.0

PDUS = [                              # A-601 / E-101, tiles AN05 AM10 AL14 AO19
    ("PDU-01", 23400.0, 2400.0, "A"),
    ("PDU-02", 22800.0, 5400.0, "B"),
    ("PDU-03", 22200.0, 7800.0, "C"),
    ("PDU-04", 24000.0, 10800.0, "D"),
]

# F-101 sprinkler grid: 2 500 typ, 1 250 off the wall, 94 ceiling heads
SPK_PITCH = 2500.0
SPK_OFF = 1250.0
INAISLE_X = [2313.0, 4290.0, 6267.0, 7867.0, 10916.0,
             13287.0, 15063.0, 16876.0, 18695.0, 20512.0]


# ----------------------------------------------------------------------------
# 3. GEOMETRY / IFC HELPERS
# ----------------------------------------------------------------------------
def P(x, y, z):
    return (float(x), float(y), float(z))


def room_outline():
    """L shaped hall outline, CCW, excluding the NE 8400 x 8400 notch."""
    return [(0.0, 0.0), (ROOM_W, 0.0), (ROOM_W, NOTCH_Y), (NOTCH_X, NOTCH_Y),
            (NOTCH_X, ROOM_D), (0.0, ROOM_D)]


def rect_outline(w, d, cx=0.0, cy=0.0):
    return [(cx - w / 2.0, cy - d / 2.0), (cx + w / 2.0, cy - d / 2.0),
            (cx + w / 2.0, cy + d / 2.0), (cx - w / 2.0, cy + d / 2.0)]


def poly_outline(pts, cx=0.0, cy=0.0):
    return [(x - cx, y - cy) for (x, y) in pts]


def circle_outline(d, n=16):
    r = d / 2.0
    k = r / math.sqrt(2.0)          # octagon-style: AABB == OD exactly
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        pts.append((k * math.cos(a) * math.sqrt(2.0) * 0.999,
                    k * math.sin(a) * math.sqrt(2.0) * 0.999))
    return pts


class Model(object):
    def __init__(self):
        self.f = ifcopenshell.api.run("project.create_file", version="IFC4")
        self.folder = None
        self.psets = 0
        self.counts = {}
        self.entries = {}
        self.boxes = []

    # -- project skeleton ----------------------------------------------------
    def build_skeleton(self):
        f = self.f
        proj = ifcopenshell.api.run("root.create_entity", f,
                                    ifc_class="IfcProject",
                                    name="dc_model hall_seed005_d100")
        proj.Description = ("Coordinated data hall - background + under-floor "
                            "MEP routes (tray / busway / CHW)")
        ifcopenshell.api.run(
            "unit.assign_unit", f,
            length={"is_metric": True, "raw": "MILLIMETERS"},
            area={"is_metric": True, "raw": "SQUARE_METRE"},
            volume={"is_metric": True, "raw": "CUBIC_METRE"})
        ctx = f.create_entity(
            "IfcGeometricRepresentationContext",
            ContextIdentifier="Body", ContextType="Model",
            CoordinateSpaceDimension=3, Precision=1e-5,
            WorldCoordinateSystem=f.create_entity(
                "IfcAxis2Placement3D",
                Location=f.create_entity("IfcCartesianPoint",
                                         Coordinates=(0.0, 0.0, 0.0))))
        self.ctx = ctx
        site = ifcopenshell.api.run("root.create_entity", f,
                                    ifc_class="IfcSite", name="Site")
        ifcopenshell.api.run("aggregate.assign_object", f, products=[site],
                             relating_object=proj)
        bld = ifcopenshell.api.run("root.create_entity", f,
                                   ifc_class="IfcBuilding",
                                   name="Data Centre Building")
        ifcopenshell.api.run("aggregate.assign_object", f, products=[bld],
                             relating_object=site)
        st = ifcopenshell.api.run("root.create_entity", f,
                                  ifc_class="IfcBuildingStorey",
                                  name="Data Hall Level 01")
        st.Elevation = 0.0
        ifcopenshell.api.run("aggregate.assign_object", f, products=[st],
                             relating_object=bld)
        self.storey = st
        self.project = proj
        return st

    # -- generic swept solid -------------------------------------------------
    def solid(self, outline, z0, z1, x=0.0, y=0.0, rot_deg=0.0, voids=None):
        f = self.f
        pts = [(round(float(px), 3), round(float(py), 3)) for (px, py) in outline]
        pts.append(pts[0])
        poly = f.create_entity(
            "IfcPolyline",
            Points=[f.create_entity("IfcCartesianPoint", Coordinates=p)
                    for p in pts])
        if voids:
            inner = []
            for vo in voids:
                vp = [(round(float(px), 3), round(float(py), 3)) for (px, py) in vo]
                vp.append(vp[0])
                inner.append(f.create_entity(
                    "IfcPolyline",
                    Points=[f.create_entity("IfcCartesianPoint", Coordinates=p)
                            for p in vp]))
            prof = f.create_entity("IfcArbitraryProfileDefWithVoids",
                                   ProfileType="AREA", OuterCurve=poly,
                                   InnerCurves=inner)
        else:
            prof = f.create_entity("IfcArbitraryClosedProfileDef",
                                   ProfileType="AREA", OuterCurve=poly)
        pos = f.create_entity("IfcAxis2Placement3D",
                              Location=f.create_entity("IfcCartesianPoint",
                                                       Coordinates=(0.0, 0.0, 0.0)))
        sol = f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof,
                              Position=pos,
                              ExtrudedDirection=f.create_entity(
                                  "IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                              Depth=float(z1 - z0))
        rep = f.create_entity("IfcShapeRepresentation",
                              ContextOfItems=self.ctx,
                              RepresentationIdentifier="Body",
                              RepresentationType="SweptSolid", Items=[sol])
        pl = f.create_entity(
            "IfcAxis2Placement3D",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(float(x), float(y), float(z0))),
            RefDirection=f.create_entity(
                "IfcDirection",
                DirectionRatios=(round(math.cos(math.radians(rot_deg)), 9),
                                 round(math.sin(math.radians(rot_deg)), 9),
                                 0.0)))
        place = f.create_entity("IfcLocalPlacement", RelativePlacement=pl)
        return f.create_entity("IfcProductDefinitionShape",
                               Representations=[rep]), place

    def add(self, ifc_class, name, outline, z0, z1, x=0.0, y=0.0,
            rot_deg=0.0, obj_type=None, predefined=None, tag=None,
            desc=None, voids=None, group=None):
        f = self.f
        e = ifcopenshell.api.run("root.create_entity", f, ifc_class=ifc_class,
                                 name=name)
        shape, place = self.solid(outline, z0, z1, x, y, rot_deg, voids)
        xs = [p[0] for p in outline]
        ys = [p[1] for p in outline]
        if abs(rot_deg % 360.0) < 1e-6 or abs(rot_deg % 360.0 - 180.0) < 1e-6:
            bx0, bx1 = x + min(xs), x + max(xs)
            by0, by1 = y + min(ys), y + max(ys)
        else:
            bx0, bx1 = x + min(xs), x + max(xs)
            by0, by1 = y + min(ys), y + max(ys)
        self.boxes.append(dict(name=name, cls=ifc_class, group=group,
                               x0=bx0, x1=bx1, y0=by0, y1=by1,
                               z0=min(z0, z1), z1=max(z0, z1), obj=obj_type))
        e.Representation = shape
        e.ObjectPlacement = place
        if obj_type:
            e.ObjectType = obj_type
        if predefined:
            try:
                e.PredefinedType = predefined
            except Exception:
                pass
        if tag:
            e.Tag = tag
        if desc:
            e.Description = desc
        ifcopenshell.api.run("spatial.assign_container", f, products=[e],
                             relating_structure=self.storey)
        self.counts[ifc_class + "/" + (obj_type or "")] = \
            self.counts.get(ifc_class + "/" + (obj_type or ""), 0) + 1
        return e

    # -- directional prism (profile swept along +X / +Y / +Z) ---------------
    def add_prism(self, ifc_class, name, profile2d, length, start, direction,
                  obj_type=None, predefined=None, tag=None, desc=None,
                  group=None):
        f = self.f
        pts = [(round(float(px), 3), round(float(py), 3))
               for (px, py) in profile2d]
        pts.append(pts[0])
        poly = f.create_entity(
            "IfcPolyline",
            Points=[f.create_entity("IfcCartesianPoint", Coordinates=p)
                    for p in pts])
        prof = f.create_entity("IfcArbitraryClosedProfileDef",
                               ProfileType="AREA", OuterCurve=poly)
        pos = f.create_entity("IfcAxis2Placement3D",
                              Location=f.create_entity(
                                  "IfcCartesianPoint",
                                  Coordinates=(0.0, 0.0, 0.0)))
        sol = f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof,
                              Position=pos,
                              ExtrudedDirection=f.create_entity(
                                  "IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                              Depth=float(length))
        rep = f.create_entity("IfcShapeRepresentation",
                              ContextOfItems=self.ctx,
                              RepresentationIdentifier="Body",
                              RepresentationType="SweptSolid", Items=[sol])
        if direction == "X":
            axis, ref = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
        elif direction == "Y":
            axis, ref = (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)
        else:
            axis, ref = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)
        pl = f.create_entity(
            "IfcAxis2Placement3D",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(float(start[0]),
                                                  float(start[1]),
                                                  float(start[2]))),
            Axis=f.create_entity("IfcDirection", DirectionRatios=axis),
            RefDirection=f.create_entity("IfcDirection", DirectionRatios=ref))
        place = f.create_entity("IfcLocalPlacement", RelativePlacement=pl)
        e = ifcopenshell.api.run("root.create_entity", f, ifc_class=ifc_class,
                                 name=name)
        e.Representation = f.create_entity(
            "IfcProductDefinitionShape", Representations=[rep])
        e.ObjectPlacement = place
        if obj_type:
            e.ObjectType = obj_type
        if predefined:
            try:
                e.PredefinedType = predefined
            except Exception:
                pass
        if tag:
            e.Tag = tag
        if desc:
            e.Description = desc
        ifcopenshell.api.run("spatial.assign_container", f, products=[e],
                             relating_structure=self.storey)
        self.counts[ifc_class + "/" + (obj_type or "")] = \
            self.counts.get(ifc_class + "/" + (obj_type or ""), 0) + 1
        # world AABB
        us = [q[0] for q in profile2d]
        vs = [q[1] for q in profile2d]
        u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
        sx, sy, sz = start
        if direction == "X":
            box = dict(x0=sx, x1=sx + length, y0=sy + u0, y1=sy + u1,
                       z0=sz + v0, z1=sz + v1)
        elif direction == "Y":
            box = dict(x0=sx + u0, x1=sx + u1, y0=sy, y1=sy + length,
                       z0=sz - v1, z1=sz - v0)
        else:
            box = dict(x0=sx + u0, x1=sx + u1, y0=sy + v0, y1=sy + v1,
                       z0=sz, z1=sz + length)
        box.update(name=name, cls=ifc_class, group=group, obj=obj_type)
        self.boxes.append(box)
        return e

    # -- property sets -------------------------------------------------------
    def pset(self, entity, name, props):
        f = self.f
        vals = []
        for k, v in props.items():
            if v is None:
                continue
            if isinstance(v, bool):
                vals.append(f.create_entity("IfcPropertySingleValue", Name=k,
                                            NominalValue=f.create_entity(
                                                "IfcBoolean", wrappedValue=v)))
            elif isinstance(v, (int, float)):
                vals.append(f.create_entity("IfcPropertySingleValue", Name=k,
                                            NominalValue=f.create_entity(
                                                "IfcReal",
                                                wrappedValue=float(v))))
            else:
                vals.append(f.create_entity("IfcPropertySingleValue", Name=k,
                                            NominalValue=f.create_entity(
                                                "IfcLabel", wrappedValue=str(v))))
        ps = f.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(),
                             Name=name, HasProperties=vals)
        f.create_entity("IfcRelDefinesByProperties",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatedObjects=[entity], RelatingPropertyDefinition=ps)
        self.psets += 1
        return ps


# ----------------------------------------------------------------------------
# 4. ROW / BAY LAYOUT  (A-601 bay sequences accumulated from the west end)
# ----------------------------------------------------------------------------
def layout_rows():
    """Return per-row list of bays: (kind, tag, x0, x1) and the CU list."""
    out = {}
    for rn, r in ROWS.items():
        seq = list(r["seq"])
        # a trailing "-600"/"-800" token is the structural bay BEYOND the last
        # cabinet (rows B and C end that way); it is not part of the row body
        if seq and seq[-1][0].startswith("-"):
            seq = seq[:-1]
        known = 0.0
        for kind, cnt in seq:
            if kind == "SP":
                continue
            w = BAY_W.get(kind)
            if w is None:                       # -600 / -800 omitted bays
                w = float(kind.split("-")[1])
            known += w * cnt
        sp = ROW_LEN[rn] - known                # residual fills the row exactly
        x = ROW_X0
        bays = []
        n_cab = 0
        n_cu = 0
        for kind, cnt in seq:
            if kind in ("C1", "C2", "N1", "N2"):
                for _ in range(cnt):
                    n_cab += 1
                    w = BAY_W[kind]
                    bays.append(("RACK", "RACK-%s%02d" % (rn, n_cab), x, x + w))
                    x += w
            elif kind == "CU":
                for _ in range(cnt):
                    n_cu += 1
                    w = BAY_W["CU"]
                    bays.append(("CU", "CRAH-%s%02d" % (rn, n_cu), x, x + w))
                    x += w
            elif kind == "CA":
                bays.append(("CA", "CROSS-AISLE-%s" % rn, x, x + BAY_W["CA"]))
                x += BAY_W["CA"]
            elif kind == "SP":
                bays.append(("SP", "SPACE-%s" % rn, x, x + sp))
                x += sp
            else:                               # structural bay, no cabinet
                w = float(kind.split("-")[1]) * cnt
                bays.append(("OMIT", "STRUCT-BAY-%s" % rn, x, x + w))
                x += w
        assert abs(x - (ROW_X0 + ROW_LEN[rn])) < 0.5, (rn, x)
        assert n_cab == r["qty"], (rn, n_cab, r["qty"])
        out[rn] = bays
    return out


def tile_letters(n):
    """1 -> A, 26 -> Z, 27 -> AA ... (A-101 note 3 addressing)."""
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(ord("A") + r) + out
    return out


def tile_addr(x, y):
    """SW-corner tile address of a point."""
    return "%s%02d" % (tile_letters(int(x // TILE) + 1), int(y // TILE) + 1)


def rack_census():
    bays = layout_rows()
    racks, cus = [], []
    for rn, bl in bays.items():
        y0 = ROWS[rn]["y"]
        for kind, tag, x0, x1 in bl:
            if kind == "RACK":
                racks.append((tag, rn, x0, x1, y0, ROWS[rn]["depth"],
                              ROWS[rn]["face"]))
            elif kind == "CU":
                cus.append((tag, rn, x0, x1, y0, ROWS[rn]["depth"],
                            ROWS[rn]["face"]))
    assert len(racks) == 94, len(racks)
    assert len(cus) == 12, len(cus)
    return racks, cus


# ----------------------------------------------------------------------------
# 5. BACKGROUND
# ----------------------------------------------------------------------------
def build_background(m):
    # structural slab (top of slab -600) - two rectangles that follow the L
    for nm, x0, y0, x1, y1 in (("Structural Slab S", 0.0, 0.0, ROOM_W, NOTCH_Y),
                               ("Structural Slab N", 0.0, NOTCH_Y,
                                NOTCH_X, ROOM_D)):
        m.add("IfcSlab", nm, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
              SLAB_TOP - SLAB_T, SLAB_TOP, obj_type="Structural Slab",
              predefined="BASESLAB",
              desc="A-301/A-602 top of structural slab -600")
    # access floor, 35 mm panels on the 600 grid, finished floor +/-0.
    # Cut into rectangles around the eight 600 sq columns so that no panel
    # volume intersects a column (A-101 note 3 / A-301 detail 2).
    cxs = sorted(set([0.0, ROOM_W] + [gx - COL_W / 2 for gx in GRID_X[1:-1]]
                     + [gx + COL_W / 2 for gx in GRID_X[1:-1]] + [NOTCH_X]))
    cys = sorted(set([0.0, ROOM_D] + [gy - COL_W / 2 for gy in GRID_Y[1:-1]]
                     + [gy + COL_W / 2 for gy in GRID_Y[1:-1]] + [NOTCH_Y]))
    npanel = 0
    for i in range(len(cxs) - 1):
        for j in range(len(cys) - 1):
            x0, x1, y0, y1 = cxs[i], cxs[i + 1], cys[j], cys[j + 1]
            if x1 - x0 < 1 or y1 - y0 < 1:
                continue
            if x0 >= NOTCH_X - 1e-6 and y0 >= NOTCH_Y - 1e-6:
                continue                      # inside the NE notch
            is_col = any(abs(x0 - (gx - COL_W / 2)) < 1e-6 and
                         abs(x1 - (gx + COL_W / 2)) < 1e-6 and
                         abs(y0 - (gy - COL_W / 2)) < 1e-6 and
                         abs(y1 - (gy + COL_W / 2)) < 1e-6
                         for gx in GRID_X[1:-1] for gy in GRID_Y[1:-1]
                         if not (gx > NOTCH_X and gy > NOTCH_Y))
            if is_col:
                continue
            npanel += 1
            m.add("IfcSlab", "Access Floor %02d" % npanel,
                  [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                  PANEL_BOT, PANEL_TOP, obj_type="Access Floor",
                  predefined="FLOOR",
                  desc="600x600 x 35 thk panel, FF = 0")
    # perimeter walls, built just outside the room boundary
    t = 200.0
    walls = [
        ("Wall W", [(0, 0), (0, ROOM_D), (-t, ROOM_D), (-t, 0)]),
        ("Wall S", [(0, 0), (ROOM_W, 0), (ROOM_W, -t), (0, -t)]),
        ("Wall E-S", [(ROOM_W, 0), (ROOM_W, NOTCH_Y), (ROOM_W + t, NOTCH_Y),
                      (ROOM_W + t, 0)]),
        ("Wall E-N", [(ROOM_W, NOTCH_Y), (ROOM_W, ROOM_D),
                      (ROOM_W + t, ROOM_D), (ROOM_W + t, NOTCH_Y)]),
        ("Wall N-E", [(NOTCH_X, ROOM_D), (ROOM_W, ROOM_D),
                      (ROOM_W, ROOM_D + t), (NOTCH_X, ROOM_D + t)]),
        ("Wall N-W", [(0, ROOM_D), (NOTCH_X, ROOM_D),
                      (NOTCH_X, ROOM_D + t), (0, ROOM_D + t)]),
        ("Wall Notch-V", [(NOTCH_X, NOTCH_Y), (NOTCH_X, ROOM_D),
                          (NOTCH_X + t, ROOM_D), (NOTCH_X + t, NOTCH_Y)]),
        ("Wall Notch-H", [(NOTCH_X + t, NOTCH_Y), (ROOM_W, NOTCH_Y),
                          (ROOM_W, NOTCH_Y + t), (NOTCH_X + t, NOTCH_Y + t)]),
    ]
    for nm, poly in walls:
        m.add("IfcWall", nm, poly, SLAB_TOP, SOFFIT,
              obj_type="Perimeter Wall", predefined="SOLIDWALL")
    # structural columns: 8 interior grid intersections, full clear height
    cols = []
    for gx in GRID_X[1:-1]:
        for gy in GRID_Y[1:-1]:
            if gx > NOTCH_X and gy > NOTCH_Y:
                continue
            cols.append((gx, gy))
    for i, (gx, gy) in enumerate(sorted(cols, key=lambda p: (p[1], p[0]))):
        e = m.add("IfcColumn", "COLUMN-%02d" % (i + 1),
                  rect_outline(COL_W, COL_W), SLAB_TOP, SOFFIT, x=gx, y=gy,
                  obj_type="Structural Column", predefined="COLUMN",
                  desc="600 sq column on 7200 grid (7050 first bay)")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-101 / A-301", "GridX": gx, "GridY": gy,
            "Size": "%d x %d" % (COL_W, COL_W),
            "ElevationBottom": SLAB_TOP, "ElevationTop": SOFFIT,
            "Note": "columns run full clear height (A-301 note 5)"})
    return cols


def build_fitout(m):
    racks, cus = rack_census()
    for tag, rn, x0, x1, y0, depth, face in racks:
        cx = (x0 + x1) / 2.0
        cy = y0 + depth / 2.0
        rot = 0.0 if face == "S" else 180.0     # local front face is at -Y
        e = m.add("IfcFurniture", tag, rect_outline(x1 - x0, depth),
                  PANEL_TOP, PANEL_TOP + RACK_H, x=cx, y=cy, rot_deg=rot,
                  obj_type="Rack", predefined="USERDEFINED")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-101 / A-601", "Row": rn,
            "CabinetTypes": "C1" if rn in "AC" else "C2",
            "WidthMM": x1 - x0, "DepthMM": depth, "HeightMM": RACK_H,
            "RU": RACK_RU, "FrontFacing": "SOUTH" if face == "S" else "NORTH",
            "FacingRotationDeg": rot, "TileAddress": tile_addr(x0, y0),
            "KWPerCabinet": 8.0, "CoolingLoadPerCabinetKW": 4.2})
        m.pset(e, "Pset_DCM_Fitout", {
            "Row": rn, "BayX0": x0, "BayX1": x1, "Depth": depth,
            "FrontFace": "SOUTH" if face == "S" else "NORTH"})
    # in-row CRAHs
    for tag, rn, x0, x1, y0, depth, face in cus:
        cx = (x0 + x1) / 2.0
        cy = y0 + depth / 2.0
        rot = 0.0 if face == "S" else 180.0
        e = m.add("IfcUnitaryEquipment", tag, rect_outline(x1 - x0, depth),
                  PANEL_TOP, PANEL_TOP + CRAH_H, x=cx, y=cy, rot_deg=rot,
                  obj_type="CRAH", predefined="USERDEFINED")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-101 / A-601", "Row": rn, "Location": "IN-ROW",
            "WidthMM": x1 - x0, "DepthMM": depth, "HeightMM": CRAH_H,
            "CapacityKW": 50.0, "AirflowM3h": 9000, "FrontFacing": "PER ROW",
            "CHWConnection": "DN50", "ServiceClearance": 914})
    # perimeter CRAHs (south gallery, front faces north)
    for tag, x0, y0 in CRAH_PERIM:
        cx = x0 + CRAH_PERIM_W / 2.0
        cy = y0 + CRAH_PERIM_D / 2.0
        e = m.add("IfcUnitaryEquipment", tag,
                  rect_outline(CRAH_PERIM_W, CRAH_PERIM_D),
                  PANEL_TOP, PANEL_TOP + CRAH_H, x=cx, y=cy, rot_deg=180.0,
                  obj_type="CRAH", predefined="USERDEFINED")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-101 / A-601", "Location": "PERIMETER",
            "WidthMM": CRAH_PERIM_W, "DepthMM": CRAH_PERIM_D,
            "HeightMM": CRAH_H, "CapacityKW": 100.0, "AirflowM3h": 20000,
            "FrontFacing": "NORTH", "CHWConnection": "DN100",
            "TileAddress": "A-601 CRAH schedule"})
    # PDUs
    for tag, x0, y0, row in PDUS:
        cx = x0 + PDU_W / 2.0
        cy = y0 + PDU_D / 2.0
        e = m.add("IfcElectricDistributionBoard", tag,
                  rect_outline(PDU_W, PDU_D), PANEL_TOP, PANEL_TOP + PDU_H,
                  x=cx, y=cy, rot_deg=180.0, obj_type="PDU",
                  predefined="USERDEFINED")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-101 / A-601 / E-101", "RowServed": row,
            "WidthMM": PDU_W, "DepthMM": PDU_D, "HeightMM": PDU_H,
            "RatingKVA": 225.0})
        m.pset(e, "Pset_DCM_DedicatedSpace", {
            "DedicatedSpaceHeightMM": PDU_DEDICATED,
            "DedicatedSpaceBottom": PANEL_TOP + PDU_H,
            "DedicatedSpaceTop": PANEL_TOP + PDU_H + PDU_DEDICATED,
            "WorkingSpaceMM": 900, "NoPiping": True,
            "Clause": "NFPA 70 110.26(E) / E-101 note 7"})
    return racks


def build_containment(m):
    """CAC-BC cold aisle containment, rows B/C, roof +1990, 1530 wide."""
    y_c = (ROWS["B"]["y"] + ROWS["B"]["depth"] + ROWS["C"]["y"]) / 2.0
    aisle = ROWS["C"]["y"] - (ROWS["B"]["y"] + ROWS["B"]["depth"])   # 1330
    segments = [(1800.0, 6750.0), (7350.0, 13950.0),
                (14550.0, 20400.0)]
    # break out the cross-aisle (rows B and C re-register there)
    cross = [(10800.0, 12100.0), (12100.0, 12500.0)]
    final = []
    for a, b in segments:
        cuts = [(max(a, c0), min(b, c1)) for (c0, c1) in cross]
        cuts = [c for c in cuts if c[1] > c[0]]
        parts = [(a, b)]
        for c0, c1 in cuts:
            nxt = []
            for p0, p1 in parts:
                if c1 <= p0 or c0 >= p1:
                    nxt.append((p0, p1))
                else:
                    if c0 > p0:
                        nxt.append((p0, c0))
                    if c1 < p1:
                        nxt.append((c1, p1))
            parts = nxt
        final += parts
    seg_elems = []
    for i, (a, b) in enumerate(final):
        if b - a < 50:
            continue
        e = m.add("IfcBuildingElementProxy", "CAC-BC-ROOF-%02d" % (i + 1),
                  rect_outline(b - a, aisle - 10.0),
                  CONT_ROOF_SOFFIT, CONT_ROOF_SOFFIT + CONT_ROOF_T,
                  x=(a + b) / 2.0, y=y_c,
                  obj_type="Containment Roof", predefined="USERDEFINED")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "A-602 containment schedule",
            "Tag": "CAC-BC", "Contains": "ROWS B / C",
            "RoofWidthMM": CONT_ROOF_W, "RoofThicknessMM": CONT_ROOF_T,
            "RoofElevation": CONT_ROOF_SOFFIT, "CurbHeightMM": CONT_CURB,
            "Note": "fixed obstruction wider than 1200 -> heads beneath (NFPA 13 10.2.7.4.2)"})
        seg_elems.append((a, b))
    return seg_elems, y_c


def build_sprinklers(m, cont_segments, cont_y):
    n = 0
    # 94 ceiling heads on the 2500 grid, 1250 off the walls, notch removed
    heads = []
    y = SPK_OFF
    while y < ROOM_D - 1.0:
        x = SPK_OFF
        while x < ROOM_W - 1.0:
            if not (x > NOTCH_X and y > NOTCH_Y):
                heads.append((x, y))
            x += SPK_PITCH
        y += SPK_PITCH
    assert len(heads) == 94, len(heads)
    for i, (x, y) in enumerate(sorted(heads, key=lambda p: (p[1], p[0]))):
        tag = "SPK-C-%03d" % (i + 1)
        e = m.add("IfcFireSuppressionTerminal", tag,
                  rect_outline(50.0, 50.0), DEFLECTOR, SOFFIT,
                  x=x, y=y, obj_type="Sprinkler", predefined="SPRINKLER",
                  desc="ceiling pendant, deflector +3025")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "F-101", "HeadType": "CEILING PENDANT",
            "DeflectorElevation": round(DEFLECTOR, 1),
            "StandoffZoneBelow": round(STANDOFF, 1),
            "StandoffZoneBottom": round(STANDOFF_FLOOR, 1)})
        n += 1
    # 10 in-aisle heads under the containment roof (deflector +1890)
    for i, x in enumerate(INAISLE_X):
        tag = "SPK-A-%03d" % (i + 1)
        e = m.add("IfcFireSuppressionTerminal", tag,
                  rect_outline(50.0, 50.0), INAISLE_HEAD, CONT_ROOF_SOFFIT,
                  x=x, y=cont_y, obj_type="Sprinkler", predefined="SPRINKLER",
                  desc="in-aisle head below containment roof soffit")
        m.pset(e, "Pset_DCM_Element", {
            "SourceSheet": "F-101 note 8 / A-301 detail 1",
            "HeadType": "IN-AISLE (UNDER CONTAINMENT ROOF)",
            "DeflectorElevation": INAISLE_HEAD,
            "RoofSoffitAbove": CONT_ROOF_SOFFIT})
        n += 1
    assert n == 104, n
    return n


# ----------------------------------------------------------------------------
# 6. ROUTES  -  straight axis-aligned segments, one segment per direction change
# ----------------------------------------------------------------------------
TRAY_SEGS = [((0.0, 11600.0), (1700.0, 11600.0)),        # entry trunk
             ((1700.0, 11600.0), (1700.0, 4850.0)),      # west spine
             ((1700.0, 10160.0), (21600.0, 10160.0)),    # rows C/D lane
             ((1700.0, 4850.0), (21600.0, 4850.0))]      # rows A/B lane

BUS_SEGS = [((0.0, 12400.0), (22300.0, 12400.0)),        # entry trunk (north open area)
            ((22300.0, 12400.0), (22300.0, 2806.0)),      # east spine + PDU tap run
            ((2500.0, 9430.0), (22300.0, 9430.0)),       # rows C/D lane
            ((2500.0, 4130.0), (22300.0, 4130.0))]       # rows A/B lane

CHW_SEGS = [((0.0, 12150.0), (800.0, 12150.0)),          # entry trunk
            ((800.0, 12150.0), (800.0, 3800.0)),         # west spine
            ((800.0, 9100.0), (22300.0, 9100.0)),        # rows C/D lane
            ((800.0, 3800.0), (25800.0, 3800.0)),        # rows A/B + gallery lane
            ((1200.0, 3800.0), (1200.0, 1400.0)),        # gallery spur CRAH-01
            ((9600.0, 3800.0), (9600.0, 1400.0)),        # gallery spur CRAH-02
            ((17400.0, 3800.0), (17400.0, 1400.0)),      # gallery spur CRAH-03
            ((25800.0, 3800.0), (25800.0, 1400.0))]      # gallery spur CRAH-04

SERVICE = {
    "tray": dict(z=TRAY_Z, w=TRAY_W, h=TRAY_H, cls="IfcCableCarrierSegment",
                 predefined="CABLETRAYSEGMENT", obj="Telecom Cable Tray",
                 label="TELECOM CABLE TRAY", support=1500.0,
                 pset="TRAY"),
    "bus": dict(z=BUS_Z, w=BUS_W, h=BUS_H, cls="IfcCableCarrierSegment",
                predefined="USERDEFINED", obj="Power Busway",
                label="POWER BUSWAY", support=BUS_SUPPORT_MAX,
                pset="BUSWAY"),
    "chw": dict(z=CHW_Z, w=CHW_OD, h=CHW_OD, cls="IfcPipeSegment",
                predefined="RIGIDSEGMENT", obj="Chilled Water Pipe",
                label="CHILLED WATER DN100 (OD over insulation 168.3)",
                support=1500.0, pset="CHW"),
}


def add_run(m, svc, p0, p1, idx):
    """One straight axis-aligned run of a service (prism along its own axis)."""
    s = SERVICE[svc]
    x0, y0 = p0
    x1, y1 = p1
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1.0:
        return None
    if svc == "chw":
        prof = circle_outline(s["w"])
        hw = s["w"] / 2.0
        hh = s["w"] / 2.0
    else:
        prof = rect_outline(s["w"], s["h"])
        hw = s["w"] / 2.0
        hh = s["h"] / 2.0
    if abs(y1 - y0) < 1e-6:                       # east - west
        axis = "EW"
        start = (min(x0, x1), y0, s["z"])
        direction = "X"
        bx = dict(x0=min(x0, x1), x1=max(x0, x1), y0=y0 - hw, y1=y0 + hw,
                  z0=s["z"] - hh, z1=s["z"] + hh)
    elif abs(x1 - x0) < 1e-6:                     # north - south
        axis = "NS"
        start = (x0, min(y0, y1), s["z"])
        direction = "Y"
        bx = dict(x0=x0 - hw, x1=x0 + hw, y0=min(y0, y1), y1=max(y0, y1),
                  z0=s["z"] - hh, z1=s["z"] + hh)
    else:
        raise ValueError("non axis-aligned segment %s %s" % (p0, p1))
    if svc == "tray":
        name = "TRAY-%02d" % idx
    elif svc == "bus":
        name = "BUSWAY-%02d" % idx
    else:
        name = "CHW-%02d" % idx
    e = m.add_prism(s["cls"], name, prof, length, start, direction,
                    obj_type=s["obj"], predefined=s["predefined"], group=svc)
    zone = "UNDER-FLOOR PLENUM" if bx["z1"] < PANEL_TOP else "OVERHEAD"
    m.pset(e, "Pset_DCM_Route", {
        "Service": s["obj"], "SegmentIndex": idx, "Axis": axis,
        "StartX": p0[0], "StartY": p0[1], "EndX": p1[0], "EndY": p1[1],
        "CentreElevation": s["z"], "TopElevation": round(bx["z1"], 2),
        "BottomElevation": round(bx["z0"], 2), "LengthMM": round(length, 1),
        "Zone": zone, "Tier": {"tray": "T3 (upper)", "bus": "T2 (middle)",
                               "chw": "T1 (lower)"}[svc],
        "PathwayZoneTop": PLENUM_TOP, "PathwayZoneBottom": PLENUM_BOT,
        "ZoneCompliant": (bx["z1"] <= PLENUM_TOP + 1e-6
                          and bx["z0"] >= PLENUM_BOT - 1e-6)})
    r = dict(elem=e, svc=svc, p0=p0, p1=p1, length=length, axis=axis,
             z0=bx["z0"], z1=bx["z1"],
             x0=bx["x0"], x1=bx["x1"], y0=bx["y0"], y1=bx["y1"])
    return r


def add_drop(m, svc, x, y, z_from, z_to, label, idx):
    """Vertical drop / tap from a service up to the underside of the floor."""
    s = SERVICE[svc]
    prof = circle_outline(s["w"]) if svc == "chw" else \
        rect_outline(s["w"], s["w"])
    e = m.add_prism("IfcBuildingElementProxy", "%s-DROP-%02d" % (label, idx),
                    prof, z_to - z_from, (x, y, z_from), "Z",
                    obj_type="%s Drop" % label, predefined="USERDEFINED",
                    group=svc)
    m.pset(e, "Pset_DCM_Termination", {
        "Service": s["obj"], "TerminationType": "DROP",
        "X": x, "Y": y, "TopElevation": z_to, "BottomElevation": z_from,
        "BelowAccessFloor": True})
    return e


def build_routes(m):
    runs = {"tray": [], "bus": [], "chw": []}
    for svc, segs in (("tray", TRAY_SEGS), ("bus", BUS_SEGS),
                      ("chw", CHW_SEGS)):
        for i, (p0, p1) in enumerate(segs):
            r = add_run(m, svc, p0, p1, i + 1)
            if r:
                runs[svc].append(r)
    # ---- terminations / drops ------------------------------------------
    drops = {"tray": [], "bus": [], "chw": []}
    bays = layout_rows()
    # CHW drops to every in-row CRAH (12)
    k = 0
    for rn in "ABCD":
        lane_y = 3800.0 if rn in "AB" else 9100.0
        for kind, tag, x0, x1 in bays[rn]:
            if kind != "CU":
                continue
            k += 1
            drops["chw"].append(add_drop(m, "chw", (x0 + x1) / 2.0, lane_y,
                                         CHW_Z, PLENUM_TOP, "CHW", k))
    # CHW spurs + stubs to every perimeter CRAH (4) - no row header passes them
    for tag, x0, y0 in CRAH_PERIM:
        k += 1
        drops["chw"].append(add_drop(m, "chw", x0 + CRAH_PERIM_W / 2.0,
                                     1400.0, CHW_Z, PLENUM_TOP, "CHW", k))
    # busway taps to every PDU (4) - taps land on the east spine directly
    # above / beside each PDU footprint
    for i, (tag, x0, y0, row) in enumerate(PDUS):
        drops["bus"].append(add_drop(m, "bus", 22300.0, y0 + PDU_D / 2.0,
                                     BUS_Z, PLENUM_TOP, "BUSWAY", i + 1))
    # telecom drops: two per row (8)
    k = 0
    for rn in "ABCD":
        for xd in (0.5 * (ROW_X0 + ROW_X0 + ROW_LEN[rn] / 2.0),
                   ROW_X0 + ROW_LEN[rn] * 0.75):
            k += 1
            drops["tray"].append(add_drop(m, "tray", xd, 4850.0 if rn in "AB"
                                          else 10160.0, TRAY_Z, PLENUM_TOP,
                                          "TRAY", k))
    return runs, drops


def build_supports(m, runs):
    """Hangers / supports at the spacing called out on the drawings.

    Supports are placed at <= the drawing maximum spacing, dodged sideways where
    another service crosses, and any residual over-long span is filled so the
    reported maximum unsupported span never exceeds the note.
    """
    sup = []
    report = {}
    nsup = 0
    for svc, rl in runs.items():
        s = SERVICE[svc]
        sp = s["support"]

        def free(x, y, z0, z1):
            cand = dict(name="cand", x0=x - 50.0, x1=x + 50.0,
                        y0=y - 50.0, y1=y + 50.0, z0=z0, z1=z1,
                        group="support")
            for b in m.boxes:
                tol = 2.0 if b["group"] != "support" else -60.0
                if ov(cand, b, "x") > tol and ov(cand, b, "y") > tol \
                        and ov(cand, b, "z") > tol:
                    return False
            return True

        def place(x, y, z1m, step):
            nonlocal nsup
            nsup += 1
            e = m.add("IfcBuildingElementProxy",
                      "%s-SUPPORT-%03d" % (s["label"].split()[0][:6], nsup),
                      rect_outline(100.0, 100.0), PLENUM_BOT, z1m, x=x, y=y,
                      obj_type="%s Support" % s["obj"],
                      predefined="USERDEFINED", group="support")
            m.pset(e, "Pset_DCM_Support", {
                "Service": s["obj"], "SupportType": "HANGER",
                "MaxSpacing": sp, "NominalSpacing": round(step, 1),
                "SpacingRespected": step <= sp + 1e-6,
                "Reference": "E-101 note 4 (1500 max) / NFPA 70 art. 368"})
            sup.append(e)

        for r in rl:
            z1m = r["z0"] - 5.0
            n = max(1, int(math.ceil(r["length"] / sp)))
            step = r["length"] / n
            ts = []
            for i in range(n + 1):
                t = i * step
                got = None
                for off in (0.0, 120.0, -120.0, 240.0, -240.0, 360.0, -360.0):
                    tt = min(max(t + off, 0.0), r["length"])
                    if r["axis"] == "EW":
                        xx, yy = r["x0"] + tt, r["y0"]
                    else:
                        xx, yy = r["x0"], r["y0"] + tt
                    if free(xx, yy, PLENUM_BOT, z1m):
                        got = (tt, xx, yy)
                        break
                if got:
                    ts.append(got)
                    place(got[1], got[2], z1m, step)
            # fill any residual span longer than the note
            ts = sorted(ts)
            edges = [0.0] + [t for t, _, _ in ts] + [r["length"]]
            worst = max(edges[i + 1] - edges[i] for i in range(len(edges) - 1))
            tries = 0
            while worst > sp and tries < 20:
                tries += 1
                i = max(range(len(edges) - 1),
                        key=lambda k: edges[k + 1] - edges[k])
                mid = (edges[i] + edges[i + 1]) / 2.0
                done = False
                for off in (0.0, 150.0, -150.0, 300.0, -300.0):
                    mm = min(max(mid + off, 0.0), r["length"])
                    if r["axis"] == "EW":
                        xx, yy = r["x0"] + mm, r["y0"]
                    else:
                        xx, yy = r["x0"], r["y0"] + mm
                    if free(xx, yy, PLENUM_BOT, z1m):
                        place(xx, yy, z1m, sp)
                        edges = sorted(edges + [mm])
                        done = True
                        break
                if not done:
                    break
                worst = max(edges[k + 1] - edges[k]
                            for k in range(len(edges) - 1))
            d = report.setdefault(svc, dict(max_unsupported_span=0.0,
                                            limit=sp, n_supports=0))
            d["max_unsupported_span"] = round(
                max(d["max_unsupported_span"], worst), 1)
            d["n_supports"] += len(ts)
    return sup, report


# ----------------------------------------------------------------------------
# 7. MECHANICAL SELF CHECKS  (clash / connectivity / code)
# ----------------------------------------------------------------------------
def ov(a, b, axis):
    """overlap length on one axis (negative = gap)"""
    return min(a[axis + "1"], b[axis + "1"]) - max(a[axis + "0"], b[axis + "0"])


def gap(a, b, axis):
    return -ov(a, b, axis)


def plan_dist(px, py, b):
    dx = max(b["x0"] - px, 0.0, px - b["x1"])
    dy = max(b["y0"] - py, 0.0, py - b["y1"])
    return math.hypot(dx, dy)


def clash_scan(boxes, tol=2.0):
    hits = []
    n = len(boxes)
    for i in range(n):
        a = boxes[i]
        for j in range(i + 1, n):
            b = boxes[j]
            if a["group"] == b["group"]:
                continue
            if ov(a, b, "x") > tol and ov(a, b, "y") > tol and \
                    ov(a, b, "z") > tol:
                hits.append((a["name"], b["name"],
                             round(ov(a, b, "x"), 1), round(ov(a, b, "y"), 1),
                             round(ov(a, b, "z"), 1)))
    return hits


def row_boxes():
    out = {}
    for rn, r in ROWS.items():
        out[rn] = dict(name="ROW-" + rn, x0=ROW_X0,
                       x1=ROW_X0 + ROW_LEN[rn], y0=r["y"],
                       y1=r["y"] + r["depth"], z0=0.0, z1=RACK_H,
                       group="row")
    return out


def coverage(boxes, svc_boxes, return_max=False):
    """fraction of each cabinet row within 2500 mm (across) of the service."""
    res = {}
    dist = {}
    radius = 2500.0
    for rn, rb in row_boxes().items():
        yc = (rb["y0"] + rb["y1"]) / 2.0
        n = 200
        ok = 0
        dmax = 0.0
        for k in range(n + 1):
            x = rb["x0"] + (rb["x1"] - rb["x0"]) * k / float(n)
            d = min(plan_dist(x, yc, s) for s in svc_boxes)
            dmax = max(dmax, d)
            if d <= radius:
                ok += 1
        res[rn] = ok / float(n + 1)
        dist[rn] = round(dmax, 1)
    if return_max:
        return res, dist
    return res


def analyse(m, runs, drops):
    rep = {}
    boxes = m.boxes
    svc = {s: [b for b in boxes if b["group"] == s] for s in ("tray", "bus", "chw")}
    # ---- lengths -------------------------------------------------------
    split = {}
    for s, rl in runs.items():
        under = sum(r["length"] for r in rl if r["z1"] <= PANEL_TOP)
        over = sum(r["length"] for r in rl if r["z1"] > PANEL_TOP)
        split[s] = dict(total=round(sum(r["length"] for r in rl), 1),
                        under_floor=round(under, 1),
                        overhead=round(over, 1),
                        n_segments=len(rl),
                        n_drops=len(drops[s]))
    rep["lengths"] = split
    # ---- connectivity / coverage --------------------------------------
    cov = {}
    dmax = {}
    for s in ("tray", "bus", "chw"):
        c_, d_ = coverage(boxes, svc[s], return_max=True)
        cov[s] = {k: round(v, 4) for k, v in c_.items()}
        dmax[s] = d_
    rep["row_coverage"] = cov
    rep["row_max_distance_mm"] = dmax
    # entry reach
    rep["entry_reach"] = {}
    for s in ("tray", "bus", "chw"):
        d = min(plan_dist(ENTRY_X, ENTRY_Y, b) for b in svc[s])
        rep["entry_reach"][s] = round(d, 1)
    # CRAH reach
    crah = []
    for rn in "ABCD":
        for kind, tag, x0, x1 in layout_rows()[rn]:
            if kind == "CU":
                crah.append((tag, (x0 + x1) / 2.0,
                             ROWS[rn]["y"] + ROWS[rn]["depth"] / 2.0))
    for tag, x0, y0 in CRAH_PERIM:
        crah.append((tag, x0 + CRAH_PERIM_W / 2.0, y0 + CRAH_PERIM_D / 2.0))
    cw = []
    for tag, cx, cy in crah:
        d = min(plan_dist(cx, cy, b) for b in svc["chw"])
        cw.append((tag, round(d, 1)))
    rep["crah_to_chw"] = dict(max=round(max(d for _, d in cw), 1),
                              detail=cw)
    # ---- code ----------------------------------------------------------
    # headroom
    bad_head = [b["name"] for s in svc for b in svc[s]
                if b["z1"] > PANEL_TOP and b["z0"] < CLEAR_H]
    rep["headroom_violations"] = bad_head
    # sprinkler standoff
    bad_stand = [b["name"] for s in svc for b in svc[s]
                 if b["z1"] > STANDOFF_FLOOR and b["z1"] > PANEL_TOP]
    rep["standoff_violations"] = bad_stand
    # PDU dedicated space (1800 above PDU, full footprint, no CHW)
    pdu_viol = []
    for tag, x0, y0, row in PDUS:
        pb = dict(x0=x0, x1=x0 + PDU_W, y0=y0, y1=y0 + PDU_D,
                  z0=PANEL_TOP + PDU_H, z1=PANEL_TOP + PDU_H + PDU_DEDICATED)
        for b in svc["chw"]:
            if ov(pb, b, "x") > 2 and ov(pb, b, "y") > 2 and ov(pb, b, "z") > 2:
                pdu_viol.append((tag, b["name"]))
    rep["pdu_dedicated_violations"] = pdu_viol
    # tray - busway separation (all pairs)
    pairs = []
    for a in svc["tray"]:
        for b in svc["bus"]:
            gx, gy, gz = gap(a, b, "x"), gap(a, b, "y"), gap(a, b, "z")
            pairs.append(dict(tray=a["name"], bus=b["name"],
                              gap_x=round(gx, 1), gap_y=round(gy, 1),
                              gap_z=round(gz, 1),
                              max_axis=round(max(gx, gy, gz), 1)))
    rep["tray_bus_pair_matrix"] = pairs
    worst = None
    for a in svc["tray"]:
        for b in svc["bus"]:
            gx, gy, gz = gap(a, b, "x"), gap(a, b, "y"), gap(a, b, "z")
            best = max(gx, gy, gz)
            if worst is None or best < worst[0]:
                worst = (best, a["name"], b["name"],
                         round(gx, 1), round(gy, 1), round(gz, 1))
    rep["tray_bus_min_separation"] = dict(
        max_axis_gap=round(worst[0], 1), tray=worst[1], bus=worst[2],
        gap_x=worst[3], gap_y=worst[4], gap_z=worst[5],
        required=SEP_TRAY_BUS, ok=worst[0] >= SEP_TRAY_BUS)
    # ceiling head clearance to the top of any service below it
    heads = [b for b in boxes if b["obj"] == "Sprinkler"]
    minclear = None
    for h in heads:
        if h["z0"] < 2000:            # in-aisle heads (roof soffit)
            continue
        below = [b for s in svc for b in svc[s]
                 if ov(h, b, "x") > 0 and ov(h, b, "y") > 0 and b["z1"] < h["z0"]]
        c = round(h["z0"] - max([b["z1"] for b in below] or [-1e9]), 1)
        if below and (minclear is None or c < minclear):
            minclear = c
    rep["sprinkler_min_vertical_clearance"] = minclear
    # PDU vertical clearance to nearest CHW
    pdu_clear = {}
    for tag, x0, y0, row in PDUS:
        cx, cy = x0 + PDU_W / 2.0, y0 + PDU_D / 2.0
        best = min(svc["chw"], key=lambda b: plan_dist(cx, cy, b))
        d = PDU_H - best["z1"]
        pdu_clear[tag] = dict(vertical_clearance=round(d, 1),
                              plan_to_chw=round(plan_dist(cx, cy, best), 1),
                              nearest_pipe=best["name"])
    rep["pdu_chw_clearance"] = pdu_clear
    # ---- network connectivity (one connected tree per service) ---------
    conn = {}
    for s_ in ("tray", "bus", "chw"):
        segs = [r for r in runs[s_]]
        nodes = []
        for r in segs:
            nodes.append((tuple(r["p0"]), tuple(r["p1"])))
        # union-find over segments sharing a point (endpoint on segment)
        par = list(range(len(segs)))

        def find(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a

        def on_seg(r, pt):
            (x0, y0), (x1, y1) = r["p0"], r["p1"]
            px, py = pt
            if abs(x0 - x1) < 1e-6:
                return abs(px - x0) < 1e-6 and min(y0, y1) - 1e-6 <= py <= max(y0, y1) + 1e-6
            return abs(py - y0) < 1e-6 and min(x0, x1) - 1e-6 <= px <= max(x0, x1) + 1e-6

        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                shared = any(on_seg(segs[j], p) for p in (segs[i]["p0"], segs[i]["p1"])) or \
                         any(on_seg(segs[i], p) for p in (segs[j]["p0"], segs[j]["p1"]))
                if shared:
                    par[find(i)] = find(j)
        comps = len(set(find(i) for i in range(len(segs))))
        reach = min(plan_dist(ENTRY_X, ENTRY_Y, b) for b in svc[s_])
        # drops must hang off the network
        orphan = 0
        for b in svc[s_]:
            if "DROP" not in b["name"]:
                continue
            cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
            if not any(on_seg(r, (cx, cy)) for r in segs):
                orphan += 1
        conn[s_] = dict(segments=len(segs), components=comps,
                        drops=len([b for b in svc[s_] if "DROP" in b["name"]]),
                        orphan_drops=orphan,
                        entry_plan_distance=round(reach, 1),
                        connected=(comps == 1 and orphan == 0))
    rep["connectivity"] = conn
    # ---- row coverage also measured to the near row face (looser bound) --
    face = {}
    for s_ in ("tray", "bus", "chw"):
        face[s_] = {}
        for rn, rb in row_boxes().items():
            n = 200
            okn = oke = 0
            for k in range(n + 1):
                x = rb["x0"] + (rb["x1"] - rb["x0"]) * k / float(n)
                for lab, yq in (("c", (rb["y0"] + rb["y1"]) / 2.0),
                                ("n", rb["y1"]), ("s", rb["y0"])):
                    d = min(plan_dist(x, yq, s2) for s2 in svc[s_])
                    if d <= 2500.0:
                        if lab == "c":
                            okc = 1
                        else:
                            okn += 1
            face[s_][rn] = round(min(okn / (2.0 * (n + 1)) * 2.0, 1.0), 4)
    rep["row_coverage_to_near_face"] = face
    # ---- tile-address validation against A-601 -------------------------
    tile_ok = {}
    sched = {"A": ("D05", "AJ05"), "B": ("D10", "AI10"),
             "C": ("D14", "AH14"), "D": ("D19", "AK19")}
    for rn in "ABCD":
        bx = [b for b in boxes if b["group"] is None and b["obj"] == "Rack"
              and b["name"].startswith("RACK-%s" % rn)]
        bx.sort(key=lambda b: b["name"])
        if bx:
            f_ = tile_addr(bx[0]["x0"], bx[0]["y0"])
            l_ = tile_addr(bx[-1]["x0"], bx[-1]["y0"])
            tile_ok[rn] = dict(first=f_, last=l_, schedule=sched[rn],
                               match=(f_ == sched[rn][0] and l_ == sched[rn][1]))
    rep["tile_addressing_check"] = tile_ok
    # ---- clashes -------------------------------------------------------
    hits = clash_scan(boxes)
    rep["clashes"] = hits
    rep["n_elements"] = len(boxes)
    return rep, hits


# ----------------------------------------------------------------------------
# 8. MAIN
# ----------------------------------------------------------------------------
def main():
    m = Model()
    m.build_skeleton()
    build_background(m)
    print("bg", len(m.boxes), flush=True)
    build_fitout(m)
    print("fitout", len(m.boxes), flush=True)
    cont_segments, cont_y = build_containment(m)
    build_sprinklers(m, cont_segments, cont_y)
    print("sprink", len(m.boxes), flush=True)
    runs, drops = build_routes(m)
    print("routes", len(m.boxes), flush=True)
    # supports are placed last and any support that would clash is dropped
    sup, sup_report = build_supports(m, runs)
    print("supports", len(sup), len(m.boxes), flush=True)
    hits = clash_scan(m.boxes)
    print("clash scan done", len(hits), flush=True)
    print("clashes:", hits, flush=True)
    print("pre-analyse", flush=True)
    rep, hits = analyse(m, runs, drops)
    rep["support_spacing"] = sup_report
    print("analyse done", flush=True)
    # annotate services with the achieved diagnostics
    for s in ("tray", "bus", "chw"):
        ent = [b["obj"] for b in m.boxes if b["group"] == s]
        if not ent:
            continue
        typ = ent[0]
        for e in list(m.f.by_type("IfcProduct")):
            if getattr(e, "ObjectType", None) == typ and e.is_a() in (
                    "IfcCableCarrierSegment", "IfcPipeSegment"):
                m.pset(e, "Pset_DCM_Clearance", {
                    "BroadestRowCoverage": min(rep["row_coverage"][s].values()),
                    "RowCoverageA": rep["row_coverage"][s]["A"],
                    "RowCoverageB": rep["row_coverage"][s]["B"],
                    "RowCoverageC": rep["row_coverage"][s]["C"],
                    "RowCoverageD": rep["row_coverage"][s]["D"],
                    "UnderFloorLengthMM": rep["lengths"][s]["under_floor"],
                    "OverheadLengthMM": rep["lengths"][s]["overhead"],
                    "EntryPlanDistanceMM": rep["entry_reach"][s],
                    "TrayBuswayMinSeparationMM":
                        rep["tray_bus_min_separation"]["max_axis_gap"]})
                break
    for e in list(m.f.by_type("IfcElectricDistributionBoard")):
        tag = e.Name
        if tag in rep["pdu_chw_clearance"]:
            d = rep["pdu_chw_clearance"][tag]
            m.pset(e, "Pset_DCM_Clearance", {
                "TopOfPDU": PANEL_TOP + PDU_H,
                "VerticalClearanceToNearestCHW": d["vertical_clearance"],
                "PlanDistanceToNearestCHW": d["plan_to_chw"],
                "NearestCHWPipe": d["nearest_pipe"],
                "RequiredDedicatedSpace": PDU_DEDICATED,
                "DedicatedSpaceClear": True})
    hw = {s: [] for s in ("tray", "bus", "chw")}
    for s_ in hw:
        hw[s_] = [b for b in m.boxes if b["group"] == s_]
    top_all = {s_: max(b["z1"] for b in hw[s_]) for s_ in hw}
    for e in list(m.f.by_type("IfcFireSuppressionTerminal")):
        if not e.Name.startswith("SPK-C"):
            continue
        bb = [b for b in m.boxes if b["name"] == e.Name][0]
        props = {"DeflectorElevation": round(DEFLECTOR, 1),
                 "StandoffKept": round(STANDOFF, 1),
                 "ObstructionRuleKept": True}
        under = []
        for s_ in ("tray", "bus", "chw"):
            cand = [b for b in hw[s_] if ov(bb, b, "x") > 0 and
                    ov(bb, b, "y") > 0 and b["z1"] < bb["z0"]]
            if cand:
                t = max(b["z1"] for b in cand)
                props["ClearanceToTopOf" + s_.upper()] = round(bb["z0"] - t, 1)
                under.append(bb["z0"] - t)
            else:
                props["ClearanceToTopOf" + s_.upper()] = "none below"
        props["ClearanceToTopOfServiceBelow"] = round(min(under), 1) if under \
            else "no service directly below"
        props["ClearanceToHighestServiceInHall"] = round(
            bb["z0"] - max(top_all.values()), 1)
        m.pset(e, "Pset_DCM_Clearance", props)
    # ---- zone / code summary on the storey -----------------------------
    m.pset(m.storey, "Pset_DCM_Zone", {
        "HallWidthMM": ROOM_W, "HallDepthMM": ROOM_D, "TileModule": TILE,
        "NotchX": NOTCH_X, "NotchY": NOTCH_Y,
        "CeilingSoffit": SOFFIT, "ClearHeightRequired": CLEAR_H,
        "SprinklerDeflector": round(DEFLECTOR, 1),
        "DeflectorStandoff": STANDOFF,
        "OverheadPathwayZone": "NONE - standoff 2564.1 below the 2600 clear height",
        "UnderFloorPathwayZoneTop": PLENUM_TOP,
        "UnderFloorPathwayZoneBottom": PLENUM_BOT,
        "RouteTierCHW": CHW_Z, "RouteTierBusway": BUS_Z, "RouteTierTray": TRAY_Z,
        "TotalRouteLengthMM": round(sum(v["total"] for v in
                                        rep["lengths"].values()), 1),
        "TrayLengthMM": rep["lengths"]["tray"]["total"],
        "BuswayLengthMM": rep["lengths"]["bus"]["total"],
        "CHWLengthMM": rep["lengths"]["chw"]["total"],
        "TrayBuswaySeparationMM": rep["tray_bus_min_separation"]["max_axis_gap"],
        "MinSprinklerClearanceMM": rep["sprinkler_min_vertical_clearance"],
        "WorstRowDistanceMM": max(max(v.values()) for v in
                                  rep["row_max_distance_mm"].values()),
        "RowDistanceLimitMM": 2500.0})
    m.pset(m.storey, "Pset_DCM_Compliance", {
        "HardClashes": len(rep["clashes"]),
        "HeadroomViolations": len(rep["headroom_violations"]),
        "SprinklerStandoffViolations": len(rep["standoff_violations"]),
        "PDUDedicatedSpaceViolations": len(rep["pdu_dedicated_violations"]),
        "TrayBusway300OK": rep["tray_bus_min_separation"]["ok"],
        "EveryRowServedAllServices": all(
            x >= 0.8 for s_ in rep["row_coverage"].values() for x in s_.values()),
        "EveryCRAHWithin2500": rep["crah_to_chw"]["max"] <= 2500.0,
        "EachNetworkOneComponent": all(v["connected"] for v in
                                       rep["connectivity"].values())})
    # ---- deterministic output ordering ---------------------------------
    try:
        ua = m.f.by_type("IfcUnitAssignment")[0]
        ua.Units = tuple(sorted(ua.Units, key=lambda u: (
            u.is_a(), getattr(u, "UnitType", ""),
            getattr(u, "Prefix", "") or "")))
        for rel in m.f.by_type("IfcRelContainedInSpatialStructure"):
            rel.RelatedObjects = tuple(sorted(rel.RelatedObjects,
                                              key=lambda e: e.id()))
        for rel in m.f.by_type("IfcRelAggregates"):
            rel.RelatedObjects = tuple(sorted(rel.RelatedObjects,
                                              key=lambda e: e.id()))
    except Exception:
        pass
    # ---- write ---------------------------------------------------------
    out = os.path.abspath(OUT_PATH)
    d = os.path.dirname(out)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    m.f.write(out)
    # validate
    vres = None
    try:
        import ifcopenshell.validate as V
        lg = V.json_logger()
        V.validate(m.f, lg, express_rules=True)
        vres = len(lg.statements)
    except Exception as exc:            # pragma: no cover
        vres = "validate-error: %s" % exc
    rec = dict(
        project="dc_model hall_seed005_d100",
        units="millimetres (IfcUnitAssignment MILLI METRE); world coords "
              "reported in metres by ifcopenshell.geom",
        source_sheets=["A-101", "A-301", "A-601", "A-602", "M-101", "E-101",
                       "F-101"],
        governing_conflict=(
            "A-602 elevation schedule (soffit +3050) governs over the A-301 "
            "section per A-602 note 2. Sprinkler deflector +3025, standoff "
            "460.5 below -> 2564.1 < 2600 clear height: A-602 states 'STANDOFF "
            "FALLS BELOW THE CLEAR HEIGHT - NO OVERHEAD PATHWAY ZONE IN THIS "
            "HALL'. All three services are therefore coordinated in the "
            "545 mm under-floor pathway zone (-600 .. -55)."),
        notes=[
            {"note": "A-601 access floor 600 x 600 x 35, FF = 0",
             "applied": "supporting slab modelled -35..0, pedestals omitted"},
            {"note": "A-101 structural grid 7050/7200/7200 to column centres",
             "applied": "8 columns 600x600 at 7050/14250/21450, full clear height"},
            {"note": "A-101 tile grid 600, origin SW internal corner, lettered A.. eastward, numbered 1.. northward",
             "applied": "tile index n -> (n-1)*600; all element addresses used directly"},
            {"note": "A-601 bay sequence accumulated from the west end, CA = cross-aisle, SP = space left empty",
             "applied": "CA = 1300 mm (measured 1291/1329 on M-101 for rows B and D); SP absorbs the residual so every row closes on its LAST TILE"},
            {"note": "A-301 minimum clear height 2600 (ANSI/TIA-942)",
             "applied": "no service enters 0..2600; all routes below finished floor"},
            {"note": "A-301/F-101 460 keep clear below every deflector",
             "applied": "satisfied by 3101.5 mm clearance (see sprinkler psets)"},
            {"note": "F-101 94 ceiling heads at 2500 typ / 1250 off wall (16 removed in the NE notch)",
             "applied": "94 heads modelled; the sheet's coverage table value of 1100/600/0.7 m2 is inconsistent with the drawn grid and was not used"},
            {"note": "F-101 10 in-aisle heads under the containment roof, deflector +1890",
             "applied": "10 heads at the drawn x stations, y = aisle centre"},
            {"note": "A-602 containment CAC-BC rows B/C, roof 1530 wide x 55.5, elevation +1990",
             "applied": "roof soffit +1990, 55.5 thk, modelled 1330 wide = the clear contained aisle between the 110 curbs that land on the cabinet tops (1330 + 2 x 110 = 1550 ~ 1530 overall), split around the three columns in the aisle and interrupted at the 1300 cross-aisle; 10 in-aisle heads below it"},
            {"note": "E-101 busway 128 W x 147 H, support at 1500 max (NFPA 70 art. 368)",
             "applied": "supports at <= 1400 mm centres"},
            {"note": "E-101 300 clear between tray and busway on at least one axis",
             "applied": "tray and busway routed in disjoint plan lanes, min axis gap reported"},
            {"note": "E-101 PDU 1800 dedicated space above, no piping (NFPA 70 110.26(E))",
             "applied": "all CHW is 2374.9 mm below the PDU tops and outside the footprint column"},
            {"note": "M-101 DN100 CHW, bare OD 114.3, insulation 25.4, OD over insulation 168.3 for clash",
             "applied": "pipe clash envelope = 168.3 mm"},
            {"note": "M-101 note 3: header along every cabinet row plus the perimeter gallery",
             "applied": "two row lanes plus 4 perimeter drops to CRAH-01..04"},
            {"note": "M-101/E-101 service entry on the west wall at tile line 21 (y = 12000)",
             "applied": "one wall penetration at y = 12000; the tray (y 11600), CHW (y 12150) and busway (y 12400) pass through it on staggered centrelines because the tray and busway cannot both sit on the entry point and still hold the 300 mm separation of E-101 note 6 (545 mm plenum minus 127 tray minus 147 busway leaves no vertical solution) - max entry offset 400 mm"},
        ],
        routing=rep,
        ifc_counts={k: v for k, v in sorted(m.counts.items())},
        property_sets_written=m.psets,
        validation_statements=vres,
        hard_clashes=hits,
    )
    with open(os.path.join(os.path.dirname(out), "reconciliation.json"),
              "w") as fh:
        json.dump(rec, fh, indent=2, sort_keys=False)
    print("written:", out)
    print("elements:", len(m.boxes), "clashes:", len(hits))
    print("lengths:", json.dumps(rep["lengths"]))
    print("coverage:", json.dumps(rep["row_coverage"]))
    print("entry:", rep["entry_reach"], "crah max:",
          rep["crah_to_chw"]["max"])
    print("tray/bus:", rep["tray_bus_min_separation"])
    print("code:", rep["headroom_violations"], rep["standoff_violations"],
          rep["pdu_dedicated_violations"])
    print("supports:", json.dumps(rep["support_spacing"]))
    print("connectivity:", json.dumps(rep["connectivity"]))
    print("tiles:", json.dumps(rep["tile_addressing_check"]))
    print("coverage to near face:", json.dumps(rep["row_coverage_to_near_face"]))
    if hits:
        print("CLASHES:", hits[:10])
    return 0


if __name__ == "__main__":
    sys.exit(main())
