**Harness commit** `c86fcca79d0db57ebebb59be8e686ecfbfbfe4f9`

[Repository and reproduction steps](https://github.com/whycantiusemyname/physeng-harness-ple/tree/c86fcca79d0db57ebebb59be8e686ecfbfbfe4f9)

# Which pairs did we check? A blind spot in MEP routing

**A generator reported zero clashes after testing 2,952 pairs. Adding just 153 omitted pairs exposed 16 overlaps.** All 16 involved members of the same service. The agent had checked routes against the building and left out route-to-route comparisons.

Ask “Which objects were eligible for comparison?” A second agent can repeat the same oversight. Our reviewer now asks for exported geometry and evidence of coverage.

## The failure behind two zeros

In a data hall, pipes and cable carriers must connect the right equipment without occupying the same space. Both mechanical, electrical and plumbing (MEP) tasks required a Python generator. Checking the script alone can miss conflicts in its exported Industry Foundation Classes (IFC) solids.

The first attempt logged 242 events. The evaluator found 46,406 clashes and failed connectivity. A later attempt restored connectivity in 194 events. Routed length grew from 225.46 to 231.20 m and the reported violation fraction fell from 63.27% to 0.36%. The evaluator still found 16 clashes. Both attempts earned **zero**.

The revised generator’s clash loop iterates over route segments and a fixed list of background objects. Its report is correct for that loop. In the offset variant the generator considers a broader list, then skips equal group labels. Seven calls to the deliverable audit and 37 reviewer model calls ended with a PASS line. The local evaluator recorded 64 clashes and zero reward.

### Change one decision

We replayed both unchanged, hash-identified generators in fresh environments with networking disabled. For each we kept the solids and the author’s test fixed. Two enclosing boxes must overlap by more than 2 mm on every axis. We changed only the set of pairs.

| Test | Original comparisons | Extra comparisons | Box hits before → after | Same pairs on reopening IFC | Archived evaluator count |
|---|---:|---:|---:|---:|---:|
| Routing | 2,952 | 153 | 0 → 16 | 16 | 16 |
| Offset | 62,192 | 52,289 | 0 → 45 | 45 | 64 |

We compared all 18 segments in routing. For offset we assigned distinct labels to box copies. An independent reader enumerated all pairs on reopened IFC solids in world coordinates, matching by entity ID in routing and unique name in offset. A repeat reproduced the aggregates byte for byte.

![Figure 4. Pair selection changes the self-check on both historical exports.](media/fig4_pair_intervention.png)

This isolates a reporting failure without regrading. The first count agrees with the evaluator. Its pair identities are unknown. The second count differs. Treating 45/64 as recall would assume the same objects, exclusions and tolerances. A separate 5 mm mesh diagnostic returned six and 32 candidates. Even a full-credit site model had one box overlap and zero mesh hits. Automatically moving every flagged object could break an intended connection.

## What an engineering review adds

A licensed engineer coordinating these services would first establish the applicable drawings, revisions, shared origin and units. Then the team would agree which systems to compare, how to handle intradiscipline conflicts and what clearances matter. [Penn State’s system and trade check matrix](https://www.opp.psu.edu/sites/opp/files/2024-09/psu-opp-bim-user-guide.pdf#page=29) and [NATSPEC coordination guide](https://bim.natspec.org/images/NATSPEC_Documents/NATSPEC_National_BIM_Guide_Appendix_C_-_BIM-use--enabler-descriptions_2022-10_Web.pdf#page=27) inform this comparison. This work has no professional sign-off.

A branch meeting a main can intentionally share an endpoint. A reviewer would trace both systems, inspect a section through the joint, check clearance and insulation, assign corrections and rerun clash and connectivity checks. The agent checked connectivity but accepted a blanket exclusion before asking what each contact represented.

### Current design

![Figure 1. Worker, export inspection, review and bounded repair.](media/fig1_architecture.png)

The worker inventories tools and files, reads drawings and tables, computes in Python and writes early. For generated geometry it is instructed to run its final program in scratch space. The inspection tool follows [IFC placements](https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2/HTML/schema/ifcgeometricconstraintresource/lexical/ifclocalplacement.htm), measures in metres and reports product counts, omitted geometry, pair limits and example IDs. The audit reopens the files and checks source and export hashes. This can reveal later edits. It cannot establish which program produced a file.

The same model reviews in a fresh context. A PASS on a detected generator with missing or unresolved evidence prompts one bounded follow-up when time permits. The harness preserves partial work. A broad-phase screen highlights candidates for inspection and never rewrites routes on its own.

On 144 analytically labelled box pairs the 5 mm box test missed 16 intersections and raised 60 false alarms. The final filter made no errors on these ideal prisms. We then tested 1,024 independently rotated pairs against polygon intersection plus vertical overlap. The 5 mm axis test missed three intersections and flagged 203 clear pairs. At 1 µm it missed none but flagged 210. Diagonal projections reduced false alarms to 103. Adding convex plan outlines reduced them to 31. All 31 had concave sections. **Neither filter removed a candidate on the four real exports.** We retained the warning even when the simple synthetic cases looked solved.

![Figure 5. Synthetic control, including residual errors on concave profiles.](media/fig5_geometry_controls.png)

## What changed across models?

The primary series keeps the latest usable enhanced DeepSeek V4.1 Flash result per task. The two other model families each have only two probes. Cells give local reward / millions of input plus output tokens. † marks graded output after an abnormal exit.

| Task | DeepSeek V4.1 Flash | GLM 5.3 Flash | Kimi K3.1 Pro |
|---|---:|---:|---:|
| Site model | 1.000 / 5.87 | 0.000 / 0.92 † | — |
| Low-voltage cable sizing | 0.883 / 37.00 | 0.308 / 71.27 | — |
| Wind shear | 0.230 / 33.53 | — | 0.235 / 15.06 |
| Fire test memo | 0.596 / 14.65 | — | 0.865 / 4.20 † |

Kimi reached a similar wind result with fewer than half the tokens. GLM used nearly twice as many on cable sizing and scored lower. The sparse probes and differing revisions prevent a general claim about model transfer. The target is `google-cloud/gemini-4-neon`. No score here was obtained with Neon.

For cable sizing, all three archived runs parsed and the drawing-to-schedule agreement was 100%. The register’s recall across all entries was 77% (DeepSeek baseline), 89% (GLM enhanced) and 100% (DeepSeek enhanced). Their hard-pass rates were 0%, 0% and 100%. A consistent set of files can still omit requirements. This is a reason to test completeness separately from cross-file agreement. It does not isolate the model effect.

## Where did the budget go?

![Figure 2. Four matched comparisons overlaid on the 17 historical results.](media/fig2_score_vs_cost.png)

The baseline disabled preflight, domain tools, vision, subtasks, independent review and the deliverable audit. Separate planning was off in both arms. On four common tasks the mean reward rose from 0.306 to 0.677 as repriced mean cost went from USD 5.64 to 9.22. There were two gains and two losses. Remove the site model and the mean gain falls from 0.372 to 0.162. Remove cable sizing too and it becomes –0.050. These single runs use different code revisions. Only the pair-list and synthetic experiments isolate one change at a time.

The clearest local plateau was wind shear. An earlier pilot earned 0.222 with 17.0M tokens. The enhanced run earned 0.230 with 33.5M. Neither cleared the hard checks. In routing, 17.3M and 36.8M tokens both bought zero reward. Neither task establishes a universal stopping budget.

We repriced reported usage at the [locked Neon rates](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/761530). With input I including cache reads C, and output O, all in millions, the proxy in USD is `3(I−C) + 0.15C + 15O`. Across 17 runs, 97.23% of input was cached. The proxy totals USD 190.62, or 11.21 per task. With no cache discount it would be 97.84 per task. This excludes judges and unreported retries. Tokenization and cache reuse can change on Neon.

Review consumed 594 of 3,106 metered calls and USD 24.85 of that proxy. Four PASS lines accompanied scores below 0.4. Our priority is to buy new evidence before more review turns. All roles now share a budget. We prompt delivery around 80M tokens and decline requests projected to exceed 98M, leaving margin below the 100M cap.

## Coverage and reproducibility

![Figure 3. All 29 outcomes. A missing task has no observed score.](media/fig3_failure_breakdown.png)

The selected 17 averaged **0.3856**. Seven of ten tasks reporting a hard-pass rate reported zero, even though all seven earned partial credit. Mechanical was weakest among measured tasks (0.256 across five). Perfecting just the two MEP zeros would add at most 2/29, or 0.069, to a 29-task mean. That is a ceiling. Four World builds failed during package installation and eight World tasks were unattempted. Counting all twelve as zero yields **0.2260**. These local results carry no leaderboard rank.

The December runs used the official local evaluator and personal OpenCode Go access. DeepSeek V4.1 Flash was also configured as judge where applicable. Twelve selected tasks use checks, three combine checks and judging, and two use rubrics. The 17 attempts lasted 1,410 to 7,386 seconds each. The README maps original staging commits and token counts to each output. `artifacts/manifest.json` retains the kit’s trial records. The kit warns about missing tasks and changed code.

| Staging commit | Outputs retained |
|---|---|
| `e16340a4df87f1cd07c404f152fc667d43d88094` | Wind |
| `a0d55ddd17745f3013ea980992c94da390612fc6` | LV cable |
| `2553ca831f0606052d1b17a132eff9bae251a9c4` | Site, fire memo, MEP routing |
| `8cfef6dae2f3bd0e5d50202d08f9d13eb2547160` | Roof, frame, MV conveyance |
| `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | Seismic, takeoff, Division 26, heat, water, landscape, review corrections, foundation, MEP offset |

The [organizers’ local check](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/771070) exposed a different failure. We used Docker and llama.cpp b13759 with Qwen3-1.7B Q4_K_M on a shared 16 GB machine. First, tool discovery succeeded but inference timed out. Shortening the prompt for tasks under 15 minutes gave the model time to call a Model Context Protocol (MCP) tool. It wrote a guessed value in the same turn. Both checks returned exit code zero despite warnings. We now defer such writes until the model sees the result. Six-hour tasks retain the full tool set. We also moved PDF rendering to PDFium.

In a separate clone, only the model setting and endpoint changed. Build, model access, WebSocket startup, file delivery, MCP and cancellation all passed. The submitted Neon tree passed validation, artifact checks with the warnings above and a fresh Docker build. These are integration checks. We have no measured reward gain for the final changes.

Original text and illustrations © 2026 PhysEng Harness contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
