# Stage 5E: specialized architectural detector

Date: 2026-10-25. **One bounded research-only pilot completed; stop for review. Production U-Net, preprocessing and Windows payloads remain unchanged.**

**Do not deploy this candidate.** Tiled door/window F1 improves on both held-out cohorts, but door precision falls and the hybrid reconstructed-wall occupancy IoU regresses. The predefined recognition gate permitted only an isolated research fusion prototype; it was not a deployment gate.

This study tests a specific **frozen-backbone YOLOX-Nano head adaptation** on a small, reviewed local pool. It does not establish the limits of all detectors, commercial eligibility, unseen-style generalization or reproducibility across training seeds. [Measured results](benchmarks/stage5e-v1/results-summary.json) and [final verification](benchmarks/stage5e-v1/verification.json) retain the evidence.

## Dataset verification and annotation counts

Freshly rehashed all **4,976** main converted drawings and original SVGs, verified original image dimensions/EXIF, and compared every exported source part against the sealed converted representation. Stage 5D had already re-parsed these source SVGs; matching immutable source/conversion hashes preserve that relationship. Independently rechecked **90,307** COCO object annotations, exact coordinates, category IDs, segmentation vertices, boxes and areas. Originals and canonical partitions are unchanged. The 23 malformed-column rejections and oversized supplement remain outside this experiment.

| Canonical split | Converted source records | Exported doors | Exported windows |
|---|---:|---:|---:|
| train | 4180 | 40170 | 35585 |
| validation | 399 | 3736 | 3278 |
| test | 397 | 3992 | 3546 |

Export totals: **47,898 doors** and **42,409 windows**. These are the full Stage 5D export counts, not optimizer exposure. Native JSONL also retains valid objects from partially available sources; COCO withholds incomplete door/window references and known duplicate-family training risks. Geometry validity does not prove exhaustive semantic annotation.

An added consistency check found **39 near-identical same-class pairs and two cross-class pairs across 31 drawings**. Their semantics need review (for example, duplicated aperture versus separate leaves); no labels were merged or silently changed. All 31 are quarantined from experimental pools. None affects the original 64-example benchmark. One affected additional test drawing was replaced using the original deterministic source-order selection before its baseline inference or training; both pool versions and hashes are retained.

Visual review of six native training tiles flagged a likely unlabelled communal-area window in `colorful/9018`. The entire source was removed from the training pool, without backfill or image/label edits. Final pool revision 3 has **127 training sources, 12 validation/monitoring sources, 12 newly reserved test layouts**, plus the separate original 64 test drawings. [Review exclusions](../ai/experiments/stage5e/data-exclusions-v1.json), [conflict audit](../.verification/stage5e/annotation-conflicts.json), and [pool revisions](../.verification/stage5e/readiness.json) document this. The initial input sheet retains the flagged example as audit evidence, not a claim it was used for training.

All 83 known image-family duplicate members were checked for exclusion from training. Actual training candidates were screened against all **800** official held-out images using rotated/mirrored perceptual hashes and against reserved layout fingerprints. The final roles additionally passed eight-orientation cross-role screening. All 64 old benchmark IDs remain excluded from training; no reserved ResPlan final-test pixels were read. This establishes no known scoped leakage, not a guarantee against unknown building-family relationships.

Missing annotation classes remain unavailable. Hand-labelled geometry, occlusion, hinge location, exact physical scale and complete annotation coverage cannot be assumed. The selected datasets do not provide an independently permissioned Guyanese/Caribbean original-drawing cohort. Official styles occur in training and testing; test layouts are unseen, but **unseen drawing-style generalization is unmeasured**.

## Detector choice and isolated environment

Selected original **YOLOX-Nano**, depth 0.33 / width 0.25 / depthwise convolutions, adapted to door/window apertures, **896,949 parameters**. The [original project](https://github.com/Megvii-BaseDetection/YOLOX) documents its small model and deployment paths under Apache-2.0. Pinned source commit: `6ddff4824372906469a7fae2dc3206c7aa4bbaee`.

| Option | Architectural-symbol evidence | Hardware / integration | Rights / decision |
|---|---|---|---|
| YOLOX-Nano | General detector; no architectural competence assumed before adaptation | Smallest reviewed option; existing CPU PyTorch; native 1024 inference and finite-loss checks passed | Original Apache-2.0 code; selected for bounded CPU feasibility |
| Original RT-DETR R18 / v2-S | No local floor-plan accuracy evidence | About 20M parameters versus Nano's ~0.9M; official throughput is GPU-specific, not this CPU | Original Apache-2.0 implementation; heavier comparison deferred |
| Ultralytics lightweight detection / OBB | Useful implementation options, not evidence of floor-plan accuracy | Additional framework/export dependencies and compatibility work | AGPL / enterprise terms require review; not installed |

Architecture sources: [original RT-DETR](https://github.com/lyuwenyu/RT-DETR), [Ultralytics licence](https://www.ultralytics.com/license). Size and documented capabilities justify a feasibility choice; no local empirical ranking against the untested alternatives is claimed.

Reviewed and acquired only the official **7,694,953-byte** [YOLOX-Nano checkpoint](https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0) and small pinned source subset. Checkpoint SHA256: `cd28f55fbbc1829f99d9ac9b38a16d259a22889739c8728ea877610201feff7b`. No distinct commercial model-card clearance was found; treat the publisher checkpoint and derivative as internal research only, not a grant of commercial data rights. Of the two-class model state, 636 tensors transferred and six class-predictor tensors were initialized fresh.

The isolated `.verification/stage5e/env` reuses installed CPU Torch/NumPy/OpenCV read-only through an explicit path file. No backend/system package was upgraded. A reviewed **77,570-byte** `pycocotools==2.0.11` Windows wheel was installed there with `--no-deps --no-index`; its [publisher-maintained COCO evaluator](https://github.com/ppwwyyxx/cocoapi) avoids inventing an AP implementation. No torchvision, ONNX Runtime, CUDA package or paid service was installed. Upstream neural/assignment math is retained; adaptations replace logging, constrain utility imports, extract three exact helper functions and provide tested NumPy NMS. Original files, Apache notice, receipts and adapted hashes remain private research evidence.

## High-resolution data and fixed training policy

All source coordinates remain full-image pixels. Training uses **1024-pixel native tiles with 256-pixel overlap**, BGR float input in the original YOLOX 0-255 convention and neutral padding. Small images are padded rather than reduced. Every fully visible object is labelled in each eligible tile. A tile containing any partially cut target is withheld in its entirety; its remaining objects are not falsely labelled as background. Original plans remain intact. Inference covers all tiles, including unsafe training boundaries, and maps predictions back through exact per-axis transforms before classwise overlap suppression.

The whole-image comparison fits the complete footprint within 1024, retaining all spatial extent but potentially losing fine detail. That is an explicit diagnostic variant, not a claim of lossless full-image resizing or a production preprocessing change. Native tiling is the primary experiment. There are 48 source objects in the larger eligible training corpus without a complete containing 1024 tile; those require whole-frame fallback/review for future training. No box was invented to cover them.

[Frozen pilot policy](../ai/experiments/stage5e/pilot-v1.json): one CPU run, seed 42, at most **120 updates / 900 wall seconds**, batch 1, AdamW 3e-4, weight decay 1e-4, clip 5; backbone/neck and all BN statistics frozen. Door/window and style strata alternate. Only paired right-angle rotations and mirrors are used; no erasure, mosaic or destructive zoom. Checkpoints every 30 updates; validation macro native F1 then lower validation loss select the candidate, with patience 2 and a resource headroom stop. A 2.5 GiB RSS cap and 1 GiB free-RAM floor are checked, with a watchdog. The run claim prevents retry/resume/automatic second training.

Hardware: Intel Core i5-1335U, 12 logical CPUs, ~15.65 GiB RAM, Intel Iris Xe without CUDA. Existing Python 3.12.10 / PyTorch 2.14.1+cpu / two Torch threads and one OpenCV thread. The bounded CPU head experiment replaces the earlier hypothetical GPU proposal; it is not a full-backbone GPU training run.

## Training progress and reproducibility

One pilot completed **120 updates in 692.405 wall seconds**, using 1207.828 process CPU seconds. Peak RSS: 703.0 MiB. Selected checkpoint: **120 updates**. Initial fixed-monitor total loss was 13.4440, macro F1 0.0237.

| Update | Mean training loss, preceding 30 updates | Fixed-monitor loss | Validation macro F1 | Selected score cutoff |
|---:|---:|---:|---:|---:|
| 30 | 10.7233 | 8.7723 | 0.1237 | 0.25 |
| 60 | 8.9890 | 8.6399 | 0.1935 | 0.1 |
| 90 | 8.6846 | 8.0849 | 0.1449 | 0.1 |
| 120 | 8.6743 | 8.2959 | 0.2440 | 0.1 |

The actual optimizer saw **71 unique sources and 669 distinct source objects**, not every image in the 127-source pool. The selected checkpoint saw 71 sources / 669 objects. Input hashes, transformed labels, sampling order and augmentation were independently reconstructed exactly for every update. **543 frozen tensors remain unchanged**; 99 head tensors changed. Training/validation losses and each checkpoint hash are recorded in the experiment directory and [training audit](../.verification/stage5e/training-audit.json).

Candidate: `E20261025-180936-nano-head-s42-86bf25a2`, SHA256 **`cdf098b933b83868b41dc64fb17e2f28b88363d3b690951d2ee6d2f4a53919fb`**. Production remains `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. No checkpoint was overwritten or promoted. One seed is reproducible preparation, not evidence that an observed gain repeats across seeds.

Training loss is the actual sampled-tile objective, not a fixed-population accuracy estimate; all component losses are retained in `steps.jsonl`. Sampling strata were 60 door / 60 window and 40 per style, but actual labelled presentations were 602 doors / 381 windows. Balanced selection does not make object counts or architectural competence equal. Recovery means retaining all experiment checkpoints and the unchanged production pin; automatic optimizer resume is deliberately unavailable. Retrying requires new approval, not deletion of the consumed run claim.

## Fresh production baseline and held-out comparisons

Before updates, reran the unchanged production pipeline on all **64** original test images. Pixel counts, native matches, transforms, house validity and reconstructed-wall metrics reproduced Stage 5C exactly. A fresh baseline also ran on the 12 newly reserved test layouts. Both systems use identical original drawings and reference availability.

Native F1 is the existing one-to-one polygon IoU >=0.5 protocol, now expressed in original-image coordinates for both systems. Candidate point metrics use cutoff **0.1**, selected solely on the 12 monitoring drawings, for both full and tiled inference. AP uses retained ranked scores, not that point cutoff. Baseline softmax/rule scores and candidate objectness-times-class scores are **uncalibrated**; they support ranking, not architectural probabilities.

| Test cohort | System | Class | Cases | Precision | Recall | F1 | Matches | FP | Misses | Matched centre error, original px |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| legacy | baseline | door | 64 | 0.3659 | 0.0220 | 0.0416 | 15 | 26 | 666 | 4.1132 |
| legacy | baseline | window | 63 | 0.1210 | 0.0938 | 0.1057 | 53 | 385 | 512 | 5.4999 |
| legacy | full | door | 64 | 0.0711 | 0.0396 | 0.0509 | 27 | 353 | 654 | 4.9846 |
| legacy | full | window | 63 | 0.2381 | 0.0619 | 0.0983 | 35 | 112 | 530 | 15.0818 |
| legacy | tiled | door | 64 | 0.1367 | 0.2570 | 0.1785 | 175 | 1105 | 506 | 4.2158 |
| legacy | tiled | window | 63 | 0.2829 | 0.3274 | 0.3035 | 185 | 469 | 380 | 9.4878 |
| independent | baseline | door | 12 | 0.4000 | 0.0152 | 0.0292 | 2 | 3 | 130 | 1.8338 |
| independent | baseline | window | 12 | 0.0833 | 0.0614 | 0.0707 | 7 | 77 | 107 | 3.3869 |
| independent | full | door | 12 | 0.1061 | 0.0530 | 0.0707 | 7 | 59 | 125 | 8.2483 |
| independent | full | window | 12 | 0.3529 | 0.0526 | 0.0916 | 6 | 11 | 108 | 12.8640 |
| independent | tiled | door | 12 | 0.1928 | 0.3258 | 0.2423 | 43 | 180 | 89 | 4.0199 |
| independent | tiled | window | 12 | 0.2273 | 0.2632 | 0.2439 | 30 | 102 | 84 | 11.0163 |

Localization errors cover matched objects only, not missed objects or physical distances. A benchmark FP is an unmatched reference prediction, not proof that no corresponding physical symbol exists in an incompletely annotated drawing.

| Test cohort | System | Class | COCO AP50:95 | AP50 | AP75 | APsmall |
|---|---|---|---:|---:|---:|---:|
| legacy | baseline | door | 0.0050 | 0.0178 | 0.0000 | 0.0054 |
| legacy | baseline | window | 0.0226 | 0.0667 | 0.0135 | 0.0000 |
| legacy | full | door | 0.0040 | 0.0142 | 0.0006 | 0.0133 |
| legacy | full | window | 0.0183 | 0.0583 | 0.0075 | 0.0038 |
| legacy | tiled | door | 0.0177 | 0.0560 | 0.0043 | 0.0250 |
| legacy | tiled | window | 0.0628 | 0.1834 | 0.0240 | 0.0023 |
| independent | baseline | door | 0.0089 | 0.0198 | 0.0050 | 0.0079 |
| independent | baseline | window | 0.0191 | 0.0377 | 0.0099 | 0.0000 |
| independent | full | door | 0.0048 | 0.0209 | 0.0004 | 0.0240 |
| independent | full | window | 0.0290 | 0.0708 | 0.0146 | 0.0000 |
| independent | tiled | door | 0.0465 | 0.1342 | 0.0142 | 0.0561 |
| independent | tiled | window | 0.0467 | 0.1428 | 0.0185 | 0.1545 |

Standard COCO bbox evaluation uses 101 recall points and maxDets 1/10/100, separately for each eligible category. Small-object area is native annotated polygon area in original pixels, not physical size. Legacy F1 retains source polygons; COCO uses their axis-aligned envelopes. These metrics are compatible between systems but not interchangeable. Score floor 0.0001, per-tile top 1000, NMS IoU 0.5 and final cap 300 were fixed before test evaluation. Per-style, match IDs, FP/miss lists and AP size categories are in the JSON.

| Test cohort | Class | Tiled F1 change | Paired drawing-bootstrap 95% interval |
|---|---|---:|---|
| legacy | door | +0.1369 | [+0.0932, +0.1818] |
| legacy | window | +0.1978 | [+0.1388, +0.2555] |
| independent | door | +0.2131 | [+0.1539, +0.3036] |
| independent | window | +0.1732 | [+0.0809, +0.2898] |

Intervals use 1000 paired drawing resamples, seed 4242. Twelve new test drawings provide limited precision; unknown building-family dependence is not removed by an image-level bootstrap. Any system difference combines new data, head adaptation, native resolution, cropping avoidance and architecture; this pilot does not isolate those causes.

| Test cohort | Drawing style | Class | Eligible cases | Baseline F1 | Tiled F1 |
|---|---|---|---:|---:|---:|
| legacy | colorful | door | 6 | 0.2456 | 0.3307 |
| legacy | colorful | window | 6 | 0.2373 | 0.2500 |
| legacy | high_quality | door | 13 | 0.0462 | 0.3490 |
| legacy | high_quality | window | 13 | 0.2767 | 0.5517 |
| legacy | high_quality_architectural | door | 45 | 0.0187 | 0.1328 |
| legacy | high_quality_architectural | window | 44 | 0.0611 | 0.2630 |
| independent | colorful | door | 4 | 0.0317 | 0.1985 |
| independent | colorful | window | 4 | 0.1087 | 0.3243 |
| independent | high_quality | door | 4 | 0.0667 | 0.4789 |
| independent | high_quality | window | 4 | 0.0465 | 0.2041 |
| independent | high_quality_architectural | door | 4 | 0.0000 | 0.1699 |
| independent | high_quality_architectural | window | 4 | 0.0317 | 0.1628 |

The styles above all occur in training; this is an unseen-layout comparison within known styles. Pooled improvement is not universal improvement per drawing. On the legacy cohort door precision falls from 0.3659 to 0.1367 and unmatched doors rise from 26 to 1,105. On the new cohort it falls from 0.4000 to 0.1928. Improved recall outweighs this decline in F1; that tradeoff is unacceptable evidence for automatic architectural deployment.

## Visual failure analysis and hybrid reconstruction

Open the [offline six-panel inspector](../.verification/stage5e/detector-evaluation-v1/index.html): original RGB image, truth apertures, production detections, whole-image candidate, tiled candidate and recognition differences. Cohort/style/error filters and raw match scores are available. Baseline and any experimental HouseModels are separately labelled. Display resizing does not alter inference inputs or original bytes. [Visual-review findings](../.verification/stage5e/visual-review.json) record observed examples; no confidence percentage or unsupported architectural class is fabricated.

Research-fusion status: **isolated-prototype-evaluated**. Fixed detector passed both-class held-out recognition criteria; experimental fusion evaluated without production integration.

Preserved all existing wall/room/default/roof properties and opening IDs; known automatic benchmark openings may be updated, while real correction IDs are protected by default. Validity 76/76 to 76/76. Three fresh complete pipeline measurements are recorded. No source-wall association or dimensional accuracy is claimed.

Fusion added **507** openings, updated **305** known automatic openings and queued **1481** uncertain predictions for review. It uses the recorded original-to-prepared transform, illustrative scale and original house origin; candidates require a valid supporting wall, sufficient orientation evidence, an in-span aperture and existing HouseModel validation. Ambiguous supporting walls and overlaps are withheld rather than trimmed or assigned invented walls. Stable IDs preserve all unmatched existing openings.

Existing openings are protected by default. Explicitly known automatic benchmark outputs alone were unlocked for the comparison. Isolated contract tests cover protected corrections and source-ID / source-region deletion tombstones so rejected structures are not re-added. The desktop correction-history adapter is **not wired to this research function**; no saved user project was opened or fused. This is a tested private interface, not deployed Stage 3 integration.

Actual HouseModel opening bands were projected back to the same original-image aperture references across the 76 drawings:

| Reconstruction | Class | Precision | Recall | F1 | Matches | Predicted | Reference |
|---|---|---:|---:|---:|---:|---:|---:|
| baseline | door | 0.4318 | 0.0234 | 0.0443 | 19 | 44 | 813 |
| baseline | window | 0.1477 | 0.0972 | 0.1172 | 66 | 447 | 679 |
| hybrid | door | 0.2611 | 0.1451 | 0.1866 | 118 | 452 | 813 |
| hybrid | window | 0.1978 | 0.1591 | 0.1763 | 108 | 546 | 679 |

All **76/76** hybrid houses pass schema/geometry checks, matching **76/76** baseline houses. Current fusion code reproduced all 76 saved houses exactly without neural inference. All wall/room/default/roof properties and original opening IDs remain intact. However, aperture cuts change occupied wall area: mean reconstructed-wall occupancy IoU **falls from 0.3230 to 0.3143 on 69 scorable drawings**. This structural regression blocks a deployment recommendation despite higher projected opening F1. Door projection precision also falls. Original structural predictions are not made correct by preserving their coordinates.

Visual checks found window-to-door confusion and missed circulation openings in `colorful/3598`; solid-wall false detections and missed wet-room doors in `high_quality/20198`; and dimension/markup false positives in `high_quality_architectural/1590`. Independent examples `colorful/12625` and `high_quality_architectural/6123` also retain numerous missed doors and false detections on hatching/cabinetry. Review was purposive and establishes failure modes, not prevalence.

True source wall association, physical dimensions, independent wall connectivity, exhaustive room closure and user correction effort are not available as ground-truth accuracies. Schema validity or a visually plausible house does not establish architectural fidelity. Existing manual editing, undo/history and project persistence are unchanged; this research tool does not access saved projects.

## Performance and timeout evidence

Candidate model construction/checkpoint loading took 0.9672 seconds once per evaluation session. Per-case inference excludes model load and diagnostic PNG/metric writing; cold Torch import is separate. Host load was uncontrolled. CPU memory figures include interpreter, model and diagnostics, not isolated tensor allocations. GPU memory is unavailable, not an invented zero measurement.

| Mode | Phase | Mean seconds over 76 drawings |
|---|---|---:|
| full | imageDecode | 0.0662 |
| full | imagePreparation | 0.1228 |
| full | neuralInference | 1.1784 |
| full | predictionDecode | 0.0303 |
| full | predictionMerge | 0.1659 |
| tiled | imageDecode | 0.0647 |
| tiled | imagePreparation | 0.2610 |
| tiled | neuralInference | 5.2055 |
| tiled | predictionDecode | 0.1418 |
| tiled | predictionMerge | 1.5514 |

Whole-image mean/p95/max: **1.569 / 1.860 / 2.057 s**. Native tiled mean/p95/max: **7.230 / 15.639 / 32.467 s**, mean 4.38 tiles. Retained raw counts, duplicate merging, transforms, process CPU and memory are in case JSON. Tiled peak process RSS: 450.4 MiB.

The fresh baseline mean case time was 15.685 s, including reference diagnostics; phase profiles separately identify NN loading, decoding, image adaptation, inference, extraction and reconstruction. A standalone opening detector does not replace the full structural pipeline. Do not call its time the total hybrid house time. Batch reference-limit exceedances are not enforced HTTP timeout frequencies.

Three fixed first examples, one per known style, additionally ran the complete production structural path, detector and fusion freshly. Detector model loading was amortized in the session, while U-Net loading was included. These are three measurements, not a population-wide speed or timeout guarantee:

| Source | Full recognition to HouseModel, seconds | Fusion seconds | Valid house |
|---|---:|---:|---|
| colorful/3598 | 6.416 | 0.00520 | True |
| high_quality/20198 | 10.958 | 0.01719 | True |
| high_quality_architectural/1590 | 12.131 | 0.03420 | True |

Feasible follow-ups: retain a loaded model per experimental session, bound tile work, avoid redundant near-identical edge tiles while preserving full coverage, validate seam/duplicate merging, and separate repeated evaluation geometry from model latency. Keeping the unchanged structural extractor can retain its expensive swing-arc search even when an opening detector is added. Removing that work requires an output-preserving structural study; no such optimization or runtime timeout change was deployed here.

## Licensing, verification and next stage

CubiCasa5K remains **noncommercial research-only**. The retained [Zenodo archive](https://zenodo.org/records/2613548) specifies CC BY-NC-SA 4.0; the [official repository](https://github.com/CubiCasa/CubiCasa5k) carries CC BY-NC 4.0. Original archive SHA256 `a4a3398534d6abb7db7b8c6ca8877a6edf18897dcbd20f4582b3fdd3c46632a5` and acquisition receipts are preserved. Permissive detector code does not establish commercial rights to data, pretraining imagery or derivatives. No commercial permission was acquired; no CubiCasa-derived checkpoint may enter a commercial release under this work.

Verification: **114 focused Python tests** in the isolated environment (including **19 Stage 5E contracts**), **613 frontend tests**, **22 backend tests**, offline gallery/browser checks and four unchanged desktop payload identities. Ordinary backend compatibility also passed **18 contracts, with one expected skip** for standard AP when the research-only evaluator is absent; existing workflows need not install it. This stage rehashed the exact previously UI-tested desktop payloads; it did **not** rerun native UI interaction or claim new packaging work. Initial audit enumeration matched an `evaluation-gates` file on case-insensitive Windows; the directory-only guard was corrected and rerun without training. Upstream Torch autocast and existing Starlette/Vite deprecations were logged without changing production dependencies. Source checkpoints, logs, model hashes and completed verification are sealed separately.

Recommendation: **retain the production model and reject deployment of this candidate**. The next proposed experiment should first audit door/window class confusion, wall-hatching hard negatives and annotation coverage, then choose per-class precision requirements solely on validation data and evaluate conservative fusion against the wall-occupancy regression. It should isolate one change, retain unseen test layouts and specify a new hardware/time budget. Further training, a larger GPU run, partial-backbone adaptation or a window-only fusion variant needs separate approval and research-only rights handling. No second run, candidate promotion, production preprocessing change or paid computation occurred. **Stage 5E ends after this one pilot and evaluation.**
