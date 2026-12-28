Both Round-1 defects are corrected in the source script, the `.docx` and the re-rendered `.pdf`; the workbook already held the correct values, so it required no change. Re-audit passes on all four files (`0` failures, LibreOffice recalc clean, no formula errors, no residual occurrences of `595 Pa` or `88.0 °C`).

## Corrections made

| # | Location | Was | Now |
|---|---|---|---|
| 1 | Appendix A.1, Table A.1, “Mean rise at the single-point crossing” (DOCX; PDF p. 14) | “88.0 °C at 130 min; 89.0 °C at 131 min”; “88.0 + (130.94 − 130) × 1.0 = 89.83 °C” (evaluates to 88.94 °C) | “**88.8 °C at 130 min; 89.9 °C at 131 min**”; “**88.8 + (130.94 − 130) × 1.1 = 89.83 °C**” — matches `2_Crossings!D135/D136` = 88.8 / 89.9 °C; reported 90 °C, §8.1’s 91 °C and +6 °C unchanged and still correct |
| 2 | §11(h) and Table 12.1 item 9 (DOCX; PDF pp. 11–12) | “p_w = 12.4 psf = 595 Pa”; “the correct value is 595 Pa” | “**p_w = 12.4 psf = 594 Pa (12.4 × 47.88 = 593.7 Pa)**”; “the correct value is **594 Pa**” — reconciled to the basis memo of record (“+12.4 psf / +594 Pa”); the underlying finding (12.4 psf issued as 12.4 Pa; item 9 open with a confirmed defect) is retained |

Re-verified independently in code: 88.8 + (130.9375 − 130) × 1.1 = 89.831 °C → 89.83 °C → 90 °C; 12.4 × 47.88 = 593.71 Pa → 594 Pa.

## Deliverables (all audit-clean)

- `output/CFDME-2025-041_Validation_Memo_S7_rev1.docx` — Word memo, 16 pp., 19 tables, incl. Annex with proposed §7 text
- `output/CFDME-2025-041_Validation_Memo_S7_rev1.pdf` — read-only rendering, 16 pp.
- `output/CFDME-2025-041_S7_validation_rollup_rev1.xlsx` — calculation record; 754 formula cells, recalculates with zero errors
- `output/README.md` — index and short answers

## Governing results (unchanged by the corrections)

- **S = 131 min** (single-point crossing 130.9375 min → 131 min) · **D = 118 min** (RBFMT-25-0918 §5.3, TC-6) · **E = S − D = +13 min**
- Acceptance limit **0.10 × D = 11.8 min**; **u_val = √(4² + 6² + 5²) = 8.77 min → ±9 min**
- **|E| = 13 min > 11.8 min** (by 1.2 min; 110.2 % of limit) **and > 8.77 min** (by 4.2 min; 1.48×) → resolved model error; no unqualified validation claim; **largest clearing prediction 129.8 min** (band 106.2–129.8 min)
- Diagnostics: criterion separation **45 min test / 45 min run** (176 − 131; 163 − 118); governing point above the nine-TC mean **85 °C test** (181 − 96) **/ 91 °C run** (181 − 89.83 → 91.17)
- Dispositions unchanged: assembly identity **yes** (IWFPE-CERT-25-0374 §1.2 matched across Red Butte §2, drawing OAS-WA-305mm-DW Rev A, revC geometry and mesh log); client’s 129 min **rejected** as D (Procedure §6); rating effect and authority (Red Butte RBFMT-25-0918-R1; Ironwood, M. Kettering PE AZ #45106); checklist **item 6 closed**, items 2, 3, 4, 5, 7, 9, 10 open; stamp language **“CFD thermal analysis only. Fire-resistance rating certified separately by others.”**

No files outside `output/` were created or changed; no new runs, tests or client data were used.