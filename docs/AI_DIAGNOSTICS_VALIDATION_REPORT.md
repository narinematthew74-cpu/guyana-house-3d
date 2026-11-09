# AI diagnostics and correction ownership: independent validation

Date: 2026-11-09. Source: upstream main `d3c76ec3eaa0b300c2876d354881b3167ab538a6`; local reviewed changes through `df0b437`. Tests ran on Linux with Node 24.22.1, Vitest 5.0.1, Next 16.3.8, TypeScript 5.9.3 and Python 3.12.14. This report records actual execution, including failures. It does not reproduce historical architectural-recognition benchmarks.

## Result

The final frontend suite passed **714 tests in 46 files**. TypeScript, independent changed-file ESLint, **22 backend tests** and **13 Node mesh/evidence tests** passed. The selected AI suite passed **315 tests with two PyTorch-dependent skips**. Two final recognition-trace tests were added after that broader AI run; a subsequent execution of the final **35 trace tests plus nine independent tests passed all 44**. These runs overlap and must not be added together as independent coverage.

The first production build failed while opening Turbopack's existing persistence database (`invalid digit found in string`). The generated `.next` directory was preserved outside the source tree and a clean default `npm run build` then **passed**, compiling, typechecking, emitting routes and completing all ten static-page generation steps. No source change or alternative bundler was needed to obtain the passing build.

The new tests independently demonstrate the corrected contracts. They do not establish improved real-plan neural accuracy: there are no model weights or real/private evaluation drawings in this checkout, and no neural inference or training was performed.

## Original synthetic plans and ground truth

The independent reviewer authored coordinates, interval truth and expected operations rather than copying the implementers' fixtures. The [machine-readable ground truth](../frontend/src/lib/__tests__/independent-fixtures/independent-plans.json) describes the original/revised Tamarind two-storey houses, eight upper-floor aperture variants, four legitimate source spaces plus a separate noise mark, and a separate three-room SVG input. These form twelve drawn/input variants; scale and workflow parameters reuse these plans.

[Rendered plan sheet (PNG)](../frontend/src/lib/__tests__/independent-fixtures/independent-plan-sheet.png) · [Precise plan sheet (SVG)](../frontend/src/lib/__tests__/independent-fixtures/independent-plan-sheet.svg) · [Deterministic importer input (SVG)](../frontend/src/lib/__tests__/independent-fixtures/independent-import-plan.svg)

![Original and revised synthetic plans, aperture variants and room candidates](../frontend/src/lib/__tests__/independent-fixtures/independent-plan-sheet.png)

The PNG/SVG sheet renders the original/revised geometry, mixed door/window nested and partial overlaps, valid touching/separated intervals, nonpositive dimensions and room candidates. The separate layer-labelled SVG is an actual importer input, not a screenshot of a gallery. One test runs it through `importSvgFloorPlan` → three-room HouseModel → wall pieces and Three.js floor buffers → project serialization/repository save/reopen, checking exact model preservation and the authored 14 m × 9 m exterior bounds.

The [Python-produced oracle trace](../frontend/src/lib/__tests__/independent-fixtures/independent-recognition-trace.json) uses the actual normalization, HouseModel conversion and trace builder over authored labels. Python checks the captured payload remains reproducible; TypeScript validates that same payload and preserves it through a project save/reopen. Its four normalized rooms become three reconstructed rooms at 0.01 m/pixel, and the legitimate small cubby has an explicit exclusion record. That is a deterministic diagnostic result, not a neural prediction.

The [fixture guide](../frontend/src/lib/__tests__/independent-fixtures/independent-README.md) and [generator](../tools/tests/independent-generate-plans.py) explain regeneration and scope. Review source hashes are deterministic SHA-256 values, and fixture sanity assertions validate both original/revised review stores before relying on workflow results.

## Before-and-after evidence

The same independent inputs were run against archived source trees with the same installed dependency versions. `a6a9268` is the local import of upstream `d3c76ec`; `04f1a16` contains the first four safeguards but predates the latest correction ownership fixes. Archiving did not change branches, user projects or model selections.

| Independent check | Before | Corrected source |
|---|---|---|
| Nineteen-case frontend set: aperture truth, authored-plan validity, SVG import/geometry/reopen, save failures, cached previews and actual room correction | On `a6a9268`: **14 failed, five passed**, plus one unhandled rejection from the old new-project path. On `04f1a16`: **five failed, 14 passed**. | The same nineteen pass; the final independent frontend set is **21 passed** after adding the modal and cross-language trace cases below. |
| Late original-project AI modal draft/Apply callbacks after switching to another project with identical house data | Supplemental test on `04f1a16`: **one failed**, eight unrelated cases skipped by name filter. The old Apply callback accepted the old plan. | Passes: the current project remains unchanged and the stale Apply returns an error. |
| Cross-language trace validator and persistence | Not applicable: this diagnostic feature was absent from the archived source. | Passes using a payload emitted by actual Python modules over authored labels. |
| Independent missing-pin selection case with older release and newer research run | On `a6a9268`: **one failed, seven passed** in the eight-case independent Python set; inference silently selected instead of refusing. | The corresponding eight pass; the final independent Python set is **nine passed** including the new trace compatibility case. |
| Independent absent/empty/partial evidence directories against actual copied CLI bytes | On `a6a9268`: **all three failed**, because the CLI exited successfully with incomplete evidence. | All three pass; a fourth positive L-shaped floor/void case reaches real triangulation successfully. |

The five remaining frontend failures on `04f1a16` were one correction-projection regression and four stale-preview attacks: another house/project, identical data with a different explicit project context, a same-house manual edit, and changed review/alignment input. The attacks invoke actual component callbacks, including a previously captured Apply handler, rather than testing an imitation of the implementation.

The C3 test actively processes a requested room change after an explicit rebind: it sets a UI-like applied marker, writes a real `correctObject` room geometry/name event, verifies a newly created room with the requested polygon and a nonzero change count, then verifies that unrelated manually edited door dimensions and the upper floor remain exact. A correction implementation that simply skips all work cannot pass this test.

Save-failure cases use original/revised authored projects and invoke the actual workspace open/new/import callbacks. They require the unsaved opening and room edit to remain current, the stored original to remain intact and only the attempted current-project save to occur. The new modal case separately captures old draft/Apply callbacks, switches between projects with identical house content, and checks that late work cannot replace the current project.

## Executed commands and logs

All commands used the already installed local frontend binary or the isolated test Python. Frontend working directory: `frontend/`.

```sh
./node_modules/.bin/vitest run --maxWorkers=2
./node_modules/.bin/tsc --noEmit
./node_modules/.bin/eslint src/lib/__tests__/independentPlans.test.ts src/lib/__tests__/independentPlanFactory.ts src/lib/__tests__/independentReviewFlows.test.tsx
npm run build
```

From the repository root:

```sh
node --test tools/tests/stage7c-mesh-audit.test.mjs tools/tests/independent-evidence.test.mjs
/workspace/scratch/ecd5c536460b/test-venv/bin/python -m pytest backend/tests -q -ra
```

The selected AI command (with dedicated `--basetemp` and `--junitxml` evidence paths) was:

```sh
/workspace/scratch/ecd5c536460b/test-venv/bin/python -m pytest \
  ai/tests/test_stage7c.py ai/tests/test_stage7c_review.py ai/tests/test_stage7c_relationships.py \
  ai/tests/test_stage7b.py ai/tests/test_stage7a.py ai/tests/test_stage7a_trace.py \
  ai/tests/test_stage6a.py ai/tests/test_stage6b.py ai/tests/test_stage6c.py \
  ai/tests/test_stage5g.py ai/tests/test_stage5g_visibility.py \
  ai/tests/test_to_house.py ai/tests/test_multi_storey.py ai/tests/test_normalize.py \
  ai/tests/test_geometry.py ai/tests/test_taxonomy.py ai/tests/test_annotation.py \
  ai/tests/test_benchmark.py ai/tests/test_public_datasets.py ai/tests/test_realeval.py \
  ai/tests/test_recognition_trace.py ai/tests/test_model_selection.py ai/tests/test_independent_plans.py -q -ra
```

After the final trace freeze:

```sh
/workspace/scratch/ecd5c536460b/test-venv/bin/python -m pytest \
  ai/tests/test_recognition_trace.py ai/tests/test_independent_plans.py -q -ra
```

| Execution evidence | Actual result |
|---|---|
| `frontend-nov9-final.log` | 714 passed, 46 files, 8.85 seconds, exit 0 |
| `typecheck-nov9-final.log`, `independent-eslint.log` | Both exit 0 |
| `backend-nov9-final.log/xml` | 22 passed, 0.65 seconds, exit 0 |
| `node-nov9-final.log` | 13 passed, zero failures, exit 0 |
| `ai-nov9-final.log/xml` | 315 passed, two skipped, 10.28 seconds, exit 0 |
| `trace-post-freeze.log/xml` | 44 passed, 1.88 seconds, exit 0; includes the final 35 trace cases |
| `build-nov9-final.log` | Initial Turbopack persistence database failure, exit 1 |
| `build-nov9-clean.log` | Clean default Turbopack build passed, exit 0 |
| `independent-frontend-original.log`, `independent-frontend-pre-c2c3.log` | Archived nineteen-case frontend comparisons above |
| `independent-modal-pre-c2c3.log` | Supplemental archived modal failure |
| `independent-python-original.log/xml` | Archived missing-pin failure and seven passing controls |
| `independent-node-original-tap.log` | Three archived false-green CLI failures |

Logs and JUnit files were retained in `/workspace/scratch/ecd5c536460b/validation-logs`. They are local execution evidence, not committed application assets. An initial accidentally invoked root-level `npx vitest` fetched a cached Vitest 5.1 executable; its overlapping output was discarded. All authoritative runs above explicitly used the installed Vitest 5.0.1 binary; package manifests and lockfiles were not changed for testing.

Existing warnings remain: Shapely's deprecated `resolution` argument, Starlette/httpx test-client deprecation and Vitest's future native config-loader warning. The two skipped tests require PyTorch, which was deliberately not installed. No model or dataset was downloaded.

The earlier Stage 6A geometry test's private-file dependency is now isolated by test-only monkeypatching of authored-mask provenance and an existing synthetic geometry profile. The test fails on unexpected metadata reads and does not write a fake `active-model.json`, load weights or change inference behavior. Its pass establishes geometry-test portability, not real checkpoint availability.

## Limits and remaining work

These checks cover deterministic SVG import, injected/oracle labels, geometry/persistence contracts and actual React callback behavior with rendering-heavy children mocked. Repository save/reopen uses `LocalProjectRepository` with `MemoryStore`. The callback harness does not replace a browser interaction study, real disk/SQLite failure tests, Windows/WebView2 packaging, offline inference or native backup/recovery verification.

The scale controls deliberately record a known limitation: a legitimate small cubby is present in the authored annotations and normalized plan but is removed by the existing physical-area export filter at 0.01 m/pixel; it survives at 0.02 and 0.04. Stage 7C retains both tiny legitimate and noise candidates as unresolved evidence without falsely claiming to distinguish them. The current changes expose these losses and preserve review evidence; they do not solve general small-room recognition or warrant relaxing noise controls automatically.

No real/private architectural plan, current neural checkpoint, historical CubiCasa inference cohort or as-built building reference was evaluated. No universal accuracy, regional generalization, construction readiness, human productivity gain or full 3D fidelity follows from these results. The next bounded evidence-gathering work is described in [the next milestone plan](AI_NEXT_MILESTONE_PLAN.md).
