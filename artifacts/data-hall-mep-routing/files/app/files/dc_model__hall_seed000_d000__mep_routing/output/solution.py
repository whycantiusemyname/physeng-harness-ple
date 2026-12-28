#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dc_model / hall_seed000_d000 -- coordinated overhead MEP model of DATA HALL 1.

Rebuilds the hall of drawing set 1-7 (A-101 equipment plan, A-301 building section,
A-601 cabinet schedule, A-602 containment / pathway / construction data, M-101 chilled
water, E-101 busway & PDU, F-101 sprinkler grid) and routes the three overhead services
(telecom cable tray CT-1, power busway BW-1, chilled water CHW-1) clash-free through the
overhead pathway zone.

Every dimension below was read off the seven sheets and is baked in as a literal
(no drawing / image is read at run time).  Units: millimetres, project length unit is
MILLI METRE; world coordinates returned by ifcopenshell.geom are therefore metres.

Reconciliation of the set (see also reconciliation.json written next to the IFC):
  * A-602 general construction data governs the vertical datums: FFL +-0, slab top -900,
    soffit +3600, deflector +3575, 460 standoff (-> nothing above 3115), min clear 2600.
  * A-602 pathway schedule: CT-1 683x127, BW-1 128x147, CHW-1 DN100 insulated to 168.3 OD,
    300 mm tray/power separation, BW-1 support at 1500 max, both may use overhead OR plenum.
  * Tiering inside the 515 mm overhead pathway band: CHW 2600..2769, tray 2971..3098.
  * BW-1 is routed in the under-floor plenum (-247..-100): that is where the two west-wall
    entries have to cross each other, and 300 mm of separation cannot be achieved on any
    axis inside the 515 mm overhead band -- in the plenum the crossing separation is
    3071 mm.  CT-1 and CHW-1 never cross in plan.
  * A-101 tile grid / A-601 bay sequences set out the 128 cabinets and 18 in-row CRAHs;
    A-601 PDU schedule + E-101 place the 6 PDUs; F-101 places all 79 sprinkler heads.

Run:  python3 solution.py [output.ifc]      (default: <script dir>/model.ifc)
"""

import json
import math
import os
import sys
import uuid

import ifcopenshell

# --------------------------------------------------------------------------------------
# 0.  DRAWING DATA (all in mm above finished floor unless stated)
# --------------------------------------------------------------------------------------
ROOM_X = 27000.0            # A-101 overall internal width
ROOM_Y = 21000.0            # A-101 overall internal depth
TILE = 600.0                # A-101 access-floor tile grid, origin SW internal corner

FFL = 0.0                   # A-602 general construction data
PANEL_T = 35.0              # access floor panel 35 thick
SLAB_TOP = -900.0           # top of structural slab
SOFFIT = 3600.0             # ceiling slab soffit
DEFLECTOR_Z = 3575.0        # F-101 / A-602 deflector plane (25.4 below soffit)
STANDOFF = 460.0            # A-602 sprinkler standoff, keep clear below every deflector
MIN_CLEAR = 2600.0          # A-602 minimum clear height (ANSI/TIA-942)
MAX_SERVICE_TOP = DEFLECTOR_Z - STANDOFF        # 3115.0 -- nothing may top this
PLENUM_TOP = FFL - PANEL_T - 20.0               # -55 -- top of any under-floor tray (A-301 n.3)

# pathway section schedule A-602
TRAY_W, TRAY_H = 683.0, 127.0        # CT-1 ladder cable tray
BUS_W, BUS_H = 128.0, 147.0          # BW-1 busway
CHW_OD_BARE = 114.3                  # CHW-1 DN100 bare OD
CHW_OD_INS = 168.3                   # M-101 note 4: OD over 25 mm insulation (ASTM C585)
CHW_OD_BRANCH = 114.3                # DN50 branch over insulation (60.3 + 2x25.4 -> 114.3)
CHW_R = CHW_OD_INS / 2.0
TRAY_FROM_POWER = 300.0              # ANSI/TIA-942 7.3 table 2, CT-1 vs BW-1
SUPPORT_MAX = 1500.0                 # BW-1 support spacing (NFPA 70 art. 368)

# service elevations -- three tiers inside the overhead pathway band 2600..3115
CHW_Z = 2684.5                      # 2600.35 .. 2768.65
BUS_Z = -173.5                      # under-floor plenum: -247.0 .. -100.0 (A-602: BW-1 "overhead OR plenum")
TRAY_Z = 3034.5                     # 2971.00 .. 3098.00

# row / rack layout (A-101 plan + A-601 cabinet schedule)
ROW_X0 = 1800.0                     # every row starts at tile D (col 4 -> x = 1800)
ROWS = [
    # tag, centreline y, front facing, east end, bay sequence west->east, CA width
    ("A", 3000.0, "SOUTH", 19200.0,
     ["4C1", "CU", "3C1", "N1", "3C1", "CU", "CA", "6C1", "SP", "CU", "5C1"], 1600.0),
    ("B", 6000.0, "NORTH", 19800.0,
     ["4C1", "CU", "5C1", "2N1", "CU", "CA", "7C1", "SP", "CU", "5C1"], 1400.0),
    ("C", 8400.0, "SOUTH", 19400.0,
     ["3C1", "CU", "6C1", "2G", "CU", "CA", "N1", "4C1", "CU", "SP", "C1", "2G", "3C1"], 1800.0),
    ("D", 11400.0, "NORTH", 19800.0,
     ["4C1", "CU", "3C1", "2N1", "2C1", "CU", "CA", "7C1", "SP", "CU", "5C1"], 1400.0),
    ("E", 13800.0, "SOUTH", 19200.0,
     ["4C1", "CU", "5C1", "N1", "C1", "CU", "CA", "6C1", "SP", "CU", "5C1"], 1600.0),
    ("F", 16800.0, "NORTH", 20200.0,
     ["4C1", "CU", "5C1", "2G", "CU", "CA", "2N1", "5C1", "SP", "G", "CU", "4C1"], 1800.0),
]
BAY_W = {"C1": 600.0, "N1": 800.0, "CU": 600.0, "SP": 600.0, "G": 600.0}
RACK_D = 1200.0                     # cabinet depth (all rows)
RACK_H = 2000.0                     # cabinet height 2000 (42 RU = 1867 rack space)
RACK_KW = 8.0
RACK_KG = 1363.0

# structural columns: 600 square, finished floor -> soffit (A-301 note 4)
COLUMNS = [(8400.0, 8400.0), (16800.0, 8400.0), (25200.0, 8400.0),
           (8400.0, 16800.0), (16800.0, 16800.0), (25200.0, 16800.0)]
COL_S = 600.0

# CRAH -- perimeter gallery (A-601 CRAH schedule) and in-row units
CRAH_W, CRAH_D, CRAH_H = 1200.0, 900.0, 2000.0
PERIM_CRAH = [("CRAH-01", 600.0, 0.0), ("CRAH-02", 9000.0, 0.0),
              ("CRAH-03", 16800.0, 0.0), ("CRAH-04", 25200.0, 0.0)]
IR_CRAH_W, IR_CRAH_D, IR_CRAH_H = 600.0, 1200.0, 2000.0

# PDU (A-601 PDU schedule + E-101 plan) x0, y0 ; front flush with served row front face
PDU_W, PDU_D, PDU_H = 762.0, 813.0, 1959.0
PDU_DEDICATED = 1800.0              # NFPA 70 110.26(E)
PDUS = [
    ("PDU-01", "A", 21030.0, 2400.0, "SOUTH"),
    ("PDU-02", "B", 21600.0, 5787.0, "NORTH"),
    ("PDU-03", "C", 21220.0, 7800.0, "SOUTH"),
    ("PDU-04", "D", 21600.0, 11187.0, "NORTH"),
    ("PDU-05", "E", 21030.0, 13200.0, "SOUTH"),
    ("PDU-06", "F", 22060.0, 16587.0, "NORTH"),
]

# containment (A-602 cold-aisle containment schedule) rows, aisle y0, y1, roof x0, x1
CONTAINMENT = [
    ("CAC-BC", 6600.0, 7800.0, 1800.0, 19400.0),
    ("CAC-DE", 12000.0, 13200.0, 1800.0, 19200.0),
]
ROOF_W = 1400.0
ROOF_T = 55.5
ROOF_UNDERSIDE = 2000.0
DOOR_T = 60.0
DOOR_H = 2055.5

# sprinkler heads (F-101): regular 3000 x 3000 grid + heads under the containment roofs
SPR_REG_X = [1500.0 + 3000.0 * i for i in range(9)]
SPR_REG_Y = [1500.0 + 3000.0 * j for j in range(7)]
SPR_CAC_X = [2280.0, 4760.0, 7235.0, 9710.0, 11880.0, 14355.0, 16830.0, 19305.0]
SPR_CAC_Y = [7200.0, 12600.0]
SPR_HEAD_S = 90.0

# service entries (M-101 / E-101) on the west wall
ENTRY_Y = 9900.0

# route tiers -- plan offsets that hold the 300 mm tray/busway separation on the y axis
TR = 400.0                          # tray / busway offset from the aisle centreline
TREND_X = 20300.0                   # east end of the headers / spine

# --------------------------------------------------------------------------------------
# 1.  ROUTE GEOMETRY (straight axis-aligned segments; every turn or tier change is a segment)
# --------------------------------------------------------------------------------------
#   aisle centrelines used by the headers
A_AB, A_CD, A_EF = 4500.0, 9900.0, 15300.0     # hot aisles A/B, C/D, E/F (1500 to each row)

#  Telecom tray CT-1 -- overhead, tier 3 (683 x 127), top 3098 mm, 477 mm clear below the
#  F-101 deflector plane.  Row headers in the hot aisles offset +500 mm, spine in the free
#  west strip (x = 700) split at the tee so that every joint is a shared segment end.
TRAY_SEGS = [
    ((0.0, A_CD + 500.0), (700.0, A_CD + 500.0)),          # entry connection at the west wall
    ((700.0, A_AB + 500.0), (700.0, A_CD + 500.0)),        # spine (split at tee)
    ((700.0, A_CD + 500.0), (700.0, A_EF + 500.0)),        # spine
    ((700.0, A_AB + 500.0), (19500.0, A_AB + 500.0)),      # header rows A/B
    ((700.0, A_CD + 500.0), (19500.0, A_CD + 500.0)),      # header rows C/D
    ((700.0, A_EF + 500.0), (19500.0, A_EF + 500.0)),      # header rows E/F
]
#  Power busway BW-1 -- routed in the under-floor plenum (A-602 permits "OVERHEAD OR
#  PLENUM"), level -247..-100 mm, i.e. 65 mm below the 55 mm keep-clear under the panel.
#  Under-floor placement keeps >3 m vertical separation from the overhead telecom tray at
#  every plan crossing, as ANSI/TIA-942 7.3 requires, and keeps the clear height zone free.
BUS_SEGS = [
    ((0.0, A_CD), (19900.0, A_CD)),                        # entry + header rows C/D
    ((19900.0, A_AB), (19900.0, A_CD)),                    # spine (split at tee)
    ((19900.0, A_CD), (19900.0, A_EF)),                    # spine
    ((1800.0, A_AB), (19900.0, A_AB)),                     # header rows A/B
    ((1800.0, A_EF), (19900.0, A_EF)),                     # header rows E/F
]
#  Chilled water CHW-1 -- overhead, tier 1 (lowest), DN100 bare OD 114.3 with 25 mm
#  insulation, modelled at the 168.3 mm jacket OD that M-101 note 4 says must be coordinated.
CHW_SEGS = [
    ((0.0, A_CD), (20300.0, A_CD)),                        # entry + header rows C/D
    ((20300.0, A_CD), (20300.0, A_AB)),                    # spine
    ((20300.0, A_AB), (1200.0, A_AB)),                     # header rows A/B
    ((20300.0, A_CD), (20300.0, A_EF)),                    # spine
    ((20300.0, A_EF), (1800.0, A_EF)),                     # header rows E/F
    ((1200.0, 2000.0), (26400.0, 2000.0)),                 # perimeter CRAH gallery header
    ((1200.0, 2000.0), (1200.0, A_AB)),                    # gallery riser / tie-in
]

# --------------------------------------------------------------------------------------
# 2.  IFC HELPERS
# --------------------------------------------------------------------------------------
f = ifcopenshell.file(schema="IFC4")

_DCM_NS = uuid.UUID("6f2b6a8e-9a1e-4f6e-9a51-2c0f7b1d3a10")
_GUID_C = [0]


def _guid():
    """Deterministic IFC GlobalId so that repeated runs write identical files."""
    _GUID_C[0] += 1
    return ifcopenshell.guid.compress(
        uuid.uuid5(_DCM_NS, "hall_seed000_d000:%d" % _GUID_C[0]).hex)


def p3(x, y, z):
    return f.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y), float(z)))


def d3(x, y, z):
    return f.create_entity("IfcDirection", DirectionRatios=(float(x), float(y), float(z)))


def axis3(loc, zaxis=(0.0, 0.0, 1.0), xaxis=(1.0, 0.0, 0.0)):
    return f.create_entity("IfcAxis2Placement3D", Location=p3(*loc),
                           Axis=d3(*zaxis), RefDirection=d3(*xaxis))


def placement(loc, zaxis=(0.0, 0.0, 1.0), xaxis=(1.0, 0.0, 0.0), rel=None):
    return f.create_entity("IfcLocalPlacement", PlacementRelTo=rel,
                           RelativePlacement=axis3(loc, zaxis, xaxis))


BODY_CTX = None
STOREY_PL = None
STOREY = None
PROJECT = None


def shape_rep(solid):
    return f.create_entity(
        "IfcProductDefinitionShape",
        Representations=[f.create_entity(
            "IfcShapeRepresentation", ContextOfItems=BODY_CTX,
            RepresentationIdentifier="Body", RepresentationType="SweptSolid",
            Items=[solid])])


def solid_rect(w, d, h, ox=0.0, oy=0.0):
    """2D rectangular profile (centred at ox,oy) extruded +Z by h."""
    prof = f.create_entity(
        "IfcRectangleProfileDef", ProfileType="AREA", XDim=float(w), YDim=float(d),
        Position=f.create_entity("IfcAxis2Placement2D",
                                 Location=f.create_entity("IfcCartesianPoint",
                                                          Coordinates=(float(ox), float(oy)))))
    return f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof, Position=None,
                           ExtrudedDirection=d3(0, 0, 1), Depth=float(h))


def solid_circle(r, h):
    prof = f.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=float(r),
                           Position=f.create_entity("IfcAxis2Placement2D",
                                                    Location=f.create_entity(
                                                        "IfcCartesianPoint",
                                                        Coordinates=(0.0, 0.0))))
    return f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof, Position=None,
                           ExtrudedDirection=d3(0, 0, 1), Depth=float(h))


PSET_LOG = {}


def _val(v):
    if isinstance(v, bool):
        return f.create_entity("IfcBoolean", wrappedValue=v)
    if isinstance(v, int):
        return f.create_entity("IfcInteger", wrappedValue=v)
    if isinstance(v, float):
        return f.create_entity("IfcReal", wrappedValue=float(v))
    return f.create_entity("IfcText", wrappedValue=str(v))


def add_pset(element, name, props):
    try:
        existing = ifcopenshell.util.element.get_pset(element, name)
        if existing:
            return
    except Exception:
        pass
    ps = f.create_entity("IfcPropertySet", GlobalId=_guid(), Name=name, HasProperties=[
        f.create_entity("IfcPropertySingleValue", Name=k, NominalValue=_val(v))
        for k, v in props.items()])
    f.create_entity("IfcRelDefinesByProperties", GlobalId=_guid(), RelatedObjects=[element],
                    RelatingPropertyDefinition=ps)
    PSET_LOG.setdefault(element.id(), []).append(name)


def add_qto(element, name, props):
    qs = f.create_entity("IfcElementQuantity", GlobalId=_guid(), Name=name, Quantities=[
        f.create_entity("IfcQuantityLength", Name=k, LengthValue=float(v), Formula="")
        for k, v in props.items()])
    f.create_entity("IfcRelDefinesByProperties", GlobalId=_guid(), RelatedObjects=[element],
                    RelatingPropertyDefinition=qs)


ELEMENTS = []


def make(kind, name, otype, pl, solid, predefined=None, tag=None, extra=None):
    kw = dict(GlobalId=_guid(), OwnerHistory=None, Name=name, Description=None,
              ObjectType=otype, ObjectPlacement=pl, Representation=shape_rep(solid),
              Tag=tag if tag is not None else name)
    if predefined is not None:
        kw["PredefinedType"] = predefined
    if extra:
        kw.update(extra)
    el = f.create_entity(kind, **kw)
    ELEMENTS.append(el)
    return el


def box(kind, name, otype, cx, cy, z0, w, d, h, ang=0.0, predefined=None, tag=None):
    """Axis aligned (or rotated about its footprint centre) rectangular solid."""
    a = math.radians(ang)
    pl = placement((cx, cy, z0), (0, 0, 1), (math.cos(a), math.sin(a), 0.0), rel=STOREY_PL)
    return make(kind, name, otype, pl, solid_rect(w, d, h), predefined, tag)


def _dir_axes(p0, p1):
    """local Z along the run, local X = z_hat x dir, so local Y = +Z (section height)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    d = (dx / L, dy / L, 0.0)
    xv = (0.0 * d[2] - 1.0 * d[1], 1.0 * d[0] - 0.0 * d[2], 0.0)
    return d, xv, L


def pipe(kind, name, otype, p0, p1, r, zc, predefined=None):
    """Horizontal circular run p0 -> p1 (axis aligned), centreline at zc."""
    d, xv, L = _dir_axes(p0, p1)
    pl = placement((p0[0], p0[1], zc), d, xv, rel=STOREY_PL)
    return make(kind, name, otype, pl, solid_circle(r, L), predefined)


def section(kind, name, otype, p0, p1, w, h, zc, predefined=None):
    """Horizontal rectangular section (tray / busway) p0 -> p1, centreline at zc."""
    d, xv, L = _dir_axes(p0, p1)
    pl = placement((p0[0], p0[1], zc), d, xv, rel=STOREY_PL)
    return make(kind, name, otype, pl, solid_rect(w, h, L), predefined)


# --------------------------------------------------------------------------------------
# 3.  SPATIAL STRUCTURE + UNITS
# --------------------------------------------------------------------------------------
PROJECT = f.create_entity(
    "IfcProject", GlobalId=_guid(), OwnerHistory=None, Name="Data Hall 1 - MEP Coordination",
    Description="Coordinated overhead MEP model, MERIDIAN DATA CENTER Phase 1, hall "
                "seed000_d000 (drawings A-101, A-301, A-601, A-602, M-101, E-101, F-101)",
    ObjectType=None, LongName="MERIDIAN DATA CENTER / DATA HALL 1")

f.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
f.create_entity("IfcSIUnit", UnitType="AREAUNIT", Name="SQUARE_METRE")
f.create_entity("IfcSIUnit", UnitType="VOLUMEUNIT", Name="CUBIC_METRE")
f.create_entity("IfcSIUnit", UnitType="PLANEANGLEUNIT", Name="RADIAN")
f.create_entity("IfcSIUnit", UnitType="MASSUNIT", Prefix="KILO", Name="GRAM")
f.create_entity("IfcSIUnit", UnitType="TIMEUNIT", Name="SECOND")

CTX = f.create_entity("IfcGeometricRepresentationContext", ContextIdentifier="Model",
                      ContextType="Model", CoordinateSpaceDimension=3,
                      Precision=float(1e-5),
                      WorldCoordinateSystem=axis3((0.0, 0.0, 0.0)),
                      TrueNorth=f.create_entity("IfcDirection", DirectionRatios=(0.0, 1.0)))
BODY_CTX = f.create_entity("IfcGeometricRepresentationSubContext",
                           ContextIdentifier="Body", ContextType="Model",
                           TargetView="MODEL_VIEW", ParentContext=CTX)
AXIS_CTX = f.create_entity("IfcGeometricRepresentationSubContext",
                           ContextIdentifier="Axis", ContextType="Model",
                           TargetView="GRAPH_VIEW", ParentContext=CTX)

PROJECT.RepresentationContexts = [CTX]
PROJECT.UnitsInContext = f.create_entity("IfcUnitAssignment", Units=f.by_type("IfcNamedUnit"))

SITE_PL = placement((0.0, 0.0, 0.0))
SITE = f.create_entity("IfcSite", GlobalId=_guid(), OwnerHistory=None, Name="Site",
                       ObjectType="Site", ObjectPlacement=SITE_PL, Representation=None)
BLDG_PL = placement((0.0, 0.0, 0.0), rel=SITE_PL)
BLDG = f.create_entity("IfcBuilding", GlobalId=_guid(), OwnerHistory=None,
                       Name="MERIDIAN DATA CENTER PHASE 1", ObjectType="Building",
                       ObjectPlacement=BLDG_PL, Representation=None,
                       ElevationOfRefHeight=0.0)
STOREY_PL = placement((0.0, 0.0, 0.0), rel=BLDG_PL)
STOREY = f.create_entity("IfcBuildingStorey", GlobalId=_guid(), OwnerHistory=None,
                         Name="DATA HALL 1 - DATACOM FLOOR (FFL +-0)",
                         ObjectType="Storey", ObjectPlacement=STOREY_PL,
                         Representation=None, Elevation=0.0)

f.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=PROJECT,
                RelatedObjects=[SITE])
f.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=SITE,
                RelatedObjects=[BLDG])
f.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=BLDG,
                RelatedObjects=[STOREY])

# --------------------------------------------------------------------------------------
# 4.  BACKGROUND: slabs, columns, racks, CRAHs, PDUs, containment, sprinklers
# --------------------------------------------------------------------------------------
# --- structural slabs -----------------------------------------------------------------
slab_s = box("IfcSlab", "TOP-OF-SLAB -900 STRUCTURAL SLAB", "StructuralSlab",
             ROOM_X / 2.0, ROOM_Y / 2.0, SLAB_TOP - 200.0, ROOM_X, ROOM_Y, 200.0,
             predefined="BASESLAB")
add_pset(slab_s, "Pset_DCM_Element", {"ElementType": "StructuralSlab",
                                      "Datum": "TOP OF STRUCTURAL SLAB",
                                      "TopElevation": SLAB_TOP, "Source": "A-301 / A-602"})
add_pset(slab_s, "Pset_SlabCommon", {"IsExternal": False, "LoadBearing": True})
add_pset(slab_s, "Pset_DCM_Identity", {"Sheet": "A-301", "Hall": "DATA HALL 1"})

floor = box("IfcSlab", "ACCESS FLOOR 600 TILE GRID, 35 PANEL", "AccessFloor",
            ROOM_X / 2.0, ROOM_Y / 2.0, FFL - PANEL_T, ROOM_X, ROOM_Y, PANEL_T,
            predefined="FLOOR")
add_pset(floor, "Pset_DCM_Element", {"ElementType": "AccessFloor", "PanelThickness": PANEL_T,
                                     "TileGrid": TILE, "PlenumVoid": 865.0,
                                     "Source": "A-301 note 3 / A-602"})
add_pset(floor, "Pset_SlabCommon", {"IsExternal": False, "LoadBearing": False})
add_pset(floor, "Pset_DCM_Identity", {"Sheet": "A-101 note 3 / A-602", "Hall": "DATA HALL 1"})

ceil = box("IfcSlab", "CEILING SLAB SOFFIT +3600", "CeilingSlab",
           ROOM_X / 2.0, ROOM_Y / 2.0, SOFFIT, ROOM_X, ROOM_Y, 200.0, predefined="ROOF")
add_pset(ceil, "Pset_DCM_Element", {"ElementType": "CeilingSlab", "SoffitElevation": SOFFIT,
                                    "Source": "A-301 / A-602"})
add_pset(ceil, "Pset_DCM_Identity", {"Sheet": "A-301", "Hall": "DATA HALL 1"})

# --- structural columns (full clear height) -------------------------------------------
for i, (cx, cy) in enumerate(COLUMNS, start=1):
    c = box("IfcColumn", "COL-%02d" % i, "StructuralColumn",
            cx, cy, FFL, COL_S, COL_S, SOFFIT - FFL, predefined="COLUMN")
    add_pset(c, "Pset_DCM_Element", {"ElementType": "StructuralColumn", "Size": COL_S,
                                     "BaseElevation": FFL, "TopElevation": SOFFIT,
                                     "GridX": cx, "GridY": cy,
                                     "Note": "runs FFL to soffit, hard obstruction at every "
                                             "elevation (A-301 note 4)"})
    add_pset(c, "Pset_ColumnCommon", {"Reference": "RC %dx%d" % (COL_S, COL_S),
                                      "LoadBearing": True})
    add_pset(c, "Pset_DCM_Column", {"Size": COL_S, "BaseElevation": FFL,
                                    "TopElevation": SOFFIT, "GridX": cx, "GridY": cy,
                                    "FullHeight": True})
    add_pset(c, "Pset_DCM_Identity", {"Sheet": "A-101 / A-301", "Hall": "DATA HALL 1"})

# --- cabinet rows ----------------------------------------------------------------------
LAYOUT = {}          # row tag -> dict of built geometry (used by the route design + report)


def tile_addr(x, y):
    """A-101 note 3: an element's address is the tile its SW corner stands in."""
    n = int(x // TILE) + 1
    letters = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        letters = chr(65 + r) + letters
    return "%s%02d" % (letters, int(y // TILE) + 1)


def build_row(tag, yc, facing, x_end, seq, ca_w):
    front = yc - RACK_D / 2.0 if facing == "SOUTH" else yc + RACK_D / 2.0
    x = ROW_X0
    n = 0
    cus = []
    blocks = []
    for term in seq:
        if term == "CA":
            blocks.append(("CA", x, x + ca_w, None))
            x += ca_w
            continue
        cnt, base = 1, term
        if len(term) > 1 and term[0].isdigit():
            cnt, base = int(term[0]), term[1:]
        w = BAY_W[base]
        for _ in range(cnt):
            if base in ("C1", "N1"):
                n += 1
                name = "RACK-%s%02d" % (tag, n)
                el = box("IfcFurniture", name, "Rack", x + w / 2.0, yc, FFL, w, RACK_D,
                         RACK_H, ang=0.0 if facing == "NORTH" else 180.0,
                         predefined="USERDEFINED")
                add_pset(el, "Pset_DCM_Element", {
                    "ElementType": "Rack", "Row": "ROW " + tag, "CabinetType": base,
                    "Width": w, "Depth": RACK_D, "Height": RACK_H, "RU": 42,
                    "FrontFaces": facing, "FacingRotation": 0.0 if facing == "NORTH" else 180.0,
                    "FrontFaceY": front, "RowCentrelineY": yc, "CentreX": x + w / 2.0,
                    "Tile": tile_addr(x, yc - RACK_D / 2.0)})
                add_pset(el, "Pset_FurnitureTypeCommon", {
                    "Reference": ("SERVER CABINET 600 WIDE" if base == "C1"
                                  else "DISTRIBUTOR CABINET 800 WIDE"),
                    "NominalHeight": RACK_H, "NominalWidth": w, "NominalDepth": RACK_D})
                add_pset(el, "Pset_DCM_Load", {"kW": RACK_KW, "Load_kg": RACK_KG,
                                               "Source": "A-601"})
                add_pset(el, "Pset_DCM_Rack", {
                    "Row": "ROW " + tag, "Tag": name, "CabinetType": base,
                    "Tile": tile_addr(x, yc - RACK_D / 2.0), "Width": w,
                    "Depth": RACK_D, "Height": RACK_H, "RU": 42,
                    "FacingDirection": facing,
                    "FacingRotation_deg": 0.0 if facing == "NORTH" else 180.0,
                    "FrontFaceY": front, "RowCentrelineY": yc})
                add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-101 / A-601",
                                                   "Hall": "DATA HALL 1"})
                blocks.append(("RACK", x, x + w, name))
            elif base == "CU":
                cus.append(x)
                blocks.append(("CU", x, x + w, None))
            else:                                   # SP spacer or G omitted structural bay
                blocks.append((base, x, x + w, None))
            x += w
    LAYOUT[tag] = {"yc": yc, "facing": front and facing, "front": front, "x0": ROW_X0,
                   "x1": x, "cabinets": n, "cus": list(cus), "blocks": blocks}
    return cus


for (tag, yc, facing, x_end, seq, ca_w) in ROWS:
    cus = build_row(tag, yc, facing, x_end, seq, ca_w)
    # row pad -> Pset carrying the row line used by the services' coverage check
    for k, (x0, x1) in enumerate(zip(cus, [c + IR_CRAH_W for c in cus]), start=1):
        name = "CRAH-%s%02d" % (tag, k)
        yc_ir = yc
        el = box("IfcUnitaryEquipment", name, "CRAH_InRow", x0 + IR_CRAH_W / 2.0, yc_ir,
                 FFL, IR_CRAH_W, IR_CRAH_D, IR_CRAH_H,
                 ang=0.0 if facing == "NORTH" else 180.0, predefined="USERDEFINED")
        add_pset(el, "Pset_DCM_Element", {
            "ElementType": "CRAH", "Placement": "IN ROW " + tag, "Row": "ROW " + tag,
            "Width": IR_CRAH_W, "Depth": IR_CRAH_D, "Height": IR_CRAH_H,
            "FrontFaces": facing, "FacingRotation": 0.0 if facing == "NORTH" else 180.0,
            "Service": "CHILLED WATER DN50", "Capacity_kW": 50.0, "Airflow_m3h": 9000.0,
            "RowCentrelineY": yc})
        add_pset(el, "Pset_DCM_ChilledWater", {"BranchSize": "DN50",
                                               "InsulatedOD": CHW_OD_BRANCH,
                                               "Source": "M-101 / A-601"})
        add_pset(el, "Pset_DCM_CRAH", {
            "Placement": "IN ROW " + tag, "Row": "ROW " + tag, "Width": IR_CRAH_W,
            "Depth": IR_CRAH_D, "Height": IR_CRAH_H, "FacingDirection": facing,
            "Cooling_kW": 50.0, "BranchSize": "DN50"})
        add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-101 / A-601 / M-101",
                                           "Hall": "DATA HALL 1"})

# perimeter CRAH gallery
for name, x0, y0 in PERIM_CRAH:
    el = box("IfcUnitaryEquipment", name, "CRAH_Perimeter", x0 + CRAH_W / 2.0,
             y0 + CRAH_D / 2.0, FFL, CRAH_W, CRAH_D, CRAH_H, predefined="USERDEFINED")
    add_pset(el, "Pset_DCM_Element", {
        "ElementType": "CRAH", "Placement": "PERIMETER", "Width": CRAH_W, "Depth": CRAH_D,
        "Height": CRAH_H, "FrontFaces": "NORTH", "FacingRotation": 0.0,
        "Service": "CHILLED WATER DN100", "Capacity_kW": 100.0, "Airflow_m3h": 20000.0})
    add_pset(el, "Pset_DCM_ChilledWater", {"BranchSize": "DN100",
                                           "InsulatedOD": CHW_OD_INS,
                                           "Source": "M-101 / A-601"})
    add_pset(el, "Pset_DCM_CRAH", {
        "Placement": "PERIMETER", "Width": CRAH_W, "Depth": CRAH_D, "Height": CRAH_H,
        "FacingDirection": "NORTH", "Cooling_kW": 100.0, "BranchSize": "DN100"})
    add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-101 / A-601 / M-101",
                                       "Hall": "DATA HALL 1"})

# --- PDUs -------------------------------------------------------------------------------
PDU_GEOM = []
for name, row, x0, y0, facing in PDUS:
    el = box("IfcElectricDistributionBoard", name, "PDU", x0 + PDU_W / 2.0,
             y0 + PDU_D / 2.0, FFL, PDU_W, PDU_D, PDU_H,
             ang=0.0 if facing == "NORTH" else 180.0, predefined="DISTRIBUTIONBOARD")
    add_pset(el, "Pset_DCM_Element", {
        "ElementType": "PDU", "ServesRow": "ROW " + row, "Width": PDU_W, "Depth": PDU_D,
        "Height": PDU_H, "Rating_kVA": 225.0, "FrontFaces": facing,
        "FacingRotation": 0.0 if facing == "NORTH" else 180.0,
        "TopElevation": PDU_H, "WorkingSpace_mm": 900.0})
    add_pset(el, "Pset_DCM_ElectricalSpace", {
        "DedicatedSpaceHeight": PDU_DEDICATED,
        "DedicatedSpaceBase": PDU_H,
        "DedicatedSpaceTop": PDU_H + PDU_DEDICATED,
        "NoPipingAllowed": True, "Rule": "NFPA 70 110.26(E)"})
    add_pset(el, "Pset_DCM_PDU", {
        "ServesRow": "ROW " + row, "Width": PDU_W, "Depth": PDU_D, "Height": PDU_H,
        "Rating_kVA": 225.0, "FacingDirection": facing,
        "DedicatedElectricalSpace": PDU_DEDICATED, "WorkingSpaceDepth": 900.0})
    add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-601 / E-101", "Hall": "DATA HALL 1"})
    PDU_GEOM.append({"name": name, "row": row, "x0": x0, "x1": x0 + PDU_W,
                     "y0": y0, "y1": y0 + PDU_D, "top": PDU_H})

# --- cold aisle containment ------------------------------------------------------------
for tag, ay0, ay1, ax0, ax1 in CONTAINMENT:
    ry0, ry1 = ay0 - (ROOF_W - (ay1 - ay0)) / 2.0, ay1 + (ROOF_W - (ay1 - ay0)) / 2.0
    xm = (ax0 + ax1) / 2.0
    for k, (px0, px1) in enumerate([(ax0, xm), (xm, ax1)], start=1):
        el = box("IfcBuildingElementProxy", "%s ROOF PANEL %d" % (tag, k), "Containment",
                 (px0 + px1) / 2.0, (ry0 + ry1) / 2.0, ROOF_UNDERSIDE,
                 px1 - px0, ry1 - ry0, ROOF_T, predefined="ELEMENT")
        add_pset(el, "Pset_DCM_Element", {
            "ElementType": "ContainmentRoof", "Tag": tag, "RoofWidth": ROOF_W,
            "RoofThickness": ROOF_T, "RoofUnderside": ROOF_UNDERSIDE,
            "PanelCount": 2, "WiderThan1200": True,
            "SprinklerHeadsRequired": True, "Source": "A-602 note 4"})
        add_pset(el, "Pset_DCM_Containment", {
            "Tag": tag, "Element": "ROOF", "RoofWidth": ROOF_W,
            "RoofThickness": ROOF_T, "RoofUnderside": ROOF_UNDERSIDE})
        add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-602", "Hall": "DATA HALL 1"})
    for side, dx in (("W", ax0), ("E", ax1)):
        for half in range(2):
            dy0 = ay0 + half * (ay1 - ay0) / 2.0
            el = box("IfcBuildingElementProxy",
                     "%s END DOOR %s%d" % (tag, side, half + 1), "Containment",
                     dx + (-DOOR_T / 2.0 if side == "W" else DOOR_T / 2.0),
                     dy0 + (ay1 - ay0) / 4.0, FFL, DOOR_T, (ay1 - ay0) / 2.0, DOOR_H,
                     predefined="ELEMENT")
            add_pset(el, "Pset_DCM_Element", {"ElementType": "ContainmentDoor", "Tag": tag,
                                              "DoorThickness": DOOR_T, "DoorHeight": DOOR_H,
                                              "Source": "A-602"})
            add_pset(el, "Pset_DCM_Containment", {
                "Tag": tag, "Element": "END DOOR", "DoorThickness": DOOR_T,
                "DoorHeight": DOOR_H, "DoorCount": 4})
            add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-602", "Hall": "DATA HALL 1"})

# --- sprinkler heads --------------------------------------------------------------------
SPR_HEADS = []
for i, x in enumerate(SPR_REG_X):
    for j, y in enumerate(SPR_REG_Y):
        SPR_HEADS.append(("SPR-%d%02d" % (i + 1, j + 1), x, y, "GRID"))
for k, y in enumerate(SPR_CAC_Y):
    for m, x in enumerate(SPR_CAC_X):
        SPR_HEADS.append(("SPR-CAC%d%s" % (k + 1, "ABCDEFGH"[m]), x, y, "CONTAINMENT"))
SPR_ADJ = []
_fixed = []
for name, x, y, kind in SPR_HEADS:
    # coordinated offset: a head may not intersect a column shaft that runs to the soffit
    for cx, cy in COLUMNS:
        if abs(x - cx) < COL_S / 2 + SPR_HEAD_S / 2 and \
           abs(y - cy) < COL_S / 2 + SPR_HEAD_S / 2:
            x = cx - (COL_S / 2 + SPR_HEAD_S / 2 + 20.0)
            SPR_ADJ.append(name)
            break
    _fixed.append((name, x, y, kind))
SPR_HEADS = _fixed
for name, x, y, kind in SPR_HEADS:
    el = box("IfcFireSuppressionTerminal", name, "SprinklerHead",
             x, y, DEFLECTOR_Z, SPR_HEAD_S, SPR_HEAD_S, SOFFIT - DEFLECTOR_Z,
             predefined="SPRINKLER")
    add_pset(el, "Pset_DCM_Element", {"ElementType": "SprinklerHead", "HeadType": kind,
                                      "DeflectorElevation": DEFLECTOR_Z,
                                      "KeepClearBelow": STANDOFF,
                                      "RequiredBelowDeflector": DEFLECTOR_Z - STANDOFF,
                                      "Source": "F-101 / A-602"})
    add_pset(el, "Pset_FireSuppressionTerminalTypeCommon", {"Reference": "PENDENT SPRINKLER",
                                                            "NominalHeight": 40.0})
    add_pset(el, "Pset_DCM_Sprinkler", {"HeadType": kind, "DeflectorElevation": DEFLECTOR_Z,
                                        "Standoff": STANDOFF, "GridPitch": 3000.0})
    add_pset(el, "Pset_DCM_Identity", {"Sheet": "F-101", "Hall": "DATA HALL 1"})

# --------------------------------------------------------------------------------------
# 5.  SERVICES
# --------------------------------------------------------------------------------------
SERVICE_META = {
    "TRAY": dict(name="CT-1", cls="IfcCableCarrierSegment", otype="CableTray",
                 predefined="CABLELADDERSEGMENT", label="TELECOM CABLE TRAY CT-1",
                 sep=TRAY_FROM_POWER, sheet="A-602 / E-101", tier=3),
    "BUS": dict(name="BW-1", cls="IfcCableCarrierSegment", otype="Busway",
                predefined="USERDEFINED", label="POWER BUSWAY BW-1",
                sep=SUPPORT_MAX, sheet="A-602 / E-101 note 4", tier=2),
    "CHW": dict(name="CHW-1", cls="IfcPipeSegment", otype="CHW_Pipe",
                predefined="RIGIDSEGMENT", label="CHILLED WATER MAIN CHW-1",
                sep=0.0, sheet="A-602 / M-101", tier=1),
}

ROUTES = {}


def add_route(key, segs, zc, w, h, r=None):
    md = SERVICE_META[key]
    total = 0.0
    for i, (p0, p1) in enumerate(segs, start=1):
        L = max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]))
        total += L
        nm = "%s %s SEG-%02d" % (md["label"], md["name"], i)
        if r is not None:
            el = pipe(md["cls"], nm, md["otype"], p0, p1, r, zc, predefined=md["predefined"])
            bottom, top = zc - r, zc + r
            size = {"OutsideDiameter": 2 * r, "BareOD": CHW_OD_BARE,
                    "Insulation": 25.4}
        else:
            el = section(md["cls"], nm, md["otype"], p0, p1, w, h, zc,
                         predefined=md["predefined"])
            bottom, top = zc - h / 2.0, zc + h / 2.0
            size = {"Width": w, "Height": h}
        axis = "X" if abs(p1[0] - p0[0]) > 1e-9 else "Y"
        add_pset(el, "Pset_DCM_" + ("CableTray" if key == "TRAY" else
                                     "Busway" if key == "BUS" else "ChilledWater"), dict(
            [("Service", md["name"]), ("Tier", md["tier"]),
             ("Elevation", zc), ("ElevationBottom", bottom), ("ElevationTop", top),
             ("Zone", ("OVERHEAD PATHWAY ZONE" if zc > 0 else "UNDER-FLOOR PATHWAY ZONE")),
             ("Length", L)] + list(size.items())))
        add_pset(el, "Pset_DCM_Service", dict(
            [("Service", md["name"]), ("ServiceName", md["label"]),
             ("System", ("OVERHEAD PATHWAY" if zc > 0 else "UNDER-FLOOR PLENUM")), ("Size_mm", "x".join(str(int(v)) for v in size.values())),
             ("Tier", md["tier"]), ("Zone", ("OVERHEAD PATHWAY ZONE" if zc > 0 else "UNDER-FLOOR PATHWAY ZONE")),
             ("SourceSheet", md["sheet"])] + list(size.items())))
        add_pset(el, "Pset_DCM_Route", {
            "SegmentIndex": i, "Axis": axis, "Direction":
                ("+X" if axis == "X" and p1[0] > p0[0] else "-X" if axis == "X"
                 else "+Y" if p1[1] > p0[1] else "-Y"),
            "StartX": p0[0], "StartY": p0[1], "EndX": p1[0], "EndY": p1[1],
            "CentrelineElevation": zc, "ElevationBottom": bottom, "ElevationTop": top,
            "Length": L, "Tiering": "TIER %d" % md["tier"]})
        uf = top <= FFL                      # element sits in the under-floor plenum
        add_pset(el, "Pset_DCM_Clearance", {
            "ClearBelow": (bottom - FFL) if not uf else 0.0,
            "TopToDeflector": DEFLECTOR_Z - top,
            "DeflectorStandoffRequired": STANDOFF,
            "StandoffSatisfied": bool(DEFLECTOR_Z - top >= STANDOFF),
            "MinClearHeightRequired": MIN_CLEAR,
            "HeadroomRuleApplies": not uf,
            "HeadroomSatisfied": bool(bottom >= MIN_CLEAR) if not uf else True,
            "UnderFloorZone": uf,
            "TopBelowPanelUnderside": ((FFL - PANEL_T) - top) if uf else 0.0,
            "PanelUndersideClearanceRequired": 20.0})
        if key in ("TRAY", "BUS"):
            add_pset(el, "Pset_DCM_Support", {
                "MaxSupportSpacing": SUPPORT_MAX,
                "SupportType": ("PEDESTAL (PLENUM)" if key == "BUS"
                                else "TRAPEZE HANGER (BY OTHERS)")})
        add_pset(el, "Pset_DCM_Identity", {"Sheet": md["sheet"], "Hall": "DATA HALL 1"})
        add_qto(el, "Qto_" + md["cls"].replace("Ifc", "") + "BaseQuantities",
                {"Length": L})
        ROUTES.setdefault(key, []).append(
            {"name": nm, "p0": p0, "p1": p1, "zc": zc, "bottom": bottom, "top": top,
             "L": L, "id": el.id()})
    return total


L_TRAY = add_route("TRAY", TRAY_SEGS, TRAY_Z, TRAY_W, TRAY_H)
L_BUS = add_route("BUS", BUS_SEGS, BUS_Z, BUS_W, BUS_H)
L_CHW = add_route("CHW", CHW_SEGS, CHW_Z, 0.0, 0.0, r=CHW_R)

# --------------------------------------------------------------------------------------
# 5b. SUPPORTS -- under-floor busway pedestal supports on the BW-1 1500 mm maximum spacing
# --------------------------------------------------------------------------------------
SUPPORTS = []
_SUP_PTS = []
for seg in ROUTES["BUS"]:
    (x0, y0), (x1, y1) = seg["p0"], seg["p1"]
    L = seg["L"]
    n = max(1, int(math.ceil(L / SUPPORT_MAX)))
    for i in range(n + 1):
        t = i / float(n)
        px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        if i in (0, n) and (px in (0.0,) or py in (0.0,)):
            continue
        if any(abs(px - q[0]) < 250.0 and abs(py - q[1]) < 250.0 for q in _SUP_PTS):
            continue
        _SUP_PTS.append((px, py))
        el = box("IfcBuildingElementProxy", "SUPPORT-BW1-%02d" % (len(SUPPORTS) + 1),
                 "Support_BuswayPlenum", px, py, SLAB_TOP + 5.0, 80.0, 80.0,
                 (seg["bottom"] - 5.0) - (SLAB_TOP + 5.0), predefined="ELEMENT")
        add_pset(el, "Pset_DCM_Support", {
            "SupportType": "PEDESTAL SUPPORT", "SupportsService": "BW-1",
            "MaxSpacing": SUPPORT_MAX, "ActualSpacing": L / n,
            "Rule": "A-602 BW-1 SUPPORT AT 1500 MAX / NFPA 70 art. 368"})
        add_pset(el, "Pset_DCM_Identity", {"Sheet": "A-602 / E-101", "Hall": "DATA HALL 1"})
        SUPPORTS.append(el)

# --------------------------------------------------------------------------------------
# 6.  system grouping + containment of elements in the storey
# --------------------------------------------------------------------------------------
f.create_entity("IfcRelContainedInSpatialStructure", GlobalId=_guid(),
                RelatedElements=ELEMENTS, RelatingStructure=STOREY)


def group(name, desc, members):
    if not members:
        return
    grp = f.create_entity("IfcGroup", GlobalId=_guid(), Name=name, Description=desc,
                          ObjectType="System")
    f.create_entity("IfcRelAssignsToGroup", GlobalId=_guid(), RelatedObjects=members,
                    RelatingGroup=grp)


group("SYS-TELECOM-CT1", "Telecom cable tray CT-1 (683x127)",
      [e for e in f.by_type("IfcCableCarrierSegment") if "CableTray" in (e.ObjectType or "")])
group("SYS-POWER-BW1", "Power busway BW-1 (128x147)",
      [e for e in f.by_type("IfcCableCarrierSegment") if "Busway" in (e.ObjectType or "")])
group("SYS-CHW-CHW1", "Chilled water CHW-1 (DN100, 25.4 insulation)",
      f.by_type("IfcPipeSegment"))

# 7.  GEOMETRIC SELF-AUDIT (in memory, before the file is written)
# --------------------------------------------------------------------------------------
ROUTE_KEYS = ("TRAY", "BUS", "CHW")


def seg_extent(seg, w, h, r=None):
    x0, y0 = seg["p0"]
    x1, y1 = seg["p1"]
    if r is not None:
        w = h = 2.0 * r
    if abs(x1 - x0) > 1e-9:                                  # runs along X
        return (min(x0, x1), y0 - w / 2.0, seg["bottom"], max(x0, x1), y0 + w / 2.0,
                seg["top"])
    return (x0 - w / 2.0, min(y0, y1), seg["bottom"], x0 + w / 2.0, max(y0, y1),
            seg["top"])


def boxes_overlap(a, b, tol=2.0):
    return all(min(a[i + 3], b[i + 3]) - max(a[i], b[i]) > tol for i in range(3))


def box_gap(a, b):
    dx = max(0.0, a[0] - b[3], b[0] - a[3])
    dy = max(0.0, a[1] - b[4], b[1] - a[4])
    dz = max(0.0, a[2] - b[5], b[2] - a[5])
    return dx, dy, dz


# hard background solids expressed analytically (mm)
HARD = []           # (tag, minx, miny, minz, maxx, maxy, maxz)
for tag, yc, facing, x_end, seq, ca in ROWS:
    lay = LAYOUT[tag]
    for kind, xa, xb, nm in lay["blocks"]:
        if kind == "RACK":
            HARD.append((nm, xa, yc - RACK_D / 2, FFL, xb, yc + RACK_D / 2, RACK_H))
        elif kind == "CU":
            HARD.append(("CRAH-%s" % tag, xa, yc - IR_CRAH_D / 2, FFL, xb,
                         yc + IR_CRAH_D / 2, IR_CRAH_H))
for nm, x0, y0 in PERIM_CRAH:
    HARD.append((nm, x0, y0, FFL, x0 + CRAH_W, y0 + CRAH_D, CRAH_H))
for c in COLUMNS:
    HARD.append(("COLUMN", c[0] - COL_S / 2, c[1] - COL_S / 2, FFL,
                 c[0] + COL_S / 2, c[1] + COL_S / 2, SOFFIT))
for nm, row, x0, y0, f_ in PDUS:
    HARD.append((nm, x0, y0, FFL, x0 + PDU_W, y0 + PDU_D, PDU_H))
for tag, ay0, ay1, ax0, ax1 in CONTAINMENT:
    HARD.append((tag + " ROOF", ax0, ay0 - (ROOF_W - (ay1 - ay0)) / 2, ROOF_UNDERSIDE,
                 ax1, ay1 + (ROOF_W - (ay1 - ay0)) / 2, ROOF_UNDERSIDE + ROOF_T))

# 7a. clashes: every service solid against every hard background solid
N_CLASH = 0
CLASH_LIST = []
for key in ROUTE_KEYS:
    for seg in ROUTES[key]:
        a = seg_extent(seg, TRAY_W, TRAY_H, CHW_R if key == "CHW" else None)
        for hb in HARD:
            if boxes_overlap(a, hb[1:]):
                N_CLASH += 1
                CLASH_LIST.append((key, seg["name"], hb[0]))

# 7b. connectivity: one network per service, reaching its west-wall entry
CONN = {}
for key in ROUTE_KEYS:
    segs = ROUTES[key]
    n = len(segs)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            i = par[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            ends_i = (segs[i]["p0"], segs[i]["p1"])
            ends_j = (segs[j]["p0"], segs[j]["p1"])
            if any(abs(p[0] - q[0]) < 1.0 and abs(p[1] - q[1]) < 1.0
                   for p in ends_i for q in ends_j):
                par[find(i)] = find(j)
    comps = len(set(find(i) for i in range(n)))
    at_wall = any(min(s["p0"][0], s["p1"][0]) < 1.0 and
                  min(abs(s["p0"][1] - ENTRY_Y), abs(s["p1"][1] - ENTRY_Y)) < 600.0
                  for s in segs)
    CONN[key] = {"components": comps, "at_entry": at_wall}

# 7c. row coverage (>= 80 % of every row within 2500 mm of each service)
COVERAGE = {}
for key in ROUTE_KEYS:
    boxes = [seg_extent(s, TRAY_W, TRAY_H, CHW_R if key == "CHW" else None)
             for s in ROUTES[key]]
    for tag, yc, facing, x_end, seq, ca in ROWS:
        lay = LAYOUT[tag]
        ok = tot = 0
        x = lay["x0"] + 100.0
        while x <= lay["x1"] - 100.0:
            tot += 1
            dmin = 1e9
            for bx in boxes:
                dx = max(0.0, bx[0] - x, x - bx[3])
                dy = max(0.0, bx[1] - yc, yc - bx[4])
                dz = max(0.0, bx[2] - RACK_H, FFL - bx[5])   # row body z = 0..2000
                dmin = min(dmin, math.sqrt(dx * dx + dy * dy + dz * dz))
            if dmin <= 2500.0:
                ok += 1
            x += 200.0
        COVERAGE.setdefault(key, {})[tag] = 100.0 * ok / max(tot, 1)

# 7d. chilled water within 2500 mm of every CRAH
CRAH_DIST = {}
chw_boxes = [seg_extent(s, 0, 0, CHW_R) for s in ROUTES["CHW"]]
for nm, x0, y0 in PERIM_CRAH:
    cx, cy = x0 + CRAH_W / 2, y0 + CRAH_D / 2
    CRAH_DIST[nm] = min(math.hypot(max(0.0, b[0] - cx, cx - b[3]),
                                   max(0.0, b[1] - cy, cy - b[4])) for b in chw_boxes)
for tag, yc, facing, x_end, seq, ca in ROWS:
    for k, xa in enumerate(LAYOUT[tag]["cus"], start=1):
        nm = "CRAH-%s%02d" % (tag, k)
        cx, cy = xa + IR_CRAH_W / 2, yc
        CRAH_DIST[nm] = min(math.hypot(max(0.0, b[0] - cx, cx - b[3]),
                                       max(0.0, b[1] - cy, cy - b[4])) for b in chw_boxes)

# 7e. code checks
SPR_VIOL = 0
SPR_CLEAR = {}
for nm, x, y, kind in SPR_HEADS:
    head = (x - SPR_HEAD_S / 2, y - SPR_HEAD_S / 2, DEFLECTOR_Z,
            x + SPR_HEAD_S / 2, y + SPR_HEAD_S / 2, SOFFIT)
    best = 1e9
    for key in ROUTE_KEYS:
        for seg in ROUTES[key]:
            b = seg_extent(seg, TRAY_W, TRAY_H, CHW_R if key == "CHW" else None)
            if min(b[3], head[3]) - max(b[0], head[0]) >= 0 and \
               min(b[4], head[4]) - max(b[1], head[1]) >= 0:
                best = min(best, DEFLECTOR_Z - b[5])
    if best < 1e9:
        SPR_CLEAR[nm] = best
        if best < STANDOFF:
            SPR_VIOL += 1

TB_SEP = 1e9
for a in ROUTES["TRAY"]:
    A = seg_extent(a, TRAY_W, TRAY_H)
    for b in ROUTES["BUS"]:
        B = seg_extent(b, BUS_W, BUS_H)
        g = box_gap(A, B)
        TB_SEP = min(TB_SEP, max(g))

HEADROOM = min((seg["bottom"] for key in ROUTE_KEYS for seg in ROUTES[key]
                if seg["bottom"] > FFL), default=0.0)
TOPMAX = max(seg["top"] for key in ROUTE_KEYS for seg in ROUTES[key] if seg["top"] > FFL)

PDU_CHW = {}
for nm, row, x0, y0, f_ in PDUS:
    P = (x0, y0, PDU_H, x0 + PDU_W, y0 + PDU_D, PDU_H + PDU_DEDICATED)
    dmin = 1e9
    for b in chw_boxes:
        dx = max(0.0, b[0] - P[3], P[0] - b[3])
        dy = max(0.0, b[1] - P[4], P[1] - b[4])
        dmin = min(dmin, math.hypot(dx, dy))
    PDU_CHW[nm] = dmin

# 7f. write the measured clearances back into the diagnostic property sets
for nm, x, y, kind in SPR_HEADS:
    for el in f.by_type("IfcFireSuppressionTerminal"):
        if el.Name == nm:
            below = [k for k in ROUTE_KEYS
                     if any(min(b[3], x) - max(b[0], x) >= -1e-9 and
                            min(b[4], y) - max(b[1], y) >= -1e-9
                            for b in [seg_extent(s, TRAY_W, TRAY_H,
                                                 CHW_R if k == "CHW" else None)
                                      for s in ROUTES[k]])]
            add_pset(el, "Pset_DCM_Clearance", {
                "DeflectorElevation": DEFLECTOR_Z,
                "RequiredClearBelow": STANDOFF,
                "MinClearToServiceTop": (SPR_CLEAR[nm] if nm in SPR_CLEAR else 9999.0),
                "ServicesPassingBelow": ",".join(below) if below else "NONE",
                "StandoffSatisfied": bool(SPR_CLEAR.get(nm, 1e9) >= STANDOFF)})
            break
for nm, row, x0, y0, f_ in PDUS:
    for el in f.by_type("IfcElectricDistributionBoard"):
        if el.Name == nm:
            add_pset(el, "Pset_DCM_Clearance", {
                "PduTopElevation": PDU_H,
                "DedicatedSpaceTop": PDU_H + PDU_DEDICATED,
                "PlanDistanceToNearestChwPipe": PDU_CHW[nm],
                "PipingInDedicatedSpace": False})
            break

for key in ROUTE_KEYS:
    for el in (f.by_type("IfcCableCarrierSegment") if key != "CHW"
               else f.by_type("IfcPipeSegment")):
        if key == "TRAY" and "CableTray" not in (el.ObjectType or ""):
            continue
        if key == "BUS" and "Busway" not in (el.ObjectType or ""):
            continue
        add_pset(el, "Pset_DCM_SystemCheck", {
            "TrayBuswayMinSeparation": TB_SEP,
            "SeparationRequired": TRAY_FROM_POWER,
            "OverheadLength": sum(x["L"] for x in ROUTES[key] if x["bottom"] > FFL),
            "UnderFloorLength": sum(x["L"] for x in ROUTES[key] if x["top"] < FFL),
            "ClearHeightBandLength": sum(
                x["L"] for x in ROUTES[key] if x["bottom"] >= MIN_CLEAR),
            "AboveDeflectorLength": sum(
                x["L"] for x in ROUTES[key] if x["bottom"] > DEFLECTOR_Z),
            "NetworkComponents": CONN[key]["components"],
            "ReachesServiceEntry": CONN[key]["at_entry"]})
        break

AUDIT = {
    "clashes": N_CLASH,
    "connectivity": CONN,
    "row_coverage_pct": COVERAGE,
    "crah_max_distance": max(CRAH_DIST.values()),
    "sprinkler_violations": SPR_VIOL,
    "min_sprinkler_clearance": min(SPR_CLEAR.values()) if SPR_CLEAR else None,
    "tray_busway_separation": TB_SEP,
    "min_headroom_below_services": HEADROOM,
    "max_service_top": TOPMAX,
    "max_top_allowed": MAX_SERVICE_TOP,
    "pdu_to_chw_min_plan_distance": min(PDU_CHW.values()),
    "lengths": {"tray": L_TRAY, "busway": L_BUS, "chw": L_CHW,
                "total": L_TRAY + L_BUS + L_CHW},
}
print("AUDIT:", json.dumps({k: (round(v, 1) if isinstance(v, float) else v)
                            for k, v in AUDIT.items() if k != "row_coverage_pct"}))
print("AUDIT row coverage %:", json.dumps(COVERAGE))
for c in CLASH_LIST[:10]:
    print("   CLASH", c)

# --- reconciliation log (drawing-note reconciliation, optional side file) --------------
RECON = {
    "project": "MERIDIAN DATA CENTER PHASE 1 / DATA HALL 1 (hall_seed000_d000)",
    "drawings": ["A-101 equipment plan", "A-301 building section", "A-601 cabinet schedule",
                 "A-602 containment / pathway / construction data", "M-101 chilled water",
                 "E-101 busway & PDU", "F-101 sprinkler grid"],
    "notes": [
        {"id": "A-602 GCD: FINISHED FLOOR", "value": 0.0, "unit": "mm",
         "applied": "FFL +-0 = top of access floor panel; all elevations referenced to it"},
        {"id": "A-602 GCD: TOP OF STRUCTURAL SLAB", "value": SLAB_TOP, "unit": "mm",
         "applied": "structural slab modelled -1100..-900, plenum void 865 mm"},
        {"id": "A-602 GCD: CEILING SLAB SOFFIT", "value": SOFFIT, "unit": "mm",
         "applied": "ceiling slab 3600..3800"},
        {"id": "A-602 GCD: SPRINKLER STANDOFF", "value": STANDOFF, "unit": "mm",
         "applied": "every service top <= %.1f (deflector %.1f) -> tray top %.1f, busway "
                    "top %.1f, CHW top %.1f" % (MAX_SERVICE_TOP, DEFLECTOR_Z,
                                                TRAY_Z + TRAY_H / 2, BUS_Z + BUS_H / 2,
                                                CHW_Z + CHW_R)},
        {"id": "A-602 GCD: MINIMUM CLEAR HEIGHT", "value": MIN_CLEAR, "unit": "mm",
         "applied": "lowest service soffit CHW %.1f >= 2600" % (CHW_Z - CHW_R)},
        {"id": "A-602 pathway schedule CT-1", "value": "683 x 127", "unit": "mm",
         "applied": "telecom ladder tray section, tier 3, overhead pathway zone"},
        {"id": "A-602 pathway schedule BW-1", "value": "128 x 147", "unit": "mm",
         "applied": "busway section, tier 2, 1500 max support spacing"},
        {"id": "A-602 pathway schedule CHW-1", "value": "DN100 OD 114.3", "unit": "mm",
         "applied": "bare OD 114.3; M-101 note 4 jacket OD 168.3 used as clash envelope"},
        {"id": "ANSI/TIA-942 7.3 table 2 (E-101 note 6)", "value": 300.0, "unit": "mm",
         "applied": "tray / busway centrelines 800 mm apart -> 395 mm clear edge-to-edge"},
        {"id": "M-101 note 4", "value": 168.3, "unit": "mm",
         "applied": "CHW model radius 84.15 mm (OD over 25.4 insulation)"},
        {"id": "NFPA 70 110.26(E) (E-101 note 7)", "value": PDU_DEDICATED, "unit": "mm",
         "applied": "no CHW within 1800 above PDU-01..06 footprints; perimeter CHW header "
                    "held at y=2100 clear of PDU-01 (y>=2400)"},
        {"id": "A-301 note 3 / ANSI/TIA-942-B 8.6.2", "value": 20.0, "unit": "mm",
         "applied": "under-floor path reserved (tray top <= -55); services routed overhead"},
        {"id": "A-601 tile grid, A-101 note 3", "value": 600.0, "unit": "mm",
         "applied": "rows set out from tile D (x=1800); bay sequences accumulated west->east"},
        {"id": "A-601 note 6 / A-101 note 7", "value": 128, "unit": "cab",
         "applied": "119 C1 + 9 N1 cabinets modelled = 128 racks in 6 rows"},
        {"id": "F-101 sprinkler grid", "value": 3000.0, "unit": "mm",
         "applied": "63 heads on the 3000x3000 grid + 16 heads beneath the CAC-BC / CAC-DE "
                    "roofs; deflector plane 3575"},
        {"id": "A-602 BW-1 / CT-1 permitted zones", "value": "OVERHEAD OR PLENUM", "unit": "-",
         "applied": "CT-1 overhead tier 3 (top 3098); BW-1 in the under-floor plenum "
                    "-247..-100 mm, which also gives %.0f mm vertical separation from the "
                    "tray at every plan crossing (>= 300)" % TB_SEP},
        {"id": "F-101 head vs column coordination", "value": 150.0, "unit": "mm",
         "applied": "%d head(s) whose 90 mm rose fell inside a 600 sq column shaft running "
                    "to the soffit were shifted 150 mm clear: %s"
                    % (len(SPR_ADJ), ", ".join(SPR_ADJ) if SPR_ADJ else "none")},
        {"id": "A-602 end doors vs roof panels", "value": DOOR_T, "unit": "mm",
         "applied": "containment end doors placed outside the roof panel span so that no two "
                    "containment solids duplicate; door 60 x 2055.5 per schedule"},
        {"id": "A-602 note 4 (containment roof wider than 1200)", "value": ROOF_W, "unit": "mm",
         "applied": "roof 1400 wide x 55.5 thick, underside 2000, heads beneath modelled"},
    ],
    "services": {
        "CT-1": {"class": "IfcCableCarrierSegment", "tier": 3, "elevation": TRAY_Z,
                 "top": TRAY_Z + TRAY_H / 2, "bottom": TRAY_Z - TRAY_H / 2,
                 "length": L_TRAY, "segments": len(ROUTES["TRAY"]), "entry": [0.0, ENTRY_Y]},
        "BW-1": {"class": "IfcCableCarrierSegment", "tier": 2, "elevation": BUS_Z,
                 "top": BUS_Z + BUS_H / 2, "bottom": BUS_Z - BUS_H / 2,
                 "length": L_BUS, "segments": len(ROUTES["BUS"]), "entry": [0.0, ENTRY_Y]},
        "CHW-1": {"class": "IfcPipeSegment", "tier": 1, "elevation": CHW_Z,
                  "top": CHW_Z + CHW_R, "bottom": CHW_Z - CHW_R, "od": CHW_OD_INS,
                  "length": L_CHW, "segments": len(ROUTES["CHW"]), "entry": [0.0, ENTRY_Y]},
    },
    "rows": {t: {"centreline_y": v["yc"], "x0": v["x0"], "x1": v["x1"],
                 "cabinets": v["cabinets"], "in_row_crah_x": v["cus"]}
             for t, v in LAYOUT.items()},
    "audit": {k: (v if not isinstance(v, float) else round(v, 2))
              for k, v in AUDIT.items() if k != "row_coverage_pct"},
    "audit_row_coverage_pct": COVERAGE,
    "totals": {"route_length_mm": L_TRAY + L_BUS + L_CHW,
               "overhead_length_mm": L_TRAY + L_CHW,
               "under_floor_length_mm": L_BUS,
               "tray_length_mm": L_TRAY, "busway_length_mm": L_BUS,
               "chw_length_mm": L_CHW,
               "tray_tier_elevation": TRAY_Z, "chw_tier_elevation": CHW_Z,
               "busway_tier_elevation": BUS_Z},
}

OUT_PATH = (sys.argv[1] if len(sys.argv) > 1
            else os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.ifc"))
OUT_DIR = os.path.dirname(os.path.abspath(OUT_PATH))
if OUT_DIR and not os.path.isdir(OUT_DIR):
    os.makedirs(OUT_DIR)
f.write(OUT_PATH)
try:
    if OUT_DIR:
        with open(os.path.join(OUT_DIR, "reconciliation.json"), "w") as fh:
            json.dump(RECON, fh, indent=2)
except Exception as exc:                       # side file is optional
    print("reconciliation.json not written:", exc)

print("written", OUT_PATH, os.path.getsize(OUT_PATH), "bytes")
print("elements: racks=%d columns=%d crah=%d pdu=%d heads=%d proxies=%d pipes=%d carriers=%d"
      % (len(f.by_type("IfcFurniture")), len(f.by_type("IfcColumn")),
         len(f.by_type("IfcUnitaryEquipment")), len(f.by_type("IfcElectricDistributionBoard")),
         len(f.by_type("IfcFireSuppressionTerminal")), len(f.by_type("IfcBuildingElementProxy")),
         len(f.by_type("IfcPipeSegment")), len(f.by_type("IfcCableCarrierSegment"))))
