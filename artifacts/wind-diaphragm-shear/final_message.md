All review defects are addressed, with one finding formally disproven by calculation.

## Response to each Round‑1 defect

**1. §6.6 torsional moment — CONFIRMED DEFECT, FIXED.** My `scen.py` built the torsional nodal forces over all nodes but then emitted only the wall‑line keys. Measured: moment delivered by the wall‑node subset = **9.8 % of M_T** — exactly as the EOR found. `scen.py` now emits the in‑plane forces at **every diaphragm node** (tributary area × radius, perpendicular, scaled so Σ r×f = M_T). A closing‑check table is now printed in the calculation package (page 3): M_T required vs moment recovered from the applied set — W09 3101.9 / 3101.9, W10 −3101.9 / −3101.9, W11 1184.4 / 1184.4, W12 −1184.4 / −1184.4 kip‑ft, i.e. **100.0 %, not 9.8 %**. W09/W10 now show the physical ±e asymmetry (line W 234/255/206 plf vs 137/127/107 plf; reactions 44.0 vs 25.3 kip).

**2. §3.3 "0.6 applied twice" — NOT REPRODUCIBLE; formally disproven.** The factor is applied once. Verification: strength‑level resultant (W01) = **191.467 kip**; ASD applied nodal load = **114.880 kip**; ratio = **0.600000**. Equilibrium Σ(k·u) = Σ(f_ext) holds to machine precision in all twelve scenarios. The EOR's own comparison (594.6 vs 589 plf = 0.9 %; 46.34 vs 46.19 kip = 0.3 %) is inside the criteria 11.3 tolerance. What *was* imperfect was a ~0.5 % load‑application discretisation: segment mid‑point sampling smeared panel loads across panel boundaries not on the 5 ft grid. The consistent nodal loads are now obtained by **exact integration of the piecewise‑linear hat functions, split at every panel boundary** — nodal resultant now equals the sum of panel R_roof to 0.0e+00 in x and y. W01–W08 move by ≤0.9 % as a result.

**3. DeckZones capacity** — no action, as the EOR concluded; `G_prime_used` = 39.7 (45.66 in Z22, stiffness‑only ×1.15 per Note 4), capacity 1076.6 plf identical in all twelve zones.

**4. design_basis items 6 & 7 — FIXED.** Both now state the selected row: G′ = **39.7 kip/in**, nominal **2,530 plf**, ASD **1,076.6 plf** (no remaining 32.6 / 1,980 / 842.6 references anywhere in the package).

**5. Convergence** — verified and re‑issued after the fix: L1 45.984, L2 46.200, L3 46.302 kip → **0.22 % ≤ 5 %**.

**6. / 7. PDF and DXF re‑issued** from the corrected model — all callouts, reaction labels and station shears now match the workbook.

## Verification after the fix
- Independent re‑derivation of every reported value from the model: **0 mismatches** across `Diaphragm` (216), `ShearWalls` (72), `Chords` (144), `Drift` (24), `Piers` (73) and `Cost`.
- Design re‑checked under the corrected torsion: max zone shear **590 plf ≤ 1076.6 plf** (DCR 0.55); deflection **0.216 in (X) / 0.401 in (Y) ≤ 0.55 in**; pier drift **0.039 in ≤ 0.84 in**; worst base connection **1.315 kip/ft ≤ 1.40**; chord max 23.50 kip ≤ 216 kip; 139 embeds; 13 tie‑downs (max 27.8 ≤ 88 kip); **cost $251,397.74 ≤ $310,000**; 1 deck type ≤ 4.
- `audit_deliverables`: **ok, 1/1 checked, 0 failed** (5 members, byte‑identical to the regenerated source files).

## Deliverable
`/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip` (87,797 B) — `lateral_schedule.xlsx`, `diaphragm_plan.dxf`, `constraint_register.xlsx` (85 rows), `calculations.pdf` (11 pp), `design_basis.md` (two prescribed tables + 13 resolved conflicts, now including the torsional load‑application statement).