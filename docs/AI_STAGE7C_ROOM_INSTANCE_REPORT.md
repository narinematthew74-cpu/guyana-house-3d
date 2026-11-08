# Stage 7C — Room instance reconstruction and false-positive control

Date: 2026-10-28. **Completed as isolated research; do not deploy.** No neural training, checkpoint replacement, production integration, distributable build or saved-user-project migration was performed. Stage 7C fixes semantic identity/render fragmentation but does not outperform full coverage on fresh room recognition or reduce merged-room errors.

## 1. Root causes and complete identity trace

The Stage 7B completion seal, source/evidence hashes and previously reproduced A/B baselines were verified before development. The selected model remains `R20261003-124349-commercial_compatible-quick`, SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. The earlier historical reproduction receipt is preserved with its source hash; it is not represented as a new Stage 7C historical inference run. Fresh reserved drawings run unchanged A production and B full-coverage inference again.

The failure has two distinct layers:

1. **Recognition and extraction:** a semantic room mask is not an instance mask. Missing partitions, merged neural regions, disconnected components, symbol occlusions and baseline morphology/extraction can change candidate geometry and count. Stage 7B admitted components corresponding to extracted annotation polygons, including regions subsequently filtered out of the baseline house. A false-positive polygon match does not establish whether a region is furniture, text, a wall artifact or a poorly localized genuine space; those semantic causes remain unverified without suitable annotations.
2. **Rendering identity:** Stage 7B triangulated holed regions and appended each triangle to `HouseModel.rooms`. Its `roomGroups` sidecar preserved the intended parent, but the existing renderer and room list iterate `model.rooms`. Every triangle therefore acquired an apparent room identity/label. This is independent of neural false positives. Hiding labels would not repair the stored representation.

The trace is now explicit: original image/hash and coordinate frame → unchanged segmentation evidence → baseline 3×3 morphology → connected candidate component → exact polygon with holes → surviving baseline-room correspondence → semantic entity → floor surface → render triangles → one entity label. Every retained candidate has component, annotation lineage, support evidence, assignment/review reason, source geometry, owner IDs and surface references. `trace.json` adds baseline extraction/normalization/reconstruction counts, scale/area losses and post-hoc reference overlaps. Reference overlaps are diagnostics only and never select a room.

Stage 7B's exact polygon preservation is reused; its floor-part-to-room adapter is not used for Stage 7C rendering. The failed Stage 7A arbitrary barrier splitter is not resumed.

## 2. Room identity architecture and rendering

The isolated [schema](../ai/experiments/stage7c/room-instances.schema.json) and `stage7c_instances.py` distinguish:

| Type | Meaning |
|---|---|
| ArchitecturalRoom | Proposed supported-lineage instance, explicitly confirmed only by a reviewer |
| ArchitecturalSpace | Reviewer-classified open spatial region; no invented enclosing wall |
| RoomCandidate | Original proposed segmentation region retained for inspection |
| FloorSurface | Polygon or polygon component owned by one semantic entity; never an independent room |

Source geometry, holes, multipart components, model provenance, image hash, coordinate frame, evidence, review status and correction history are preserved. A room can own multiple surfaces. Triangulation affects render geometry only. Validation refuses duplicate IDs, dangling owners, mixed frames, invalid active surfaces and a floor/owner area mismatch. IDs survive deterministic reconstruction of the same evidence and save/reopen. Cross-model re-identification after a future inference run is not implemented.

The baseline house is copied unchanged as structural evidence. Its legacy room array is not the Stage 7C semantic collection. Nothing converts this document into an ordinary production project. The research viewer reuses the existing Three.js floor helper and existing wall/opening geometry helpers, avoiding duplicate rendering algorithms. It does not add the production rectangular base slab beneath holes; roof, slab and multi-storey integration remain future work. A preserved segmentation hole may still be a furniture/symbol occlusion rather than a physical void.

Scene-graph relationships are remapped through candidate-to-entity ownership. Relations collapsing within one semantic space or lacking a unique active owner remain unresolved evidence. Wall-room and passage relations retain their source provenance and uncalibrated review status. No adjacency accuracy is claimed from these hypotheses.

## 3. Development experiments and merged-room investigation

Six official validation drawings, previously used in Stage 7B, were reused for development. No final-test results selected thresholds. The experiments were:

- **Identity:** consolidate connected candidate parts under the corresponding surviving baseline room; retain unsupported components for review.
- **Support 0.25 / 0.50:** require the existing wall-boundary support diagnostic in addition to identity lineage. These values are uncalibrated support fractions, not room probabilities.
- **Existing-wall separation:** subtract only existing predicted wall bands and inspect disconnected resulting regions. No physical wall, gap closure or synthetic partition is added.

| Development variant | Matches | Predictions | False rooms | Recall | F1 | Merged predictions |
|---|---:|---:|---:|---:|---:|---:|
| B full coverage | 15 | 50 | 35 | 0.2381 | 0.2655 | 9 |
| Identity | 14 | 50 | 36 | 0.2222 | 0.2478 | 9 |
| Support 0.25 | 14 | 47 | 33 | 0.2222 | 0.2545 | 9 |
| Support 0.50 | 14 | 39 | 25 | 0.2222 | 0.2745 | 9 |
| Existing-wall separation | 14 | 52 | 38 | 0.2222 | 0.2435 | 9 |

None preserved B's recall. The predetermined selection procedure therefore retained the identity variant as a **failed diagnostic fallback**, not a qualified candidate. The support filter's better F1 alone was insufficient. Existing-wall subtraction did not reduce merged errors. This supports keeping uncertain partitions reviewable rather than automatically splitting open-plan spaces.

No new minimum-area gate is used. However, correspondence to *surviving* baseline rooms inherits baseline small-space losses. All small candidates remain inspectable and manually confirmable; automatic small-room recovery is not solved. This conservative choice must not be advertised as a general small-room recognizer.

## 4. Dataset separation and frozen evaluation

The previous 24 drawings are regression-only. Eighteen additional official test drawings were reserved by metadata hash, six per source style, excluding known prior-evaluation families, reserved benchmark sources and known exact/near-duplicate quarantines. Official train/validation/test membership is preserved. The family audit covers known links; unidentified related drawings remain possible, so fully independent external-domain generalization is not certified.

Three reserved drawings contain invalid native room polygons: `colorful/8389`, `high_quality/4712`, and `high_quality_architectural/789`. The first scoring failure triggered an audit of all 18 references. These drawings are retained for inference/diagnostics and excluded from room metrics consistently across A–D, with no replacement. The scoreable cohort is therefore 15 drawings, five per style. Missing/invalid annotation is not treated as absence.

The algorithm and gates were frozen before final inference. Preserved infrastructure amendments document a runner syntax fix before inference and the later all-variant reference-eligibility handling. No room policy, threshold, sampling order or acceptance tolerance was adjusted using final results.

Predetermined gates require at least 10% fewer false rooms than Stage 7B, recall no lower than full coverage, fewer merged errors, no render-generated semantic entities, unchanged wall/opening geometry, valid editable outputs and bounded resource use. Commercial eligibility remains false for CubiCasa-derived research assets.

## 5. Benchmarks and acceptance

The machine-readable [per-drawing comparisons](benchmarks/stage7c-v1/per-drawing.csv) and [summary](benchmarks/stage7c-v1/summary.json) contain the completed measurements and per-style/complexity breakdowns. Room matching uses unchanged native grouped Space annotations at polygon IoU ≥0.5, including outdoor spaces. A native Space is not proof of an enclosed architectural room. Merge/split definitions remain those used in Stage 7B.

The previous 24-drawing regression cohort yielded Stage 7C **F1 0.4000, precision 0.5000, recall 0.3333**, with 93 matches, 93 false rooms and 186 missing reference spaces. Full coverage had F1 0.3914, 91 matches and 95 false rooms; Stage 7B had F1 0.3819, 97 matches and 132 false rooms. Stage 7C reduces false rooms relative to Stage 7B but recovers fewer references. **All three retain 46 merged predictions.** This is regression evidence, not an untouched generalization result.

On the **15 newly reserved scoreable drawings, containing 196 reference spaces**:

| Metric | A production | B full coverage | C Stage 7B | D Stage 7C |
|---|---:|---:|---:|---:|
| Matched reference spaces | 55 | 79 | 83 | 79 |
| Predicted room instances | 209 | 135 | 159 | 135 |
| Precision | 0.2632 | 0.5852 | 0.5220 | 0.5852 |
| Recall | 0.2806 | 0.4031 | 0.4235 | 0.4031 |
| F1 | 0.2716 | **0.4773** | 0.4676 | **0.4773** |
| False rooms | 154 | 56 | 76 | 56 |
| Missing reference spaces | 141 | 117 | 113 | 117 |
| Merged predictions | 19 | 30 | 30 | 30 |
| Split reference spaces | 25 | 1 | 2 | 1 |
| Mean hole-aware room-region IoU | 0.5645 | 0.7533 | 0.7531 | 0.7515 |

Stage 7C removes 20 of Stage 7B's 76 false rooms (**26.3% reduction**) but also loses four of its additional true matches. It matches full coverage's instance scores on **every one of the 15 drawings**, not merely in aggregate. Mean region IoU decreases slightly. The lower production merged count is not evidence of superior reconstruction: production misses more spaces and produces many more splits/false rooms.

Per-style F1, with five scoreable drawings in each group:

| Style | A | B | C | D |
|---|---:|---:|---:|---:|
| Colorful | 0.2727 | 0.5217 | 0.5203 | 0.5217 |
| High quality | 0.3091 | 0.5897 | 0.5679 | 0.5897 |
| High-quality architectural | 0.2454 | 0.3768 | 0.3709 | 0.3768 |

By native-space count, the ten medium-complexity drawings (6–12 spaces) have A/B/C/D F1 **0.3163 / 0.3714 / 0.3562 / 0.3714**. The five large drawings (>12 spaces) have **0.2297 / 0.5550 / 0.5455 / 0.5550**. No small-building stratum (≤5 native spaces) remains in this fresh cohort; do not infer small-building generalization from it.

Wall occupancy IoU is available for **11 of these 15 drawings**, not all 15: mean A **0.4223**, B/C/D **0.5519**. Four cases have unavailable wall-reference metrics and are not counted as zero or silently assumed wall-free. Stage 7C keeps full coverage's walls/openings exactly unchanged. All 15 scored B structural houses pass the existing geometric validator, and all active D room polygons are valid; this is not proof that the recognized building is architecturally correct. Ground-truth adjacency, measured dimensions and complete-house 3D accuracy remain unavailable.

Across the scored fresh cohort, D stores **135 semantic rooms and 137 floor surfaces**, compared with **97,021 HouseModel room entries** in C's render adapter. No surface/triangle creates a new semantic identity. The retained original candidates remain reviewable. Geometry and raw segmentation failures are still visible in the [comparison inspector](../.verification/stage7c/index.html) and per-candidate trace files.

**Acceptance:** the false-room reduction and recall-preservation gates pass on the fresh set. The merged-room reduction gate fails, and recognition does not meaningfully improve over full coverage. Development recall also failed. Research-only licensing and unimplemented production migration remain separate barriers. **Do not recommend deployment.**

Two visually inspected failures illustrate the remaining bottlenecks:

- [`colorful/11867`](../.verification/stage7c/final-instances/000/comparison.jpg): nine native spaces; 12 raw connected room components become 13 after opening, five extracted polygons and four baseline/D instances. D matches three spaces. Large continuous predictions cross multiple native boundaries; preserving holes around symbols does not separate those spaces. The component count is demonstrably not the room count.
- [`high_quality_architectural/20022`](../.verification/stage7c/final-instances/017/comparison.jpg): 11 native spaces; 24 raw components become 18 opened candidates, eight extracted polygons and seven baseline/D instances. **None of those seven matches a reference at IoU 0.5.** Unmatched regions extend into drawing margins and around fixtures/dimension marks. A has F1 0.25 while B/C/D are zero, showing that full coverage itself can regress on difficult conventions. These visual observations do not establish a calibrated semantic cause for each false region.

## 6. Human-assisted fallback and native compatibility

The loopback-only research viewer supports confirm, reject, split, merge, open-space classification, undo/redo, explicit snapshot saving and reopening. Split lines change semantic regions, never physical walls. Rejected entities and original candidates remain in evidence/history. It cannot access the production project repository or trigger inference/training.

Stage 3 `correctObject` is reused for review audit records. Its existing schema cannot represent holes/multipart geometry, so its envelopes are explicitly marked non-authoritative; the typed research document retains full geometry. Research snapshots are separate from approved training datasets and remain `trainingApproved: false`.

A reproducible browser task completed confirm/undo/redo, open-space classification, rejection/recovery, two-point split, merge, save, rejection and disk reload. It used 14 recorded button/point actions plus four region-selection actions. Automated task duration was 34.526 seconds, including setup and comparison checks. This is workflow feasibility evidence, **not a human time-savings study or a measurement of human-assisted architectural accuracy**.

The development example previously represented seven semantic spaces as 907 separately labeled native rooms. The Stage 7C viewer displays **seven labels for seven semantic spaces and seven surfaces**, with 2,100 total scene triangles including structural geometry. False outer regions remain visibly present; this is not label suppression to disguise recognition errors.

The Windows native experiment used the existing WebView2 and a private data profile. The original navigation restriction correctly rejected a direct second-origin navigation. The passing harness fulfills research resources through test-only routing inside the existing permitted origin; it does not disable that restriction or modify packaged application routes. Native close/reopen preserved geometry, identity and confirmed corrections. The measured initial render call was 72.3 ms; navigation, confirmation and snapshot workflow took 4.263 seconds on that development example. These are not worst-case import-to-preview latency guarantees or proof of production integration.

The separate stable desktop acceptance test passed offline packaged inference, 3D rendering, correction undo/redo, invalid-geometry recovery, exact original image export, pending-edit close, history/scale persistence, restart and backup restoration. The final runtime audit passed: four canonical/build-tree/portable/installed payload identities and three executable hashes remain identical, release research flags remain disabled, and prior protected assets remain intact. Portable/installed copies were verified by identity, not separately relaunched. Final protected-file and evidence receipts accompany this report.

## 7. Tests and reproducibility notes

- 261 selected non-training Python regression tests passed. Subsequent focused tests passed all 22 room-identity/review tests and two relationship-remapping tests; these counts overlap the regression suite.
- 627 frontend tests passed on the bounded two-worker rerun. One storage test timed out at its unchanged five-second limit during the initial concurrent run and left a cleanup error. No product code or test timeout was changed to obtain the pass.
- 22 backend tests passed. Production frontend and isolated research TypeScript checks passed.
- Browser WebGL/review/snapshot checks and native research checks passed. Existing stable native acceptance passed.
- Render-mesh audits passed **all 48 documents** (six development, 24 regression, 18 fresh, including the three unscorable-reference cases). The unchanged production floor helper's triangle area matches the stored hole-aware surface area within declared numerical tolerance; nondegenerate triangle centroids remain within the surfaces and outside holes. Parent ownership is checked independently of triangle count. These checks verify rendering consistency, not architectural recognition accuracy.
- The initial default pytest temporary-directory cleanup hit a Windows access-denied junction despite passing test bodies; dedicated workspace temporary directories resolved the harness problem.
- Existing Shapely and Starlette/httpx deprecation warnings remain. No system-wide Python change or dependency installation was performed.
- Intermediate orchestration, missing-receipt and native navigation failures remain in evidence rather than being discarded. A full runtime-integrity audit hit its initial 180-second harness cap under concurrent I/O; its subsequent 600-second-bounded run passed after inference completed.
- The first report aggregation correctly encountered unavailable wall IoUs as null but did not yet handle their mean. Reporting was corrected to retain nulls and disclose the 11-case eligible denominator; no prediction, reference, threshold or missing-annotation convention changed.

CPU evaluation workers use two PyTorch threads and one OpenCV thread, a 240-second per-worker limit, 3 GiB RSS limit and 768 MiB minimum available physical memory. All 18 reserved drawings completed baseline inference with **zero inference timeouts**. The three invalid-reference exclusions are annotation failures, not inference timeouts. The 15 scoreable topology comparison workers completed without timeouts.

Fresh A+B worker time, including both pipelines, model loading, extraction, scoring and evidence output, averaged **47.66 seconds**, maximum **112.70 seconds**, with maximum observed process peak RSS **748.5 MiB**. Stage 7C cached instance reconstruction/scoring/output averaged **3.42 seconds**, maximum **12.77 seconds**, with evaluation-process peak RSS **113.5 MiB**. It performs no new neural inference. Some test/integrity work ran concurrently, so timings are observed workstation measurements rather than exclusive-machine microbenchmarks. These worker totals are not production import-to-preview latency. Native Stage 7B import timing and Stage 7C research-viewer timing measure different workflows and must not be presented as a like-for-like speedup.

## 8. Recommendations and remaining limitations

The representation separates real semantic identity from render fragmentation and supports reversible research review. It does not establish a reliable enclosed-room detector, repair missing walls, determine open-plan intent, classify physical voids, or supply independently verified room adjacency. Physical scale remains illustrative where no measurement exists. Complete-house reconstruction fidelity cannot be scored without suitable 3D/structural ground truth.

Prioritize semantic-room/surface integration and geometry-preserving correction contracts as a separately reviewed change; retain this research schema until migration and multi-storey/roof/slab behavior are validated. Next, obtain permissioned instance/boundary/open-transition/void annotations and external family-isolated evaluation data. Only then propose a separately approved room-instance or boundary-aware recognition experiment with wall/window retention gates. Keep missing-partition and open-plan ambiguities reviewable. Measure real human correction effort and final architectural correctness before claiming productivity improvements.

No model training, release integration or deployment is recommended automatically. See the [research README](../ai/experiments/stage7c/README.md) for tools and limitations. Stop for review after the isolated evaluation.
