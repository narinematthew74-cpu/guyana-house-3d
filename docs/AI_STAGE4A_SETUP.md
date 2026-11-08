# Stage 4A local preparation tools

Run these commands from the repository root in PowerShell. They do not train, download datasets, select models, or rebuild the packaged desktop application.

## Diagnose the existing development environment

```powershell
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
& backend/.venv/Scripts/python.exe tools/ai-environment-doctor.py --infer --output .verification/stage4a/doctor.json
& backend/.venv/Scripts/python.exe tools/ai-environment-doctor.py --infer --native-threads --output .verification/stage4a/doctor-defaults.json
```

The doctor checks package consistency, a single OpenCV provider, native file hashes, CPU/CUDA availability, representative OpenCV operations, and actual selected-model inference. Its bounded thread profile affects only that diagnostic process. `--native-threads` retains the normal thread settings. Supplying a known width is necessary to test complete reconstruction rather than recognition without physical scale.

The observed package versions are in `ai/environments/windows-py312-observed.lock.txt`. This is an exact version snapshot, **not** a wheel hash lock or proof that every package remains available online. The development and packaged runtime are separate; never install into `desktop-runtime/stage3/runtime/python` to repair development dependencies.

`ai/environments/windows-py312-cpu.hashes.txt` pins the archived Windows wheels by SHA256. The local wheel archive is `.verification/stage4a/wheelhouse/`, including its `sha256.json` inventory. Preserve that directory separately if offline recreation is needed; it is deliberately excluded from source control and source-only checkpoints. `tools/archive-ai-environment.py` checks that the wheelhouse exactly matches the current environment's distributions, emits the hash lock, and can create and test a separate venv with `--fresh`.

For a separate clean local environment, use an installed Python 3.12.10 interpreter, preserving `backend/.venv` until verification succeeds:

```powershell
& backend/.venv/Scripts/python.exe -m venv .venv-ai-preparation
& .venv-ai-preparation/Scripts/python.exe -m pip install --no-index --find-links .verification/stage4a/wheelhouse --require-hashes -r ai/environments/windows-py312-cpu.hashes.txt
& .venv-ai-preparation/Scripts/python.exe -m pip check
& .venv-ai-preparation/Scripts/python.exe tools/ai-environment-doctor.py --infer --output .verification/stage4a/clean-doctor.json
```

A clean recreation must pass the doctor before being used. If the wheel archive is unavailable, first obtain the exact Windows/Python-compatible wheels using the version snapshot, then verify each against the hash lock before installation. Confirm that Torch imports as the intended CPU/CUDA build; version pins alone do not encode the build provenance. No global Python changes are required.

OpenCV publishes four mutually exclusive wheel providers sharing the `cv2` namespace. This application needs one headless provider; installing a second provider is not a repair. If diagnostics identify a collision or damaged native binary in a disposable development venv, uninstall all four providers **in that venv only**, reinstall the locked headless version, run `pip check` and the doctor again. Do not do this to a healthy environment merely because an old log contains an OpenCV exception. [OpenCV packaging guidance](https://pypi.org/project/opencv-python-headless/).

## Stage a permissioned dataset without changing it

```powershell
$env:PYTHONPATH = 'ai'
& backend/.venv/Scripts/python.exe -m ghai.preparation ingest --raw D:/permissioned/source-v1 --receipt D:/reviews/source-v1.json --output .verification/datasets/source-v1
& backend/.venv/Scripts/python.exe -m ghai.preparation audit --manifests .verification/datasets/source-v1/manifest.json .verification/datasets/other-v1/manifest.json --output .verification/datasets/cross-source-audit.json
```

Start with `ai/experiments/stage4a/receipt.example.json`; replace every placeholder after checking the exact archive's license, original drawing rights, annotation semantics and official partitions. The receipt references a local, hashed permission evidence file inside the source root. A filled receipt is a recorded review, not a grant of rights. It does not authorize a download or training. No Stage 4A command downloads anything.

CubiCasa format is `cubicasa5k-svg` with dataset ID `cubicasa5k`: all three official split lists and every paired `model.svg` / `F1_scaled.png` are required. Existing semantic mappings are reused; every source label must be explicitly mapped or retained as null in the receipt. Polygon coordinates support nested affine transforms and SVG viewBox alignment; without a viewBox the explicit pixel viewport must match the image. Paths, curves, nested viewports and compound-hole SVG constructs are not a general CAD parser: the staging wrapper rejects unsupported geometry constructs for review rather than claiming complete coverage.

FloorPlanCAD support is **conditional support for a reviewed COCO pixel export**, not a native CAD converter. Specify `coco-pixel-export`, exact source-label mappings, `image-pixels`, annotation semantics, canonical per-image splits and building-family groups. Polygon parts and boxes are retained with source IDs; RLE, unsupported transforms, unknown coordinate units, orphan identities and unreviewed labels fail. A symbol box is never silently treated as a filled wall mask. Outputs are `examples.jsonl` plus a versioned manifest, with `trainingAuthorized: false` and no training masks.

Cross-source audit is mandatory before future dataset preparation. Hashes and rotated perceptual hashes flag exact and near duplicates; manual building-family grouping remains necessary. Similarity screening can have false positives and false negatives. The existing Stage 2 frozen-source exclusion guard remains active in the training collector. Do not move staged research files into production prepared-data directories.

## Offline preprocessing and release gates

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage4a_benchmark.py --output .verification/stage4a/preprocessing-new-version
& backend/.venv/Scripts/python.exe ai/tools/stage4a_audit.py --output .verification/stage4a/history-new-version
& backend/.venv/Scripts/python.exe -m ghai.preparation gates --baseline baseline-reviewed.json --candidate candidate-reviewed.json --output .verification/stage4a/gate-result.json
```

Use a new results directory for each preprocessing comparison. Defaults compare both existing checkpoints on two frozen development-validation ResPlan renders and two freshly generated synthetic sources, with 11 capture variants and four preprocessing methods. Variants are correlated, not independent examples. No final-test images are opened. Summaries separate real-derived geometry renders from synthetic plans; overlays support inspection. Production-style registered preprocessing is a replay using rounded transform metadata, not bit-for-bit end-to-end production preprocessing.

The gate input contract is exercised in `ai/tests/test_stage4a.py::gate_records`. Missing identities, missing/nonfinite metrics, unverified prerequisites, insufficient independent regional coverage or critical-class regression fail. Evidence flags must be supported by reviewed reports; self-asserting them is not a leakage audit. Thresholds and required cohort sizes are proposals awaiting review, not statistical guarantees. Gates always leave training and model promotion unauthorized, even when evaluation passes.

`reconstruction --house <house.json> --footprint <truth.json> --output <report.json>` optionally compares an independent footprint. Truth must use house-frame metres and the same wall-centreline enclosure convention as the predicted envelope; pixel masks or exterior wall-face boundaries require a reviewed conversion first. Without compatible reference data, omit `--footprint` and report diagnostics only. `--review <review.json>` adds correction audit counts, not measured human time.

Future experiment protocol and experimental category readiness are in `ai/experiments/stage4a/`. No experiment runner or training command was added. Stage 4B requires explicit approval and a separately agreed compute budget.
