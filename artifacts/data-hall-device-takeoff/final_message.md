All five EOR defects are resolved and the package re-audited clean.

## What changed in response to the EOR review

**1. D1 no longer drags an outlet box (E‑12).** The `BOX-4SQ-15 / D1 / CEILING ×27` attribution row is deleted. D1's assembly is now **`INS-DUCT-DET` ×1 only** — installation, wiring and interlock of a detector furnished under Division 23, in the supply duct at the unit; no box, no ring (28 31 76 1.3; E‑002 mounting = AT UNIT / IN SUPPLY DUCT). Qty stays 27.

**2. No DRY-listed item in a damp location (E‑12/E‑13).** The `BOX-4SQ-15` **and** the `RING-1G-58` attributions are removed from both DAMP pairs (R1 ×1, R5 ×20 = 21 devices). Every catalogue box is LISTED FOR *DRY* or *MASONRY*, so none is permitted; `basis.md` §6 now states that the **cast-metal gasketed box, the gasketed plate and the extra-duty while-in-use hood are not carried in the catalogue and are to be provided under a separate allowance** — no line invented. DAMP = `DEV-GFCI-20` only.

**3. ADD‑02 cloud re‑documented from the sheet (E‑07/C6).** `basis.md` §5 now records that E‑201 rev 2 is *“ADDENDUM 1 — SEE CLOUDS”* (2026‑07‑27), that ADD‑02 (2026‑08‑07) postdates it, gives the cloud's four edges (x 360–1240, y 1290–2690) and the triangle “2” tag at (1230,1290), notes that the circle “2” at the top right is the *grid bubble*, and tables **every device inside the cloud** with the ADD‑02 action. Deleted set = the four R1 at (1069,1459), (1069,1837), (1069,2311), (916,2531); the two R2 land at the two southern‑most, **(916,2531)** and **(1069,2311)**, both bay **A1 / DRY-MASONRY**, which is what `locations.csv` carries.

**4. Glyph audit is now explicit (E‑04b/E‑04).** `basis.md` §7 enumerates the nine screened **reference‑only R1/J1 instances** on E‑201/E‑202 — (981,244) C1, (2228,244) C2, (2674,610) B2, (2674,988) B2, (2674,1838) A2, (2674,2311) A2, (2809,1095) B3, (584,244) C3, (1209,244) C3 — quantity **zero**, explaining that the extra stroke on the `(2671,·)` glyphs is wall line‑work crossing a screened symbol, plus six classes of non‑device marks (CRAH equipment symbols, column markers and grid bubbles, detail bubbles, match‑line/panel text, dash‑and‑hatch fragments, border furniture) — all zero, none counted.

**5. R2 substitution stated (E‑12).** R2 is now carried as **`DEV-DUP-20` ×2 per R2** (a quadraplex presents four outlets = two duplex devices) with an explicit statement that the catalogue has no quadraplex line and that this is the nearest listed 20 A 125 V specification‑grade substitute, to be re‑priced on release of a quadraplex item.

## Re‑totalled result (reconciled to `bom.csv`)
| | before | after |
|---|---|---|
| attribution rows | 65 | **60** |
| purchase rows | 27 | **27** (one per catalogue item) |
| **basket total** | $15,694.43 | **USD 15,617.46** |

Verified after the fix: every extended price = qty × unit price; every unit price is the correct band rate for the item's own required quantity; every purchase is a whole carton and ≥ 1.05 × required (BOX‑4SQ‑15 122 → 150 = 6×25; RING‑1G‑58 64 → 75 = 3×25; DEV‑GFCI‑20 29 → 40; DEV‑DUP‑20 66 → 70; INS‑DUCT‑DET 27 → 29); `locations.csv` ↔ `bom.csv` agree on all 26 (type, condition) pairs; totals 219 = 219; `basis.md`'s basket figure equals the attribution sum to the cent.

**Deliverable:** `/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip` — 5 members, `audit_deliverables` PASS on every file.