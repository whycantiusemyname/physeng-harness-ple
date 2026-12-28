The revised package is on disk and fully re-verified.

## Response to the EOR review — three findings adjudicated, two fixed, one confirmed as a false positive

**Defect 1 & 4 & 5 — ACCEPTED and fixed (genuine modelling error).**
The tray group factor must count **every current-carrying conductor physically in CT-R1, including parallel sets**. F-04 (2 sets) + F-08 (1) + F-12 (2) + F-13 (1) = 6 sets = **18 conductors**, not 12. I re-ran the whole optimisation with `N` computed from the live set count (coupling iterated to a fixed point), and the whole package was re-solved:
- All four tray circuits: **4/0 AL** (was 3/0 AL) — corrected ampacity **171.93 A** at k_t = 1.90 vs design 155.0/151.25 A.
- `tray_current_carrying_conductors` = **18**; tray OD sum = **10.404 in** (18 single conductors × 0.578 in, versus the 16.2 in limit) — both now computed from the selections, not assumed.
- Because 3/0 dropped out of the palette, the standardised set is now **4/0, 300, 350, 500, 600 kcmil**; F-02 (1 × 500 Cu) and F-06 (2 × 4/0 AL) re-optimised.

**Defect 2 — REJECTED (the review read the wrong column of Table 250.122).**
The values cited (600 A → 2/0, 800 A → 3/0, 1600 A → 350 kcmil) are the **aluminium** column of NFPA 70‑2023 Table 250.122. Every EGC on this project is **copper** (EDS‑26 Rev 4 3.1/3.2), so the **copper** column applies: 600 A → **1 AWG**, 800 A → **1/0**, 1600 A main device → **4/0** — exactly as submitted. Register row 82 now states this explicitly and names the non-applicable aluminium values so the point cannot be re-litigated.

**Defect 3 — REJECTED (false positive; arithmetic verified line by line).**
Summing the 47 ledger line items gives material **99,715.63**, labour **53,242.90**, amount **152,958.53** — identical to the Total row (the review appears to have subtracted the whole −6,117.19 adjustment from *both* columns instead of its −4,679.47/−1,437.72 split). To make the arithmetic self-evident I added an explicit **Subtotal** line before the adjustment; the Total row still equals the sum of every other line in both columns (now material 100,533.92 + labour 53,633.76 = **154,167.68**).

## Updated result (single source of truth → all five files regenerated)

| | |
|---|---|
| Installed cost | **$154,167.68** (conductor 96,666.14 + terminations 9,407.94 + raceway 48,093.60; material 100,533.92 / labour 53,633.76); prior $152,958 was under-costed because the tray ampacities were over-stated |
| SE-1 | 5 × 600 kcmil Cu, 2026 A ≥ 2000 A bus, EGC 4/0 Cu (1600 A main device, copper column) |
| Governing VD | worst total B-17 **4.999 %** ≤ 5 %; worst feeder chain LP-1 **2.878 %** ≤ 3 %; worst branch own 2.35 %; fire pump 1.41 % FL / 2.78 % LR |
| Duct bank | 10 of 12 DB-1 ducts available, 3 of 4 DB-2; SE-1 D1/D4/D9/D8/D10, F-10 D2/D3, F-05 E1/E2/E3; peak mutual heating **26.75 K** (F-10, D3) |
| Standardisation | exactly five sizes > #1 AWG: **4/0, 300, 350, 500, 600 kcmil** |
| Register | 118 single-requirement rows; tray-N row now 18 (k_t 1.90), EGC row states the copper column, standardised-size row lists the actual five |

Self-verification (all 32 circuits: ampacity incl. re-derived tray N, VD chain, EGC per 250.122 copper column + 250.122(B), lug/terminal limits, fill, jam ratio, standardisation, tray OD, length, cost) returns **0 errors**; `audit_deliverables` on all five paths plus the zip: **6/6 ok**. DXF re-read from its text entities: 32 rows, **zero** designation/size mismatches against `wire_schedule.csv`.