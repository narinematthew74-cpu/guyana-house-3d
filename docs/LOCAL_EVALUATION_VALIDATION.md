# Local evaluation handoff and offline review — independent validation

Executed 2026-11-09 UTC (2026-11-08 in Guyana) on `research/local-evaluation-handoff`, following the coverage-isolation baseline `d4ffdb6`. This milestone adds explicit local intake/preflight, an offline evidence viewer and a geometry-only review ZIP. It does not change the production importer, train/promote a model, upload private files or validate a Windows installation.

## Result

Final selected AI gate: **618 passed, three skipped, zero failures/errors**, exit 0 in **23.765 seconds** after final source freeze. Its **621 collected cases** include the previous selected coverage/geometry/trace regressions, **121 owner tests** for this milestone and **34 independent cases: 33 passed and one explicitly skipped local-browser test**. The other two skips require unavailable PyTorch. The actual inline JavaScript runs in separate Node DOM/event tests; lead-performed real cloud-Chromium observations are recorded below.

The independent local CLI runs produce the expected **partial / exit 2** oracle control and **blocked / exit 2** missing-pin model attempt. Both retain all three authored cases, produce verifiable review packs, and preserve the exact bytes of selected sources, manifests, the pin/model fixtures and the explicitly protected project. No genuine drawings or real neural checkpoints were evaluated.

## Independent inputs and contracts

[Original scenario JSON](../ai/tests/fixtures/local-evaluation/independent-review-scenario.json) · [Original Cedar source-frame SVG](../ai/tests/fixtures/local-evaluation/cedar-review-plan.svg) · [Independent tests](../ai/tests/test_local_evaluation_independent.py) · [DOM/event harness and limits](../ai/tests/fixtures/local-evaluation/independent-README.md)

The reviewer authored two room outlines, a divider and an excluded candidate in a 240×160 prepared frame, with a known half-scale transform from a 480×320 source frame. A blocked case and a conversion-failed case with unknown source registration remain selectable. These are illustrative saved-evidence records, not neural predictions. The fixture also contains deliberate script-closing text and artificial source/model/cache/path sentinels to test safety and export policy.

All model-selection tests use **inert identity-test bytes**, never loadable weights. An older selected run and a newer research run exercise pin behavior. Temporary projects and sources are owned synthetic fixtures. No user project, installed model or private drawing is altered by these tests.

| Area | Independent executed checks |
|---|---|
| Existing model identity | Missing/stale pin, changed checkpoint bytes, unsafe run ID and protocol input-size mismatch block with a specific reason. An existing valid older pin wins over a newer research run and an environment override. Model loading remains explicitly untested. |
| Bounded discovery and rights | Explicit absolute/traversal/Windows-drive paths and escaping symlinks are refused. Directory selection is nonrecursive. Unknown or denied evaluation rights produce zero source opens observed across `Path.open`, built-in `open` and Pillow image opening. |
| Intake identity and uncertainty | Expected source hashes are retained on mismatch. Unknown class completeness and scale remain unknown rather than guessed. Preparation leaves input bytes unchanged. |
| Integrity proof | Same-length tampering of a protected project is detected by content hash. Actual wrapper runs verify unchanged input/pin/project bytes, not just timestamps. |
| Offline safety | Script-closing report text remains JSON/text content. The generated executable script matches its CSP hash; external scripts and network connections are prohibited. Duplicate cases, nonfinite coordinates and contradictory declared frame sizes are refused. |
| Actual viewer logic | Execute the generated inline script in Node with native-like selects, events and SVG elements. Switch cases/arms, overlay and separate views, class/layer filters, candidate focus/fit and source/prepared frames. Check inverse coordinates exactly and keep blocked/unknown-frame cases visible. |
| Pairing restrictions | Different prepared registrations fall back to separate panels; a common verified source frame can still map each arm using its inverse. Different source identities block both overlay modes even when sizes/matrices happen to match. |
| Portable review boundary | ZIP contains exactly `manifest.json`, `report.json`, `review.html`. Artificial raw source/model/cache bytes, absolute paths and free diagnostic text are absent. Derived roof `ridgeAxis: z` survives. All three case statuses remain present. |
| ZIP verification/unpacking | Refuse traversal/extra entries, duplicate entries, changed bytes/hashes, oversized entries, symlink entries and trailing data. Verify before unpacking. Existing ZIP files, including empty ones, and existing output directories are preserved. |

## Meaningful interaction evidence

The [independent Node harness](../ai/tests/fixtures/local-evaluation/node-dom-review-harness.js) extracts the **actual executable inline script** from generated HTML. It does not copy the implementation's rendering logic. It supplies the DOM methods/events used by that script and examines the resulting element tree and SVG attributes.

The checks establish that controls change rendered evidence rather than only labels: room filtering yields four room polygons, wall filtering yields two, hiding geometry removes them, hiding A removes A's outline, candidate focus changes the viewBox and Fit restores it. Switching to the source frame doubles the authored coordinates from `(12,12)…(116,12)` to `(24,24)…(232,24)` and sets a 480×320 viewBox. Selecting blocked or unknown-frame cases disables unavailable source registration and never invents coordinates. Network traps record zero requests; injected report text never executes.

This is **not a real browser, layout, accessibility, keyboard/pointer or CSP-enforcement test**. Static tests independently check escaping and the exact executable-script CSP hash. The installed Playwright package has no Chromium, Firefox or WebKit binary, and no browser executable was found on the local PATH. No browser or dependency was installed.

The engineering lead also exercised the generated viewer in **real cloud Chromium** through the temporary managed preview at `terminal.local`. Observed desktop checks passed: A/B overlay, switching to the known EXIF-oriented 1000×600 source frame through a 0.5 transform, a layer checkbox removing actual SVG geometry, B-candidate focus at 5.3×, and a blocked case clearing geometry, disabling source/focus controls and showing the missing-checkpoint message. The lead then repeated the controls in a **375 CSS-pixel iframe** with no horizontal overflow (reported document width 375). The tested synthetic fixture HTML had SHA-256 `f46b8cfa42d8e82b602a491e43bce3ad5950a8d3e5d05aeee43b8ece1ad99315`. These observations validate those browser flows independently of the Node simulation. They do not execute the local Windows launcher, WebView2, installed application, physical touch device or native local browser. Exact file-origin behavior remains separate from that managed preview.

## Review findings and fixes

A real independent regression was reproduced twice: building a ZIP from valid JSON with naturally ordered diagnostic count keys succeeded, but verifying that same ZIP failed with “HTML differs from the supported offline renderer.” The report file was canonicalized with sorted keys while its original embedded HTML data retained insertion order. Regeneration therefore produced different bytes. The package builder now renders from the same canonical JSON-normalized object used by verification. The verifier remains strict; its HTML comparison was not weakened. The independent build/verify/unpack test now passes.

Read-only review also found a derived-geometry allowlist typo: valid HouseModel roof axis `z` was omitted while unsupported `y` was accepted. The owner corrected the enumeration, and the independent package fixture verifies `z` preservation. This was a reviewed source discrepancy, not a fabricated neural-performance failure.

Model/configuration fixture sanity was maintained as the preflight contract was finalized: inert run records include the supported explicit architecture/base/input/channel metadata. Invalid fixture metadata is not counted as a product defect or as proof that pin validation works.

The **raw local HTML** and the **portable ZIP** have different privacy boundaries. Raw local review may retain free diagnostic/error text, including local path details. It is a private troubleshooting artifact. The ZIP strips free text and raw file/provenance fields, aliases unsafe identifiers and retains only allowlisted geometry, status counts and metrics. Removing images does not make the design anonymous; derived geometry and stable identifiers can still disclose a private building. Nothing is uploaded automatically.

ZIP hashes establish internal integrity and supported-format consistency, **not sender authenticity**. Receipts explicitly retain `integrityOnly: true` and `authenticityVerified: false`. An unsigned self-consistent bundle is not authenticated evidence from a trusted sender.

## Actual wrapper calls

The independent tests invoke fresh Python processes through the actual module:

```sh
PYTHONPATH=ai /workspace/scratch/ecd5c536460b/test-venv/bin/python \
  -m ghai.realworld.coverage_local run \
  --repo-root /temporary/owned-repository \
  --protocol /temporary/owned-repository/ai/experiments/coverage-isolation-v1/protocol.json \
  --manifest /temporary/authored-inputs/manifest.json \
  --private-root /temporary/authored-inputs --out /temporary/new-output \
  --mode oracle --protect-file /temporary/owned-repository/projects/owner-project.json
```

The second invocation uses `--mode model` with its pin deliberately absent. It blocks rather than selecting the newer run. Both cases inspect `local-run.json`, `execution/report.json`, the verified ZIP and before/after fingerprints. Oracle mode invokes only authored-mask/E0 controls; the model-blocked mode never invokes the engine. All three original source cases remain represented.

No native `.cmd`, Windows interpreter or installed desktop application was executed. The [Windows handoff](LOCAL_EVALUATION_HANDOFF.md) is a documented local workflow requiring the user's real environment and authorized assets, not a completed native acceptance test.

## Final validation command and evidence

Use the existing isolated test environment. The final gate includes the previous selected geometry/identity/trace/model-selection/coverage suites and all new local-stage tests:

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
  ai/tests/test_coverage_isolation*.py ai/tests/test_coverage_intake.py \
  ai/tests/test_coverage_local.py ai/tests/test_coverage_review.py ai/tests/test_coverage_review_bundle.py \
  ai/tests/test_local_evaluation_independent.py -q -ra
```

Actual execution adds dedicated `--basetemp` and `--junitxml` paths under `/workspace/scratch/ecd5c536460b/validation-logs`.

| Evidence | Result |
|---|---|
| `local-evaluation-final.log`, `local-evaluation-final.xml` | Final selected gate: 618 passed, three skipped, zero failures/errors, exit 0, 23.765 seconds |
| `local-evaluation-final-summary.json` | Parsed complete JUnit result and exact three skip reasons; terminal stdout ended during progress, so JUnit plus process exit is authoritative |
| `local-independent-final-target.log/xml` | Earlier independent integration: 33 passed, one local-browser skip, 4.02 seconds |
| `local-rights-spy.log` | Three focused tests passed after strengthening source-open observations |
| `local-independent-second.log`, `local-zip-repeat.log` | Preserved valid-ZIP self-verification failure before canonical render fix |

`compileall`, Node syntax checks for the actual viewer and independent harness, and `git diff --check` passed. A source comparison against `d4ffdb6` confirms no edits to production `nn/infer.py`, `nn/extract.py`, `normalize.py`, `to_house.py` or the frontend.

These runs overlap; their test counts must not be summed as independent coverage. The earlier coverage milestone's 464 passed/two skipped and frontend's 714-test/build result are historical baselines, not new executions for this local-stage report. No frontend change requires relabelling those results.

## What remains unvalidated

- Actual Windows execution of the launcher, installed Python/PyTorch and selected real checkpoint; checkpoint hashes/configuration alone do not prove deserialization or inference compatibility.
- Native WebView2/desktop packaging, offline installed-app import/edit/save/backup/recovery and Windows-specific file behavior.
- Genuine permissioned diagnostic drawings, independently reviewed architectural labels/scale, real recognition accuracy, human correction effort or as-built/3D fidelity.
- Full browser layout/accessibility/file-origin behavior beyond any separately recorded lead observation.

The current result is an inspectable, bounded handoff with honest blockers and portable private review evidence. It does not establish universal or 100% floor-plan interpretation, and it does not authorize model promotion or public deployment.
