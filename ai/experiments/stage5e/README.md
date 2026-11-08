# Stage 5E: one controlled research detector pilot

Production U-Net, preprocessing, desktop payloads and project storage are unchanged.
The experiment is noncommercial research only. It must not enter a commercial build.

The Stage 5E authorization permits **one** pilot. The exclusive claim is stored at
`.verification/stage5e/pilot-claim.json`; it prevents automatic retry or resume.
Do not delete that claim or launch another run without a new authorization.

The final frozen pool is revision 3: 127 training sources, 12 monitoring drawings,
12 newly frozen test layouts, and the separate 64 legacy test examples. Known image
families, 31 sources with near-identical/conflicting instances and one source with
uncertain annotation coverage are excluded from the actual experiment. Original
datasets, annotations and official partitions remain unchanged. `pools-v2.json`,
`pools-v3.json` and the preceding snapshots record why source eligibility changed.

The isolated environment is `.verification/stage5e/env`, Python 3.12. It reuses the
existing backend CPU Torch/NumPy/OpenCV packages read-only through a path file;
it does not install or change those backend/system packages. The only additional
evaluation package is the pinned 77,570-byte pycocotools 2.0.11 Windows wheel.
The original YOLOX source commit, licence, download receipts and explicitly adapted
subset remain under `.verification/stage5e/vendor`. The official 7.7 MB pretrained
Nano asset is hashed and retained for research, without commercial rights clearance.

The model is the original depthwise YOLOX-Nano with two class predictors. Training
freezes the backbone/neck and all BN statistics; only head parameters adapt. Model
initialization transfers 636 compatible tensors and initializes six class-predictor
tensors. RGB images become BGR values in 0-255, preserving the upstream convention.
Native 1024 tiles retain complete targets in every accepted overlapping training
tile; any tile with partial targets is excluded in its entirety. Whole-image fitting
is a separate inference diagnostic, with exact rounded-axis transforms recorded.

The policy caps one CPU run at 120 updates or 900 seconds, with resource checks and
a watchdog. It saves checkpoints every 30 updates and selects only on monitoring
macro native F1 and validation loss. Both test cohorts stay outside optimization and
threshold choice. A global monitoring-selected cutoff is used for both test modes.
COCO AP is evaluated separately from the existing polygon-based native F1 metric.

The completed experiment can be inspected without training:

```powershell
& .verification/stage5e/env/Scripts/python.exe ai/tools/stage5e_audit.py
& .verification/stage5e/env/Scripts/python.exe -m pytest ai/tests/test_stage5e.py -q --basetemp=.verification/stage5e/pytest-NEW
& backend/.venv/Scripts/python.exe tools/stage5e_desktop_verify.py
```

Evaluation/report tools refuse existing output directories where necessary. Preserve
the sealed report and use a fresh version for any approved future comparison. A new
training experiment needs a new authorization, identifier, policy, independent data
check and compute budget; the existing claim must remain as evidence of this run.
Source configuration and saved model states support reproduction, but optimizer
continuation is intentionally not provided. Do not interpret one seed as proof of
repeated improvement or broad architectural/generalization performance.

Completed result: one 120-update CPU head pilot, 692.405 wall seconds, selected
checkpoint SHA256 `cdf098b933b83868b41dc64fb17e2f28b88363d3b690951d2ee6d2f4a53919fb`.
Tiled F1 improved for doors/windows on both held-out cohorts, but door precision
fell and the isolated hybrid wall-occupancy IoU regressed. Deployment is not
recommended. Read [the report](../../../docs/AI_STAGE5E_DETECTOR_REPORT.md) and
[offline inspection gallery](../../../.verification/stage5e/detector-evaluation-v1/index.html).
Production weights, preprocessing and desktop payloads remain unchanged. Stop
for review; the original one-run authorization is consumed.
