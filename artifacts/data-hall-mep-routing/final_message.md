All deliverables are built, verified and pass the pre-submission audit. Final summary:

## Deliverables
| Path | Content |
|---|---|
| `output/solution.py` | Self-contained build script (stdlib + `ifcopenshell` only, deterministic GUIDs, 2.9 s headless, no network, no image reads) → writes `sys.argv[1]` else `<script dir>/model.ifc` |
| `output/model.ifc` | IFC4, 322 products, units `MILLI METRE`, `express_rules=True` → **0 issues**, world span **27.0 × 21.0 × 4.9 m** (reload-verified via `geom`, no 1000× unit error) |
| `output/reconciliation.json` | 19 drawing-note reconciliation entries + full audit record |

## Rebuilt background (A-101/A-301/A-601/A-602/M-101/E-101/F-101)
128 racks (`IfcFurniture`/`USERDEFINED`/`Rack`, 119 C1 + 9 N1, 1200 deep × 2000 h, rows at y = 3000/6000/8400/11400/13800/16800, set out from tile D = x 1800 by the A-601 bay sequences, facing rotations about footprint centres) · 18 in-row + 4 perimeter CRAHs · 6 PDUs (front flush with served row) · 6 columns 600² FFL→soffit · 35 mm access floor on the 600 grid + slab −900 + soffit +3600 · 2 contained cold aisles (2 roof panels 1400 × 55.5, underside 2000, 4 end doors) · 79 sprinkler heads (63 on the 3000×3000 grid + 16 under the CAC roofs).

## Routes (straight axis-aligned segments, tier changes as new segments)
| Service | Tier / zone | Elevation (mm) | Length |
|---|---|---|---|
| CT-1 telecom tray 683×127 | 3 – overhead | soffit 2971 … top 3098 | 67.9 m |
| CHW-1 DN100, OD over insulation 168.3 | 1 – overhead | 2600.35 … 2768.65 | 96.4 m |
| BW-1 busway 128×147 | 2 – **under-floor plenum** (A-602 permits *overhead or plenum*) | −247 … −100 (65 mm below panel underside) | 66.9 m |
| | | **total** | **231.2 m** |

Headers in the hot aisles A/B (y 4500), C/D (9900), E/F (15300) serve two rows each; CHW additionally runs the perimeter gallery header (y 2000) to reach CRAH-01…04. BW-1 is in the plenum because both entries penetrate the west wall at y 9900, so the two networks must cross — 300 mm separation is geometrically impossible inside the 515 mm overhead band (127+147+300 = 574), while in the plenum the crossing separation is **3071 mm**.

## Gate / compliance results (measured, not asserted)
* Clash: **0** service-vs-background overlaps (racks, columns, CRAHs, PDUs, containment, heads, supports); only same-service elbow coincidences remain.
* Connectivity: **1 component** per service, each reaching the west-wall entry (0, 9900); row coverage **100 %** for all 3 services on all 6 rows; CHW ≤ **1466 mm** to every CRAH (limit 2500).
* Code: max service top 3098 ≤ 3115 (deflector 3575 − 460, min clearance **477 mm**); min soffit 2600.35 ≥ 2600; tray–busway 3071 mm ≥ 300; no CHW inside any PDU 1800 mm dedicated space (closest 316 mm laterally); under-floor top 65 mm below panel (≥ 20).
* 1421 property sets including `Pset_DCM_Identity/Element/Service/Route/Clearance/SystemCheck/Rack/CRAH/PDU/Column/Sprinkler/Containment/CableTray/Busway/ChilledWater/Support`, 3 system `IfcGroup`s, BW-1 pedestal supports at ≤1500 mm spacing.