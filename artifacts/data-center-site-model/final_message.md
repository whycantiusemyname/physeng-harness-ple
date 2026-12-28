All deliverables are complete and verified. Final state:

## Executive summary — `p6_002` two-phase data-center campus

**Primary deliverable:** `submission/model.ifc` — IFC4 (ISO‑10303‑21) STEP file, 10,914 B, length unit `IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)`, exactly one `IfcProject`, one `IfcSite` (all buildings aggregated under it), **7 `IfcBuilding` extruded solids** (`IfcArbitraryClosedProfileDef`→`IfcPolyline`, +Z), **9 `IfcBuildingStorey`** entities, `DCD_Layout` psets (LayoutId/LayoutType/Phase/HeightM/GrossFloorAreaM2) and the road/MV/graph payload in `DCD_Networks` on the site (STEP‑escaped JSON). Model extent 222 m × 244 m ⇒ scale gate satisfied.

**Supporting files:** `submission/design_state.json` (single source of truth), `submission/design_report.md`, `submission/site_plan.png`, `submission/constraint_check.log`; generators `build_ifc.py`, `check.py`, `extract_ifc.py` (IFC → geometry → re‑check round trip: **0 fails**).

**Governing results (SI):**
| Item | Value | Limit |
|---|---|---|
| GFA per hall (4 500 m² × 2 storeys) | 9 000 m² | ≥ 7 200 m² |
| Height / floor‑to‑floor | 9.0 m / 4.5 m | ≤ 13.8 m / 3.2–5.5 m |
| Σ footprints (excl. basin/berm) | 11 308 m² | ≤ 13 529.6 m² (15.1 %) |
| Setback (min) | 19.0 m | ≥ 18 m |
| Wetland buffers (structures / roads) | ≥ 9.67 m / ≥ 16.0 m | ≥ 8 m, no crossing |
| Retention (impervious 13 327 m²) | 1 702 m² | ≥ 1 573 m² |
| Noise R1 / R2, full build‑out | 37.52 / 38.52 dB(A) | ≤ 42.35 (P1‑only 37.04 / 38.50) |
| H‑1 gen-yard separation | 29.07 m (to CTP) | ≥ 28 m |
| Apparatus access | 1.5–16.6 m | ≤ 18 m |
| MV drawn / greatest straight line | 293.1 m / 181.1 m | drawn ≥ straight |
| Weighted cost | 293.1 + 0.3×336.5 = **394.0** | ≤ 473 |
| Phase‑1 weighted cost | 201.1 + 0.3×324.0 = **298.3** | ≤ 314 |
| Connector / entrance tolerance | 0.60, 0.60, 1.58 m / gate at (170, 0) | ≤ 5 m / ≤ 2 m |

**Hard‑constraint compliance:** all 17 binding requirements pass (single south‑frontage entrance; continuous two‑polyline road network joined at 0 m; MV continuous POI→SUB→DH_P1/DH_P2 with typed `utility_feed`/`power_feed` edges; every building and line phase‑tagged; Phase 1 standalone including its own berm screening and stormwater; no utility beneath a cross‑phase footprint). Noise/visibility credit comes from the 8 m L‑shaped berm (blocks R2) and the 9 m northern hall (blocks R1), verified by 3‑D line‑of‑sight sampling; non‑binding clauses (retail berths, heritage tree, watercourse, FEMA, sewer, H‑2/H‑3) correctly impose no obligation.