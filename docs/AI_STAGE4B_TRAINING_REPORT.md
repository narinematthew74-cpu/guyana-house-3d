# Stage 4B — controlled AI training report

Date: 2026-10-25 (America/Guyana).

**No model promotion is recommended.** Two pilots completed; the third hit its fixed 180-second limit during epoch 2. Training stopped immediately and the conditional second-seed run was cancelled. Evaluation used the last complete checkpoint, without resuming training. Production weights, selected-model pin and production preprocessing remain unchanged.

## 1. Baseline verification

Selected model: `R20261003-124349-commercial_compatible-quick`; SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`.

The complete Stage 4A comparison was reproduced across **352 cases with zero execution errors**. Case identities, source identities, every pixel confusion count, preprocessing actions and every originally recorded reconstruction field match exactly. Only execution times and additive diagnostic fields were excluded from equality. Training did not begin until this gate passed.

The production-style replay on two real-derived drawings and their correlated captures reproduced wall/door/window/room IoU **0.5508 / 0.3469 / 0.3456 / 0.5584** and validator success **21/22** for the selected model. Identity preprocessing reproduced **0.8484 / 0.7002 / 0.7672 / 0.9511**, with **22/22** validator success. Across both historical checkpoints all 338 previously valid reconstructions reproduced identically; the same 14 reconstruction failures remain recorded.

The separate pilot evaluation below uses a predeclared 64-drawing cohort and the same existing full-frame `small_probs`/`probs_from_small` functions for every model. It isolates neural recognition from the known adaptive crop failure. Its scores must not be mixed with the smaller Stage 4A aggregate or interpreted as production import results.

## 2. Data validation, provenance and separation

Only existing local ResPlan derived-vector renders were used. License recorded locally: **Data: CC BY 4.0. Code (resplan_utils): MIT.**. No original listing drawings, restricted archives, user corrections or new online datasets were used. Research pilots do not clear existing commercial-release/takedown review flags.

Audited **1500** training candidates; **790** passed the conservative audit and **710** were excluded from the pilot pool. Originals were not altered or deleted. Geometry checks include finite coordinates, valid rings/holes, image bounds, frame/mask agreement, five-class masks and fingerprint consistency. Exact and near duplicates are screened against training peers and all validation/test metadata, including frozen exclusion ledgers.

Of the excluded samples, 626 include invalid ring topology, 80 have out-of-frame geometry without that topology error, and four are duplicate/near-duplicate training drawings. Many defects affect auxiliary source polygons; exclusion does not imply all 706 corresponding raster masks were corrupted. This conservative filter introduces selection bias and needs annotation review before scaling up.

**128** verified training drawings were chosen by fixed SHA256 ordering. **32** monitor drawings control epoch selection; a disjoint **64** development-evaluation cohort is never used for gradient updates or epoch selection. Two project-generated synthetic drawings are scored separately and never enter training. All **296 final-test drawings remain sealed**; only reservation/fingerprint metadata is inspected.

These evaluation images come from previously used development-validation data, not a new independent original-drawing cohort. There are zero permissioned Guyanese/Caribbean originals. Source URLs, exact upstream revision, annotation/image hashes, exclusions, warning lists and fixed cohorts are retained in `.verification/stage4b/data-audit/data.json`; the versioned summary records its SHA256.

## 3. Experiment configuration

All pilots initialize from the selected production weights, use 256 px full-frame inputs, AdamW with constant learning rate **0.00003** and weight decay **0.0001**, batch size **8**, gradient clipping **1.0**, and inverse-square-root class-frequency CE plus **0.5 foreground Dice**. BatchNorm running statistics stay frozen while affine parameters remain trainable. There is no optimizer/schedule resume and no fresh OneCycle warm-up.

Common augmentation: aspect-preserving full-page resize/padding, 90-degree rotations/mirrors, and mild brightness/contrast changes. There is no zoom/content crop, class-erasing resizes fail, and edge-room/destructive-crop regression tests pass. Production preprocessing was preserved byte-for-byte; no experimental preprocessing variant was deployed.

| Pilot | Seed | Sampling/loss factor | Saved evaluation epoch | Status |
|---|---:|---|---:|---|
| uniform | 42 | Uniform shuffle; existing loss weights | 2 | completed |
| balanced-sampling | 42 | Clipped rare-class-aware image sampling with replacement; same loss | 2 | completed |
| critical-loss | 42 | Uniform shuffle; wall/window CE weights multiplied by 1.25 | 1 | stopped |

Each run is capped at two epochs/32 updates, 180 wall seconds, four CPU threads, 2.5 GiB RSS and at least 768 MiB free physical memory; total session cap is 720 seconds/four runs. Nonfinite loss/gradients and wall/window monitor-IoU drops greater than 0.02 halt the session. Epoch selection uses a stricter 0.005 critical-class tolerance before mean-IoU improvement. Patience is one epoch.

The sampling pilot reweights images by audited foreground rarity, clipped to 0.5–2.0; it does not guarantee equal class pixels in every batch. The loss-weighting experiment is incomplete, so a saved uniform epoch-1 reference is evaluated to provide a matched-epoch comparison without additional training. A random-initialized scratch model was not appropriate for this tiny budget and was not trained. The unchanged pretrained model supplies the no-fine-tuning control.

Checkpoint architecture config retains legacy parent fields; actual pilot hyperparameters are authoritative in each `run.json.policy` and `session.json.policy`, not legacy parent `config.lr`. Checkpoints remain in unique experiment directories outside `ai/runs`.

## 4. Per-class model comparison

Full-frame pixel IoU on the same 64 development drawings:

| Model | Wall | Door | Window | Room | Foreground mean |
|---|---:|---:|---:|---:|---:|
| Production baseline | 0.8412 | 0.6701 | 0.7248 | 0.9437 | 0.7950 |
| uniform | 0.8745 | 0.7317 | 0.8029 | 0.9502 | 0.8398 |
| balanced-sampling | 0.8692 | 0.7255 | 0.8005 | 0.9493 | 0.8361 |
| critical-loss | 0.8658 | 0.7063 | 0.7667 | 0.9476 | 0.8216 |
| Uniform, epoch 1 reference | 0.8673 | 0.7055 | 0.7719 | 0.9480 | 0.8232 |

Critical pixel precision/recall (higher IoU alone does not protect against extra wall predictions):

| Model | Wall precision | Wall recall | Window precision | Window recall |
|---|---:|---:|---:|---:|
| Production baseline | 0.9061 | 0.9216 | 0.7499 | 0.9558 |
| uniform | 0.8929 | 0.9770 | 0.8335 | 0.9563 |
| balanced-sampling | 0.8847 | 0.9802 | 0.8378 | 0.9473 |
| critical-loss | 0.8912 | 0.9682 | 0.7921 | 0.9599 |
| Uniform, epoch 1 reference | 0.8962 | 0.9641 | 0.7984 | 0.9588 |

Native source-instance matching at IoU ≥ 0.5, independent of ground-truth extraction. Invalid/out-of-frame ground truth makes that class unavailable for that image rather than silently repairing its polygons. Coverage is identical across models. Precision/recall, false positives, misses and matched pixel-position errors are retained in the JSON comparison.

| Model | Door F1 | Window F1 | Room F1 | Door/window/room cases scored |
|---|---:|---:|---:|---|
| Production baseline | 0.5569 | 0.6515 | 0.6951 | 64 / 64 / 62 |
| uniform | 0.6305 | 0.7768 | 0.6726 | 64 / 64 / 62 |
| balanced-sampling | 0.6329 | 0.7736 | 0.6756 | 64 / 64 / 62 |
| critical-loss | 0.6000 | 0.7391 | 0.6673 | 64 / 64 / 62 |
| Uniform, epoch 1 reference | 0.6035 | 0.7522 | 0.6737 | 64 / 64 / 62 |

Represented category slices (the same critical thresholds are also checked within each slice):

| Model | Room-count group | Cases | Wall IoU | Window IoU | Native room F1 |
|---|---|---:|---:|---:|
| Production baseline | large_room_count | 48 | 0.8405 | 0.7195 | 0.6777 |
| Production baseline | small_room_count | 16 | 0.8432 | 0.7367 | 0.7772 |
| uniform | large_room_count | 48 | 0.8697 | 0.7950 | 0.6580 |
| uniform | small_room_count | 16 | 0.8895 | 0.8210 | 0.7411 |
| balanced-sampling | large_room_count | 48 | 0.8629 | 0.7906 | 0.6587 |
| balanced-sampling | small_room_count | 16 | 0.8886 | 0.8232 | 0.7551 |
| critical-loss | large_room_count | 48 | 0.8622 | 0.7604 | 0.6511 |
| critical-loss | small_room_count | 16 | 0.8771 | 0.7808 | 0.7437 |
| Uniform, epoch 1 reference | large_room_count | 48 | 0.8641 | 0.7646 | 0.6588 |
| Uniform, epoch 1 reference | small_room_count | 16 | 0.8769 | 0.7884 | 0.7437 |

Per-category comparisons are retained for small versus large room-count drawings. Residential, single-floor, locally rendered South Asian source geometry is the only real-derived domain represented; there is no commercial/multistorey/real-scan/regional accuracy claim.

Synthetic cohort (two fixed generated drawings; separate from real-derived scores):

| Model | Wall IoU | Door IoU | Window IoU | Room IoU | Valid house rate |
|---|---:|---:|---:|---:|---:|
| Production baseline | 0.7473 | 0.4900 | 0.6756 | 0.7646 | 1.0000 |
| uniform | 0.6960 | 0.4818 | 0.6574 | 0.7165 | 1.0000 |
| balanced-sampling | 0.6827 | 0.4707 | 0.6729 | 0.7144 | 1.0000 |
| critical-loss | 0.7005 | 0.4532 | 0.6693 | 0.7158 | 0.5000 |
| Uniform, epoch 1 reference | 0.7054 | 0.4536 | 0.6957 | 0.7155 | 1.0000 |

## 5. Reconstruction quality and visual inspection

| Model | House valid rate | Endpoint connectivity diagnostic | Reconstructed wall occupancy IoU | Mean closed wall enclosures | Opening support errors |
|---|---:|---:|---:|---:|---:|
| Production baseline | 0.9844 | 0.7654 | 0.7058 | 2.5238 | 0 |
| uniform | 1.0000 | 0.8170 | 0.7516 | 3.4688 | 0 |
| balanced-sampling | 1.0000 | 0.8246 | 0.7475 | 3.5156 | 0 |
| critical-loss | 1.0000 | 0.7978 | 0.7398 | 3.1094 | 0 |
| Uniform, epoch 1 reference | 1.0000 | 0.7954 | 0.7419 | 3.0312 | 0 |

Invalid reconstructions stay in the denominator and receive zero wall-occupancy fidelity when ground-truth walls exist. Endpoint distances, room-polygon validity, closed enclosures and room-to-wall boundary distances are diagnostics; they are not ground-truth connectivity or room-closure accuracy. Absolute scale is inherited/estimated, not recognized by the network.

**Building footprint accuracy, correct supporting-wall association accuracy and absolute dimension accuracy are unavailable** without compatible independently reviewed reference annotations. They remain null. Valid supporting-wall intervals and native matched opening centre errors are reported separately; valid attachment alone does not establish correct placement.

The offline viewer at `.verification/stage4b/evaluation-final/index.html` reuses the existing benchmark interface. It provides original images, ground truth, predictions, error colors, per-case metrics and interactive 3D HouseModel wall/opening views for all evaluated models. No server or external service is required. [Retained visual comparisons](benchmarks/stage4b-v1/visual-examples.md) include a room-instance regression and a synthetic wall regression. The reference checkpoint was evaluated in a separate read-only process with the same four-thread numerical protocol, and only complete 66-case model results were merged.

## 6. Resource use and bounded stop

Total recorded training-session wall time: **472.249 seconds** (including the stopped run), below the 720-second session cap. CPU-only PyTorch on a 12-logical-CPU, approximately 16 GiB Windows machine; at most four training threads. No GPU, paid compute or large-scale training was used.

| Pilot | Wall seconds | Process CPU seconds | Peak recorded RSS GiB | Notes |
|---|---:|---:|---:|---|
| uniform | 142.156 | 555.9219 | 1.296 | 32 completed optimizer updates |
| balanced-sampling | 149.843 | 578.9219 | 1.296 | 32 completed optimizer updates |
| critical-loss | 180.250 | unavailable | 1.296 | Stopped run: final CPU/RSS unavailable; saved samples only |

The third run was stopped at 180.25 seconds by the 0.25-second polling watchdog during the second epoch. Only its fully saved first epoch (16 updates) is evaluated. An additional 0–16 second-epoch updates may have occurred but were not durably recorded; no count is invented. There was no recorded nonfinite loss or critical validation failure. The time stop is not evidence that loss weighting is inherently slower or worse.

No further training, automatic retry, larger budget or second-seed repeat was attempted. The complete epoch checksum and format were verified before creating an evaluation copy; `.writing` files are never loaded. Final stopped-run CPU consumption is unavailable rather than inferred from wall time.

## 7. Regression analysis and gates

Predeclared thresholds are in `ai/experiments/stage4b/promotion-policy-v1.json`: maximum wall/window IoU loss 0.005, door/room loss 0.01, critical precision/recall and native F1 loss 0.01, reconstruction/connectivity/wall-fidelity loss 0.01, and matched opening-centre error increase 1 px. These development checks cannot override missing independent real-world evidence.

- **uniform**: wall pixel precision regression/missing metric; room native-instance F1 regression/incomparable coverage; synthetic: wall pixel IoU regression/missing metric; synthetic: window pixel IoU regression/missing metric; synthetic: room pixel IoU regression/missing metric; synthetic: wall pixel precision regression/missing metric; synthetic: window pixel precision regression/missing metric; synthetic: window pixel recall regression/missing metric; synthetic: door native-instance F1 regression/incomparable coverage; synthetic: window native-instance F1 regression/incomparable coverage; synthetic: Reconstruction regression/missing: meanEndpointConnectivityFraction; synthetic: Reconstruction regression/missing: reconstructedWallOccupancyIoU; large_room_count: wall pixel precision regression/missing metric; large_room_count: room native-instance F1 regression/incomparable coverage; small_room_count: room native-instance F1 regression/incomparable coverage.
- **balanced-sampling**: wall pixel precision regression/missing metric; room native-instance F1 regression/incomparable coverage; synthetic: wall pixel IoU regression/missing metric; synthetic: door pixel IoU regression/missing metric; synthetic: room pixel IoU regression/missing metric; synthetic: wall pixel precision regression/missing metric; synthetic: window pixel recall regression/missing metric; synthetic: door native-instance F1 regression/incomparable coverage; synthetic: window native-instance F1 regression/incomparable coverage; synthetic: Reconstruction regression/missing: meanEndpointConnectivityFraction; synthetic: Reconstruction regression/missing: reconstructedWallOccupancyIoU; large_room_count: wall pixel precision regression/missing metric; large_room_count: room native-instance F1 regression/incomparable coverage; small_room_count: room native-instance F1 regression/incomparable coverage.
- **critical-loss**: wall pixel precision regression/missing metric; room native-instance F1 regression/incomparable coverage; synthetic: wall pixel IoU regression/missing metric; synthetic: door pixel IoU regression/missing metric; synthetic: window pixel IoU regression/missing metric; synthetic: room pixel IoU regression/missing metric; synthetic: wall pixel precision regression/missing metric; synthetic: window pixel recall regression/missing metric; synthetic: door native-instance F1 regression/incomparable coverage; synthetic: window native-instance F1 regression/incomparable coverage; synthetic: Reconstruction regression/missing: houseValidRate; synthetic: Reconstruction regression/missing: meanEndpointConnectivityFraction; synthetic: Reconstruction regression/missing: reconstructedWallOccupancyIoU; large_room_count: wall pixel precision regression/missing metric; large_room_count: room native-instance F1 regression/incomparable coverage; small_room_count: room native-instance F1 regression/incomparable coverage.
- **Uniform, epoch 1 reference**: room native-instance F1 regression/incomparable coverage; synthetic: wall pixel IoU regression/missing metric; synthetic: door pixel IoU regression/missing metric; synthetic: room pixel IoU regression/missing metric; synthetic: wall pixel precision regression/missing metric; synthetic: window pixel recall regression/missing metric; synthetic: door native-instance F1 regression/incomparable coverage; synthetic: window native-instance F1 regression/incomparable coverage; synthetic: room native-instance F1 regression/incomparable coverage; synthetic: Reconstruction regression/missing: meanEndpointConnectivityFraction; synthetic: Reconstruction regression/missing: reconstructedWallOccupancyIoU; large_room_count: wall pixel precision regression/missing metric; large_room_count: room native-instance F1 regression/incomparable coverage; small_room_count: room native-instance F1 regression/incomparable coverage.

The strongest completed render-segmentation result is uniform fine-tuning: mean IoU rises from 0.7950 to 0.8398, but wall precision falls from 0.9061 to 0.8929 and native room F1 falls from 0.6951 to 0.6726. Better pixel-room IoU does not imply better separation of individual rooms. The first-epoch reference already loses room-instance F1; the second epoch improves pixel scores while pushing wall precision beyond the declared tolerance.

Rare-class sampling does not outperform uniform fine-tuning on overall render pixel IoU in this pilot (0.8361 versus 0.8398), though some native-instance measures differ. At the matched first epoch, extra wall/window loss weighting does not improve their render IoU versus the uniform reference (wall 0.8658 versus 0.8673; window 0.7667 versus 0.7719). These are single-seed observations, not reliable causal estimates across runs.

The separate synthetic cohort exposes further regressions: every candidate loses wall and room IoU relative to the original model. Uniform wall IoU falls from 0.7473 to 0.6960; the recovered weighting checkpoint reconstructs only one of the two synthetic drawings. Synthetic windows also worsen from uniform epoch 1 to epoch 2. These two drawings are not a broad robustness study, but their observed regressions cannot be dismissed because rendered-development averages improve. Synthetic and represented room-count slices are included in the internal regression flags.

Comparison with previous fine-tuning remains confounded by the cleaner training subset, much lower constant LR, frozen normalization statistics and safer augmentation. These common safeguards are not isolated causal proof. The observed cross-domain regression warrants replay/domain-coverage experiments only after an approved new scope and reviewed data; it does not by itself prove catastrophic forgetting. No across-seed improvement claim is justified.

## 8. Candidate recommendation

**Retain the existing production model. No candidate is recommended for promotion or deployment.** Every evaluated candidate fails internal regression checks, including room-instance and synthetic behavior; completed pilots also lose wall precision. Independent real-original/Guyanese evaluation and cross-seed reproducibility are missing, the weighting pilot is incomplete, and compatible footprint/support-wall truth is unavailable. Any positive development result is a reason for a separately reviewed research experiment, not evidence of broader architectural understanding.

## 9. Verification, artifacts and recovery

Verification results and source/model integrity are retained beside this report in `docs/benchmarks/stage4b-v1/verification.json`. The model pin, all existing production checkpoints, production Python pipeline and frozen reservations are checked against the pre-training snapshot. No existing weights were overwritten.

Artifacts: [comparison JSON](benchmarks/stage4b-v1/comparison.json), [gate decisions](benchmarks/stage4b-v1/decisions.json), [baseline replay receipt](benchmarks/stage4b-v1/baseline-reproduction.json). Pilot weights, immutable epoch checkpoints, configurations and resource logs are under `ai/experiments/stage4b/pilot-20261025-v1/`. Exact masks/images and receipts are hashed; no originals were changed.

Recovery commands and limits are documented in `ai/training/README.md`. Preserve experiment weights separately from source control; they are deliberately ignored by Git. A watchdog-stopped session can export a complete verified epoch for evaluation, but cannot resume automatically. New training requires a new session directory and appropriate approval. Deployment requires separate explicit approval and satisfied evidence gates.

## 10. Remaining limitations and next steps

1. Review a footprint-preserving preprocessing experiment before more training; the known largest-component crop can remove rooms and remains unchanged in production.
2. Review rejected annotations and the bias of training only on the cleaner subset. Validate common label conventions and repair only through a versioned reviewed dataset.
3. Obtain permissioned independent real originals, including Guyanese/Caribbean, scans/photos, commercial and multistorey drawings. Keep their building families sealed from training.
4. If approved, repeat a promising fixed recipe across seeds using a smaller pilot that fits an agreed budget. Do not infer reproducibility from a single seed or the matched-epoch reference.
5. Improve per-step durable resource logging before another watchdog-bounded run, and establish reviewed footprint, opening-wall and scale references.
6. Do not deploy or enlarge training until the report and any further bounded scope are reviewed. Stage 4B training is stopped; production remains on the original selected checkpoint.
