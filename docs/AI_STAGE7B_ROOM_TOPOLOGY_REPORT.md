# Stage 7B — Generalized room recognition and architectural topology

Date: 2026-10-27. **Completed as an isolated research experiment. Do not deploy this candidate.** No neural training, checkpoint replacement, production integration, public build or modification of saved user projects occurred.

The new scene graph and room-preservation adapter retain holes, multipart regions, small extracted candidates, source evidence and review status. They correct a representation limitation exposed by Stage 7A, but do not solve room recognition. On 24 newly reserved drawings, room-instance F1 was **0.246 production, 0.391 full coverage, and 0.382 Stage 7B**. Stage 7B matched six additional spaces but added 37 additional false positives. Merged-room errors did not decrease. Native testing also exposed an impractical mapping of semantic rooms to floor fragments.

## 1. Baseline reproduction and isolation

The selected model remains `R20261003-124349-commercial_compatible-quick`, SHA-256:

`c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`

Before development evaluation, all 12 historical Stage 7A drawings were processed again through unchanged production and the preserved Stage 6A full-coverage pipeline. Segmentation-image hashes and room-instance metrics matched exactly. Reconstructed room/wall occupancy scores matched within 1e-12. Historical pooled F1 reproduced **0.27424749 / 0.40816327**. Evidence: `.verification/stage7b/baseline-reproduction.json`.

Stage 7A's unsuccessful barrier splitter is not used. The new implementation reuses baseline inference, extraction, coordinate handling and scoring infrastructure, plus diagnostic helpers. Its different approach preserves pixel regions rather than cutting them with new morphological barriers. The specific hole-loss mechanism is addressed by exact pixel-cell geometry and an area-checked render adapter, not by filling holes or claiming they are recognized stairwells.

The pre-change archive and protected inventory are in `.verification/stage7b/initial.json`. Production source, original taxonomy, selected and prior checkpoints, packaged runtimes and existing release artifacts remain unchanged.

## 2. Implemented scene graph

Implementation: [stage7b_scene.py](../ai/ghai/realworld/stage7b_scene.py). Machine-readable schema: [scene.schema.json](../ai/experiments/stage7b/scene.schema.json).

The research schema supports walls, rooms, doors, windows, open passages, stair regions, columns and unknown objects. Geometry supports Polygon, MultiPolygon, interior rings, LineString and Point. It stores scene-scoped stable identity, original source frame, image hash, model hash or correction/source-annotation provenance, original labels, licensing, evidence references, review status and recognition capability. Runtime validation checks finite coordinates, canonical taxonomy IDs, duplicate identities, mixed frames and dangling relationships. Invalid polygons can remain review evidence; they are not silently repaired or projected.

Relationships include wall-bounds-room, rooms-share-wall, opening-supported-by-wall, door-creates-passage, window-belongs-to-wall, room-connects-room, stair-occupies-region and object-contained-in-room. Their source geometry remains available through referenced objects. Derived relationships are explicitly **hypotheses requiring review**. Inherited opening/wall associations are predictions, not verified architectural facts. Door connectivity additionally requires two candidate rooms on opposite sides of the supporting wall. Open regions do not receive invented walls or mandatory doors. Existing approved relationship records are preserved when deriving additional hypotheses.

The unchanged 209-category Stage 7A taxonomy is referenced, not replaced. Six development annotation scenes were independently serialized and round-trip checked. Native labels, attributes, holes, grouping, annotation hashes and research licensing are retained through the adapter. Stair/column annotations are source evidence, **not newly learned predictions**. The current network still recognizes only its existing five coarse pixel classes. Rejected opening proposals remain available in the preserved baseline artifacts; the current inferred graph uses reconstructed walls/openings and room evidence, not a new opening detector.

Stable content-based IDs are reproducible for identical predictions. Native annotation IDs are based on source identity. Existing graph IDs can be retained during explicit edits; automatic identity tracking across a changed model or a new inference is not implemented. A scene editor and a production correction-merge workflow are outside this isolated stage.

## 3. Room preservation and reconstruction

Implementation: [stage7b_topology.py](../ai/ghai/realworld/stage7b_topology.py).

The experiment starts with full-image probabilities and the same 3×3 room-mask opening used by the baseline. Removed raw pixels remain available in saved segmentation and tile evidence; morphology has not been eliminated as a possible loss stage. Every resulting connected candidate is vectorized as an exact union of pixel cells. This retains curved/irregular raster boundaries, holes and disconnected geometry without external-contour filling, polygon repair, bounding-box replacement or a new physical-area cutoff.

Each region records geometric correspondence to baseline extraction, predicted wall-boundary support, original-image ink support, source component, validity, holes and review reasons. Correspondence means at least 50% overlap with a baseline extracted polygon; it is an inferred link, not an independently learned instance identity. Image/wall support values are heuristic evidence, not calibrated confidence. Calibrated confidence remains null.

Two development alternatives were compared:

| Six development drawings; 63 reference spaces | Matched | Predictions | F1 |
|---|---:|---:|---:|
| Full-coverage baseline | 15 | 50 | 0.265 |
| Preserve baseline correspondence plus support-gated new regions | 14 | 78 | 0.199 |
| Preserve baseline correspondence; new regions stay review-only | 14 | 57 | 0.233 |

The conservative alternative was frozen before final-test inference. Extra regions remain structured scene nodes rather than becoming automatic floors. No final-test thresholds were tuned. This does not remove the baseline extraction's own earlier area/contour losses; it preserves candidates that survived that stage and exposes the rest for review.

The disposable 3D adapter deep-copies the full-coverage house, retains original rooms separately, and leaves walls, openings, source, defaults and other properties exactly unchanged. It uses the explicit source-to-house registration, refuses ambiguous transforms/unregistered upper floors, and protects explicitly identified existing correction rooms against overlapping replacement. It does not save projects or run inference.

For holed polygons, constrained Delaunay triangulation produces simple floor pieces. Each piece must be covered by the original region; their union must match its area within the declared numerical tolerance. A separate `roomGroups` map retains the semantic parent. Disconnected parts keep one parent identity. This is a render-copy adapter, not a migration of the production HouseModel schema.

**Important distinction:** a segmentation hole may represent a fixture, text, occlusion, column or prediction error rather than a physical floor void. Hole geometry is preserved, but hole meaning remains unknown. No stair detector or verified stairwell interpretation was introduced.

## 4. Where multiroom recognition diverges

The diagnostic path records source/prepared frames, segmentation components, morphology losses, extracted annotations, normalized rooms, scale-filtered polygons, reconstructed rooms, retained review regions and actual projected semantic groups. Room counts are not used as an optimization target.

A concrete final-set failure is `colorful/11260`:

| Stage | Count |
|---|---:|
| Native annotated Space instances | 14 |
| Full-coverage raw room components, including noise | 28 |
| Components after baseline morphology | 23 |
| Baseline extracted room polygons | 5 |
| Full-coverage reconstructed rooms | 2 |
| Stage 7B projected logical regions | 5 |
| Matched reference spaces, production / full coverage / Stage 7B | 0 / 0 / 0 |

Here, extraction loses many regions before reconstruction; the scale-dependent 0.5 m² rule then removes three of the five extracted polygons. Restoring those polygons increases the count but does not recover a correct room instance. Across the final cohort, 46 production and 34 full-coverage extracted regions were below the existing physical-area threshold at the illustrative scale. These are region-removal counts, not proof that every removed region is a legitimate small room.

The Stage 7A deterministic three-annotations-to-one-room scale test remains in the passing regression suite. None of the 24 fresh cases produced exactly one production room; the specific user-observed upload was not supplied in this stage. Its individual cause therefore remains unconfirmed.

Other observed/generalizable mechanisms remain:

- Cropping can exclude a separate view or part of a drawing; the historical reproduction confirms the prior coverage findings. Full coverage observes the entire source, but does not guarantee correct segmentation.
- Missing/fragmented partitions and door gaps merge spatial evidence before a graph exists. The graph cannot infer an unobserved partition safely.
- Open-plan functional spaces can have separate native labels without a physical wall. Enclosure count is not necessarily semantic room count.
- Morphology, thickness-derived component thresholds and contour simplification can remove thin/small evidence. Physical scale is unknown for this benchmark, so a fixed m² threshold is not independently justified.
- Source furniture/annotations can create holes and false regions. Preserving those regions faithfully does not make them architecturally correct.
- A valid polygon and a plausible adjacency hypothesis are not evidence of correct recognition.

## 5. Dataset separation and final evaluation

The source remains the previously authorized official CubiCasa conversion: 4,976 records, checksum `efd80fe76b2dd39f7089595a8e27f06c92e0b1e1757f5268753d853cee8a9b1a`. No new data were acquired or downloaded. Original images, annotations and official partitions remain unchanged.

The new family manifest connects known exact/near-image pairs and identical image hashes. It quarantines all 83 previously implicated source IDs and any cross-partition families. Selection uses one source per remaining known family, official partitions, valid class references, resource bounds and metadata hash ordering. Previously observed sources/families and the reserved 64 drawings are excluded. Training groups are recorded only for separation/planning; no training loader or training authorization is created.

There are **six validation-partition development drawings** and **24 newly reserved official test drawings**, eight from each native style. The historical 12 are explicitly historical, not untouched final tests. The final cohort contains one small, 13 medium and ten large examples when complexity is defined by native Space count (≤5, 6–12, >12). That is a space-count proxy, not a verified building type, size or storey count.

**Known-family isolation is verified; complete family independence is not certified.** Unidentified related drawings/near duplicates may remain. This is an unseen-within-CubiCasa test, not a newly acquired external-domain or regional corpus. No additional permissioned Guyanese/Caribbean drawings were available. Multi-view sheets remain in source-sheet coordinates; their 3D copies do not establish correct multi-storey registration.

CubiCasa-derived data and evidence remain **CC BY-NC-SA 4.0, noncommercial research only**. This stage grants no commercial release rights or approval to train.

## 6. Final benchmark results

All 24 reserved cases completed. There are 279 native Space instances. Instance matching uses the existing one-to-one polygon IoU ≥ 0.5 convention. Native multipart groups/holes are retained. Mesh pieces are grouped by semantic parent before scoring, so thousands of triangles do not inflate the candidate's reported room count.

| Metric | Production A | Full coverage B | Stage 7B T |
|---|---:|---:|---:|
| Room predictions | 290 | 186 | 229 |
| Matched native spaces | 70 | 91 | 97 |
| Room precision | 0.241 | 0.489 | 0.424 |
| Room recall | 0.251 | 0.326 | 0.348 |
| Room F1 | 0.246 | 0.391 | 0.382 |
| Missing-room rate | 74.91% | 67.38% | 65.23% |
| Mean hole-aware room-region IoU | 0.494 | 0.727 | 0.725 |
| Merged predictions | 22 | 46 | 46 |
| Split reference spaces | 31 | 1 | 2 |
| Mean legacy room-occupancy IoU | 0.469 | 0.726 | 0.724 |
| Mean wall-occupancy IoU | 0.324 | 0.518 | 0.518 |
| Geometrically valid houses | 23/24 | 24/24 | 24/24 |
| Opening-support errors | 1 | 0 | 0 |
| Mean raw room segmentation IoU | 0.609 | 0.723 | 0.723 |

The raw B/T segmentation is identical: Stage 7B performs no new model inference. Instance scores are pooled; IoUs are drawing means. The new room-region metric preserves reference holes; the legacy occupancy evaluator is retained for comparison and gates an entire invalid house to zero. Production's invalid case, `high_quality/1877`, had a window extending beyond its supporting wall; it was retained in the results.

Compared with B, Stage 7B adds **6 true matches and 37 false positives**. Its F1 improves on three drawings, regresses on nine and ties on twelve. Room-region IoU regresses on 15 drawings. The missing-room rate improves by 2.15 percentage points, but merge count stays at 46 and split errors increase. The lower *fraction* of predictions marked merged is a denominator effect, not a reduction in merged-room errors.

Merge diagnostic: a prediction covers at least 25% of each of two or more reference spaces. Split diagnostic: at least two predictions each cover ≥10% of a reference, with ≥50% of each prediction inside it. These declared overlap diagnostics are not independently annotated merge/split labels.

| Native style, eight drawings each | Production F1 | Full coverage F1 | Stage 7B F1 |
|---|---:|---:|---:|
| colorful | 0.270 | 0.346 | 0.329 |
| high_quality | 0.220 | 0.431 | 0.453 |
| high_quality_architectural | 0.252 | 0.394 | 0.367 |

For large examples (>12 native spaces), B/T F1 is 0.383/0.367; for medium examples it is 0.411/0.412. Only one small example was available in this fixed sample; no broad small-building conclusion is justified.

All **424 retained region polygons were valid**; 125 contained holes. The adapter projected 229 logical regions, including 121 holed regions, and retained 195 regions for review. Their render representation contained **143,812 simple pieces**. These are geometric preservation results, not evidence that all holes or regions are semantically correct.

The existing endpoint-connectivity diagnostic averaged 0.664 for A and 0.016 for B/T. It measures centerline endpoint proximity at its fixed tolerance, not ground-truth wall connectivity; preserved full-coverage wall bands are not automatically joined centerlines. B and T have identical wall/opening geometry. No independent room-adjacency graph, wall-junction correspondence, measured source scale or complete 3D ground truth is available. Adjacency accuracy, true connectivity accuracy, physical dimension accuracy, whole-building correctness and human correction effort are therefore **unreported**, rather than fabricated from heuristic relationships.

Per-drawing results: [CSV](benchmarks/stage7b-v1/per-drawing.csv). Machine summary: [JSON](benchmarks/stage7b-v1/summary.json).

## 7. Visual inspection and actual desktop behavior

The updated [offline inspector](../.verification/stage7b/index.html) has a page for every final drawing. It shows the original, raw segmentation, candidates, retained/rejected regions and reasons, missing/merged-instance overlays, graph hypotheses, experimental geometry, and production/full-coverage/Stage 7B 3D floor/wall/opening views. Clicking a candidate reveals provenance and review evidence. Camera angles rotate together; each view is fitted separately and does not establish matching physical dimensions. There are no network requests or project writes.

The unchanged Windows application successfully imported a disposable development house, preserved exact geometry through save/reopen and retained material edits without inference. This verifies data compatibility for that case, **not usability or production readiness**. Seven logical spaces required 907 floor pieces; the app displayed **907 rooms and hundreds of overlapping labels**, because it does not understand the experimental parent grouping. The native import/save/live-WebGL check took **67.979 s**. This is not a first-frame GPU benchmark or a worst-case test.

The native screenshot was inspected. The independent desktop base slab is still a rectangular mesh; preserving holes in room floor pieces does not cut structural voids through that slab. Thus neither valid polygons nor successful import establish complete stairwell/void reconstruction. No slab, room-label, roof or production renderer behavior was changed to hide these limitations.

Existing correction editing, undo/redo, original drawing export, pending-edit close, history/scale persistence and backup recovery passed the separate stable native test. The graph adapter protects explicitly supplied correction IDs, but semantic editing of its grouped floor pieces is not integrated into the application. It must not be applied automatically to user projects.

## 8. Performance and verification

Hardware: Intel Core i5-1335U, 10 cores / 12 logical processors. Research workers use two PyTorch CPU threads and one OpenCV thread. Limits are 12 million source pixels, 196 coverage tiles, 200,000 room-geometry vertices, 3 GiB worker RSS, at least 768 MiB available memory and a 240-second worker deadline. Batches are bounded. Some regression/native verification overlapped timing measurements; these are not exclusive-machine throughput measurements.

- Mean scene construction: **5.00 s**.
- Mean room projection: **8.11 s**.
- Mean topology process including cached probability replay, reference loading and scoring: **25.65 s**. It makes zero new neural calls.
- Maximum observed topology process peak RSS: **625,721,344 bytes**, approximately **597 MiB**.
- Maximum floor pieces for one final drawing: **24,726**.
- Final baseline inference timeouts: **0/24**; topology timeouts: **0/24**. Complete per-case resource/timing records are retained in the summary.

Verification completed:

- **236 selected Python tests passed**, including 16 new tests covering holes, irregular/curved geometry, disconnected components, scale invariance of the projection rule, protected corrections, source registration, relationships, unsupported categories, serialization and merge/split/group scoring. Existing non-training reconstruction, taxonomy, annotation, multi-storey and comparison regressions passed. No fitting/training tests were invoked.
- **627 frontend tests passed** across 41 files; TypeScript checking passed.
- **22 backend tests passed**.
- Native stable offline inference/correction/persistence/recovery acceptance passed using a separate data profile.
- Native experimental import, exact-geometry persistence and material editing passed on the smallest development render after correcting the unrelated fixture lot. Semantic grouping/label usability failed inspection as documented above.
- Offline inspectors were exercised with external requests blocked, including mode switching, populated 3D canvases and linked camera interaction. Final inspector test evidence records all generated case pages.
- Six development native-annotation scenes passed serialization checks; schema/canonical category validation remains separate from prediction capability.
- Existing integrity verification confirms unchanged release flags, four packaged runtime payload identities and three release/portable/installed executable hashes. Native behavioral tests used the current build-tree release; portable and installed applications were checked by identity, not separately relaunched.

Intermediate issues are retained: nested coordinate tuples originally differed from lists after serialization and were canonicalized before final freeze; the first frontend wrapper returned an error while handling a Vite warning despite passing tests, and the rerun captured the actual zero exit code; the first experimental import was correctly rejected because the old demo lot did not contain the new house. Only the disposable fixture lot was enlarged. Existing Shapely `resolution` and Starlette/httpx deprecation warnings remain informational. No system-wide dependencies were installed.

## 9. Decision and prioritized next work

**Do not deploy Stage 7B.** It fails to improve overall F1 over full coverage, fails to reduce merged-room count, regresses on multiple styles/drawings, and produces an impractical native representation. Full coverage remains the stronger recognition comparison, not an approved production replacement. The existing production default remains selected.

Recommended sequence:

1. **Separate semantic spaces from render meshes and physical voids.** Preserve one editable room identity across polygon parts/holes, distinguish symbol occlusions from actual stairwells/voids, and use compact geometry rather than thousands of separately labeled rooms. Keep this experimental until save/reload and correction bindings are verified.
2. **Improve annotation/evaluation contracts before training.** Acquire permissioned external/regional drawings and verified room-instance, open-transition, void and adjacency annotations. Strengthen family identification beyond the current exact/near-image audit. Native Space count alone is not physical enclosure truth.
3. **Prepare an instance/boundary-aware recognition experiment.** The five-class semantic mask cannot reliably distinguish functional open-plan spaces or recover missing partitions. A future approved experiment should evaluate boundary/junction evidence and room instances, preserve full-plan coverage, retain wall/window safeguards and compare against the frozen full-coverage baseline. Do not substitute arbitrary polygon splitting for missing architectural evidence.
4. **Validate measured-scale handling and small-space retention.** Treat unknown scale explicitly; do not select scale or physical-area thresholds to obtain a desired room count. Evaluate small bathrooms, closets and utilities separately from noise and fixture regions.
5. **Measure human-assisted benefit.** Present ambiguous regions and relationships for review without changing the house automatically; measure correction actions/time before claiming reduced user effort.

No training configuration was executed and no further run or integration is authorized by this report. The implementation guide is [Stage 7B README](../ai/experiments/stage7b/README.md). Evidence, reservations, frozen hashes, logs, scene graphs and final integrity receipt are under `.verification/stage7b/`. Stop here for review before production integration or neural training.
