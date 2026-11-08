# Recognition benchmark data and runs

This extends the existing dataset registry and prepared `TrainingExample` format. It does not download data, train, update run records, or select a checkpoint.

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH='ai'
backend/.venv/Scripts/python.exe -m ghai.benchmark --verify
backend/.venv/Scripts/python.exe -m ghai.benchmark --run
```

`AI Benchmark.cmd` runs the full comparison. Each invocation creates an immutable timestamp/protocol-hash directory in `.verification/stage2/`, containing `protocol.json`, copied manifest, full results, compact summary, and `index.html`. Open `index.html` locally: it needs no service, CDN, or internet. Both checkpoints use exactly the same examples. `--limit 2` is a smoke check, never a substitute for the full report.

```powershell
backend/.venv/Scripts/python.exe ai/tools/reproduce_benchmark.py .verification/stage2/RESULT_DIRECTORY
node tools/benchmark-viewer-smoke.mjs .verification/stage2/RESULT_DIRECTORY
```

Reproduction checks three spread-out examples per checkpoint by default, comparing the complete inspection JSON exactly (including matches, confidence and deterministic HouseModel). It verifies hashes of recorded numerical pipeline source files and checkpoint files. The display-only `viewer.py` revision is recorded separately; it does not affect measured outputs. It does not claim that a repeated subset proves a second full evaluation. Environment and thread count are recorded; results on other PyTorch builds/hardware may need numerical tolerance review.

The existing `AI Dataset Tools.cmd` also offers **B** to run the comparison and **E** to verify the frozen set. Neither option trains a model.

For deeper diagnostics, `ai/tools/audit_oracle_extraction.py RESULT_DIRECTORY` runs perfect annotated masks through geometry extraction; `ai/tools/compare_resume_checkpoints.py RESULT_DIRECTORY` compares terminal snapshots on a fixed 60-example subset. `ai/tools/report_stage2_benchmark.py RESULT_DIRECTORY` renders the report from completed measured results. These tools do not start training.

## Sources, annotation validation and splits

- `sources.json` records the Stage 2 rights/format audit, exclusions, and regional gaps. The authoritative public source records remain in `ai/datasets/registry/public-datasets.json`, with their existing license evidence, upstream lineage, review flags, and adapters.
- `manifests/stage2-v1.json` freezes 298 **validation**, not final test, examples with image, mask, annotation and source-group identities. Four synthetic capture variants are held separately as diagnostics from one generated house. They are not independent real houses.
- `manifests/final-test-reservations-v1.json` is a training-exclusion ledger for the 296 sealed final-test source groups and their existing fingerprints. It reads annotation metadata only, never final-test images/masks. It is not a runnable evaluation manifest. The training collector checks it alongside the development benchmark manifest, so changing a final-test example's split cannot make it eligible for training.
- Freeze refuses annotation validation errors, within-benchmark exact duplicates, and exact or existing orientation-aware near-fingerprint overlaps with public training. Existing preparation already groups/deduplicates layouts across splits. Verification checks file and annotation hashes and rechecks training exclusion. Original test pixels are never opened.
- The existing training collector now checks frozen manifests before sampling training rows. Feedback replay also checks them after its existing held-out checks. Reserved image bytes, ids, dataset/source groups and available mask fingerprints are blocked even if their split is relabelled. Keep manifests in source control and do not delete them to bypass a failure.
- Original source IDs/building groups must remain intact across derivatives. Fingerprints are a useful safeguard, not proof that all arbitrary redraws can be detected. New scans/photos/revisions of the same building must share its reviewed house group. The existing house registry and feedback split ledger support those group assignments.
- No new data belongs in the frozen manifest by editing it in place. Review source rights and format, validate annotations, check duplicates, then freeze a new manifest version. Existing result manifests and hashes remain available for historical comparison.

## Adding permissioned Guyanese drawings

Use the existing source/house registry and `TrainingExample` schema. Record the owner's permission evidence, permitted purposes (evaluation separately from training), source, country, capture type, house identity across revisions/sheets, and reviewer. Keep private drawings outside Git. An `evaluation_only` string alone is not permission evidence. No permissioned local plans were available for this release.

Annotate wall bands and reviewed centerlines/junctions; opening instances and their supporting wall ids; individual rooms with holes and shared boundaries; exterior footprint; verified dimension anchors and units; floor level/alignment. Mark annotation completeness per task so missing labels cannot be treated as negative examples. Have a second reviewer resolve disagreements before scoring. Preserve unsupported stair/column/roof labels using the existing extensible taxonomy; do not coerce them into walls or rooms.

Coverage must distinguish residential/commercial/mixed use; small/large area (state scale confidence); floor/storey count; digital/scan/photo; resolution and blur; wall type/thickness/style; opening symbol; room arrangement; region and drafting convention. Include elevated houses, undercroft columns, verandas, porches and exterior stairs. The present rendered South Asian subset cannot fill these categories.

New source adapters should preserve source instance IDs, coordinate transforms, holes and relationships, and provide per-task completeness flags. Until an audited source has such an adapter, keep it listed as pending; never infer ground truth from the model's own output. The present runnable freeze command targets the available ResPlan dataset, while the existing registry/adapter system supplies the multi-source management foundation.

## Metric interpretation

`summary.pixel` comes from the existing confusion-matrix implementation. `nativeInstances` matches doors/windows/rooms against original source polygons, one-to-one at IoU >= 0.5, retaining missed ids, extra ids and matched center errors in pixels. It can differ substantially from the existing `oracleDiagnostics`, whose object/geometry ground truth is passed through the same extractor as predictions. Neither set establishes correct supporting-wall associations.

Boundary distances are symmetric mean distances between raster boundaries; tolerance agreement uses 2 pixels. Wall-width error is a coarse difference of median distance-transform ridge widths, not physical structural thickness. Reconstruction wall occupancy back-projects actual generated wall bands, cuts opening spans at plan level (including windows), restores sheet origin, and compares with the annotated wall mask. This is occupancy fidelity, not footprint or topology accuracy. House validity means schema/geometric consistency, not agreement with the original building.

The public vectors have estimated scale; metric dimensions are not independently verified. Do not call oracle endpoint error or supplied width an absolute dimensional accuracy measurement. Native ground-truth wall graphs, floor footprints, wall associations and 3D heights are not currently available in a reliable shared scoring representation; these remain unmeasured, explicitly documented in the main report.

## Tests without training

Some legacy tests train models in temporary folders. Under a no-training instruction, exclude them:

```powershell
backend/.venv/Scripts/python.exe -m pytest ai/tests --ignore=ai/tests/test_fine_tuning.py --ignore=ai/tests/test_feedback_training.py --ignore=ai/tests/test_cv_pipeline.py
```

The new benchmark tests exercise scoring and leakage without optimizer steps. Existing feedback guard tests can also be invoked individually by node id, without invoking the file's training tests.
