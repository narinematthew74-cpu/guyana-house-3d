Training skeleton: `ai/ghai/baseline/` (features, pixel classifier, post-processing), `ai/ghai/resolution.py` (canonical scale), `ai/ghai/augment.py` (degraded copies), `ai/ghai/manifests.py` (frozen training manifests). CLI: `build-manifest`, `train`, `evaluate`, `robustness`. Models are written outside Git (`*.joblib` is ignored).

## Controlled Stage 4B pilots

The approved 2026-10-25 pilot session uses `ghai.pilots`, reusing the current U-Net, loss, extraction, annotation and 3D components. It never writes to `ai/runs`, changes the active pin, or changes production preprocessing. New experiment outputs require a new directory under `ai/experiments/stage4b/`; checkpoints are named by unique experiment/seed IDs. Epoch checkpoints are immutable, with a final `model.pt` copy of the monitor-selected epoch for evaluation.

The session is bounded to four runs, two epochs/32 updates per run, four CPU threads, 180 seconds per run and 720 seconds total. A watchdog stops the process on time or memory limits; nonfinite gradients/losses and excessive wall/window validation regressions stop the session. No GPU or paid service is used. Further or larger training requires a new approved scope.

From the repository root, using the existing local venv:

```powershell
# Reproduce the existing full benchmark before any optimizer is constructed.
& backend/.venv/Scripts/python.exe ai/tools/stage4a_benchmark.py --output .verification/stage4b/baseline-reproduction
& backend/.venv/Scripts/python.exe ai/tools/stage4b_baseline_gate.py --actual .verification/stage4b/baseline-reproduction/results.json --output .verification/stage4b/baseline-gate.json
& backend/.venv/Scripts/python.exe ai/tools/stage4b_data.py --output .verification/stage4b/data-audit

# This command trains: run only within an explicitly approved bounded session.
& backend/.venv/Scripts/python.exe ai/tools/stage4b_train.py --data .verification/stage4b/data-audit/data.json --baseline-gate .verification/stage4b/baseline-gate.json --output ai/experiments/stage4b/NEW-UNIQUE-SESSION
& backend/.venv/Scripts/python.exe ai/tools/stage4b_evaluate.py --data .verification/stage4b/data-audit/data.json --session ai/experiments/stage4b/NEW-UNIQUE-SESSION/session.json --output .verification/stage4b/NEW-EVALUATION
```

These session-specific commands also require the protected input snapshot at `.verification/stage4b/initial-state.json`, created before implementation and training. Receipts are not interchangeable across model/data/source versions. Existing output directories fail rather than being overwritten. The initial snapshot, dataset receipt and baseline receipt should be archived with experiment records when reproducing this session elsewhere.

Data auditing validates all 1,500 local training candidates, rejects bad geometry and duplicate/held-out overlaps, and records hashes and reasons without changing originals. It chooses 128 verified training drawings, 32 monitor drawings, and a disjoint 64-drawing development evaluation cohort. All 296 final-test drawings remain sealed; only their reservation metadata is used. Synthetic sources are evaluated separately and never mixed into pilot training.

Pilot input handling keeps the full source frame, with aspect-preserving resize/padding and orthogonal rotations/mirrors. It has no zoom or content crop; destructive crops and class-erasing resizes have regression tests. Baseline production cropping remains unchanged pending separate approval.

Recovery: inspect `session.json`, per-run `run.json`, logs and any `fatal-stop.json`. Keep completed epoch files and their SHA256s. Do not load `.writing` files. A stopped run is not automatically resumed or promoted. Re-evaluation of a completed checkpoint is read-only; another training attempt requires a new session directory and appropriate approval. The unchanged active production model remains the recovery option throughout.

See `docs/AI_STAGE4B_TRAINING_REPORT.md` for measured outcomes and limitations. Existing development renders cannot establish real-world, photographic or Guyanese/Caribbean generalization. No tool in this workflow promotes a model.
