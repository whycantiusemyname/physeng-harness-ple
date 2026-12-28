# CFDME-2025-041 — Section 7 validation memo (10/10/2025)

## Deliverables in this folder

| File | What it is |
|---|---|
| `CFDME-2025-041_Validation_Memo_S7_rev1.docx` | The Word memo. Fourteen sections of required content, the proposed §7 text for report rev B (Annex), the checklist disposition, the stamp block and the paragraph for Bianca Rennert. |
| `CFDME-2025-041_Validation_Memo_S7_rev1.pdf` | Read-only rendering of the same memo (16 pages). |
| `CFDME-2025-041_S7_validation_rollup_rev1.xlsx` | Calculation record behind every number: inputs, crossing-time interpolation, live-formula rollup, provenance. Recalculates without error. |

Nothing outside `output/` was created or changed. No new runs, tests or client data were used.

## Headline result

| Quantity | Value | Source |
|---|---|---|
| Simulation prediction, governing (single-point) criterion | **S = 131 min** (130.94 min interpolated) | `E119_companion_sim_results.csv`, run of 10/09/2025 |
| Certified experimental value | **D = 118 min** | RBFMT-25-0918 §5.3 |
| Model error | **E = S − D = +13 min** | — |
| Acceptance limit | **0.10 × D = 11.8 min** | Validation Procedure rev 2 §5 |
| Validation uncertainty | **u_val = ±8.77 min (reported ±9 min)**; u_num ±4 min, u_inp ±6 min, u_exp ±5 min | Validation Procedure rev 2 §4 |
| Outcome | \|E\| = 13 min **exceeds** both 11.8 min and 8.77 min → resolved model error; no unqualified validation claim | §5 |
| Largest prediction that would clear the criterion | **129.8 min** (band 106.2–129.8 min) | D + 0.10 D |
| Separation of the two E119 criteria | test 45 min (163 − 118); run 45 min (176 − 131) | §8 |
| Governing point above the nine-point mean at governance | test 85 °C (181 − 96); run 91 °C (181 − 90) | §8 |

## Short answers

- **Assembly identity:** yes — the run's assembly (OAS-WUI-01_revC) matches every normative parameter of the certified geometry (IWFPE-CERT-25-0374 §1.2): 50/205/50 mm, 305 mm overall, siliceous aggregate, 9-gauge 3.8 mm galvanised truss ties at 600 mm o.c., 25 mm embedment, open cavity. Rests on the certification table, the Red Butte report, drawing OAS-WA-305mm-DW Rev A and the revC geometry file plus mesh log. RevD (610 mm parapet) post-dates the mesh build and is not in the run.
- **Client's 129 min:** not admissible as D (Validation Procedure §6 — no reissued report, no calibration certificate authorising a correction, no supersession statement). D remains 118 min. Were it ever substantiated it would support a 2-hour rung, but only Red Butte (reissued report RBFMT-25-0918-R1) and Ironwood (Marla Kettering, PE, AZ PE #45106) can act.
- **Stub:** S = 131 min stands as the prediction; the validation it implies does not.
- **Rework:** not started. Belongs in the global through-wall thermal model first (exposure BC, temperature-dependent properties, transient time-stepping), the tie-bridge idealisation second, and the case-setup documentation third.
- **Checklist:** item 6 closes on this memo; items 2, 3, 4, 5, 7, 9 and 10 stay open.
- **Stamp language:** "CFD thermal analysis only. Fire-resistance rating certified separately by others."
