The submission is complete and fully verified. Executive summary:

## Deliverable
`/filesystem/final_batch4__mechanical_task3_ct_heat_lcc__blind/output/submission.zip` (117 kB, 8 files) — `audit_deliverables` passes on every member:

| File | Content |
|---|---|
| `CT_SCHEDULE_CUP.dxf`, `…_ANNEX.dxf`, `…_LAB.dxf` | `M-CTWR-SCHD` (11 cell keys × 4/4/3 tags + 14 PLANT keys), `M-CTWR-PLAN` (4/4/3 closed cell support-frame outlines in M-401 Rev C coordinates), `G-TBLK` with REVISION C |
| `CT_CALC_CUP/ANNEX/LAB.xlsx` | `DesignPoint`, `OffDesign` (249 bins, hours = 8 760, no blanks), `WaterBalance`, `Energy`, `LifeCycleCost` — every required key numeric |
| `constraint_register.csv` | 111 rows, document+clause for every applied requirement; **no** superseded/cancelled source (UFC 3-230-13:2023, UFC 3-400-02, NIST IR 85-3273-39, M-401 Rev B and 23 25 00 all excluded) |
| `design_basis.md` | Governing documents, methods, the 3 CONFLICT lines and the 3 GOVERNING CONSTRAINT lines |

## Governing design (governing calculations with units)
Weather basis: Phoenix Airport POR 2022–24, FM‑15/16 only (27 389 obs), P̄ = 97 264 Pa. 1.0 % WB = 75.0 °F **+5 °F = 80.0 °F** (UFC 3‑410‑01 2‑4‑2‑4); 0.4 % WB = 76.0 **+5 = 81.0 °F** failure case (PBS‑P100 5.1.3); 99.6 % DB = 41.0 °F > 32 °F → **no basin heater**.

| | CUP | ANNEX | LAB |
|---|---|---|---|
| Cells / flow | 4 × CTX‑0600‑S / 1 830 gpm | 4 × CTX‑0600‑S / 1 830 gpm | 3 × CTX‑0900‑H / 2 040 gpm |
| Reset (floor/offset) | 72 / 10 °F | 83 / 12 °F | 55 / 8 °F |
| Design point CWS / approach / range | 85.41 / 5.41 / 12.46 °F | 85.75 / 5.75 / 13.46 °F | 86.01 / 6.01 / 14.49 °F |
| Redundancy (1 cell out) | 917 t ≥ 820 t | 945 t ≥ 880 t | 1 233 t ≥ 1 070 t |
| COC / max allowable (PSI = 5.60) | 4.15 / 4.158 | 4.01 / 4.018 | 3.88 / 3.887 |
| Plant energy / peak demand | 2 132 534 kWh / 510.9 kW (528) | 3 660 338 kWh / 573.5 kW (590) | 3 138 778 kWh / 632.6 kW (641.14) |
| Annual makeup | 9 373 / 10 300 kgal | 12 116 / 12 600 kgal | 16 946 / 17 400 kgal |
| LCC / basic LCC / **net savings** | $5.613 M / $5.843 M / **$229 701** | $7.672 M / $7.868 M / **$196 262** | $7.708 M / $8.007 M / **$299 298** |

Evaporation declared and used as **SATURATED-EXIT** throughout (schedule + workbook + costing, per EC‑01 6). LCC: 3.0 % real, 26‑yr study period (1 yr construction + 25 yr service), UPV* 15.3352 / 21.3562 / 16.9060, investment lump sum from VD‑05, UT‑01 ratchet 12 months, COC‑driven water/sewer and O&M.

## Hard-constraint compliance
Every design satisfies: YorkCalc envelope at all 249 bins (WFRR 0.756–0.763, range 2–40 °F, approach 2–72 °F, L/G ≤ 8), VD‑01 and VD‑03 flow limits at design and with a cell out, chiller ECWT limits (60/75/55–95 °F), 10 CFR 431.25 Table 5 motors (premium only), ≤102 dB, ≥0.002 % drift met by DE‑2, SS‑304 (PBS‑P100 5.3.3.11), 4 ft basin clearance, 25 ft intake separation (35/35/46 ft), zone containment + one framing zone per support, MCC spare and reclaimed-water allocation (annual, peak-day and blow-down limits all met), and 3–9 % fan headroom below nameplate.

`GOVERNING CONSTRAINT CUP: structural capacity (relative margin 0.0250)` · `ANNEX: electrical capacity (0.0280)` · `LAB: electrical capacity (0.0133)`.