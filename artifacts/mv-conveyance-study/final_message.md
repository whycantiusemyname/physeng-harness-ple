The study package is complete and verified. Executive summary:

## Deliverable
`/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip` containing, at the zip root:
- **`conveyance_study.xlsx`** — all 11 template sheets with the template headers: Items (7), Segments (39), Structures (18), Pulls (19), Alternatives (34 = every item × every type in RFP 1.4), Takeoff (733 priced lines), LaborRates (9 classes), EquipmentRates (10 units), Markups (9 parameters), Register (40 requirements), Findings (13 document errors). 383 live formulas (`direct_cost_usd`→`cost_per_lf_usd` reference the labor/equipment/material/subcontract cells and the Markups cells; `loaded_rate_usd` is a formula), with cached values also written so the workbook reads correctly before recalculation.
- **`conveyance_study_report.md`** and **`conveyance_study_report.docx`** — per-item narrative: recommendation, route rationale, admissibility table with the deciding clause, labor hours/dollars, rates used, $/LF of every type, roll-up, design tables, pulling calculations, criteria-compliance checks, findings and register.

## Recommendations and governing calculations (total project cost, RFP 3.6 basis)

| Item | Type | Cable / sets | I_design | Ampacity per set (governing) | Route | Total | $/LF |
|---|---|---|---|---|---|---|---|
| C01 F1→MSG-A | **CEDB** | 2 × 500 kcmil | 640 A | 331.5 A (ρ=150, 2 ducts, LF 100 %) | 930 ft | $322,676 | 346.81 |
| C02 F2→MSG-B | **CEDB** | 2 × 500 kcmil | 560 A | 321.9 A | 1,190 ft | $418,024 | 351.28 |
| C03 F3→CUP-1 | **CEDB** | 1 × 500 kcmil | 400 A | 438.7 A | 490 ft | $120,360 | 245.63 |
| C04 CF-2→LS-2 | **CEDB** | 1 × 250 kcmil | 60 A | 321.2 A | 1,360 ft | $300,658 | 221.07 |
| C05 MSG-A→USS-A1 | **RMC 5 in** | 2 × 250 kcmil | 200 A | 160 A (conduit in air, 40 °C) | 400 ft | $208,640 | 521.60 |
| C06 F4→GH-1 | **OH (ACSR 1/0, 7 poles)** | 1 × 250 kcmil risers | 40 A | 196 A (ACSR @40 °C) | 1,952 ft | $124,732 | 63.88 |
| C07 CF-1→W-3 | **CEDB** | 1 × 250 kcmil | 120 A | 330.5 A | 680 ft | $155,535 | 228.73 |

**Admissibility (clause that decides):** UEDB and DBC excluded by IEDS Rev 3 4.2 (UFC 3‑550‑01 3‑11.2.1/3‑11.3.1); HDD as whole-run method excluded by IEDS 4.3/UFC 3‑550‑01 3‑11.4.1; OH excluded for C01–C04, C07 by IEDS 4.1 (73–100 % of each direct route lies inside the C‑101 industrial area) and permitted only for C06 (riser pole at x=200, y=290 outside the area); EMT excluded by UFGS 26 20 00 3.1.6.7; TRAY‑LD by UFC 3‑520‑01 Table 3‑1 (art. 328); TRAY‑EN by IEDS 5.1 (18 in required vs 14 in at COR‑1D / 16 in at MR‑2).

**Engineering checks (all pass):** 250 kcmil minimum for 16.5 kA at 0.5 s (16.6 kA); cover 24 in min (34 in over SD‑30, 58 in over SS‑8/rail, 81–120 in for bores); spares ≥ 1/3; jam ratio outside 2.8–3.2; fill ≤ 29 %; max pull tension ≤ 2,322 lb vs 6,000 lb limit; max sidewall ≤ 121 lb/ft vs 600 lb/ft submittal limit; sloping per OSHA (Type B 1:1, Type C 1.5:1) with dewatering where depth exceeds the governing groundwater (B‑7 4.0 ft, B‑10 3.0 ft).

**Mark-ups:** JOOH 9.5 %, HOOH 4.5 %, profit 7.9493 % (weighted guidelines, $4.2 M / 15 mo / 30 % sub), bond effective 1.244430 % (Class B schedule + 3 months surcharge), escalation 1.019388 (UFS 3‑701‑01 Table 4‑2 interpolated), contingency 5.0 %, SIOH 5.7 %, **ACF = 1.00** (UFS 3‑701‑01 4‑1.1 forbids MILCON ACF on detailed take-offs — finding F‑06).