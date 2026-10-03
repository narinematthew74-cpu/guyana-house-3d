# Training runs (`ai/runs/<run_id>/`)

Created by `python -m ghai train`. Nothing here is committed except this README: checkpoints,
logs, overlays and predictions stay on the machine that trained them.

Each run folder holds:

- `run.json` — datasets (prepared checksums + upstream versions), licence lineage, git commit,
  configuration, architecture, seed, split counts, hardware, duration, per-epoch history,
  evaluation summaries and any logged test-set evaluations
- `train.log` — the console output
- `model.pt` (best on validation) and `last.pt`
- `eval-validation.md/json` (and `eval-test.*` after a logged `--final` run)
- `visualizations/<split>/*.png` — input | ground truth | prediction | errors
- `predictions/<split>/*.prediction.json` and `inference/` outputs of `infer`
