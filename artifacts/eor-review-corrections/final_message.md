All 14 review items are resolved; the corrected package audits clean.

## What changed in this revision cycle

**Material corrections**

1. **BP-3 amendment-route delta is now itemized and reconciled** (§4): a four-line table showing revision-block charge 17 × $240 = **$4,080**, overflow (replace-oldest) 3 × $520 = **$1,560**, zero on bundle/sheet/added-sheet/non-concurrence/extension (both courses finish 12 Sep and both carry D = 0), total **$5,640** — with an explicit reconciliation of the superseded "≈$5,400" working figure.
2. **Dates made consistent** (§4, §9, continuation sheet): the amendment is dated **14 September 2026** (production complete); the backcheck closes 29 September 2026; the delay is computed against the **bid opening of 28 September 2026** (not the 6 July advertisement), giving D = 1 and a moved bid opening of 29 September.
3. **Which window binds is now argued** (§9): ¶6 item g's 30-day pre-advertisement start **cannot apply to BP-2** (advertised; no future advertisement date to count back from); BP-2 binds item g's *resolved-before-bid-opening* requirement read with ¶6 item e(4)'s 15 days. BP-3 (not advertised) binds the 30-day start; item e(4) does not apply to it.
4. **Revision-block occupancy re-audited from the title blocks** — a major correction: only **6 of 14** BP-2 sheets are full (C-101, M-101, M-501, S-101, S-102, S-502), not 13. Option 1 is therefore 6 × $520 = **$3,120** vs option 2 **$1,760** (saving $1,360, not $5,000). `revision_log.csv` now carries the true row position per sheet (3, 4 or 9 by occupancy); added sheets sit at row 1 because a new sheet's block carries no inherited history — stated explicitly.
5. **Title blocks**: a full 52-sheet DES/DRW/CHK/seal audit now reports **six** defects, adding **BP-3 A-501 (CHK_EQUALS_DES, HGB/HGB)**, and states which four are cleared by this reissue and which two sit outside it.
6. **DRAWING INDEX now reissued in both packages** (it is regenerated content): GI-001 appears in `sheet_index.csv` (REPLACE), `revision_log.csv`, `issue_plan.csv`, the 00 01 15 LIST OF DRAWINGS, and in the added-sheet comments' `SHEETS_CHANGED`. This changes production to 16/17 sheets and BP-3 to 12 days (§9 corrected).
7. **Marginal-cost table for the seven preferential incorporations** (§2), per comment: marginal sheet, revision-block, extent, overflow against $2,400 + the 1 or 3,020 backcheck day avoided; every net is positive, and the two non-concurrences are decomposed (EOR-2-011 gross $3,836.80 → +$1,436.80; EOR-3-030 gross $7,324.64 → +$4,924.64).
8. **Reference-sweep consistency**: continuation-sheet basis lines are now generated from the same data as `SHEETS_IMPACTED`, distinguishing "content changed by" from "reissued by reference through", so M-101 correctly shows EOR-2-004/015/023/027 as reference effects.

**Presentation** — GI-002-before-GI-001 justified against ¶2.4.4.2's notes/abbreviations/legends lead; file names mapped field-by-field to Figure 12-5 and ¶12-3.5.6; the packing basis (¶12-3.5.1 cap, ¶12-3.5.2.1 discipline integrity) stated; extents and totals published to 0.001 in² with per-package totals rows so the arithmetic reproduces; register carries ¶5.8.3.1, ¶5.8.5, ¶5.8.7, ¶5.8.7.3 and ¶5.9.1.2, and ER 1110-1-8159 is now described as administrative only.

## Final package (`output/submission.zip`, 33.6 kB, 7 files, audited clean)

| | BP-2 | BP-3 |
|---|---|---|
| Issue state | AMENDMENT **0003** | PRE_ADVERTISEMENT_REISSUE (no change number) |
| Comprehension | 24 incorporated, 2 documented non-concurrences, 8 void | same |
| Sheets | 14 reissued + 2 added = 16 (3 bundles) | 15 reissued + 2 added = 17 (2 bundles) |
| Days / window / D | 14 / 15-day / **1** | 12 / 30-day / **0** |
| Ledger | 14,400 + 20,427.15 + 12,800 + 3,840 + 1,760 + 2,400 + 2,740 = **$58,367.15** | 9,600 + 21,758.24 + 12,800 + 0 + 0 + 2,400 + 0 = **$46,558.24** |

Every ledger line recomputes exactly from the delivered CSVs; licensing checks (16- and 12-word windows) return zero matches; every cited clause number is present in its shipped document; the plan remains the minimum of the enumerated concur/non-concur space recomputed after the index change.