## Updated executive engineering summary — EOR Round 1 closed out

**Deliverable:** `/filesystem/final_batch4__mechanical_task5_pcw_flush_mop__blind/output/submission.zip` (7 files, re-audited clean).

### Disposition of the five review findings

**1 — Zero-quantity azole rows (accepted, corrected).** The retained passivation charge already holds 10 ppm TTA across V_s, so the "difference" increment is genuinely nil. The rows are now filed on the basis on which turnover *does* add azole — cl.3.8 requires the circuit be topped up *"with treated makeup water carrying the maintenance charge"* — so the increment is 10 ppm TTA over the top-up volume (V_s − V_f): 2,580 / 2,580 / 1,450 / 1,950 gal for C4/C5/C6/C7 → 0.048 / 0.048 / 0.027 / 0.037 gal → **one 1 gal bottle each**. `basis_volume_gal` on those rows is now V_s − V_f, stated explicitly. **No row anywhere in `chemistry_plan.csv` carries a zero package.**

**2 — PASSIVATE durations (already correct; now proven).** cl.3.10 b passivation occupancy is *V_f at flow **plus** the required recirculation*. For C2: 5,596/(623.7×60) = 0.150 h + 0.500 h = **0.650 h** versus the 0.649 h reported (0.6495 rounded); the ~4× factor is the 30-min UFC 5‑7.3.2.2 d recirculation, which dominates the small circuits. Every `flush_plan.csv` row now carries `vf_at_flow_h`, `recirc_h`, `circulation_contact_h` and `occupancy_basis`, and §8 tabulates the decomposition for all eight circuits.

**3 — Standing volume (accepted, corrected).** `flush_plan.csv` now carries `standing_volume_gal` (zero except the turnover row = V_s), summing to **84,508.9 gal**. `resources.json` gains `water_effluent_balance` by stage and by circuit with the cascade terms; the per-circuit identity draw − effluent = V_s − (cascade in) + (cascade out) closes to **0.000 gal on every circuit** and **0.000 gal programme-wide**.

**4 — Skid head values (verified; method now stated).** The values are exact chord interpolation between the two bracketing published points: C4 at 360.2 gpm = 163 + (141−163)(60.2/150) = **154.17 ft** (VD‑01 is 300/163 and 450/141); C7 = 163.40; C8 = 175.90; C1 on FS‑1200‑A at 1181.4 gpm = 119.60. The 149.7 ft figure comes from interpolating over the wrong interval. §3 now states the rule and works all four examples.

**5 — Register authority (accepted, clarified).** Rev B cl.3 keeps Rev A local limits in force; the clause cell now quotes that sentence verbatim, the requirement is prefixed "carried forward from Revision A by Revision B cl.3", and a new row states Rev B as current with Rev A superseded as an issue. 146 register rows, none naming a superseded/cancelled/non-adopted document.

### Unchanged engineering (re-verified after regeneration)
- Flows 1181.4 / 623.7 / 720.4 / 360.2 / 476.1 / 360.2 / 295.4 / 151.2 gpm at max(3.28 ft/s UFC, 4.0/2.0 ft/s class); required head 88.3–107.1 ft w.c. against available 119.6–194.6 ft — all duties inside the published curves.
- Rinse n = 6 (η 0.62) / 8 (η 0.45); 5 cascades (C1→C5→C4, C8→C6→C7, C3→C2); molybdate-azole (C1‑C5, C7) and polysilicate-azole (C6, C8); passivation 50 ppm Mo / 45 ppm SiO₂ at pH 7.5‑8.5, **21-day hold**; TTA ≥10 ppm wherever copper is wetted; RETAIN_AND_TOP_UP throughout.
- Balance: draw 619,252.8 − effluent 534,743.9 = standing 84,508.9 gal (**residual 0.000**). Sewer 475,294.2 gal ≤ 500,000; 59,449.7 gal by tanker. Worst day 81,367 gal of its 92,000 limit, honouring SI‑04 (61,000 gal days 2‑3; 30,000 gal trucked-only day 6).
- Hydrostatic: C3, C5, C6, C7 tested at 127.5 psig / 120 min (charts TR‑0414/0416/0417/0418 absent under 01 91 13 cl.1.3); C1/C2/C4/C8 not retested. Milestones h8.0 / h294.0 / h799.5 / h804.0 against TM‑1/2/3/4.
- **Governing constraint** (least room, tighter permitted form): RINSE ENDPOINT — 0.0198 (C1‑C3), 0.0107 (C4, C5, C7), 0.0289 (C6), 0.0359 (C8); conductor form undercuts the displacement form on every circuit.
- **Total programme cost $55,969.40** (change +$368 from the four azole bottles): skids $9,690 · crew $18,860 · water $4,428 · sewer $4,468 · tanker $9,988 · chemicals $8,536.