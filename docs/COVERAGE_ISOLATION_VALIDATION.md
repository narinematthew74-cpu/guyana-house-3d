# Coverage isolation v1 — independent validation

Executed 2026-11-09 UTC (2026-11-08 in Guyana) on the frozen working tree of `research/coverage-isolation-v1`, with frozen implementation commit `6544e6c`, data/protocol commit `4c8b9fa`, the independent tests/fixtures in the reviewed working tree, and the preceding audited diagnostics/correction work. Run reports record source, protocol, model/configuration and preprocessing identities. This milestone introduces an isolated research harness; it does not change production serving, select a checkpoint, train a model or establish new architectural accuracy.

## Result

Final selected AI gate: **464 passed, two skipped, zero failures**, exit 0 in **18.08 seconds** after all implementation owners froze their files. This includes **25 independent tests** and **122 owner tests** for the new harness, plus existing geometry/identity/trace/model-selection regressions. The two skips require unavailable PyTorch. These are software/evaluation contracts, not neural accuracy results.

Production A replay was independently compared with the existing `nn.infer.finish` path over an original drawing, an actual production crop and a noninteger working resize. HouseModel geometry was identical after removing only `source.importedAt`; warning and conversion-error lists matched. This checks E0 parity with existing production behavior, rather than merely comparing the new adapter with itself.

Three original synthetic plan families were generated. **Zero genuine families** were evaluated, leaving all **24 target diagnostic families missing**. Oracle inputs are authored class masks, and supplied callbacks are harness controls. No neural recognition, model promotion, training or real-plan improvement is claimed.

## Independent plans

The reviewer authored [JSON ground truth and adversarial case definitions](../ai/tests/fixtures/coverage-isolation/independent-plan-truth.json) and these precise SVG drawings:

| Plan | Purpose and truth limits |
|---|---|
| [Mangrove detached wings](../ai/tests/fixtures/coverage-isolation/mangrove-detached-wings.svg) | Two distant wall components and three authored room instances expose dropped coverage and largest-component crop behavior. A full-source arm must account for the entire sheet, including its far lower corner. |
| [River courtyard and narrow circulation](../ai/tests/fixtures/coverage-isolation/river-courtyard-neck.svg) | A courtyard hole, surrounding circulation and a tiny candidate exercise retained evidence. The existing SheetAnnotation geometry cannot encode polygon holes; **room reference eligibility is unknown**, not falsely complete. Exact source rings/oracle mask remain available. |
| [Open space with no usable wall](../ai/tests/fixtures/coverage-isolation/open-space-no-usable-wall.svg) | Room evidence has no usable enclosing wall and unknown physical scale. Annotation/normalization evidence must survive an explicit failed conversion; an empty successful house is not acceptable. |

The [standalone generator](../tools/tests/independent-coverage-plans.py) writes source PNGs, indexed masks, existing-schema annotations, SVGs, a three-case manifest, an empty manifest and an exact protocol copy into the requested external `--out` directory. Temporary rasters and run outputs are not committed. All cases are `synthetic-regression`, evaluation/annotation permissions are explicit, and training is denied. These inputs are original regression assets, not substitutes for permissioned architectural drawings.

```sh
/workspace/scratch/ecd5c536460b/test-venv/bin/python \
  tools/tests/independent-coverage-plans.py --out /absolute/path/to/new-synthetic-inputs
```

## Adversarial contracts exercised

The [independent tests](../ai/tests/test_coverage_isolation.py) invoke actual runner, cache, replay, manifest, metrics and CLI modules.

- Deliberately drop the final tile from the actual coverage scheduler. The full-source path refuses the resulting uncovered pixels. A coverage hole also cannot be persisted as valid complete-sheet evidence.
- Reject contradictory work transforms and singular source registration before replay. Validate the unmodified evidence first so rejection cannot pass solely because the test fixture was already invalid.
- Change external cache bytes and an individual array while preserving its old descriptor. External and embedded hashes refuse the inconsistent cache. A refusal to overwrite a preexisting file must preserve that file, even when it is empty.
- Replay identical probabilities, grayscale, scale and metadata from live/cache inputs and compare canonical geometry. Documented timestamps/performance observations are excluded; warnings, failures and geometry remain comparison inputs.
- Compare actual production `finish` against A/E0 after an independently checked crop and noninteger resize, using the same explicit probability array and known prepared-sheet scale.
- Insert an exact room duplicate under a fresh ID. One-to-one scoring gives four predictions, three reference rooms and only three matches; precision is 0.75. The duplicate does not become a second true match.
- Mark an unlabelled reference class unknown while predictions exist. Its metric remains unavailable. A complete, genuinely empty class remains distinguishable and does not acquire a fabricated perfect recall/F1.
- Keep failed conversions and absent arms in planned case/family/pair denominators. Their complete-pair gains remain null. Known-scale/no-wall and valid-wall/unknown-scale controls isolate different conversion blockers.
- Relabel family/provider/case IDs while reusing source bytes across splits. Exact hashes and family guards reject the bypass. Compatible metadata-only reservations also block the same image under new training IDs/datasets through the existing exclusion checker; no training collector or optimizer runs.
- Execute the actual CLI with all three oracle cases, empty intake, missing weights, a hash-mismatched inert checkpoint and a malformed mask. All planned cases remain visible, including pre-replay exceptions and global blockers. The inert bytes test only early identity rejection and are never loaded as weights.

## Actual CLI outcomes

Each test calls the module in a fresh Python process with an external private input root and a new output directory:

```sh
PYTHONPATH=ai /workspace/scratch/ecd5c536460b/test-venv/bin/python \
  -m ghai.realworld.coverage_isolation \
  --manifest /absolute/path/to/inputs/manifest.json \
  --protocol ai/experiments/coverage-isolation-v1/protocol.json \
  --private-root /absolute/path/to/inputs \
  --out /absolute/path/to/new-report-directory --mode oracle
```

| Input/mode | Required and observed integration result |
|---|---|
| Three authored plans / `oracle` | `partial`, exit 2: all three cases appear in the report and metric planned counts; the no-wall/unknown-scale case retains a failed conversion. Zero genuine families and no A/B/C neural comparison claim. |
| Empty manifest / `oracle` | `blocked`, exit 2, explicit missing-intake problem; no empty successful evaluation. |
| Three cases / `model`, no explicit checkpoint | `blocked`, exit 2; all three planned cases remain represented and active-model state is unchanged. |
| Inert checkpoint bytes with intentionally wrong expected hash / `model` | `blocked`, exit 2, before loading any model; all three planned cases remain in the metric inventory. |
| One malformed oracle mask with correctly updated asset hash | `partial`, exit 2; its failed case remains one of all three planned metric cases, alongside completed and conversion-failed cases. |

Exit 2 is the expected result for these intentionally blocked/partial inputs. It is not represented as a passing neural evaluation. The engineering lead also executed the documented generator/CLI workflow in four fresh output directories: oracle, empty intake, missing model and cached oracle replay. Their statuses were respectively partial/blocked/blocked/partial, all exit 2, with planned counts **3/0/3/3**, zero genuine families and a gap of 24. Oracle and cache each retained two valid E0 results and one explicit unknown-scale conversion failure. The independent reviewer read all four report files and independently confirmed exact canonical oracle-to-cache replay equality for all three cases, including the failed case's warnings/errors/trace. This is cached-oracle consistency, not an A/B/C neural gain.

## Review findings and corrections

Independent testing reproduced a real immutability defect: `save_cache` raised `FileExistsError` for a preexisting empty target, then deleted that target in exception cleanup. The implementation now tracks whether its own exclusive create succeeded and only removes a file created by that call. The independent regression passes after the correction.

Team review also identified and corrected:

- pre-replay/global failures omitted from metric planned counts, and mixed conversion failures accidentally counted as a fully completed run;
- cache case/protocol/model/preprocessing identity and frame consistency checks, plus strict scoring eligibility for mismatched metadata;
- resource accounting that bounded H×W but overlooked the existing square resampling allocation for long thin inputs;
- generated-source hash path mistakes, code-hash coverage of the experiment's actual decision modules, and explicit failure-row fallback if scoring itself fails;
- immutable cache-bundle identities, confined child paths and bounded/non-pickled oracle/cache loading.

The report distinguishes these review fixes from newly achieved architectural performance. A complete pre-milestone comparison is unavailable because the harness did not previously exist; no old architectural benchmark result is manufactured. The initial cache defect is preserved in `independent-coverage-cache-first.log`; the other findings were corrected during review before the final gate.

## Final commands and evidence

From the repository root, the selected gate includes existing geometry/identity/trace/model-selection contracts and every new harness test module:

```sh
/workspace/scratch/ecd5c536460b/test-venv/bin/python -m pytest \
  ai/tests/test_stage7c.py ai/tests/test_stage7c_review.py ai/tests/test_stage7c_relationships.py \
  ai/tests/test_stage7b.py ai/tests/test_stage7a.py ai/tests/test_stage7a_trace.py \
  ai/tests/test_stage6a.py ai/tests/test_stage6b.py ai/tests/test_stage6c.py \
  ai/tests/test_stage5g.py ai/tests/test_stage5g_visibility.py \
  ai/tests/test_to_house.py ai/tests/test_multi_storey.py ai/tests/test_normalize.py \
  ai/tests/test_geometry.py ai/tests/test_taxonomy.py ai/tests/test_annotation.py \
  ai/tests/test_benchmark.py ai/tests/test_public_datasets.py ai/tests/test_realeval.py \
  ai/tests/test_recognition_trace.py ai/tests/test_model_selection.py ai/tests/test_independent_plans.py \
  ai/tests/test_coverage_isolation*.py -q -ra
```

Actual execution adds a dedicated `--basetemp` and `--junitxml`. Logs/JUnit evidence are retained under `/workspace/scratch/ecd5c536460b/validation-logs`:

| Evidence | Result |
|---|---|
| `coverage-final.log`, `coverage-final.xml` | Final selected gate: 464 passed, two skipped, zero failures, exit 0, 18.08 seconds; includes all 25 independent tests after final freeze |
| `independent-coverage-cli.xml` | Earlier integration: 25 passed, zero failures/skips, exit 0, 7.021 seconds |
| `independent-coverage-arm-parity.log` | Actual production A parity and deliberately omitted tile: two passed |
| `independent-coverage-integration.log` | Earlier non-CLI controls: 18 passed, one then-unavailable tiler case deselected |
| `independent-coverage-cache-first.log` | Initial immutable-cache regression reproduced; an unrelated provisional replay fixture was also invalid before its required metadata was completed |
| `coverage-root-cli-verification.json` | Independent readback of the lead's four CLI reports; all three oracle/cache canonical results equal |

The four lead-produced reports are retained at `/workspace/scratch/ecd5c536460b/coverage-validation/inputs/runs/root-{oracle,empty,model-blocked,cache}/report.json`. Generated manifests/caches and outputs remain outside committed source.

The selected test environment is Python 3.12.14 with NumPy 2.3.5, OpenCV headless 5.0.0.93, Shapely 2.2.0, Pillow 13.0.0 and pytest 9.2.0. `ai/requirements-experiments.txt` explicitly includes the non-neural Shapely requirement. No package installation was performed for this milestone. Existing PyTorch-dependent cases remain skipped because PyTorch/weights are absent.

`compileall` for the new modules/test/generator and `git diff --check` passed. The frontend was not changed by this milestone, so its earlier 714-test/build results are not relabelled as new executions here. A source comparison against `e1a62c3` confirms no milestone edits to `nn/infer.py`, `nn/extract.py`, `normalize.py`, `to_house.py` or the frontend. The new E0 adapter imports the existing extractor/normalizer/converter; it does not enable Stage 6A wall repair or opening relocation.

## Limits and next decision

Input coverage, candidate counts and geometric validity do not establish semantic completeness. Tiling changes context, sampling and blending as well as coverage. Crop-dependent adaptation is declared in the shared preprocessing policy; it cannot be ignored when interpreting an A/B/C difference. Cache replay fixes probabilities, grayscale, scale and configuration; it does not recreate an unavailable model run or certify original data rights.

The callback and oracle tests can isolate harness/reconstruction losses. They cannot decide how much real-plan failure is due to the current neural predictor without the actual verified checkpoint, reviewed reference labels and independent permissioned drawings. Five-class semantic masks may not encode all room instances or open-plan intent. Courtyard room truth is deliberately unavailable in the present annotation contract, and inferred/unknown scale never becomes a measured dimensional accuracy claim.

No real-world accuracy, regional generalization, full 3D/as-built fidelity, human correction-time improvement, Windows packaged behavior or production deployment was evaluated. The appropriate conclusion is infrastructure readiness with explicitly missing genuine evidence, followed by the permissioned diagnostic intake and one controlled experiment described in [the milestone specification](AI_NEXT_MILESTONE_PLAN.md).
