# Stage 4A — advanced AI preparation

Date: 2026-10-23. Scope: preparation, diagnostics and evaluation only. No optimizer was run, no checkpoint was replaced, and no selected-model or production preprocessing change was made.

## Outcome and review status

Implemented local dataset staging and cross-source audits, experimental preprocessing comparisons, reconstruction diagnostics, proposed training protocols and fail-closed evaluation gates. The development Python environment now passes direct and browser inference checks. Important prerequisites remain unresolved: the historical OpenCV exception cannot be reproduced, restricted datasets are not available locally with reviewed permission receipts, and independent permissioned Guyanese/Caribbean originals are absent. These limits prevent claiming production accuracy improvements or readiness to promote a model.

The selected checkpoint remains `R20261003-124349-commercial_compatible-quick`, SHA256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. The October 9 checkpoint is a comparison candidate only. The working Stage 3 desktop executable/runtime was exercised without rebuilding it.

Before changes, a source checkpoint was created at `../guyana-house-3d-removed-files/checkpoints/pre-stage4a-20261023-132613.zip`. The existing working tree contained earlier-stage changes; they were preserved rather than committed together or reset.

## 1. Environment investigation

The historical evidence is `.verification/stage3-browser-dev-runtime-failure.log`: an unspecified OpenCV C++ exception surfaced through the browser import route. That log contains no native call-site traceback. The earlier test used a different, CPU-heavy browser graphics profile; resource pressure is a hypothesis, not an established cause.

Current findings:

| Check | Result |
|---|---|
| Development Python | 3.12.10, repository-local `backend/.venv` |
| OpenCV provider | Exactly one: `opencv-python-headless==5.0.0.93`; imported OpenCV 5.0.0 |
| NumPy / Torch | 2.5.3 / 2.14.1+cpu; CUDA unavailable |
| Package consistency | `pip check`: no broken requirements |
| Native OpenCV binary | Development and packaged `cv2.pyd` share SHA256 `eefedf6ee006a84bbc7d3df5ec66046429b8c95dbfd5f8f8f98c5772b91d6d48` |
| Native operations | Resize, connected components, contours, blur, homography and Hough operations pass |
| Bounded inference | Same ResPlan 10047 image, selected model, explicit 12 m width: complete valid reconstruction; about 5.8 s in the initial diagnostic |
| Default-thread inference | Same image and width also succeeds with normal OpenCV thread defaults |
| Browser with development venv | Actual inference, corrected 3D, undo/redo, recovery, original-image preservation and reload pass |

No dependency conflict, duplicate provider or ABI mismatch was found. **The historical failure's root cause is unresolved; no dependency repair is claimed.** Reinstalling healthy packages would not establish a cause. No system Python, development packages or packaged dependencies were changed.

Added `tools/ai-environment-doctor.py` with dependency/native diagnostics and optional full inference, plus exact-version and SHA256 wheel locks. Archived all **47** installed distributions, then created a separate `.verification/stage4a/clean-venv` and installed offline using `--no-index --require-hashes`. The clean environment passed `pip check`, OpenCV/PyTorch smoke checks, actual selected-model inference (about 4.9 s), and all 52 preparation tests. This demonstrates reproducible installation on this Windows/Python combination without changing the working venv or system Python. The first archive probe incorrectly counted setuptools' vendored metadata as additional wheel metadata; top-level metadata selection was fixed and a regression fixture added before the successful installation.

[Setup instructions](AI_STAGE4A_SETUP.md) explain isolated recreation, the archived wheels, CPU-build verification and venv-only repair if a real conflict is detected. Keep the wheel archive for offline restoration; source checkpoints contain locks, not the wheels. OpenCV's maintainers advise using a single wheel provider because all providers install into the same namespace. [OpenCV packaging guidance](https://pypi.org/project/opencv-python-headless/).

Evidence: `.verification/stage4a/environment-dev.json`, `environment-default.json`, `environment-clean.json`, `clean-install-v2.log`, `clean-evaluation.log`, `packaged-environment.json`, `browser-dev/report.json`. Hash lock: `ai/environments/windows-py312-cpu.hashes.txt`; local wheel inventory: `.verification/stage4a/wheelhouse/sha256.json`.

## 2. Datasets, rights and ingestion

| Source | Availability and license review | Stage 4A status |
|---|---|---|
| ResPlan | Existing local derived vector geometry; CC BY 4.0 data, with original listing drawings excluded and existing release-review/takedown flags retained | Existing adapter, 1,500 training masks and frozen development examples reused; no new download |
| Project synthetic generator | Local project-generated drawings | Separate diagnostic cohort; no real-world accuracy claims |
| CubiCasa5K | No local raw archive. Repository LICENSE says CC BY-NC 4.0; previous registry records CC BY-NC-SA 4.0 for the Zenodo archive | Conditional local SVG-polygon ingestion, not official-archive validation. Exact archive/version rights must be reconciled; noncommercial restrictions remain |
| FloorPlanCAD | No local raw archive. Upstream licenses annotations/site CC BY-NC 4.0 and disclaims underlying drawing ownership | Conditional reviewed COCO pixel-export ingestion; native CAD curves require a reviewed converter |
| User-linked FloorPlanCAD mirror | No local download. Card header says CC BY-SA 4.0 while body says noncommercial; title says test split while viewer labels all samples train | Quarantined. Known mirror URL cannot be staged as training data; canonical identity and rights must be reconciled |
| Guyanese/Caribbean originals | No permissioned original collection available | Required future independent regional cohort; no proxy regional accuracy claimed |

Source review: [ResPlan](https://github.com/m-agour/ResPlan), [CubiCasa repository license](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE), [FloorPlanCAD license and formats](https://floorplancad.github.io/), [user-linked mirror card](https://huggingface.co/datasets/guruprasad-hegde/FloorPlanCAD). The Zenodo record was not independently accessible during this review; the older registry evidence was preserved without removing possible share-alike obligations. No restricted drawings were downloaded.

`ai/experiments/stage4a/sources.json` records availability, rights questions and source links. Other sources can enter through reviewed local COCO exports, with individual rights and annotation review rather than blanket approval.

`cohort-intake.example.json` specifies provenance, building-family/storey grouping, source/image transforms, annotation coverage and regional style/capture strata for permissioned future intake. It is a collection checklist, not evidence that those cohorts already exist.

The new `ghai.preparation ingest` command reuses `TrainingExample` and the existing CubiCasa adapter. It preserves raw files and records their byte hashes before/after staging. Every staged version stores source IDs, labels, declared coordinates, annotation semantics, canonical splits, building groups, a hashed local permission receipt and the annotation-file digest. It creates no masks and records `trainingAuthorized: false`.

CubiCasa polygon conversion now handles nested affine transforms, viewBox coordinates and multiple polygons. Strict staging rejects unsupported SVG constructs for review, missing image/SVG pairs, external entities, invalid geometry and unreviewed source labels. This is **not** a complete arbitrary SVG/CAD parser. The enhanced adapter passed generated contract fixtures; it has not been validated against the full official archive.

COCO support requires explicit pixel coordinates, exact image dimensions, source-label mappings, annotation semantics and canonical building-family partitions. It preserves multipart polygons and boxes as those geometry types. RLE and unresolved native CAD/vector semantics fail rather than being interpreted as architectural walls. FiftyOne normalized boxes/instance masks from the mirror need a separately reviewed export; their mask coverage must not be invented from bounding boxes.

Duplicate checks include exact image hashes, four-rotation perceptual hashes, building groups, and existing layout fingerprints when annotations support them. Cross-source `audit` verifies staged annotation/image hashes and finds collisions across separately staged datasets. Suspected near duplicates crossing partitions fail for review. These screens are not proof of independence: crops, redrawn variants and building families still require human reconciliation. The existing frozen Stage 2 training-exclusion guard remains in place. Staged research data is kept outside prepared production training directories.

The two new synthetic development sources are frozen under `ai/benchmarks/assets/stage4a-v1/` and reserved by `ai/benchmarks/manifests/stage4a-v1.json`. Existing training collection now also excludes these IDs, source groups and exact image hashes before any optimizer is constructed. All capture variants must retain their parent evaluation group. This supplements the existing real-source reservations; cross-source near-duplicate review remains necessary. The frozen-data/training-separation verification passed after adding these reservations.

## 3. Preprocessing benchmark

`ai/tools/stage4a_benchmark.py` evaluates the selected and October 9 checkpoints on identical development inputs. It uses two existing frozen ResPlan validation renders and two locally generated synthetic sources, each with 11 capture conditions and four preprocessing methods: 352 planned model/input/method cases. The 296 final-test drawings are not used in this Stage 4A comparison.

Conditions cover original rendering, lower/higher resolution, thinner/thicker ink, paper-gradient scan simulation, noise/JPEG compression, rotation, simulated perspective photography, interfering labels/dimension lines and colored-ink luminance. Methods are production-style preprocessing, identity, CLAHE, and experimental rectification/deskew/background flattening.

Image and ground-truth transforms share coordinate registration. Pixel confusion counts include content cropped out by preprocessing as background predictions rather than ignoring it. The production-style method replays geometry using rounded diagnostic metadata to register truth exactly; it is not a bit-for-bit full production pipeline replay. Ink perturbations retain the original physical wall-band labels. Capture perturbations cannot establish performance on true photographs or new architectural symbol conventions.

All **352 cases completed with zero execution failures**. Each method below has 22 cases per source kind, consisting of only two underlying sources and their 11 correlated capture variants. Results for the selected model:

| Source kind | Method | Wall IoU | Door IoU | Window IoU | Room IoU | House-validator pass rate |
|---|---|---:|---:|---:|---:|---:|
| Real-derived renders | Production-style replay | 0.5508 | 0.3469 | 0.3456 | 0.5584 | 21/22 |
| Real-derived renders | Identity | 0.8484 | 0.7002 | 0.7672 | 0.9511 | 22/22 |
| Real-derived renders | CLAHE | 0.8480 | 0.6908 | 0.7506 | 0.9579 | 22/22 |
| Real-derived renders | Rectify/deskew/flatten | 0.8479 | 0.6948 | 0.7658 | 0.9490 | 22/22 |
| Synthetic | Production-style replay | 0.6703 | 0.5068 | 0.6247 | 0.8453 | 22/22 |
| Synthetic | Identity | 0.7060 | 0.4571 | 0.6045 | 0.7579 | 19/22 |
| Synthetic | CLAHE | 0.6900 | 0.4509 | 0.5881 | 0.7673 | 20/22 |
| Synthetic | Rectify/deskew/flatten | 0.7169 | 0.4719 | 0.6339 | 0.7644 | 21/22 |

**Main finding:** the current largest-connected-component crop can discard valid, disconnected drawing components. On clean ResPlan 10060, its crop is `[278,133,496,444]`, retaining the right-hand living-room component while excluding other rooms from a complete 512-pixel drawing. This is visible in the saved prepared/ground-truth overlays. Neural inference cannot recover structures removed from its input. Audit whole-building crop selection before assuming retraining is the first remedy. Larger-component union or no-crop experiments should be compared on independent originals before changing production.

Identity preprocessing is promising for these real-derived renders, but synthetic door/room and reconstruction results regress relative to production. Therefore neither identity nor flattening is a universal replacement on this evidence. On identity real-derived inputs, the October 9 model again trails the selected model on wall/window IoU (0.7941/0.7468 versus 0.8484/0.7672), while improving doors/rooms (0.7126/0.9625 versus 0.7002/0.9511).

Across both models and all methods, 338/352 cases yielded validator-passing houses; all 338 rebuilt identically from the same annotations. Fourteen cases failed reconstruction: 12 had no identified exterior walls and two had no usable walls. Of the 338 passing houses, 300 still had endpoint disconnection warnings under the approximate 25 mm diagnostic tolerance. A passing schema validator therefore does not establish correct architectural connectivity. No endpoint recognition accuracy is inferred from this count.

Outputs include per-case confusion matrices, extraction/reconstruction diagnostics and overlays. Full results: `.verification/stage4a/preprocessing-v1/`. Retained compact results: [summary](benchmarks/stage4a-v1/summary.md), [JSON](benchmarks/stage4a-v1/summary.json). The offline `inspection.html` in the full-results directory offers 24 model/capture/method overlay examples; browser checks loaded the first and last examples successfully. There is a large wall-time outlier in one case, so this run's timing is not a controlled throughput benchmark; do not use its total duration to estimate training costs.

No production preprocessing default will change based on this small, correlated development sample. Preprocessing choice must be tested on permissioned independent originals, with critical-class and reconstruction checks, before release.

## 4. Architectural category readiness

The existing annotation schema already admits `stair`, `column` and generic `opening`; space subtypes can represent verandas. Production segmentation remains exactly background, wall, door, window and room. No logits, probabilities or model detections for additional categories were introduced.

| Category | Reusable representation | Required before automatic reconstruction |
|---|---|---|
| Stairs | `stair` annotations; existing manually configured 3D stairs | Flight/landing footprint, ascent direction, floor linkage, reviewed rise/run |
| Concrete columns | `column` footprint | Material must be annotated explicitly; elevation, renderer/schema support and collision tests |
| Porches/verandas | Room subtype `gallery_veranda`, experimental outdoor metadata | Exterior-space boundaries, slab/elevation and support/railing relationships; avoid treating every porch as an enclosed room |
| Exterior/interior walls | Wall objects and existing 3D exterior flag | Explicit wall-role labels, unknown role preserved, reviewed envelope boundaries |
| Structural openings | Generic opening annotations and stable wall bindings | Valid supporting wall, offset/width, height/sill and subtype known or explicitly unknown |

`ai/experiments/stage4a/categories.json` records these experimental contracts. Metadata support is not a trained recognition capability. A future new output head requires approved training, independent annotations, reconstruction migration and evaluation.

## 5. Why earlier fine-tuning regressed

The existing identical-input 298-drawing comparison is the appropriate historical comparison, rather than comparing unlike reports. These are previously used development data, not a fresh independent final evaluation. [Existing comparison report](AI_MODEL_COMPARISON.md):

| Class IoU | Selected October 3 | October 9 candidate | Change, percentage points |
|---|---:|---:|---:|
| Wall | 0.8383 | 0.8039 | -3.44 |
| Door | 0.6818 | 0.7213 | +3.95 |
| Window | 0.7181 | 0.7089 | -0.92 |
| Room | 0.9385 | 0.9413 | +0.28 |
| Foreground mean | 0.7942 | 0.7938 | -0.04 |

The training-time mean-validation selection was particularly misleading: October 9's chosen epoch improved its reported mean only slightly while reducing critical wall/window scores compared with the parent's chosen epoch. Stage 2 recomputation also exposed differences between training-time resize/augmentation scoring and the later standardized benchmark. Those measurements must not be mixed.

Read-only audit counted all 1,500 training masks: background **51.127%**, wall **6.195%**, door **0.763%**, window **0.983%**, room **40.932%**. Recorded class weights were background 0.25, wall 0.70, door 2.01, window 1.77, room 0.27. This is material imbalance, but does not by itself prove the cause of any regression.

| Factor | Evidence and interpretation | Isolating experiment |
|---|---|---|
| Class/loss balance | Inverse-square-root class weighting plus foreground Dice emphasizes rare classes; critical classes can trade off | Fixed data/seeds, critical-class weight ablation, then CE-versus-CE+Dice |
| Domain shift | Both runs used the same ResPlan source, so new-source domain shift is not established as the cause | Future approved new-domain mixture versus original-domain replay, score each domain separately |
| Annotation consistency | Derived wall bands/window strips differ from symbol boxes/native CAD primitives | Independent label-policy audit on identical images; do not convert missing labels into negative truth |
| Forgetting/drift | Weight initialization retained the parent, but wall/window losses followed further optimization | Same-data low-rate control; later fixed-teacher/replay control on approved new-domain data |
| LR and schedule | Candidate log explicitly records a fresh optimizer and schedule; max LR changed from 0.002 to 0.0003, fresh OneCycle warm-up | Fixed initialization/budget, constant low LR versus matched-maximum OneCycle |
| Schedule/budget | Candidate best epoch 2; interrupted before the requested 12 epochs completed, with nonmonotonic validation | Equal completed-epoch comparisons, full LR trace and three seeds |
| Architecture/resolution | Small 1.94 M parameter U-Net at 256 px may lose thin windows and fine line detail | Resolution ablation first, capacity ablation only with matched architecture controls and agreed budget |

These are testable hypotheses, not a proven causal attribution. No training was performed to resolve them during Stage 4A. Historical audit and pixel counts: `.verification/stage4a/history/history.json`.

## 6. Reconstruction evaluation and correction effort

`ghai.preparation.reconstruction.quality` extends the existing house validator with endpoint-to-wall connectivity checks, enclosure polygonization, room polygon validity, room-vertex distances to wall geometry, and opening-support/interval checks. Geometry is canonically hashed; the benchmark rebuilds from the same annotations with a fixed timestamp to compare deterministic results.

The endpoint tolerance defaults to 25 mm in inherited model units. Approximate source scale makes this a diagnostic tolerance rather than measured dimensional accuracy. Room polygon validity does not prove that a room was correctly recognized or enclosed by the right walls. Openings encode their orientation through wall binding; valid support/offset is not a ground-truth positioning score. Existing Stage 2 pixel/instance metrics remain available and are reused rather than replaced.

The new detailed endpoint/room/opening diagnostics currently cover the ground-floor arrays used by this benchmark. The existing house validator also checks upper-floor schema/geometry, but new per-floor structural scoring and floor-link truth remain future work; no multistorey recognition accuracy is claimed.

Footprint IoU is computed only when an explicit valid independent footprint polygon is supplied to `quality` or the `reconstruction --footprint` CLI. It uses closed wall-centreline enclosures, not the extent of all image ink. Reference coordinates must be reviewed as house-frame metres with the same boundary convention; exterior wall-face boundaries or pixel masks require conversion first. This benchmark has no such independent complete footprint annotation, so footprint IoU and dimensional accuracy remain null. Cropped CAD blocks cannot establish full-building footprint accuracy.

`correction_effort` reads Stage 3 audit events, excludes inactive history, and reports active events, object counts and correction types. Human time, acceptance rates and comparative user effort remain unavailable until an independent review study exists. Event counts are not inferred labor or accuracy.

## 7. Proposed experiments and evaluation gates

`ai/experiments/stage4a/protocol.json` defines common seeds, initialization, data identities, preprocessing, optimizer/loss settings and factor-isolating proposals. E00 tests reproducibility; E01/E02 isolate rate and schedule; E03/E04 test weighting/loss; E05 tests resolution; E06/E07 test approved new-domain replay and forgetting; E08 tests annotation policy; E09 tests capacity. These are non-executable proposals with `trainingAuthorized: false`. The current trainer does not yet implement every proposed ablation; future implementation requires Stage 4B scope and budget approval.

The gate checker requires identical dataset/case/house-group/annotation/preprocessing/metric identities, audited rights and leakage, independent review, reproducibility, adequate regional coverage, critical wall/window IoU/F1/precision/recall, valid reconstruction and structural outputs, reviewed correction effort and a positive paired independent-house gain interval. Declared coverage must match distinct reviewed house IDs and regional IDs must be a subset of real houses. Missing or nonfinite values fail. A deterministic paired-house bootstrap helper is provided; grouping independence remains the caller's reviewed responsibility.

Proposed thresholds: wall/window IoU loss no more than 0.005, critical F1/precision/recall loss no more than 0.01, real-drawing mean IoU gain at least 0.01, reconstruction and structural validity at least 98% with no more than 1 percentage point regression, no increase in reviewed correction events, three seeds, at least 20 independent real houses including at least 10 Guyanese/Caribbean houses. These are review proposals; coverage thresholds do not guarantee statistical power. Confidence intervals and per-style/critical failure review are still required.

The current development benchmark cannot pass these gates: it lacks independent originals, sufficient regional coverage and reviewed user-effort measurements. Even a passing gate always returns `promotionAllowed: false` and `trainingAuthorized: false`. Stage 4B training and selected-model replacement each require explicit approval. No automatic model-switch path was added.

## 8. Compute and storage estimates

Current Torch is CPU-only; no GPU training timing or memory estimate was measured. Historical candidate epochs on 1,500 training images took roughly 9–12 minutes on four CPU threads, excluding setup and with machine-load variability. A six-epoch, three-seed single-factor proposal is therefore roughly **3–4 CPU hours plus repeated evaluation**. Ten proposals are not one approved batch: prioritize the control and one hypothesis after reviewing budget and data.

At 384 px there are 2.25 times as many pixels as at 256 px; that is an arithmetic scaling indicator, not a measured runtime or RAM guarantee. Effective batch size, gradient accumulation, new architecture and larger source images require a profiling experiment before committing to a schedule. Peak training memory is unmeasured. Keep raw sources, converted versions and evaluation overlays in separate directories; archive exact wheels and original source hashes if offline reproduction is required. No paid services or expensive training were used.

## 9. Verification

| Verification | Result |
|---|---|
| Frontend | 613 tests in 40 files pass; typecheck and lint pass |
| Safe Python regression | 370 pass, one skip for optional Tesseract OCR not being installed |
| Latest preparation and benchmark contracts | 66 pass, including 52 preparation tests; overlaps the regression suite and also covers later additions |
| Clean offline environment evaluation | 52 preparation tests pass; dependency checks, native smoke and full inference pass |
| Backend | 22 pass; one existing Starlette/httpx deprecation warning |
| Actual packaged Windows app | All 11 native Tauri/WebView2 checks pass: offline import/inference, review, 3D/material editing, corrections/undo/redo, original drawing, migration, disk persistence, restart and backup recovery |
| Browser with development Python | Actual inference and corrections/recovery/pending-draft persistence pass |
| Preprocessing | 352 scored cases, zero execution errors; 14 reconstruction failures reported rather than omitted |
| Frozen source/training exclusion | Passes after new development-source reservations; no final-test pixels read |
| Inspection gallery | 24 examples indexed; first/last image sets load successfully |

Training-containing test files are deliberately excluded from the safe Python regression command: `test_fine_tuning.py`, `test_feedback_training.py`, `test_cv_pipeline.py`. No training-containing tests were run. New tests cover permission receipts, unknown labels, coordinate transforms, invalid geometry, immutable originals, duplicate/leakage rejection, registered perturbations, reconstruction diagnostics, deterministic paired bootstrap, critical-class regression blocking, coverage grouping, nonfinite/out-of-range metrics, wheel hashes and publication reservations. Setup and verification commands are in [AI_STAGE4A_SETUP.md](AI_STAGE4A_SETUP.md).

Final integrity passed: all four existing checkpoint hashes, the selected-model pin and the staged desktop manifest are unchanged; no additional run checkpoints exist, and the working development-package inventory is unchanged. A post-change source checkpoint was created and its ZIP CRC verified. [Integrity receipt and checkpoint location](benchmarks/stage4a-v1/verification.json). The checkpoint preserves the existing working-tree changes and excludes the separately archived dependency wheels.

## 10. Remaining limits and Stage 4B prerequisites

1. Historical OpenCV exception has no reproducible root cause. Current native, inference and browser checks pass; retain diagnostics if it recurs.
2. No full CubiCasa5K/FloorPlanCAD archive ingestion or commercial-use clearance was established. Conditional adapters require exact source-format review; unsupported native curves/masks must receive a reviewed converter.
3. Four development source drawings and generated perturbations cannot demonstrate broad real-world or regional generalization. Prior validation/test exposure also prevents rebranding old splits as untouched independent evidence.
4. No calibrated confidence or prediction exists for the proposed additional architectural categories. No production schema/head migration was introduced.
5. Independent footprint, scale, opening-to-wall truth and measured user-effort cohorts remain incomplete. Unavailable metrics are null or explicitly qualitative.
6. Clean offline installation was verified on this Windows/Python/CPU combination only; other Python, operating-system, GPU or driver combinations need their own compatible wheel locks and checks. The historical OpenCV exception remains unexplained despite successful in-place and clean-environment reproduction attempts.
7. **Stage 4B remains unapproved.** Review the measured preprocessing results, supply permissioned independent drawings, reconcile licenses/splits, agree on gate thresholds and select a bounded first experiment before requesting training approval. Model replacement remains a separate decision.
