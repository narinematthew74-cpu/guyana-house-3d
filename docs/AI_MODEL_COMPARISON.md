# Model comparison — 2026-10-09

Serving decision: keep `R20261003-124349-commercial_compatible-quick` selected. The new fine-tuned checkpoint is retained as an experimental candidate. Public rendered-plan object scores improved, but the image diagnostic set did not demonstrate an overall improvement and exposed window-count regressions. Neither checkpoint has demonstrated reliable accuracy on Guyanese floor plans.

## Training

Candidate: `R20261009-103214-commercial_compatible-quick`, initialized from the selected model. ResPlan supplied 1,500 training plans and 298 validation plans. Training ran on CPU with four threads, a 0.0003 learning rate and a 45-minute limit. Five epochs were recorded, with the last stopped during training at the time limit; the best checkpoint was epoch 2. Recorded training duration: 2,741.4 seconds. The candidate's 296-example test split remains held out; it was not used to choose a serving model.

Parent checkpoint SHA256: `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. Dataset lineage, attribution and release-review flags are inherited by the candidate. Model selection is separate from commercial release approval.

## Same-pipeline validation on 298 public plans

Both checkpoints were evaluated with the current extraction pipeline. Pixel IoU measures segmentation overlap; AP50 and object F1 compare detected objects with the same extraction applied to the ground-truth mask, using IoU of at least 0.5. Geometry metrics also use this extracted ground truth, so they isolate segmentation errors rather than measuring all extraction-rule errors. These are rendered public vector plans, not an independently labelled Guyanese sample.

| Metric | Selected model | Candidate |
| --- | ---: | ---: |
| Foreground pixel mean IoU | 0.7942 | 0.7938 |
| Wall pixel IoU | 0.8383 | 0.8039 |
| Door pixel IoU | 0.6818 | 0.7213 |
| Window pixel IoU | 0.7181 | 0.7089 |
| Room pixel IoU | 0.9385 | 0.9413 |
| Door AP50 | 0.7982 | 0.8730 |
| Window AP50 | 0.8268 | 0.8279 |
| Wall object F1 | 0.9352 | 0.9473 |
| Door object F1 | 0.8451 | 0.9043 |
| Window object F1 | 0.8727 | 0.8715 |
| Room object F1 | 0.8741 | 0.9135 |
| Wall geometry recall | 0.8957 | 0.9189 |
| Wall geometry precision | 0.9307 | 0.9485 |
| Wall endpoint error (metres) | 0.0426 | 0.0485 |
| Valid constructed house fraction | 1.0000 | 1.0000 |

Structured validity does not prove that a house matches the drawing. Training-time validation mean IoU uses a different evaluation path and should not be compared directly with these extracted-pipeline metrics.

## Image diagnostics

The six-image set contains two drawings of unknown provenance with incomplete ground truth and four variants of one generated test drawing. It is a diagnostic set, not six independent real houses. The unknown-provenance drawings were evaluated only and were not used for training.

Both checkpoints produced four valid and three usable houses out of six with image preparation enabled. Missing scale inputs prevent houses from being built for the two unknown drawings. Both checkpoints found only one of the eight expected doors in RP001; the expected count itself is not independently verified.

The generated drawing has expected counts of 7 doors, 9 windows and 7 rooms:

| Image | Selected doors/windows/rooms | Candidate doors/windows/rooms |
| --- | --- | --- |
| RP003 clean | 7 / 9 / 7 | 7 / 9 / 7 |
| RP004 scan | 7 / 9 / 7 | 7 / 8 / 7 |
| RP005 unrealistic camera | 7 / 6 / 7 | 8 / 6 / 7 |
| RP006 realistic camera | 6 / 8 / 7 | 7 / 7 / 7 |

The candidate corrected one missing door in RP006 while losing a window there and in RP004, and added an extra door in RP005. Without image preparation, valid-house output fell from four to three out of six; neither checkpoint produced usable houses in that mode. These mixed results do not support replacing the selected model for image imports.

Full machine-readable reports and checkpoint files are under `ai/runs/` (local, ignored artifacts); browser verification reports are under `.verification/`. Reproduce public evaluation with `python -m ghai evaluate --run <run>` and image diagnostics with `python -m ghai realplan eval --run <run>` from `ai/`.

## Application verification

Frontend: 526 tests passed; type checking, lint and production build passed. Backend: 22 tests passed. AI: 255 tests passed and one was skipped in the final full run. Total: 803 passing tests. The production npm dependency audit reported zero vulnerabilities; dev-only lint dependency advisories remain.

Browser checks passed for real local AI inference, corrections, feedback export, autosave/reload, cloud project/source-image restoration in a fresh browser and owner isolation. Cloud checks used a controlled local Supabase-compatible service, not a live database. Live RLS, email confirmation/reset and container deployment still require external services.
