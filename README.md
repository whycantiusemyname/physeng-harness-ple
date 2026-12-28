# PhysEng Harness

A tool-using agent for [Physical-Engineering’s Last Exam](https://www.kaggle.com/competitions/physical-engineerings-last-exam). The submitted configuration names **Google Gemini 4 Neon**. The archived development runs used **DeepSeek V4.1 Flash**. They measure earlier versions, and are local evidence only.

## Run the entry

Use a Linux x86-64 machine with Git, a local Docker daemon, uv and network access during the build. Keep this checkout at `../entry`, alongside the [official PLE kit](https://github.com/google-research/ple). Use the exact commit named in the Writeup. The kit creates a Python 3.12 environment under `/opt/harness` using the 32 pins in `requirements.txt`. To re-resolve for a future release, use `uv pip compile --python-version 3.12 --python-platform x86_64-unknown-linux-gnu requirements.in` in a separate development copy.

```bash
git clone https://github.com/google-research/ple.git ple
cd ple
git checkout --detach 40357c967e22240509792623c54ffd4a61e044d3
uv run python -m kit validate ../entry
uv run python -m kit artifacts ../entry
uv run python -m kit build ../entry --rebuild
```

With an authorized [Google model proxy](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3/kit/model_proxy), export `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` outside the checkout. Run `uv run python -m kit check ../entry --cancel-test`. Google provides evaluation access to finalists. No API keys are bundled.

For the [organizer’s local-model route](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/771070), follow [the kit guide](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/local-models.md). Make a separate clone for development. In that clone only, replace the `model_api` line with the following configuration.

```yaml
model_api: openai-compatible/Qwen3-1.7B-Q4_K_M
model_base_url: https://llm.example.org/v1
```

Commit this change locally. Set `MODEL_API_KEY` to the key of a private, authenticated llama.cpp server with the same alias, reachable from Docker. Use [llama.cpp b13759](https://github.com/ggml-org/llama.cpp/releases/tag/b13759) with [the GGUF weights](https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/tree/d7f544eead698dbd1f15126ef60b45a1e1933222), `-t 1 -tb 1 -np 1 -c 6144 -b 256 -ub 128 -fa on -ctk q8_0 -ctv q8_0 --cache-ram 0 --fit off --jinja --chat-template-kwargs '{"enable_thinking":false}' --temp 0 --seed 29`. Use the local override below. The example URL in the file is unused. Validate the original Neon tree and its artifacts again after the local check.

```bash
uv run python -m kit check ../local-check --model-base-url http://127.0.0.1:18093/v1 --cancel-test
uv run python -m kit validate ../entry
uv run python -m kit artifacts ../entry
```

The local configuration cannot receive the kit’s sponsored-model readiness flag. A passing integration check measures connectivity, protocol and file delivery. It does not measure engineering quality.

## Architecture and limits

The kit starts `serve.py` on the assigned WebSocket port. `taskbridge.py` speaks the evaluator protocol. `harness.py` manages the worker, scoped subproblems, export checks and a fresh reviewer context, all on the declared model. `ple_harness/tools/` includes drawing crops, clause search, calculations, and checks on generated IFC geometry. Inspection records the tested population, missing geometry and pair limits. Intersections are review candidates. Engineering use requires an independent review by a qualified professional.

A model generates sibling tool calls before seeing their results. When a workspace call is followed by a file write in the same response, we defer that write and the remaining operations, return the observed data and request a new turn. This prevents saving a guessed value before the model sees it. Tasks with less than 15 minutes use a shorter prompt and retain shell, file, visual and MCP access.

The setup targets two CPUs, 4 GB of RAM, a read-only installation and six hours per task. The worker can take up to 400 turns. Explicit planning is off. A separate review round runs when the time budget permits. Agents share an input-plus-output ledger, with delivery guidance near 80 million tokens and a reserve below the 100 million limit. There is no training step, external search, model weight or custom gateway in the entry.

## Reading the evidence

`artifacts/` contains the original exported files and final replies for 17 public tasks. The earlier harness revisions ran through the official `eval/run.py` on dataset revision `9ca4de831267dd81750f958c6c6c58df6407104b`. DeepSeek V4.1 Flash also served as local judge when required. The selected run for each task is the last usable enhanced run in logged order, including both completed zero scores. The 12 other tasks are absent. Four World builds failed and eight were unattempted. Missing tasks contribute zero in a 29-task mean. The original manifest intentionally retains the earlier harness and model metadata, so the kit warns about source changes and missing tasks.

Use the [official evaluator instructions](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/README.md) to obtain the gated inputs and configure a judge separately. Run `uv run python eval/run.py --artifacts ../entry` for a fresh grading pass in an appropriate environment. Model judgments can vary. To generate new outputs with `uv run python eval/run.py ../local-check` use a disposable development clone and the documented local model override. It updates the clone’s output folder. Keep the submitted snapshot unchanged.

The table gives the producing staging commit, local reward and reported tokens for each reviewed output. The original staging commits identify historical runs and are not branches in this repository. Input includes cache reads. At [locked Neon rates](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/761530), the estimated USD cost per row is `(3 × (input − cached) + 0.15 × cached + 15 × output) / 1,000,000`. It excludes judge usage and unreported retries. Actual billing and sponsor usage can differ.

| Task | Producing revision | Reward | Input | Cached | Output | Proxy USD |
|---|---|---:|---:|---:|---:|---:|
| data-hall-mep-routing | `2553ca831f0606052d1b17a132eff9bae251a9c4` | 0.000000 | 16992018 | 16652160 | 292376 | 7.903038 |
| fire-test-validation-memo | `2553ca831f0606052d1b17a132eff9bae251a9c4` | 0.596154 | 14518294 | 13930880 | 131802 | 5.828904 |
| data-hall-mep-routing-offset | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.000000 | 32256760 | 31182336 | 369679 | 13.445807 |
| eor-review-corrections | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.338039 | 40914818 | 39905536 | 253832 | 12.821156 |
| foundation-strategy | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.548699 | 51059421 | 49831424 | 254892 | 14.982085 |
| landscape-sheet-revision | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.636364 | 24923626 | 23959168 | 178199 | 9.160234 |
| data-center-site-model | `2553ca831f0606052d1b17a132eff9bae251a9c4` | 1.000000 | 5473156 | 5263232 | 399234 | 7.407767 |
| frame-extension-method | `8cfef6dae2f3bd0e5d50202d08f9d13eb2547160` | 0.369000 | 17020492 | 16577920 | 202965 | 6.858879 |
| mv-conveyance-study | `8cfef6dae2f3bd0e5d50202d08f9d13eb2547160` | 0.303410 | 24713245 | 24110464 | 218523 | 8.702758 |
| data-hall-device-takeoff | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.173913 | 46767909 | 45114368 | 272040 | 15.808378 |
| division-26-specifications | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.242328 | 53730123 | 52758784 | 232046 | 14.308525 |
| heat-rejection-life-cycle-cost | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.371429 | 28818762 | 28250752 | 235250 | 9.470393 |
| cooling-water-flush-plan | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.311111 | 21201905 | 20432640 | 248677 | 9.102846 |
| wind-diaphragm-shear | `e16340a4df87f1cd07c404f152fc667d43d88094` | 0.230159 | 33269898 | 32490368 | 255510 | 11.044795 |
| seismic-diaphragm-shear | `2b2156f983a0498e35901beb0cf6ab3bb181dd3a` | 0.282353 | 38991205 | 37623680 | 353270 | 15.045177 |
| roof-deck-design | `8cfef6dae2f3bd0e5d50202d08f9d13eb2547160` | 0.269048 | 44056850 | 42880768 | 412201 | 16.143376 |
| lv-cable-sizing | `a0d55ddd17745f3013ea980992c94da390612fc6` | 0.883368 | 36716121 | 35737600 | 286069 | 12.587238 |

Across 17 tasks, mean reward was **0.385610** and the estimated total was **USD 190.621356**. Giving all missing tasks zero yields **0.226047**. Both figures use the same 17 measured outcomes.

## Licenses and credits

Copyright 2026 PhysEng Harness contributors. Original software is under [Apache-2.0](LICENSE). Original documentation and the accompanying Writeup and illustrations are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Give credit, link the revision and license, and mark changes. The unmodified [sample bridge](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/sample_submissions/taskbridge.py) is copyright 2026 Google LLC, Apache-2.0. Dependencies are installed separately under their own terms, including [pypdfium2 and PDFium](https://pypi.org/project/pypdfium2/#licensing).

The evaluated outputs respond to [Google’s PLE development tasks](https://huggingface.co/datasets/google/physical-engineerings-last-exam) and contain agent calculations and proposed designs. They are examples for evaluation. The authors claim no rights to third-party material. Obtain task environments and graders separately under the dataset terms and [competition rules](https://www.kaggle.com/competitions/physical-engineerings-last-exam/rules).
