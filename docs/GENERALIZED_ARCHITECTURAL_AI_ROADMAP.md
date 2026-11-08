# Generalized architectural AI roadmap

Date: 2026-10-26. Scope: evidence review and architecture/evaluation design. **No training, new inference experiment, production change, dataset acquisition or deployment was performed for this roadmap.**

The next priority is an independently evaluated architectural representation and structural pipeline, followed by specialized recognition. More fine-tuning of the current model, stricter opening filters, or repair of one drawing is not a sufficient plan. Preserve the existing Windows application, correction engine and selected checkpoint; improve the recognition modules behind explicit, versioned interfaces.

“All types of plans” is the long-term objective, not a testable universal accuracy claim. Each release must declare its supported categories and input domains, measure unfamiliar sources separately, and retain unresolved evidence rather than fabricate geometry. The recently inspected drawing is a diagnostic only. RP-003, used in Stage 6C native acceptance, is project-generated; it is neither an independent architectural original nor evidence of regional accuracy.

## 1. Missing capabilities first

| Capability | Existing implementation | Missing architectural understanding |
|---|---|---|
| Wall recognition | Five-channel grayscale U-Net: background, wall, door, window, generic room; selected input 256 pixels | Reliable thin/diagonal/curved wall evidence, junction topology, wall-instance identity and distinction from symbols/annotations |
| Wall roles | HouseModel exterior boolean and geometry-derived roles | Evidence-backed exterior/interior/unknown roles; structural/load-bearing versus nonstructural partition is a separate, generally unobservable attribute in ordinary floor plans |
| Doors/windows | Segmentation components and wall/swing heuristics; isolated YOLOX-Nano research candidate | Aperture versus leaf/swing separation, sliding/double/cased openings, reliable support and orientation, calibrated abstention, precision on unfamiliar symbols |
| Stairs/columns | Annotation labels; manually configured straight flights and square posts in HouseModel | Trained recognition, reliable floor connections, landings, straight/spiral/curved distinction, arbitrary column sections; material cannot be inferred from a dark mark |
| Rooms/open areas | Explicit room polygons; manually named spaces and upper floors | Individual room identity and adjacency, open transitions, holes/courtyards, reliable boundary topology and distinction between indoor/outdoor space |
| Porches/verandas/balconies | Space metadata and manually represented floor areas | Recognition of exterior/open areas, levels/supports and partially bounded spaces without inventing enclosing walls |
| Fixtures/furniture | Source metadata and broader taxonomy | Reliable recognition or nuisance classification; exclusion from structural evidence without erasing actual walls beneath symbols |
| Text/dimensions | Optional Tesseract adapter and annotation/normalization hooks | Validated local OCR availability, dimension-line associations, units and independent scale anchors; no measured production scale-understanding capability |
| Multiple floors | Existing registered-floor conversion, upper-floor editing and stair links | Robust sheet/view separation and cross-floor correspondence from unfamiliar originals; cannot infer floor elevation from a floor-plan silhouette |
| Relationships/uncertainty | Explicit source links, geometric warnings, experimental support candidates | A versioned graph of alternative associations, unknown categories and uncertainty; thresholds and warning counts are not architectural probabilities |
| Correction-to-learning | Immutable predictions, original assets, stable bindings, edit history, reviewed exports | Independent annotation acceptance, intended-use consent, versioned dataset admission and family-level leakage controls spanning every correction/export |

Metadata or rendering support must never be reported as learned recognition support. Unknown roles require a richer evidence layer before conversion: the current required `Wall.exterior: boolean` cannot faithfully encode an unresolved role.

## 2. Existing architecture to retain

The current path is original image → preparation/rectification/deskew/content selection → U-Net probabilities → geometric extraction → SheetAnnotation → NormalizedPlan → HouseModel → Three.js. The converter is `ai/ghai/to_house.py`, not `ai/ghai/nn/to_house.py`.

Reuse these components:

- [Model](../ai/ghai/nn/model.py), [inference](../ai/ghai/nn/infer.py), [extraction](../ai/ghai/nn/extract.py), [normalization](../ai/ghai/normalize.py), [conversion](../ai/ghai/to_house.py), and [annotation/normalized schemas](../ai/ghai/schemas.py). Keep production as the immutable comparison baseline.
- [HouseModel](../frontend/src/lib/houseModel.ts), existing Three.js rendering, Tauri local-service security, project/image stores and backup recovery. Straight walls can have arbitrary endpoint directions in HouseModel; the current neural extractor's axis-oriented bands are a narrower limitation. Curves and holed rooms need explicit future representation work.
- [Correction engine](../frontend/src/lib/aiCorrections.ts) and [review state](../frontend/src/lib/aiReview.ts): preserve original predictions, original/prepared image references, registration, stable IDs, independent 3D properties, append-only edits and undo/redo. Conversion failures retain the last valid house.
- Existing benchmark/realworld modules, rights-aware [intake](../ai/ghai/architecture/intake.py), experimental [reasoning](../ai/ghai/architecture/reasoning.py), duplicate audits and [final-test reservation ledger](../ai/benchmarks/manifests/final-test-reservations-v1.json). Extend their contracts rather than building a second registry or evaluator.
- Stage 6A full-image transforms/coverage and Stage 6C paired preview as research controls. Their code remains isolated. Stage 6C is not an accuracy improvement, does not apply results to projects, and cannot currently compare perspective/nonuniform transforms safely.

Selected checkpoint: `R20261003-124349-commercial_compatible-quick`, SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. Its approximately 1.94M-parameter U-Net is a useful small CPU baseline, not a complete architectural semantic system. Optional OCR is not equivalent to a bundled, evaluated document-understanding pipeline.

## 3. Evidence across Stages 2–6C

These studies have different data, eligibility, preprocessing and metric definitions. Their values must not be concatenated into a single accuracy trend. In particular, segmentation IoU, native aperture F1, projected 3D opening F1 and wall-occupancy IoU measure different outputs.

| Reviewed stage | Evidence that affects the roadmap | Limit on the conclusion |
|---|---|---|
| [2](AI_STAGE2_BENCHMARK_REPORT.md) | On 298 rendered ResPlan validation plans, selected wall/window IoU 0.8383/0.7181 versus later checkpoint 0.8039/0.7089; doors/rooms improve. All outputs may validate despite geometric losses. | Derived renderings, previously used validation; not original scan/photo generalization. Four synthetic captures are one building family. |
| [3](AI_STAGE3_CORRECTION_REPORT.md) | Reliable structured correction, explicit application, preservation and undo/reload already exist. | Recognition is unchanged; room boundaries are not automatically inferred from moved walls; unsupported corrections do not become supported 3D classes. |
| [4A](AI_STAGE4A_PREPARATION_REPORT.md) | Crop loss and sensitivity to capture style; 352 cases include correlated perturbations of only four sources. Category contracts and evaluation gates already prepared. | Identity preprocessing helps some cohorts but harms others; no universal replacement demonstrated. Historical OpenCV failure had no established reproducible root cause. |
| [4B](AI_STAGE4B_TRAINING_REPORT.md) | Uniform pilot improves rendered mean IoU 0.7950→0.8398 but loses wall precision 0.9061→0.8929 and room-instance F1 0.6951→0.6726; synthetic regressions remain. | One seed, narrow rendered domain, incomplete weighting run. This does not uniquely prove catastrophic forgetting or an LR cause. |
| [5A](AI_STAGE5A_ARCHITECTURE_REPORT.md) | Perfect-mask controls still lose geometry/instances; conservative repair produces zero proposals on 66 development cases. | Valid safety logic with zero edits is no demonstrated recognition gain. |
| [5B](AI_STAGE5B_DATASET_REPORT.md) | Original CubiCasa evaluation: production door/window native F1 0.0416/0.1057; Stage 4B candidate loses wall/window/room pixel IoU. Packaging synchronization repaired the stale runtime. | 64 originals, different eligible counts per class; rendering-to-original gap is real but confounded by input/label/geometry differences. |
| [5C](AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md) | One 8-update mixed-source pilot retains step four, shows no meaningful original-drawing gain, and introduces a rendered reconstruction failure. On 48 training sources, 200/436 doors have a projected thin dimension <2 pixels at input 256. | Retained checkpoint saw only 8+8 unique sources. Tiny adaptation cannot establish the limits of U-Net, mixing or freezing. |
| [5D](AI_STAGE5D_RECOGNITION_REDESIGN_REPORT.md) | Independent matching controls reproduce weak opening scores; even relaxed IoU leaves poor recall. Coordinates and aperture semantics were audited. | Neither matching thresholds nor additional training alone explains all missed objects. |
| [5E](AI_STAGE5E_DETECTOR_REPORT.md) | Tiled YOLOX improves legacy door/window F1 to 0.1785/0.3035, but door precision falls to 0.1367 and hybrid wall occupancy falls 0.3230→0.3143. | One frozen-backbone pilot; data, resolution and architecture changed together. Its 12 new layouts share training styles. |
| [5F](AI_STAGE5F_CALIBRATION_REPORT.md) | Calibration/filtering sharply reduces false proposals but misses almost all windows in the small additional cohort; final houses retain false production openings. | Twelve repeatedly used monitors and many settings risk selection overfit. Proposal precision is not complete-house quality. |
| [5G](AI_STAGE5G_ROOT_CAUSE_REPORT.md) | Predicted walls can represent only 26.45% of source doors and 52.14% of windows in an answer-guided diagnostic; verified bands reach 99.63%/97.50%. Geometry filtering loses 83 matched openings; 46 gain eligible support with verified walls. | Privileged source geometry is a diagnostic upper bound, not deployable recognition or verified engineering topology. |
| [6A](AI_STAGE6A_STRUCTURAL_RECONSTRUCTION_REPORT.md) | Same weights with full-source processing improve mean wall segmentation 0.3297→0.5271 and experimental occupancy 0.3230→0.4844 on eligible reused layouts; 13/69 occupancy cases regress and fragmentation increases. | Coverage, photometry and resolution change together. Experimental C beats B on 38/69 occupancy cases but loses on 31; not a universally better extractor. |
| [6B](AI_STAGE6B_STRUCTURAL_REFINEMENT_REPORT.md) | Nine of 13 prior regressions accompany segmentation loss; four persist despite segmentation gain. Continuity variants change zero houses. On 12 previously unevaluated layouts, wall occupancy improves in 10, but two regress and a severe room regression remains. | C equals Stage 6A exactly. Those 12 are now exposed; they are not a fresh final test for future design. |
| [6C](AI_STAGE6C_COMPARISON_REPORT.md) | Isolated comparison preserves complete project exports, scale/cameras, correction history and native recovery. | One generated acceptance drawing and two timings do not establish recognition generalization, human-effort gains or tail latency. |

### Recurring failure categories and evidence strength

| Category | Systematic finding | Next discriminating measurement |
|---|---|---|
| 1. Walls/connectivity | Cropped regions, weak thin-wall evidence, axis/band extraction, fragmented supports and semantic clutter recur across rendered and original cohorts. Full coverage helps averages but is insufficient. | Separate mask→primitive→junction→render losses; source-supported junction precision/recall and missing spans using independently reviewed graph labels. |
| 2. Doors/windows | Low input resolution, aperture/swing mismatch, class confusion, weak support and harmful rejection recur in 5C–6A. | Native/oriented aperture matching, size/style slices, support correctness, and final projected openings; retain misses in denominators. |
| 3. Stairs/columns | Production lacks output classes. Their metadata/rendering support cannot establish recognition. | Independently annotated object footprints, subtype and floor relations. Current accuracy is unknown, not zero or assumed adequate. |
| 4. Rooms/topology | Better room pixels can coexist with worse instances; open/outdoor spaces collapse into generic room; holes and split/merge failures remain. | Room instance/boundary scores, explicit open-transition graph and split/merge matching on reviewed topology truth. |
| 5. Fixtures/symbols | Furniture, cabinetry, hatching and stair-like strokes appear among errors on several inspected plans. | Labelled nuisance masks/instances and structurally important overlap regions; quantify confusion before claiming its prevalence. |
| 6. Text/dimensions | Dimension/border strokes can become geometry; no evaluated text-to-dimension association or physical-scale accuracy. | Text transcription, dimension association and scale error on verified anchors, plus wall retention where labels overlap structures. |
| 7. Preparation/scale | Loss of disconnected content is directly measured; source coverage does not preserve every thin feature. Coordinate round-trip accuracy does not verify physical scale. | Full-frame coverage, annotation retention, exact transforms, thin-feature visibility and independently measured scale/registration error. |
| 8. Extraction | Perfect-mask controls still lose openings/rooms; Stage 6B separates recognition and downstream losses. | Freeze probabilities and swap only extraction; compare native primitives and strict editing admission. |
| 9. Reconstruction | Valid schema/support intervals can be geometrically wrong; Python/basic/strict validators disagree on some outputs. | Shared numeric conventions, real span/overlap rejection, final raster/graph fidelity and preservation of manual properties. |

The strongest repeated priorities are input preservation, structural recognition/extraction, and opening association. Stair/fixture/text competence is a missing capability needing labels, not a measured model regression. Do not reinterpret 5G's **1,856→100** as total proposal counts: these are false positives; total scored proposals fell **2,289→156**, with true positives **433→56**. Fewer predictions is not success.

## 4. Proposed semantic representation

Extend SheetAnnotation/NormalizedPlan with a versioned **architectural evidence graph**, initially a research sidecar. Keep current project/HouseModel serialization unchanged until a separately tested migration is justified. Do not maintain a competing editable project model.

Each element should carry:

- Stable ID, source document/view/floor, original image hash, source-category name and mapping version.
- Canonical category and subtype, including `unknown`; distinguish `wall` from structural-role attributes and `door leaf` from its `aperture`.
- Original-frame geometry: polygon with holes/multipart support, oriented aperture interval, centerline/polyline, curve or point footprint as appropriate. Bounding boxes are envelopes, not wall thickness or exact occupied area.
- Orientation with its convention and unknown state; geometry uncertainty separately from classification, association and scale uncertainty.
- Evidence origin (`model`, `source_annotation`, `human`, `ocr`, `derived`), model/checkpoint/pipeline versions, raw score and score semantics. Calibrated probability stays null unless calibration has been independently assessed for that domain. Human labels have no fabricated model confidence.
- Review state, alternatives and conflicts; source rights, intended-use consent and immutable prediction reference. Original category and geometry remain recoverable when a mapping is unsupported.

Relationships are first-class objects with IDs, evidence and review state: `bounds`, `contains`, `adjacent_to`, `traversable_via`, `aperture_in`, `leaf_for`, `connects_levels`, `labels`, `dimension_measures`, and `same_element_across_views`. Adjacency does not imply traversability. A wall may be geometrically exterior but have unknown load-bearing role. A label saying “concrete” is evidence for review, not a structural certification.

Keep alternative supporting walls instead of forcing a nearest-wall choice. Room boundaries may include explicit open transitions. A dimension records text, parsed value/unit, measured endpoints, sheet/frame and scale-estimation residuals; conflicting dimensions trigger review. Store floor elevations and registration separately from planar scale. Multi-view drawings and photographs require their own transforms, not one global guessed scale.

**Projection contract:** accepted, representable evidence → existing HouseModel plus source-to-3D mapping and an unresolved-feature list. Unsupported curved stairs, room holes or ambiguous roles stay visible in review; do not silently approximate them as straight walls/closed rooms. Any user-approved approximation must record its assumptions and preserve source geometry. A renderer's need for height, sill or roof defaults never makes those defaults model predictions.

## 5. Hybrid recognition and contextual reasoning

```mermaid
flowchart TD
  A[Immutable drawing and provenance] --> B[Full-frame transforms and view registration]
  B --> C[Structural segmentation and boundary evidence]
  B --> D[Opening and architectural object specialists]
  B --> E[Optional local text and dimension extraction]
  B --> V[Optional native vector primitives]
  C --> F[Versioned architectural evidence graph]
  D --> F
  E --> F
  V --> F
  F --> G[Alternative associations and deterministic validation]
  G --> H[Unresolved evidence and human correction]
  G --> I[Representable geometry preview]
  H --> I
  I --> J[Explicit application through existing correction engine]
```

Start with the production and Stage 6A controls; do not replace them. Add branches only after their labels and metrics exist. Use full-frame context alongside detailed tiles, not a single largest component. Preserve RGB source data even where a branch uses grayscale. Transform ledgers must cover rotations, padding, clipping validity and reversible mapping. Photograph rectification must preserve an original-frame review path and explicitly identify unsupported/nonplanar images. Inference can abstain or fail within a resource limit; it cannot silently return a cropped house.

Architectural rules provide contextual evidence, not universal constraints:

| Context | Proposed reasoning | Exception/safety behavior |
|---|---|---|
| Door corresponds to a boundary aperture | Combine aperture extent, boundary evidence, leaf/swing where present and adjacent space evidence | Sliding, double and open passages need no swing arc; a broken predicted wall is not proof a door is false. Preserve competing hypotheses. |
| Window has envelope/wall support | Rank plausible support spans with orientation and overlap evidence | Interior glazing and curtain walls exist. Unknown envelope type cannot justify deleting a proposal or inventing a wall. |
| Rooms have boundaries | Build adjacency and traversability separately; permit open transitions | Do not close a veranda, stairwell, courtyard or open-plan area to satisfy an enclosure rule. |
| Stairs contain repeated patterns | Combine repeated treads with landing/arrow/context evidence | Repetition alone also describes hatching or furniture; no automatic stair or partition generation. |
| Fixtures/text are nonstructural evidence | Preserve separate symbol/text layers and competing structural evidence | Never blanket-erase dark pixels or OCR boxes: real walls can lie behind labels or fixtures. |
| Scale should be consistent | Compare independent dimension anchors and registered floor frames | Conflicts remain unresolved; do not rescale a saved project without explicit approval. |

Validate any soft-ranking system on development/validation relationships before using its score. Hard rules should be limited to representational safety (finite coordinates, valid intervals, referential integrity), with architectural ambiguity handled through abstention and review. User-approved edits and deletion tombstones always take precedence. No algorithm may add walls merely to make a detector proposal fit.

### Established architectures worth comparing

These are research candidates, not a ranking of measured GuyanaHouse performance. Primary sources were checked on 2026-10-26; no package or weights were acquired.

| Candidate family | Relevant mechanism | Fit and required evidence |
|---|---|---|
| CubiCasa multi-task floor-plan analysis | Joint floor-plan targets beyond the current four foreground categories | A relevant raster-plan reference for separating room, icon and structural evidence. Audit exact target definitions and rights; richer targets do not guarantee correct reconstruction. [Authors' repository](https://github.com/CubiCasa/CubiCasa5k), [paper](https://arxiv.org/abs/1904.01920). |
| HEAT | Corner/edge attention for planar graph reconstruction | Useful precedent for jointly reasoning over wall connections. Published floor-plan inputs include point-density images, not a proof of transfer to dimension-heavy architectural scans. Needs reviewed graph labels and Windows/operator profiling. [Paper](https://openaccess.thecvf.com/content/CVPR2022/papers/Chen_HEAT_Holistic_Edge_Attention_Transformer_for_Structured_Reconstruction_CVPR_2022_paper.pdf). |
| RoomFormer | Room/polygon and corner queries produce structured polygons | Relevant to room topology. It reconstructs from projected 3D-scan density maps; the published Linux/CUDA custom operators and input domain are not a drop-in CPU Windows solution. Adaptation requires an approved experiment. [Authors' implementation and input specification](https://github.com/ywyue/RoomFormer). |
| SymPoint / FloorPlanCAD methods | Semantic/instance reasoning over CAD primitives | Relevant to native SVG/CAD symbols, including non-wall objects. Vector primitives are not available from a photograph; do not treat raster vectorization as a free substitute. Keep a separate optional vector path. [Primary paper](https://proceedings.iclr.cc/paper_files/paper/2024/hash/dd2eb673b257e6827660abf3475f131d-Abstract-Conference.html), [authors' implementation](https://github.com/nicehuster/SymPoint). |
| Existing YOLOX plus oriented or mask targets | Object proposals independent of structural segmentation | Retain its measured failure baseline. Test aperture geometry and hard-negative coverage before increasing model size. A different detector needs equal input/data/budget controls. [Original implementation](https://github.com/Megvii-BaseDetection/YOLOX). |

Prefer a small boundary/instance-aware structural comparison before a wholesale transformer rewrite. Test full-frame versus tiled resolution separately from architecture and training data. A topology-aware loss or graph decoder requires topology labels and validation; it is not justified merely because output looks more connected. OCR should initially propose text/dimensions for confirmation rather than decide scale or remove pixels automatically.

## 6. Data and independent evaluation requirements

### Available evidence and rights

| Source | Current role | Constraint |
|---|---|---|
| ResPlan local pinned derived geometry | Rendered training/retention and diagnostic geometry | CC BY 4.0 derived data; original listing drawings are not included by that grant. Rendered plans remain a separate domain. Current upstream graph definitions distinguish adjacency from open connections; audit the pinned local definition rather than silently upgrading it. [Upstream description](https://github.com/m-agour/ResPlan). |
| CubiCasa5K official local archive | Research originals; 4,977 conversions including oversized supplement, 23 malformed-column exclusions; per-class eligibility varies | Repository CC BY-NC 4.0 and archived CC BY-NC-SA 4.0 receipt remain research-only. Do not bundle data, derivatives or trained research weights into commercial builds without appropriate authorization. [Repository notice](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE); archived receipt and exact counts in [5B](AI_STAGE5B_DATASET_REPORT.md) and [5C](AI_STAGE5C_REAL_WORLD_TRAINING_REPORT.md). |
| FloorPlanCAD official source | Possible independent CAD-symbol cohort; not currently integrated as a validated native corpus | Authors license annotations/site CC BY-NC 4.0 and disclaim ownership of drawings. Primitive labels are not filled wall/room truth. Resolve drawing rights, class mapping and family/split identity before acquisition. [Official source](https://floorplancad.github.io/). |
| User-linked FloorPlanCAD mirror | Quarantined | Previously conflicting license and test/train metadata; do not inherit its displayed split as training permission. |
| Permissioned architectural offices/owners, including Guyana/Caribbean | Required independent original drawing families and drafting conventions | No such evaluated cohort is established in prior reports. Obtain explicit permitted uses, privacy review and annotation rights before intake; no scraping or contacting others is authorized by this roadmap. |
| Project generators/capture perturbations | Geometry and robustness contracts | Never count multiple captures of one house as independent buildings or as regional accuracy. |

The official CubiCasa archive page could not be fetched during this review; retain the previously archived license receipt rather than infer relaxed rights. Dataset, code, pretrained weight, derivative and redistribution permissions are separate checks. “Commercial-compatible” in a run name is not a replacement for a reviewed asset lineage. No new dataset download or commercial clearance is claimed here.

### Proposed cohort design — must be frozen before experiments

1. Inventory every previously viewed/evaluated ID and derivative. The legacy 64, subsequent 12, Stage 6B's 12, all monitors, and the recent diagnostic belong to **exposed development/regression evidence**, even when never used for gradient updates. Preserve existing training exclusions; do not reclassify them as trainable or newly blind.
2. Group by building/project/design family, revision, floor, crop, rendering, scan/photo and augmentation, across dataset names. Keep complete connected family groups in one role. Use hashes, rotated/mirrored perceptual checks, geometry fingerprints, metadata and reviewed near-duplicate resolution. Unknown independence is recorded, not certified by a clean hash screen. Honor official splits; quarantine conflicting families rather than move test examples into training.
3. Define separate training, development/ablation, calibration, and sealed final cohorts. Reserve at least one entire independent source/drafting provider from all training, prompt/rule design, threshold selection and calibration. A new layout from a known CubiCasa style tests layout generalization; it does not test an unseen convention.
4. Proposed initial planning target: at least **100 independent final-test building families**, spanning at least **two independent real-original sources**, with a source-disjoint cohort of at least 30 families. Include commercial, residential, scan/photo/digital, color/monochrome, dimension-heavy/minimal, rotated, line-weight/resolution and complexity slices. Seek at least 20 permissioned regional families before making even a limited regional claim. These are collection targets, not current availability or statistical power guarantees; if unavailable, narrow the claim and keep the missing gate blocked.
5. Use a separate 20–30-family development annotation pilot to estimate variance, annotation disagreement and annotation cost. Before final selection, compute the family count needed for the predeclared smallest useful effect and uncertainty interval. Expand from the planning targets when necessary. Do not spend the final cohort to discover the needed sample size.
6. Annotate source-native masks/instances, valid wall bands/axes/junctions, aperture parent and extent, room identities/open transitions/holes, nuisance categories, view/floor registration and available scale anchors. Record category completeness as complete/partial/unknown/verified-absent, not inferred from an empty list. Independently review topology/scale labels and adjudicate disagreement. Record annotation-version and reviewer provenance.
7. Freeze IDs, hashes, family graph, label eligibility, mappings, metric definitions, candidate configuration, operating points and resource limits before final inference. Keep labels unavailable to selection code. Log final-set access. Once inspected for design changes, retire those examples from future blind confirmation and create a fresh reservation; never silently recycle the test set.

CubiCasa, rendered ResPlan and FloorPlanCAD are not interchangeable metric pools. Report each dataset/domain separately, then an explicitly weighted macro summary only over compatible targets. Never pool CAD primitive accuracy with raster wall IoU. Retain missing-label and incompatible-reference counts beside every score.

### Metrics and decision gates

| Target | Required measurement | Ground-truth requirement / restriction |
|---|---|---|
| Structure | Wall pixel P/R/IoU; boundary distance/recall; primitive support/width error; junction/edge P/R | Native masks and reviewed structural graphs. Endpoints near any line and component counts remain diagnostics without topology truth. |
| Openings | Per-class P/R/F1, AP under a declared target definition, FP/drawing, matched localization plus miss rate | Distinguish aperture polygon/oriented interval from full swing artwork; exact eligible denominators. No matched-only localization claim for all objects. |
| Rooms | Occupancy IoU, native instance F1, boundary scores, split/merge and adjacency/traversability errors | Reviewed room/open-area identities and graph. Do not force every area to be closed. |
| Relationships | Opening-to-wall parent correctness, room membership, floor/stair links | Score all eligible truths, with unresolved/unmapped counts; also provide conditional matched-object scores explicitly labelled as such. |
| Reconstruction | Projected wall/opening/room fidelity, strict editing admission, reproducible geometry, preservation checks | Independent footprint/metric dimensions/full 3D references only where available. Missing heights/roof/scale means complete-house accuracy is unavailable. |
| Additional semantics | Category AP/F1, subtype and nuisance-to-wall confusion, unknown/abstention coverage | New reviewed labels; unsupported category is unknown, not a negative. |
| Text/scale | Transcription, dimension association, unit parsing, independent anchor/scale error | Annotated text and surveyed/declared anchors; preserve conflicts and uncertainties. |
| Human assistance | Completed-task accuracy, elapsed time and actual action counts | Counterbalanced tasks across independent plans/reviewers, fixed target quality and blinded scoring; report failed tasks. Review-queue simulation is not measured labor saving. |
| Resources | Cold/warm load, per-phase CPU/wall time, process-tree memory, p50/p95, enforced request timeouts | Same hardware/payload, bounded concurrency, fixed inputs, recorded load. Include service/WebView overhead separately from worker RSS. |

Predeclare one primary improvement target per experiment, guard critical categories, and report per-source/style/building-type/quality/complexity slices and worst failures. Use paired **building-family** bootstrap intervals; report sparse slices and counts instead of claiming precision from many correlated objects. Predefine multiplicity handling for multiple candidate comparisons; choose on validation and open final data once for a frozen candidate. Invalid outputs and timeouts stay in operational denominators and contribute no successful reconstruction; geometry-only conditional scores must not hide them.

Proposed research advancement gates, to review and freeze before the first experiment (not measured achievements):

- Zero known family leakage, unreviewed rights violations, source mutation or manual-correction loss. Missing prerequisite means blocked, not pass.
- Primary structural change: at least +0.02 absolute family-mean wall occupancy IoU, with paired 95% gain interval above zero on independent originals, plus no unacceptable topology loss. Detector change: at least +0.03 native F1 for its declared target class, with improved precision/FP burden and preserved final geometry. These are starting practical-effect proposals, not universal tolerances.
- Preserve historical critical tolerances as an initial floor: wall/window IoU loss ≤0.005; critical precision/recall/F1 loss ≤0.01. Apply to compatible sufficiently supported cohorts, including retention. Freeze uncertainty/non-inferiority handling and any revised tolerances before final scoring; insufficient power does not establish non-regression.
- No new invalid editable houses; no new severe per-family wall/room occupancy loss >0.10 without adjudication and a blocked advancement decision. Improvement in averages cannot override destructive failures.
- A recognition result must also pass final reconstruction and strict frontend checks. Do not select using fewer warnings, ground truth for an incoming user image, or an oracle's privileged associations.
- Multi-seed confirmation for trained candidates and independent source evidence before any generalization claim. Research advancement is not model promotion; deployment additionally needs intended-use rights, native/offline preservation and explicit approval.

## 7. Correction-to-learning design

Preserve Stage 3's existing data rather than introduce a new feedback database. Extend the export envelope with dataset/category/mapping versions, global building-family ID, object/relationship completeness, evidence-frame transforms, reviewer identity and adjudication, and scoped consent for evaluation, research training and commercial training separately. Tie approval to the exact image/prediction/correction/version hashes; edits invalidate that approval.

Proposed lifecycle: `local draft → exported candidate → rights/family audit → independent annotation review → authorized dataset version → approved experiment`. Every transition is explicit and append-only. A user clicking “reviewed” is not independent annotation acceptance. A Stage 6C comparison preference contains neither corrected geometry nor images and must not become a supervised example automatically.

Dataset admission rechecks every source ID, family, image hash and derivative against **all** reservation ledgers before creating training masks or constructing an optimizer. Corrections to evaluation drawings remain evaluation-only. Preserve original predictions, effective corrected geometry, inactive redo branches, deletion tombstones, unknown categories and review history. Export only consented material; record revocations/removal requests in dataset lineage and prevent future use, without falsely promising removal of influence from an already trained model. Training requires a separate approved run and may never read mutable live project folders.

## 8. Priorities, complexity and computational planning

The current measured workstation is an i5-1335U, 12 logical CPUs and about 16 GiB RAM, using CPU PyTorch. Estimates below are engineering planning ranges, not booked compute or measured gains; annotation lead time is additional.

| Priority / change | Expected benefit and evidence | Complexity / planning effort | Compute expectation |
|---|---|---|---|
| P0: independent data/metric contract | Makes generalization measurable; prevents tuning on the same drawings | Medium, 1–2 engineering weeks plus permission/annotation work | CPU hashing/conversion; batch at bounded memory. No training. |
| P1: full-frame evidence and structural extraction | Strongest repeated measured bottleneck; avoid lost components and preserve native geometric meaning | Medium/high, 2–4 weeks of isolated adapters and diagnostics | Reuse current model/caches. Historical 6B experimental previews 32–40 s on three cases; not a new latency guarantee. |
| P1: semantic/relationship representation | Prevents fixture/text/open-space evidence becoming forced walls and makes uncertainty reversible | Medium, 1–2 weeks for contracts/adapters; more for migration | Small relative to image tensors; test on CPU. Accuracy benefit unmeasured. |
| P2: boundary/instance-aware structural recognition | Could reduce fragmentation and room merges; existing masks/graphs must be suitable | High, 3–6 weeks including data/loss/evaluation work | GPU may be useful; require bounded profiling and separately approved training. 512 versus 256 has 4× pixels, not a guaranteed 4× runtime or fixed RAM. |
| P2: specialist openings and nuisance recognition | Detector recall gains exist, precision/fusion failures remain | Medium/high, 2–4 weeks after data contracts | Historical YOLOX tiled inference mean 7.23 s over 76 drawings; adds to structural work, not total import time. |
| P3: graph/room transformer comparison | Possible global relationship benefit; no local superiority evidence | High, 4–8 weeks including operator/input compatibility | Research GPU/custom operators may be needed; do not assume CPU Windows portability. No purchase or cloud service proposed. |
| P3: OCR/dimensions, stairs/columns and floors | Extends supported semantics and scale with explicit evidence | High, staged category pilots, 2–4 weeks each after annotations | Profile each local branch. Unsupported categories remain review-only until measured. |
| Parallel after P0: correction study | Tests whether uncertainty presentation actually lowers work at equal quality | Medium, 1–2 engineering weeks plus reviewer sessions | Existing desktop, no neural training required. |

Do not run these as one large cycle. Start with the smallest isolated change and a fixed experiment card: hypothesis, unchanged control, one variable, datasets/families, metrics, stop criteria, compute cap and failure interpretation. Consider combining only after ablations identify benefit. Training-data quality and source diversity have higher priority than simply increasing model capacity.

Historical anchors: Stage 5C's 8-update pilot took 54.9 s; Stage 5E's frozen-head 120-update pilot took 692.4 s and about 703 MiB peak RSS. Neither predicts full-backbone or richer-category training cost. Stage 6C's single generated drawing took 20.7–29.8 worker seconds and about 622 MiB peak worker RSS; cold native preview took 79.5 s. Use these as feasibility references only.

For the first future CPU diagnostic card, propose sequential workers, two Torch threads, one OpenCV thread, 12 MP input and 240 s request bounds, a 3 GiB worker guard and logged host headroom, consistent with prior research. Profile at least ten development families before setting a total evaluation budget. Record startup/GUI memory and cancellation behavior; fail explicitly on limits without reducing structural coverage. A proposed GPU capacity range such as 8–16 GiB is only a starting profiling hypothesis, not a requirement or a purchase recommendation. No GPU training budget is approved here.

## 9. Implementation phases and acceptance criteria

Each phase ends with a concrete reviewable result. The ordering is a roadmap, not authorization to execute training or alter production defaults.

| Phase | Deliverable and boundary | Acceptance criteria / stop condition |
|---|---|---|
| G0 — Evidence and evaluation charter | Rights/coverage inventory, exposed-ID register, grouped split proposal, annotation handbook and metric contract | At least two viable independent original sources with documented permitted uses for the planned claim; known duplicate families resolved/quarantined; fresh final data reserved; coverage/power gaps explicitly block claims. Freeze protocol before any new large experiment. |
| G1 — Semantic evidence contract | Versioned research sidecar and legacy adapters, no project schema migration | Round-trip existing supported geometry/IDs without loss; retain unknown roles/categories/holes/alternatives; no fake scores; exact coordinate tests across translation/rotation/padding and documented perspective limits. Human corrections survive unchanged. |
| G2 — Structural diagnosis and deterministic improvement | Frozen production/6A controls plus one extraction or preparation change at a time | 100% source coverage within supported bounds; no structural-erasing crop; oracle-mask/graph controls separated from recognition; gains meet frozen structural/retention gates on blind originals; failed gates stop advancement. No training needed for this phase. |
| G3 — Approved recognition pilot | Only after separate training approval: one bounded boundary/instance or opening experiment, matched controls | Valid labels/rights, fixed seed/budget/checkpoint policy, immutable production hashes; monitor recognition **and** reconstruction; stop on resource/nonfinite/critical regression. Evaluate frozen candidate on untouched data once. No extra runs without scope approval. |
| G4 — Relationship and review workflow | Compare hard, validated soft, and review-only proposals using identical upstream outputs | Measure correct relationships, abstention/miss burden and final geometry; zero silent invented walls or overwritten corrections; actual counterbalanced tasks demonstrate effort improvement at equal target accuracy before making that claim. |
| G5 — Category expansion | One reviewed category family at a time: partitions/roles, columns/straight stairs, exterior spaces, OCR/dimensions; curved/spiral stairs later | Annotation sufficiency and per-category gates first; supported projection and editor/renderer tests; ambiguous floors/materials remain unknown. No fake classes in current production logits. |
| G6 — Private desktop qualification | Candidate integration behind opt-in with recovery and project migration tests if required | Browser and native offline import/correction/save/reload/undo/backup tests; old projects round-trip; process-tree performance and enforced timeout workload; release asset/rights audit. No public build or default change until separate approval. |

For G3, compare constant conservative LR, source-aware replay, class-aware sampling/loss, controlled augmentation and partial freezing **one factor at a time**, using the same initialization, actual update budget and monitor identities. Preserve per-domain wall/window precision and room instances; log train exposure rather than nominal pool size. Use whole-plan transforms, scale-aware tiles and ignored partial targets; do not label tile-truncated objects as background. Add approved hard negatives from training/development sources, never from the blind final set. Include several seeds only in a separately budgeted confirmation stage. A larger backbone is warranted only after resolution, annotation and extraction controls show the residual error it would address.

## 10. Technical risks and immediate next actions

Major risks are unavailable independent rights-cleared originals, incomplete labels, undetected related designs, repeated test exposure, selection bias from excluding malformed examples, nonuniform photo geometry, annotation/renderer mismatch, source-dependent uncertainty, CPU latency and unsupported operators. A 2D drawing generally does not determine wall material, load-bearing role, roof form or complete building heights. Better planar recognition cannot by itself certify a structurally correct physical building.

Immediate next actions, in order:

1. Approve a **small G0 scope**: inventory existing reservations/exposure and define the independent-source/annotation/metric contract. Do not launch another training or geometry search first.
2. Identify permissioned providers and appoint annotation review; record missing regional/commercial/photo coverage. Acquisition/contact requires its own authorization where needed. Keep research-only and intended commercial datasets separate.
3. Specify the G1 evidence sidecar against existing schemas, including aperture semantics, open-space topology, wall-role unknowns and floor/scale provenance. Review the contract before changing project persistence.
4. Freeze the first G2 card: compare unchanged production, unchanged 6A, and one structural extraction/representation change, with independent graph/occupancy references and retention gates. The recent drawing remains a diagnostic, not the selector.
5. Use results to decide whether the next approved pilot should target structural boundaries, opening precision or a different architecture. Preserve the selected model until evidence and explicit deployment approval support replacement.

Verification for this task is documentation-focused: local report/code references, primary-source capability checks, roadmap completeness and unchanged selected-checkpoint/reservation hashes. Historical test counts in linked reports are not presented as new executions. No application regression suite, neural inference, training, benchmark replay or packaging was needed for this documentation-only change.
