All eight review defects are corrected, the pipeline was re-run end-to-end, the workbook re-verifies from its own declared design (0 failures), and the package audits clean.

## Corrections made (review items 1–8)

| # | Defect | Correction (verified in the delivered file) |
|---|---|---|
| 1 | 26 05 73 §3.2.1 carried an unresolved alternative ("THE REMAINDERgoing medium voltage feeders … as indicated for main electric supply substations"), contradicting SOW ¶3.5 | The whole paragraph is now a single resolved scope statement: begins at the utility transformer secondary, runs through MSB, HM1, H1A, H2A, ATS-E, HE1, ATS-L, LP1A, LP2A, LC1, LE1 for normal and generator source with UP‑4410 Rev 2 data, and explicitly states that medium-voltage work is not in the project |
| 2 | ATS withstand rating not registered against 26 36 23 | New **R‑67** — "ATS‑E 18 kA (calculated 14.31 kA); ATS‑L 14 kA (calculated 10.64 kA), next standard ≥ calculated and ≥ UFC 3‑520‑01 14 kA minimum", `applies_to` = 26 36 23 |
| 3 | LE1 raceway basis not traceable | Row now states the installed 1½ in EMT in `raceway_in` with `fill_pct` 37.67 reproducible from it, and carries the modelled condition in dedicated columns `model_raceway_in` = 1.25 and `fill_pct_in_model_raceway` = 51.27, plus a note citing FDB‑01 ¶6 / F‑02; F‑02 states the reporting basis |
| 4 | Title parity | DOCX titles, `Sections` sheet and **every** cross-reference now use the identical UFGS strings — 26 32 15 "ENGINE-GENERATOR SET STATIONARY 15-2500 KW, WITH AUXILIARIES" and 26 36 23 "AUTOMATIC TRANSFER SWITCHES AND BY-PASS/ISOLATION SWITCH" (the guide's singular "SWITCH" cross-reference was normalized too) |
| 5 | Mis-cited revisions | F‑11 and F‑12 now cite "UFGS 26 51 00 (May 2020), Change 2 – 11/21"; F‑13/F‑14 retain the correct "(February 2026)" |
| 6 | Non-consecutive article numbering | Deleted articles are retained as the heading plus "Not used." (26 20 00: 21 markers — 2.3, 2.4, 2.7.1.2, 2.7.6, 2.7.8, 2.7.9, 2.7.12, 2.14, 2.21, 2.23, 2.25, 3.1.3, … — numbering now reads consecutively); also applied to 26 32 15 (5) and 26 36 23 (2) |
| 7 | Fault Current Study coded RO | Now `c. Fault Current Study; G, AE` (Table 2 "Short-circuit" = G/AE); "Service Entrance Available Fault Current Label" stays RO |
| 8 | R‑10 scope | `applies_to` extended to 26 20 00, 26 36 23 |

Additional defects found and fixed during re-work: empty submittal group `SD-04 Samples` removed (no samples per OPR ¶5.6) and an automatic rule now deletes any `SD-xx` group left with no items; the residential-style `3.1.23 Watthour Meters` article (guide body "ANSI C12.1.") replaced with the project's Form 9S / Modbus TCP installation requirement; "VDCcompatible" spacing artefact fixed.

## Final engineering results (unchanged, re-verified by reload-back)

- **Feeders (17)**: MSB 251.5 ft, 3 sets 600 kcmil, 1260 A ≥ 1250 A, VD 1.57 % ≤ 3 %, fill 33.3 %; ATS‑L 0.27 % and GEN‑ATSL 1.45 %, T‑E1 0.19 %, LE1 0.17 % all ≤ **2 %** emergency limit; LE1 installed 1½ in EMT (model 1¼ in infeasible, 51.27 %). 0 constraint failures.
- **Short circuit (11 buses)**: MSB 16.04→18 kA; H1A 14.29→18; ATS‑E 14.31→18; HE1 13.51→14; H2A 10.09→14; ATS‑L 10.64→14; HM1 9.95→14; LP1A 5.75→10; LP2A 4.03→10; LE1 2.85→10; LC1 2.78→10 kA — every rating reproduces as "next standard ≥ total" and ≥ UFC minima.
- **Photometric**: 36 spaces, all meet IES‑26 ¶11.6 with the 10 % margin; whole-building LPD **0.2605 ≤ 0.285 W/ft²** (furnished model 0.2940 — corrected).
- **Step load**: 3 steps (40 kVA → 2.50 %/0.80 s; 94.5 kVA → 5.57 %/1.05 s; 232.3 kVA → 12.48 %/1.60 s), all ≤ 15 % and ≤ 3 s; 144 kVA = 115.2 kW ≤ 150 kW.
- **Register** 67 rows, **Findings** 15 rows, **Sections** 6 rows; all six DOCX pass the format gate (SECTION line, title, date line, `PART 1/2/3`, literal numbering, `-- End of Section --`, no brackets, guide text retained).