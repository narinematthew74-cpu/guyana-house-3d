# Stage 5B: original-drawing integration and evaluation

**No training is authorized by these tools. No checkpoint is selected or replaced.**
The draft [research-pilot-proposal.json](research-pilot-proposal.json) requires annotation/family review and a new explicit approval. Its output would remain research-only, ineligible for commercial production under the existing dataset policy.

Run from the repository root using `backend/.venv/Scripts/python.exe`. The production pin stays in `ai/runs/active-model.json`. Every output directory must be a new version; retain incomplete attempts for diagnosis rather than overwrite evidence.

## Sources and immutable partitions

Follow [the official acquisition procedure](../../../docs/AI_STAGE5B_CUBICASA_SETUP.md). Retain the ZIP, published MD5, locally recorded SHA256, license notices and acquisition receipt. Official archive: CC BY-NC-SA 4.0; repository notice: CC BY-NC 4.0. Never infer commercial rights from a mirror.

The completed originals are `ai/datasets/public/research_only/cubicasa5k/raw-stage5b-v1/cubicasa5k/`. Main converted output is `converted-stage5b-v2/`; the earlier v1 is incomplete. Canonical train/validation/test lists remain 4200/400/400 and are copied byte-for-byte. `stage5b-cubicasa-v1.json` is an additive exclusion ledger protecting all 800 official validation/test sources; it is not a ResPlan rendering manifest.

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage5b_validate.py --raw ai/datasets/public/research_only/cubicasa5k/raw-stage5b-v1 --acquisition ai/datasets/public/research_only/cubicasa5k/acquisition-stage5b-v1/acquisition.json --output ai/datasets/public/research_only/cubicasa5k/converted-NEW
```

Conversion uses official native `F1_scaled.png` polygon coordinates, not a guessed SVG viewBox scaling. The generic legacy SVG adapter is not this audited original-drawing path. Unsupported categories, source group IDs and room subtypes remain in metadata/raw SVGs. Invalid references make the affected metrics unavailable; no automatic polygon repair. The unusually large source is separately audited by `ai/tools/stage5b_large_source.py`, with `--converted` and a new `--output`; it does not join training or the 64-case evaluation automatically.

## Frozen evaluation

The first 64 official test IDs in SHA256(`stage5b-v1:` + source ID) order were frozen before inspecting their annotations. Main production inference runs on the original PNG, with unchanged adaptation, input size, extraction and reconstruction. Captured exact transforms map predictions to a whole-frame reference raster of at most 1024 pixels per edge. The reference resize is for scoring/display, not a production preprocessing replacement. All Space subtypes, including Outdoor, collapse to the existing generic room class; no room-type accuracy is claimed.

```powershell
& backend/.venv/Scripts/python.exe ai/tools/stage5b_evaluate.py --converted ai/datasets/public/research_only/cubicasa5k/converted-stage5b-v2 --production-only --output .verification/stage5b/evaluation-NEW
```

Omit `--production-only` to evaluate the same selected model plus the preserved Stage 4B uniform pilot sequentially. `--model-id` permits separate read-only workers. The 2400-second default is per worker, with four Torch threads, one OpenCV thread and resource checks. Increase neither evaluation scope nor resource limits silently. Never call train/first-run/select-model to reproduce this stage.

Completed paired results and offline gallery: `.verification/stage5b/real-evaluation-final/`. Both models have identical 64 source identities, input hashes and exact preprocessing matrices. `results.json` contains all per-example eligibility, matches, confidence sources and reconstruction diagnostics. `summary.json` contains aggregate/style comparisons. Open `index.html` locally; no server or external services are needed.

```powershell
node tools/stage5b-viewer-smoke.mjs .verification/stage5b/real-evaluation-final
```

Use a new version for repeat evaluation. The collector `stage5b_merge_evaluation.py` is specific to the retained Stage 5B worker paths and should not be used as a general launcher. Inference failures remain in denominators; invalid houses do not disappear from reconstruction scores.

## Desktop repair and recovery

`tools/desktop.mjs` synchronizes verified generated resources after successful builds/bundles. `tools/runtime_identity.py` detects stale frontend/Python/model mixtures; `tools/sync_desktop_runtime.py` additionally compares current production sources and preserves the previous build-tree runtime before replacement. It excludes experimental research modules and datasets from the commercial app payload.

Close build-tree applications before bundling. Use the existing `Start Desktop.cmd`, `Start Viewer.cmd` and build workflows. To recreate a portable artifact, use `tools/package_portable.py --help`; it verifies the release payload and requires a new archive filename. Normal Windows extraction can exceed MAX_PATH in unused Torch headers; the containment-checked test extractor uses Win32 extended paths without changing system settings. Extract end-user archives to a short path with a long-path-capable extractor.

Known-working `desktop-runtime/stage3/` remains unchanged. The old release runtime is retained in `frontend/src-tauri/target/release/runtime.previous-*`; use a complete preserved app/runtime pair for recovery, not mixed files. Project directories and backups are never rollback targets. The production model needs no recovery because it was not modified.

Research images/overlays, logs and full datasets are gitignored and must not enter commercial assets or distributable packages. Keep source rights and attribution with any separately shared research evidence. See [the report](../../../docs/AI_STAGE5B_DATASET_REPORT.md) for measured results, rejected conversions and limitations.
