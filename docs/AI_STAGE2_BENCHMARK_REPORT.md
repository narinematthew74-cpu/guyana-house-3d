# Stage 2 — AI recognition benchmark

Date: 2026-10-21. No serving-model change. Stage 3 remains unstarted.

The benchmark infrastructure and available-data comparison are complete. **Comprehensive real-drawing and Guyanese accuracy remain unestablished:** no permissioned independently annotated regional drawings were available. The primary scored set is locally rendered real-derived geometry, not original architectural scans. These results do not certify accurate reconstruction of real houses.

Full results and offline inspection: [open index.html](../.verification/stage2/20261021-235454-7a19ec944297/index.html). Run `20261021-235454-7a19ec944297`; protocol hash `7a19ec94429755877a5291fcab4789ff45122b59381adb5fa413e8c3f758568f`. The report retains [protocol/environment](benchmarks/stage2-v1/protocol.json) and [machine-readable summary](benchmarks/stage2-v1/summary.json).

## Reused tools and changes

Inspected `ghai/nn/infer.py` (sheet rectification, deskew, content crop, stroke adaptation, inference and export), `ghai/nn/extract.py` (thresholds, axis-oriented walls, connected components and opening rules), and `ghai/to_house.py` (normalization, wall joining, opening attachment, snapping and HouseModel validation). There is no `ghai/nn/to_house.py`; reconstruction lives one directory above `nn`.

Reused `nn/evaluate.py`, pixel confusion/AP/room metrics, annotation validation, public dataset adapters/registry, group/fingerprint deduplication, and real-eval preprocessing/footprint diagnostics. Reviewed both run records, historical `eval-validation` reports and `AI_MODEL_COMPARISON.md`. Existing object and wall-geometry scores use the same extractor on prediction and ground-truth masks; they are retained as **oracle diagnostics**, not independent geometry accuracy. Existing real-eval count verdicts permit roughly 25% count error and do not establish detection precision/recall.

Added `ghai.benchmark`: frozen hashes, source-polygon door/window/room matching, pixel boundary diagnostics, generated-wall back-projection, per-category comparison, independent output directories, and offline 3D inspection. Added training/feedback exclusion checks only; serving inference, extraction and reconstruction algorithms were not changed in Stage 2. No packages or system dependencies were installed.

## Datasets, rights and coverage

| Source | Evaluated | Rights and provenance | Scope |
|---|---:|---|---|
| ResPlan validation | 298 plans, each on both best checkpoints | Authors' derived geometry CC BY 4.0; original listing drawings are not supplied/licensed | South Asian, residential, single floor; locally rendered 512×512 |
| Project-generated diagnostic house | 4 images × raw/prepared × 2 models = 16 runs | Project-owned generator output; ONE house group | Digital, simulated scan, unrealistic photo, realistic camera photo |
| RP-001 / RP-002 | 0 | No verified drawing permission evidence; local evaluation_only label insufficient | Excluded, not redistributed |
| User-linked FloorPlanCAD mirror | 0 | Conflicting license metadata and underlying drawing rights | Metadata audit only; no data download |
| Guyana / Caribbean | 0 | No suitable permissioned, independently annotated set available | Explicit coverage gap |

ResPlan attribution: Abouagour et al., *ResPlan: A Large-Scale Vector-Graph Dataset of 17,000 Residential Floor Plans*, CC BY 4.0. Its upstream [README](https://github.com/m-agour/ResPlan/blob/main/README.md) and existing source record distinguish derived geometry from original images and retain takedown/release review flags. Dataset revision and local hashes are frozen. No new datasets were downloaded.

Render styles: 146 solid, 77 hatched and 75 gray-wall plans. The room-count strata contain 66 plans with ≤6 rooms and 232 with >6 rooms; this is layout complexity, not a verified building-area classification. All 298 images are 512×512 with estimated scale. Residential/commercial, small/large physical buildings, multiple storeys, varied input resolutions, real scans/photos and regional drafting accuracy cannot be claimed from this set.

The [supplied mirror](https://huggingface.co/datasets/guruprasad-hegde/FloorPlanCAD) tags CC BY-SA 4.0 but describes noncommercial licensing. The [original project](https://floorplancad.github.io/) licenses its annotations CC BY-NC 4.0 and disclaims drawing copyright ownership. The card calls the conversion a test split while the viewer labels it train. Described masks trace primitives at fixed stroke width, not filled wall bands; no room polygons are described. Resolve rights, original groups/splits, optional mask availability and coordinate transforms before any adapter or ingestion. Do not use this mirror for training as supplied.

Source audit: [sources.json](../ai/benchmarks/sources.json). Data management and annotation requirements: [benchmark guide](../ai/benchmarks/README.md).

## Checkpoints and protocol

- `R20261003-124349-commercial_compatible-quick/model.pt` (selected), SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`.
- `R20261009-103214-commercial_compatible-quick/model.pt` (experimental fine-tuned candidate), SHA256 `8be3a006baf36a6a92f57224eaba04d0d898a1b63f6a4eb98df144535eb0fb8f`.

Both receive the same complete 298-example frozen validation set. Neural comparison follows existing evaluation: area resize to the 256px checkpoint input, softmax, bilinear probabilities back to annotation resolution, then unchanged extraction. Production sheet adaptation is evaluated separately on the synthetic inputs. This is a development comparison on previously used validation data, not a fresh independent final test. All 296 final test plans remain sealed.

## Pixel recognition

| Class | Selected P / R / IoU | Candidate P / R / IoU | IoU change |
|---|---|---|---|
| wall | 0.8998 / 0.9246 / 0.8383 | 0.8607 / 0.9241 / 0.8039 | -0.0344 |
| door | 0.7454 / 0.8888 / 0.6818 | 0.7822 / 0.9026 / 0.7213 | +0.0395 |
| window | 0.7421 / 0.9569 / 0.7181 | 0.7292 / 0.9622 / 0.7089 | -0.0092 |
| room | 0.9780 / 0.9587 / 0.9385 | 0.9802 / 0.9596 / 0.9413 | +0.0028 |

Foreground mean IoU: selected 0.7942; candidate 0.7938. These are pooled pixel metrics; they are not the percentage of houses reconstructed correctly.

The later fine-tune improves pixel IoU for door, room, while regressing for wall, window. This reproduces a per-class tradeoff, not a uniform improvement. Keep the selected model unchanged; use the source-instance and category tables alongside pixel scores before considering any future promotion.

## Source-annotation instance recognition

Greedy, one-to-one source polygon IoU ≥0.5 with holes retained. Counts below are pooled across all images. An unmatched prediction/annotation can reflect a localization or shape error, rather than an entirely invented/missing physical object. Center errors are conditional on successful matches and expressed in image pixels.

| Model | Class | Precision | Recall | F1 | Extra / missed | Matched center error px |
|---|---|---:|---:|---:|---:|---:|
| selected | door | 0.6964 | 0.6426 | 0.6684 | 606 / 773 | 1.8549 |
| selected | window | 0.7409 | 0.5695 | 0.6440 | 433 / 936 | 2.0280 |
| selected | room | 0.8972 | 0.7445 | 0.8138 | 206 / 617 | 7.3038 |
| candidate | door | 0.7927 | 0.7282 | 0.7590 | 412 / 588 | 1.7847 |
| candidate | window | 0.7347 | 0.5593 | 0.6352 | 439 / 958 | 2.0649 |
| candidate | room | 0.9273 | 0.7818 | 0.8483 | 148 / 527 | 6.5004 |

Pixel error counts distinguish absent foreground from wrong-class predictions. They count pixels, not separate architectural elements.

| Model / GT class | Predicted background (missed pixels) | Wrong foreground class pixels | Extra class pixels (all non-class GT) |
|---|---:|---:|---:|
| selected / wall | 83997 | 279944 | 496783 |
| selected / door | 3735 | 63113 | 182498 |
| selected / window | 10927 | 22419 | 257531 |
| selected / room | 751884 | 579066 | 694864 |
| candidate / wall | 68703 | 297578 | 721494 |
| candidate / door | 1506 | 57055 | 151039 |
| candidate / window | 4176 | 25104 | 276678 |
| candidate / room | 595062 | 708445 | 625312 |

## Per-category results

All categories use identical example membership for both models. Missing categories have no scores.

| Category | n | Selected / candidate wall IoU | Door F1 | Window F1 | Room F1 |
|---|---:|---|---|---|---|
| large_room_count | 232 | 0.8357 / 0.8004 | 0.6586 / 0.7501 | 0.6293 / 0.6245 | 0.8077 / 0.8476 |
| small_room_count | 66 | 0.8475 / 0.8165 | 0.7255 / 0.8105 | 0.7037 / 0.6791 | 0.8460 / 0.8522 |
| grey | 75 | 0.8212 / 0.7970 | 0.5239 / 0.6781 | 0.6019 / 0.5526 | 0.7694 / 0.8314 |
| hatched | 77 | 0.8312 / 0.7936 | 0.6957 / 0.7775 | 0.6065 / 0.6164 | 0.8346 / 0.8591 |
| solid | 146 | 0.8497 / 0.8124 | 0.7283 / 0.7913 | 0.6874 / 0.6892 | 0.8248 / 0.8513 |

## Reconstruction and error attribution

| Diagnostic | Selected | Candidate |
|---|---:|---:|
| Wall segmentation boundary mean distance (px) | 0.7719 | 1.0484 |
| Room segmentation boundary mean distance (px) | 1.8530 | 1.7778 |
| Median raster ridge-width difference (px; coarse proxy) | 0.4002 | 0.6373 |
| Generated wall occupancy IoU (per-image mean) | 0.7113 | 0.6883 |
| Schema/geometric HouseModel validity rate | 1.0000 | 1.0000 |
| Foreground pixels with max softmax <0.7 (per-image mean) | 0.0591 | 0.0539 |

Boundary distances diagnose positioning, not wall-junction correctness. Raster ridge widths diagnose segmentation thickness only; they do not establish true material/structural thickness. Generated wall occupancy restores the sheet origin and cuts opening spans at plan level, including windows, then compares wall bands against the native class mask. It measures raster fidelity under that convention, not true building footprint, room graph, or load-bearing structure.

Layer attribution: off-diagonal pixel confusion is neural segmentation error. Comparing direct source-instance scores with `oracleDiagnostics.objectsVsOracle` exposes the effect of the shared extractor/annotation representation; an oracle can itself miss valid source objects. Additional changes between extracted objects and generated wall bands arise from centerline approximation, snapping/joining, minimum sizes, opening clipping/overlap removal, and normalization. This evidence localizes failure layers, but cannot assign every case a unique causal diagnosis automatically. Original prediction/GT JSON, masks, match ids and reconstruction warnings remain inspectable.

Not reliably measured: true wall instance counts and junction topology; correct supporting-wall association; room adjacency/connectivity correctness; individual room split/merge graph accuracy; true exterior footprint IoU; absolute dimensional accuracy; roof, column, stair and multi-floor reconstruction accuracy. Native wall graphs, complete independent reconstruction annotations and verified scale anchors are unavailable. No substitute scores are presented as these metrics. Room instance misses/extras and boundary distances are available, but are not labeled as verified split/merge errors.

## Synthetic preprocessing comparison

Known counts: 7 doors, 9 windows, 7 rooms; known dimensions 36ft ×30ft. Width is supplied to inference and is not an independent scale test. Depth is a diagnostic check against 9.144m. These are four variants of one house, never a real-world accuracy estimate.

| Model | Input | Preparation | Doors / windows / rooms | Valid house | Reconstructed depth m |
|---|---|---|---|---|---:|
| selected | RP-003 | raw | 0 / 17 / 5 | True | 8.92 |
| selected | RP-003 | prepared | 7 / 10 / 7 | True | 8.92 |
| selected | RP-004 | raw | 0 / 0 / 6 | True | 9.22 |
| selected | RP-004 | prepared | 7 / 9 / 7 | True | 8.93 |
| selected | RP-005 | raw | 0 / 4 / 3 | True | 6.04 |
| selected | RP-005 | prepared | 7 / 6 / 7 | True | 8.06 |
| selected | RP-006 | raw | 1 / 2 / 1 | True | 5.84 |
| selected | RP-006 | prepared | 6 / 8 / 7 | True | 8.88 |
| candidate | RP-003 | raw | 3 / 11 / 5 | True | 8.86 |
| candidate | RP-003 | prepared | 7 / 9 / 7 | True | 8.92 |
| candidate | RP-004 | raw | 1 / 1 / 5 | False | unavailable |
| candidate | RP-004 | prepared | 7 / 8 / 7 | True | 8.93 |
| candidate | RP-005 | raw | 1 / 2 / 5 | True | 9.33 |
| candidate | RP-005 | prepared | 8 / 6 / 7 | True | 8.07 |
| candidate | RP-006 | raw | 3 / 2 / 3 | True | 8.66 |
| candidate | RP-006 | prepared | 7 / 7 / 7 | True | 8.88 |

Preparation substantially improves recognition on this one CAD-style house. It still produces extra/missed windows and photo errors. RP-005's unrealistic projection should remain a stress diagnostic, not a physical camera/scale benchmark. Keep production preprocessing unchanged pending broader permissioned comparisons; do not infer a general accuracy gain from these four images.

## Visual inspection and concrete errors

The [offline inspector](../.verification/stage2/20261021-235454-7a19ec944297/index.html) supplies the original image, GT overlay, prediction/objects, pixel differences, match ids and confidence, plus draggable 3D wall/opening reconstruction from the actual HouseModel. Green = correct foreground, cyan = missed foreground, red = extra foreground, magenta = incorrect class. These colors refer to pixels; independent instance matches are listed separately. Synthetic rows explicitly lack aligned GT masks. No external requests are needed.

- **resplan-3786 (door)**: source-annotation F1 0.0000; 12 unmatched predictions, 14 unmatched annotations. [Input](benchmarks/stage2-v1/examples/door-resplan-3786-input.png), [GT](benchmarks/stage2-v1/examples/door-resplan-3786-truth.png), [prediction](benchmarks/stage2-v1/examples/door-resplan-3786-prediction.png), [differences](benchmarks/stage2-v1/examples/door-resplan-3786-difference.png). Missed ids: `o13, o14, o15, o16, o17, o18, o19, o20, o21, o22, o23, o24, o25, o57`; extra ids: `door-1, door-2, door-3, door-4, door-5, door-6, door-7, door-8, door-9, door-10, door-11, door-12`.
- **resplan-10797 (window)**: source-annotation F1 0.0000; 5 unmatched predictions, 9 unmatched annotations. [Input](benchmarks/stage2-v1/examples/window-resplan-10797-input.png), [GT](benchmarks/stage2-v1/examples/window-resplan-10797-truth.png), [prediction](benchmarks/stage2-v1/examples/window-resplan-10797-prediction.png), [differences](benchmarks/stage2-v1/examples/window-resplan-10797-difference.png). Missed ids: `o35, o36, o37, o38, o39, o40, o41, o42, o43`; extra ids: `window-11, window-12, window-13, window-14, window-15`.
- **resplan-3657 (room)**: source-annotation F1 0.1111; 5 unmatched predictions, 11 unmatched annotations. [Input](benchmarks/stage2-v1/examples/room-resplan-3657-input.png), [GT](benchmarks/stage2-v1/examples/room-resplan-3657-truth.png), [prediction](benchmarks/stage2-v1/examples/room-resplan-3657-prediction.png), [differences](benchmarks/stage2-v1/examples/room-resplan-3657-difference.png). Missed ids: `o1, o2, o3, o4, o5, o6, o7, o8, o9, o41, o43`; extra ids: `room-47, room-48, room-50, room-51, room-52`.

These examples are automatically selected by lowest class F1, not hand-picked demonstrations of improvement. Images are local renderings of ResPlan derived geometry, with attribution above. The full inspector exposes every example on both models.

Visual review adds necessary context: in `resplan-3786`, doors can be near the right locations yet fail strict source-polygon IoU. For example, source door `o13` is approximately 5px thick while nearby predicted `door-2` is 12px thick; their overlap falls below the matching threshold. Its zero door F1 therefore does not mean no door locations were found. It exposes opening-band shape/width mismatch as well as the limits of an IoU-only detection definition. Preserve this score, but add a separately specified localization/width diagnostic on future reviewed development data rather than relabeling all unmatched boxes as hallucinations.

In `resplan-3657`, the curved outer boundary is approximated by axis-aligned wall fragments and predicted room regions extend outside the drawn enclosure. This visually illustrates both segmentation leakage and the reconstruction representation's difficulty with non-rectilinear walls. In `resplan-10797`, visible window predictions also need band-width/position review before interpreting all unmatched instances as physical omissions. These are image/geometry inspections, not independently verified structural assessments.

## Guyanese architectural priorities

No regional scores are available. Elevated houses need separation of inhabited upper-floor walls from open undercroft columns; verandas/porches need exterior/open-space labels; exterior stairs need direction, landing and floor-level relationships; concrete columns need point/footprint instances distinct from wall junctions; mixed-use buildings need room/use labels and varied symbol conventions. These are requested evaluation targets, not claims about features measured in the current set.

The [CH&PA drawing guidance](https://chpa.gov.gy/single-window/) describes black-and-white submissions, colored change hatching, black dimensions and imperial sheet scales. Those are relevant future test conditions; the guidance does not grant reuse rights for submitted/sample drawings. Its [contractor catalogue](https://contractors.chpa.gov.gy/catalogues) is a potential route for requesting permission, not an evaluation dataset. No drawings were downloaded from it and no parties were contacted.

## Recommendations before training

1. Obtain permissioned, independently reviewed Guyanese/Caribbean sheets and preserve house/revision groups across digital, scan and photo variants. Reserve an untouched regional test set before selecting settings. Document annotation completeness, source rights, metric anchors and unsupported features.
2. In Stage 3, prioritize direct correction and linked 3D updates, explicit uncertain predictions and unsupported geometry, then audit opening/room instance losses and wall snapping on the worst examples. Preserve correction history and separate independently reviewed training candidates from test data. Stage 3 implementation has not begun.
3. Compare preprocessing options on a permissioned development set without changing serving behavior: crop retention around porches/stairs, thin/hatched walls, photo rectification, resolution sensitivity and scale-anchor handling. Existing synthetic raw/prepared evidence supports investigation, not automatic deployment.
4. Only after approval, consider controlled fine-tuning using licensed real drawings, reviewed complete annotations, replay of existing licensed data and targeted hard examples. Keep regional test houses and all derivatives out of training. Use paired validation metrics per class/category; require no material wall/window regression and independently reviewed reconstruction improvements. Expand model taxonomy for stairs/columns only with suitable labels, rather than silently mapping them into current classes.

Risks: regional domain shift, source-rights uncertainty, thin-wall loss at 256px input, class imbalance, incomplete labels, correlated capture variants, estimated scale, annotation/extractor mismatch, and default 3D heights/roofs. More epochs alone cannot resolve unsupported labels or missing reconstruction ground truth. There is no measured promise of improved accuracy from a new training run.

Compute: this full CPU benchmark took 812.4s, using 4 PyTorch threads and no GPU/paid APIs. The historical small fine-tune used about 45 CPU minutes, but that is not a forecast for a larger real-drawing run. First time a bounded pilot only after approval; measure throughput/RAM and estimate wall-clock from sample/epoch budget before requesting a longer CPU/GPU run. No GPU rental, paid API use or dependency installation was initiated.

## Verification and remaining limits

- Full benchmark failures: 0; selected file and both evaluated checkpoint hashes unchanged: True.
- Dataset freeze/verification: 1,500 training examples checked; no exact or existing near-fingerprint train overlap; 298 validation examples reserved. The [final-test reservation ledger](../ai/benchmarks/manifests/final-test-reservations-v1.json) also protects all 296 test source groups/fingerprints against split relabelling, without opening their images/masks. Test metadata/fingerprints may be read for leakage checks; final test images/masks are not evaluated.
- Automated AI suite excluding training files: 321 passed, 1 skipped. Two targeted feedback leakage tests passed. The final targeted benchmark rerun passed 14 tests, including a new metadata-only final-test reservation check. Tests cover matching, source holes, boundary error, opening back-projection, immutability, hashes and training exclusion.
- Frontend regression: 568/569 passed initially; one overlapping disk-save test hit its 5-second timeout under concurrent CPU load. Isolated rerun passed all 7 storage tests. Existing Windows native integration passed 9 checks: private runtime/security, browser migration, offline inference/review, WebGL/editing, close flush, restart persistence, backups and unchanged model. No frontend source was changed in Stage 2.
- Validation incident: initial validation invocations included legacy tests that perform tiny synthetic training in temporary test directories. This crossed the no-training instruction. The broader invocation was stopped, those files were excluded, and subsequent checks avoided optimizer runs. No serving or historical project checkpoint was trained, overwritten or promoted; their recorded hashes remain unchanged. Temporary test output is not a training candidate or a benchmark result.
- Offline viewer and exact sample reproduction evidence are linked below when generated. The reproduction check repeats a spread-out subset, not the entire benchmark. A clean-machine installer test was not repeated for this evaluation-only change.

- [viewer-test.json](benchmarks/stage2-v1/viewer-test.json): passed = True.
- [reproduction.json](benchmarks/stage2-v1/reproduction.json): passed = True.

## Perfect-mask extraction audit

Supplied perfect source segmentation masks to the unchanged extractor on all 298 validation plans, then matched its outputs directly to original source polygons. This isolates rule/representation losses without neural predictions or any training. It is a diagnostic, not a guaranteed accuracy ceiling: a learned prediction could sometimes compensate for rule mismatches. [Audit summary](benchmarks/stage2-v1/oracle-extraction-audit.json).

| Class | Perfect-mask extraction P / R / F1 | Selected prediction F1 | Candidate prediction F1 |
|---|---|---:|---:|
| door | 0.9753 / 0.9140 / 0.9437 | 0.6684 | 0.7590 |
| window | 0.9890 / 0.7838 / 0.8745 | 0.6440 | 0.6352 |
| room | 0.9986 / 0.8828 / 0.9371 | 0.8138 | 0.8483 |

Perfect-mask reconstruction wall occupancy IoU is 0.8379 across 298 generated houses, versus 0.7113 for selected-model predictions. Thus segmentation accuracy alone does not establish faithful geometry: rule extraction/normalization/reconstruction and source representation remain separate improvement targets. These differences are diagnostic comparisons, not an additive causal error decomposition.

## Terminal snapshot comparison

Additionally evaluated both available `last.pt` terminal/resume snapshots on the same deterministic 60-example validation subset. Best-checkpoint results below use exactly those same example ids from the full run; do not compare these subset scores directly to the 298-image totals. No snapshots were selected. [Ids, hashes and complete subset summary](benchmarks/stage2-v1/resume-comparison.json).

| Run / file | Wall IoU | Door IoU | Window IoU | Room IoU | Mean IoU |
|---|---:|---:|---:|---:|---:|
| R20261003-124349-commercial_compatible-quick / last.pt | 0.7907 | 0.6802 | 0.6961 | 0.9419 | 0.7772 |
| R20261009-103214-commercial_compatible-quick / last.pt | 0.8421 | 0.7245 | 0.7146 | 0.9505 | 0.8079 |
| R20261003-124349-commercial_compatible-quick / model.pt | 0.8386 | 0.6853 | 0.6965 | 0.9450 | 0.7913 |
| R20261009-103214-commercial_compatible-quick / model.pt | 0.8026 | 0.7253 | 0.6817 | 0.9464 | 0.7890 |

Approval remains required before Stage 3, new model training, model replacement, restricted data ingestion or major inference changes. The main remaining blocker to a comprehensive real-drawing benchmark is rights-cleared, independently annotated diverse/regional data.
