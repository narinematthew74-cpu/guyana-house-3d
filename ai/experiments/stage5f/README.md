# Stage 5F: calibration and geometry evidence, no training

All code and results are isolated research artifacts. Production U-Net, YOLOX
checkpoint files, preprocessing, runtime payloads and saved user projects are
unchanged. CubiCasa-derived assets remain noncommercial research only.

The data are the exact Stage 5E revision 3 pools. Only 12 official-validation
monitoring drawings select thresholds and geometry settings. These monitoring
drawings were already used to select the Stage 5E checkpoint; they are not an
independent calibration-validation population. All 76 held-out layouts are used
for final A/B/C/D evaluation after `frozen-calibration.json` is exclusively created.

Stage 5E retained detections have already undergone NMS at IoU 0.5 and a 300-box
cap. This experiment calibrates those retained outputs and additional suppression
at IoU 0.25/0.5. It cannot recover discarded pre-NMS candidates or claim that
higher upstream NMS thresholds were tested. Nine fresh model cases matched
exactly; all 76 saved predictions and houses were re-scored/rebuilt. The first
fresh pass was deliberately stopped under high host latency, preserving partial
artifacts. This is recorded separately from full deterministic replay.

The finite policy is [protocol-v1.json](protocol-v1.json). The selected thresholds
are door 0.15 and window 0.25. Scores and geometric warnings are uncalibrated;
neither is an architectural probability. Existing openings are protected by
default; benchmark-only automatic IDs are explicitly unlocked. Rejected IDs and
source-region tombstones prevent re-adding deleted corrections.

Calibration/evaluation tools refuse overwriting their frozen outputs. Do not
delete the calibration seal to select again from test results. There is no Stage
5F training entry point and no permission to run further Stage 5E training.

Read [the report](../../../docs/AI_STAGE5F_CALIBRATION_REPORT.md) and the
[offline inspector](../../../.verification/stage5f/evaluation-v1/index.html).
The prototype is not deployed or recommended for deployment: recall loss and
remaining house-level errors require review.

Read-only verification and contracts:

```powershell
& backend/.venv/Scripts/python.exe tools/stage5f_verify.py
& .verification/stage5e/env/Scripts/python.exe -m pytest ai/tests/test_stage5f.py -q --basetemp=.verification/stage5f/pytest-NEW
```

Native tests use an explicitly isolated data directory. Controlled browser
performance tests use disposable profiles and the installed service's unchanged
files; experimental responses are intercepted only inside that test browser.
They do not add a persistent correction-store adapter or modify the desktop app.
