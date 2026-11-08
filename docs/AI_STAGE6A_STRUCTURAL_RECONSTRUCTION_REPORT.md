# Stage 6A — Full-plan preservation and structural reconstruction

Completed 2026-10-26 (America/Guyana). **Isolated research completed; production integration and deployment are not recommended or enabled.** No research/neural-network training, checkpoint replacement, preprocessing change in production, paid service, dataset acquisition or user-project migration was performed. One legacy classical-classifier unit-test fixture fit ran in disposable test data; the scope exception is disclosed in section 9.

Unchanged-weight full-plan processing increased mean wall segmentation IoU from **32.97% to 52.71%**. Experimental C wall-occupancy IoU increased from **32.30% to 48.44%**. C passed the existing strict correction validator on 76/76 drawings. However, wall-band fragmentation increased, 13/69 wall-occupancy cases regressed versus production, C regressed versus B on 31/69 cases, and window opening recognition remains weak. These are measurable gains in this reused benchmark, not complete-house reconstruction accuracy or deployment readiness.

## Evidence and scope

- [Offline six-panel inspector and A/B/C/D 3D views](../.verification/stage6a/evaluation-report-v1/index.html); open locally, no server or network required.
- [Machine-readable summary with all per-drawing results](benchmarks/stage6a-v1/results-summary.json), [full geometry/results](../.verification/stage6a/evaluation-report-v1/results.json), [paired analysis](../.verification/stage6a/analysis.json).
- [Protocol](../ai/experiments/stage6a/protocol-v1.json), [validation-only selection](../.verification/stage6a/frozen.json), [opening controls](../.verification/stage6a/opening-diagnostics-v1/results.json), [wall diagnostics](../.verification/stage6a/wall-diagnostics.json).
- [Boundary/region-support metrics](../.verification/stage6a/quality-metrics.json), [strict frontend validation](../.verification/stage6a/frontend-geometry.json), [native acceptance](../.verification/stage6a/desktop-native/report.json), [runtime integrity](../.verification/stage6a/desktop-verification.json).
- [Pre-change source checkpoint](../.verification/stage6a/initial-state.json), [final integrity seal and post-change checkpoint](benchmarks/stage6a-v1/verification.json). Existing Stage5G evidence is preserved unchanged.

Production U-Net: `R20261003-124349-commercial_compatible-quick`, SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. Preserved research YOLOX-Nano SHA-256 `cdf098b933b83868b41dc64fb17e2f28b88363d3b690951d2ee6d2f4a53919fb`; this stage makes **zero detector inference calls** and reuses cached proposals for a separate control. No research checkpoints were created.

The same 12 official validation drawings select whole-frame versus tiled processing; 64 legacy and 12 additional held-out drawings receive the finalized comparison. Split reservations and existing source/duplicate/leakage evidence remain unchanged. The held-out drawings were examined in earlier stages; they are not a fresh blind generalization sample. CubiCasa5K remains **noncommercial research data** under the archived CC BY-NC-SA 4.0 / repository CC BY-NC 4.0 restrictions. No research outputs were copied into desktop payloads. No permissioned Guyanese/Caribbean cohort is available.

## 1. Where coverage and structural evidence were lost

The inspected path is `preprocess.py` → `nn/infer.py` → `nn/extract.py` → `normalize.py` → `to_house.py` → existing frontend HouseModel/correction validators. The reconstruction module is `ai/ghai/to_house.py`; there is no `ai/ghai/nn/to_house.py` in this repository.

| Stage | Observed risk | Stage6A treatment |
|---|---|---|
| General image preparation | Blank-margin crop and maximum-side fitting alter frame/scale | Research worker starts from hashed original raster; production remains unchanged |
| `infer.load_gray`, `rectify_page`, `deskew` | EXIF transpose, inferred sheet crop/perspective warp, rotated canvas clipping change coordinates | Raw original annotation-aligned raster retained; EXIF orientation recorded, no silent rotation or guessed page boundary |
| `prepare_input` / `building_box` | Content crop followed by largest connected heavy-stroke component; legitimate disconnected rooms/buildings may be excluded | No content/building crop in B/C; `adapt=False` alone would still run cropping/flattening in existing code |
| Background flattening, double-wall filling, thickening, 256-square fit | Domain/line-width changes; small structures lose resolution; restoring coordinates cannot restore excluded content | Raw grayscale plus recorded padding and overlapping local fits; unchanged 256-input network |
| `extract(gray=...)` | Largest predicted wall body, floating-wall removal, swing-based relabeling, rule-generated doorway wall spans | B retains existing rules; C passes `gray=None`, preserving neural structures without those rules |
| `to_house` | Axis snapping, collinear joining, minimum lengths, millimetre rounding and nearest-wall/clamping opening rules | B retains these; C disables these hooks only inside a private worker and restores them in `finally` |

Stage5G visibility-v2 already measured at least 95% annotation-area exclusion for **323 wall parts, 143 doors, 142 windows and 147 room parts**. Those are source visibility losses, not false-negative counts. B/C covered every source pixel on all 76 drawings, including disconnected regions. Pixel coverage is not proof that every source feature survives the 256-input fit or is correctly recognized.

## 2. Full-source processing and frozen selection

Validation compared whole-source square fitting (mean wall IoU **50.69%**) against 1024-pixel tiles / 256-pixel overlap (**51.94%**), using 10 eligible wall masks from 12 drawings. Both configurations completed all 12 drawings. Tiles were selected before opening Stage6A held-out outputs; no held-out thresholds or geometry parameters were tuned.

Each tile records original bounds, source↔tile mappings, exact square padding and pixel-centre tile↔256-network mapping. The inverse uses existing probability resampling. Positive sine-edge weights blend probabilities, normalize per pixel, and run geometry extraction once globally. This avoids separately emitting duplicate tile boxes; seam tests verify coverage/remapping but cannot guarantee that a learned prediction never breaks at a seam. Original→working is identity; no predictions are emitted outside the source canvas.

All **169,566,366 held-out source pixels** were covered. Resource limits are explicit: 12 million source pixels, 196 tiles, one worker at a time, 240 seconds, 3 GiB worker RSS, at least 768 MiB available physical memory, two Torch threads and one OpenCV thread. Over-budget images fail explicitly, never return a cropped/partial house. The largest evaluated held-out drawing was 7,321,659 pixels / 15 tiles; validation also included an 8,671,320-pixel source. Arbitrarily larger drawings remain outside the verified envelope.

Confirmed `declaredScale.metresPerPixel` is preserved exactly; an explicit invalid/unconfirmed declaration fails. These dataset drawings do not provide verified physical scale: the benchmark uses the existing illustrative 15 m / full-image longest dimension and labels it unverified. Wall heights, sill heights, roof and floor assignments are assumptions, not measured accuracy. Production import/storage formats were not changed.

## 3. Experimental extraction and conservative geometry

C reuses the existing neural extractor and HouseModel conversion. It removes the late largest-body/floating-wall and doorway/swing heuristics, disables implicit snapping/joining/minimum metric length/mm rounding in an isolated worker, then projects the same neural opening proposals with frozen Stage5F hard constraints. This is a bundled extraction/reconstruction experiment, not a single-algorithm causal ablation. Existing mask thresholding, morphological line extraction, polygon approximation and exterior-wall inference still apply; learned/morphological boundaries are not source truth.

The new normalization library is immutable and opt-in for explicit automatic IDs. It merges only actually overlapping/touching collinear wall intervals with compatible properties, preserves the wall-band union and stepped thickness, assigns stable IDs with a provenance map, and stores reversible before/after ledgers. Separate parallel axes, actual gaps, different exterior/material/height properties, or openings spanning multiple canonical pieces remain unchanged and reviewable. Handed openings on reversed axes are protected rather than guessing swing. Manual objects are protected by default.

Exact centerline intersections and finite-thickness wall contacts are diagnostic graphs; they do not invent walls or snap across missing evidence. Holed/invalid room annotations are retained for review because the current HouseModel cannot faithfully represent their holes. Room polygons are not forcibly closed against guessed walls. C triggered **zero collinear normalization events** on these predicted outputs; D triggered 26. C gains therefore cannot be attributed to that library alone. The conservative normalization capability is verified by constructed geometry tests.

## 4. A/B/C/D recognition and reconstruction

A reuses the exact sealed production float32 recognition counts and Stage5G production houses. B performs fresh full-source recognition with unchanged weights and existing extraction/reconstruction. C uses the **same exact B probabilities**, plus experimental extraction/reconstruction. D is a privileged annotation oracle using representable original-source wall bands, room polygons and source-parent opening associations. D is not recognition and has no segmentation IoU.

| Metric / eligible drawings | A production | B full-source | C experimental extraction | D annotation oracle |
|---|---:|---:|---:|---:|
| Wall segmentation IoU / 69 | 32.97% | 52.71% | 52.71% | unavailable |
| Door pixel IoU / 76 | 3.84% | 13.28% | 13.28% | unavailable |
| Window pixel IoU / 75 | 12.96% | 27.83% | 27.83% | unavailable |
| Room pixel IoU / 56 | 62.20% | 76.43% | 76.43% | unavailable |
| Wall-occupancy IoU / 69 | 32.30% | 45.96% | 48.44% | 92.38% |
| Room-occupancy IoU / 56 | 51.59% | 69.66% | 76.86% | 98.21% |
| Wall boundary symmetric distance / reference px | 32.225 | 18.625 | 14.581 | 0.535 |
| Wall boundary recall within 2 reference px | 37.97% | 54.20% | 60.56% | 97.51% |
| Annotated floor-region support IoU / 56 | 58.79% | 70.37% | 78.09% | 99.49% |

Values are mean per-drawing IoUs; pixel precision/recall counts are in the summary separately. Wall occupancy back-projects actual wall bands with plan-level opening cuts. Only compatible masks are scored: **69 wall, 76 door, 75 window, 56 room**. Missing/incompatible annotations remain unknown. Earlier Stage5G prose said 62 room masks; 62 is room-annotation availability, while the existing scorer actually requires all-class compatibility on 56. This report corrects the denominator description without rewriting Stage5G evidence or numeric results.

Boundary distances use the unchanged whole-frame ≤1024 reference raster, not metres. B distance is computed on 65/69 cases because four wall-eligible houses fail Python validation; they retain zero boundary recall/occupancy contributions rather than disappearing. A/C/D distance use 69/69. Annotated floor-region support is the union of annotated walls/apertures/rooms, including source outdoor room classes; it is a **proxy**, not a surveyed building footprint. Independent footprint accuracy, room-closure accuracy, junction graph accuracy and complete-house 3D accuracy remain unavailable.

A→C wall segmentation improves on 59/69 drawings and regresses on 10; wall occupancy improves on 56/69 and regresses on 13; room occupancy improves on 50/56 and regresses on 6. The paired layout-bootstrap 95% interval for mean A→C wall-occupancy gain is **+12.37 to +19.98 percentage points** (2,000 resamples, seed 6001). This describes the reused layouts; it does not establish population independence or regional generalization.

C versus B improves wall occupancy on 38/69 and regresses on 31/69; mean +2.48 points (descriptive interval +0.06 to +5.44). On the 12 additional-test drawings, C **regresses** versus B in mean wall occupancy: 51.43% versus 52.00% (6 improve / 6 regress; interval crosses zero). This blocks any claim that C extraction is consistently superior. A→B includes raw grayscale, photometry and field-of-view/resolution changes; its gain cannot be attributed only to eliminating crop.

| Cohort / wall masks | A segmentation / occupancy | B segmentation / occupancy | C segmentation / occupancy |
|---|---:|---:|---:|
| legacy / 57 | 33.38% / 32.82% | 51.47% / 44.69% | 51.47% / 47.81% |
| independent / 12 | 31.02% / 29.83% | 58.60% / 52.00% | 58.60% / 51.43% |

Connectivity remains a substantial weakness. Mean finite-thickness connected wall-band components are A **3.43**, B **7.63**, C **13.54**, D **1.92**. C preserves more detached predictions after removing joining/removal; this can retain real evidence and false fragments. The legacy 0.025 m endpoint-to-centerline diagnostic falls from A 64.56% to C 0.93%; annotated wall faces can meet without centerlines intersecting, and physical scale is unverified, so this is not calibrated connectivity accuracy. The separate contact audit identifies 36 C and 694 D finite-band contacts without centerline intersection. None of A/B/C/D passes every legacy structural diagnostic on any drawing. Lower component counts or more polygonized enclosures alone do not establish correct rooms.

| Positive matched-part wall diagnostics | A | B | C | D |
|---|---:|---:|---:|---:|
| Parts with best verified-source IoU ≥0.5 | 371/2759 | 756/2448 | 782/2808 | 1880/1881 |
| Median relative thickness error on those matches | 17.89% | 14.21% | 14.29% | 0.00% |
| Mean endpoint distance to verified source axes / native px | 43.352 | 38.389 | 48.488 | 0.000 |
| Exterior/interior agreement on matched parts with known role | 71.31% | 62.93% | 64.43% | 100.00% |

These are observational conditional diagnostics: fragmented/duplicated predicted parts may share a source match, the reference axis network contains only representable bands, and role/thickness errors exclude unmatched parts. They are not instance precision/recall, junction error or engineering certification. Exterior/interior is still inferred by existing geometry rules rather than a newly trained production class.

## 5. Validation audit and ground-truth findings

| Existing validator / cases passed | A | B | C | D |
|---|---:|---:|---:|---:|
| Python schema validation | 76/76 | 71/76 | 76/76 | 76/76 |
| Frontend basic HouseModel | 75/76 | 71/76 | 76/76 | 75/76 |
| Frontend strict correction preview | 74/76 | 71/76 | 76/76 | 66/76 |
| Strict preview after optional bounded numeric repair | 75/76 | 71/76 | 76/76 | 66/76 |

Production validators were not edited. Two separate research-copy repairs address floating-point-only endpoint excess and adjacency overlap ≤1e-9 m, with before/after ledgers and explicit automatic-object opt-in. A `/1778` opening exceeds its support by 1.11e-16 m; D `/6402` adjacent windows overlap by 8.88e-16 m. Real spans/overlaps are never accepted by these repairs. C required no numeric repairs in the held-out cases.

B has five genuine opening span failures after existing conversion/rounding (`/4553`, `/4589`, `/2085`, colorful `/11565`, `/1165`), retained as failures. A `/5039` retains a substantive overlap. D retains ten strict overlap cases: source bands with incompatible roles/properties cannot be unioned without discarding semantics, and overlapping supported apertures remain blocked. The optional numeric fixes do not remove those conflicts. The raw D IoUs are therefore diagnostic raster fidelity before strict editing admission, not 76 ready-to-edit approved houses.

The secondary strict-admission score zeroes blocked houses while retaining eligible wall denominators: A 31.18%, B 45.96%, C 48.44%, D 80.38%. It is an operational gate rather than a new architecture accuracy metric.

An audit caught inherited prepared/cropped-frame assumptions in the original D worker control. The authoritative D supplement (`truth-native-v2`) reconstructs the original source frame, source wall roles and compatible room polygons; original worker-D and superseded v1 remain archived. No B/C probability, algorithm or threshold changed after evaluation. Unsupported wall polygons and 18 invalid/holed source-room polygons remain explicit review records; source-parent opening placement uses annotation privileges, not a deployable association algorithm. D achieves 92.38% wall and 98.21% room occupancy, demonstrating remaining recognition/extraction loss, while also exposing HouseModel/strict-validator representational limits.

## 6. Opening preservation without a new detector

Actual reconstructed openings are scored against native source polygons with existing one-to-one IoU≥0.5 matching, before strict correction admission. There are 813 source doors / 76 drawings and 679 source windows / 75 drawings; an unavailable class is not a negative.

| Final geometry | Door precision / recall / F1 | Window precision / recall / F1 | Door / window false positives |
|---|---:|---:|---:|
| A | 43.18% / 2.34% / 4.43% | 14.77% / 9.72% / 11.72% | 25 / 381 |
| B | 61.79% / 9.35% / 16.24% | 20.14% / 25.33% / 22.44% | 47 / 682 |
| C | 66.90% / 11.93% / 20.25% | 22.00% / 22.68% / 22.34% | 48 / 546 |
| D | 100.00% / 99.75% / 99.88% | 100.00% / 97.50% / 98.73% | 0 / 0 |

C improves door recall versus A/B, but window F1 is slightly worse than B (22.34% versus 22.44%). C window false positives remain 546, above A 381. Higher window pixel IoU is therefore not proof of reliable final window placement.

A separate control empties automatic openings only on private scaffold copies and uses the **same 686 cached calibrated detector proposals** with unchanged Stage5F hard rules on each wall set. A→C projected door recall rises 6.40%→7.26%, while window recall falls 3.39%→2.80%. With exact source apertures but the same hard association rules, A→C door recall rises 22.02%→42.31%, while window recall falls 41.09%→34.32%. Verified walls plus the hard rules still recover only 76.26% of doors and 72.16% of windows. The privileged D source-parent control recovers 99.75% / 97.50%; annotation-assisted performance is not model recognition.

C retains **1,164 uncertain neural opening proposals** in ledgers: 1,143 fail frozen hard support rules and 21 conflict with another candidate. Original proposal coordinates and uncalibrated scores remain available; they never cause new walls or silent structural changes. No score is presented as a calibrated probability. This is an export/inspector research workflow, not a newly integrated persistent correction UI.

## 7. Per-drawing and visual inspection

The offline inspector displays source image, source wall/opening annotations, A segmentation replay, B/C segmentation, C geometry/differences, and actual A and selectable B/C/D HouseModel wall/opening views. Roof is hidden; heights/scale remain assumptions. Production segmentation **display** is replayed from archived float16 probabilities; authoritative A metrics use sealed float32 observations. Original imports are not overwritten.

Visual review included the largest wall-occupancy regression (`high_quality_architectural/9886`), largest gain (`high_quality/7790`) and the multiregion `/6123` inspector/3D screenshot. `/9886` has visibly thinner/fragmented reconstructed bands and furnishing-derived extra lines; `/7790` retains the large right-hand region missed by production room segmentation, while residual false/misaligned opening cuts remain. `/6123` shows restored regions alongside disconnected/furniture-like fragments. These are qualitative observations, not new accuracy scores.

- [Largest regression contact sheet](../.verification/stage6a/visual-regression.png), [largest gain contact sheet](../.verification/stage6a/visual-gain.png), [inspector and actual geometry screenshot](../.verification/stage6a/evaluation-report-v1/viewer-test.png), [qualitative review record](../.verification/stage6a/visual-review.json).

All eligible per-drawing wall-occupancy IoUs and C−A differences follow. “unavailable” keeps incompatible reference masks unscored, not zero. Full segmentation, room, error/proposal and validation detail is in the linked JSON/inspector.

| Drawing | Cohort | A | B | C | D oracle | C−A points |
|---|---|---:|---:|---:|---:|---:|
| high_quality_architectural/1590 | legacy | 31.71% | 60.76% | 57.75% | 95.94% | +26.04 |
| high_quality_architectural/5064 | legacy | 24.27% | 52.01% | 51.20% | 88.09% | +26.93 |
| high_quality_architectural/4553 | legacy | 24.93% | 0.00% | 63.28% | 93.66% | +38.35 |
| high_quality_architectural/6269 | legacy | 43.78% | 29.12% | 30.25% | 91.46% | -13.53 |
| high_quality/20198 | legacy | 43.71% | 73.89% | 72.16% | 95.25% | +28.45 |
| high_quality_architectural/1191 | legacy | 16.63% | 34.47% | 31.44% | 91.11% | +14.81 |
| high_quality_architectural/416 | legacy | 30.14% | 57.90% | 52.88% | 96.01% | +22.74 |
| high_quality_architectural/4589 | legacy | 25.05% | 0.00% | 18.39% | 90.95% | -6.67 |
| high_quality_architectural/479 | legacy | 30.34% | 30.75% | 29.26% | 91.68% | -1.07 |
| high_quality/20197 | legacy | 75.10% | 73.41% | 73.44% | 96.84% | -1.66 |
| high_quality_architectural/1772 | legacy | 25.43% | 40.02% | 42.71% | 89.56% | +17.28 |
| high_quality/19 | legacy | 22.85% | 57.98% | 56.57% | 89.87% | +33.71 |
| high_quality_architectural/774 | legacy | 29.26% | 45.59% | 48.18% | 79.87% | +18.91 |
| high_quality_architectural/3660 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality_architectural/1945 | legacy | 40.87% | 43.56% | 45.49% | 96.03% | +4.62 |
| high_quality_architectural/6549 | legacy | 26.27% | 33.51% | 35.17% | 89.53% | +8.90 |
| high_quality_architectural/2085 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality/5774 | legacy | 34.03% | 65.49% | 65.03% | 94.18% | +31.00 |
| colorful/3598 | legacy | 80.69% | 88.62% | 88.65% | 96.16% | +7.96 |
| high_quality_architectural/6152 | legacy | 8.77% | 47.01% | 47.19% | 94.45% | +38.42 |
| colorful/11664 | legacy | 44.02% | 65.49% | 64.33% | 93.56% | +20.31 |
| high_quality/1506 | legacy | 32.56% | 78.55% | 77.05% | 97.26% | +44.49 |
| high_quality_architectural/8573 | legacy | 52.60% | 42.55% | 43.03% | 87.97% | -9.57 |
| high_quality/3954 | legacy | 40.01% | 64.62% | 59.83% | 90.26% | +19.82 |
| high_quality_architectural/6402 | legacy | 19.68% | 31.53% | 33.49% | 88.80% | +13.81 |
| high_quality_architectural/875 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality/9671 | legacy | 19.05% | 59.92% | 63.57% | 96.84% | +44.53 |
| high_quality/488 | legacy | 39.30% | 48.89% | 51.04% | 87.13% | +11.73 |
| high_quality_architectural/7715 | legacy | 25.05% | 11.29% | 11.57% | 87.49% | -13.48 |
| high_quality_architectural/5023 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality_architectural/3608 | legacy | 20.64% | 32.21% | 37.07% | 92.34% | +16.44 |
| high_quality/3676 | legacy | 45.22% | 72.35% | 74.45% | 97.57% | +29.23 |
| high_quality_architectural/6378 | legacy | 39.50% | 48.15% | 49.50% | 92.86% | +10.00 |
| high_quality_architectural/4847 | legacy | 45.73% | 66.05% | 66.83% | 92.22% | +21.10 |
| high_quality_architectural/5886 | legacy | 26.07% | 25.62% | 26.58% | 93.02% | +0.51 |
| high_quality_architectural/5765 | legacy | 15.51% | 30.30% | 29.78% | 86.71% | +14.26 |
| colorful/11573 | legacy | 30.93% | 61.69% | 60.79% | 97.58% | +29.86 |
| high_quality_architectural/1284 | legacy | 33.33% | 20.08% | 20.47% | 93.49% | -12.86 |
| high_quality_architectural/9093 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality_architectural/2539 | legacy | 38.73% | 46.73% | 46.69% | 96.21% | +7.96 |
| high_quality/4767 | legacy | 26.87% | 38.33% | 40.28% | 94.09% | +13.41 |
| high_quality_architectural/3860 | legacy | 19.30% | 13.91% | 13.61% | 92.73% | -5.69 |
| colorful/12139 | legacy | 35.84% | 52.88% | 53.66% | 89.33% | +17.82 |
| high_quality/3162 | legacy | 41.57% | 66.69% | 65.76% | 95.54% | +24.19 |
| high_quality_architectural/9886 | legacy | 43.66% | 28.04% | 29.85% | 96.30% | -13.82 |
| high_quality_architectural/7061 | legacy | 25.05% | 25.82% | 25.15% | 95.33% | +0.10 |
| high_quality_architectural/6355 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality_architectural/9384 | legacy | 25.82% | 51.79% | 54.19% | 93.99% | +28.37 |
| high_quality_architectural/1921 | legacy | 31.36% | 46.20% | 43.06% | 93.79% | +11.70 |
| colorful/11565 | legacy | 69.23% | 0.00% | 69.59% | 92.49% | +0.37 |
| high_quality_architectural/6726 | legacy | 24.85% | 38.28% | 38.87% | 96.30% | +14.02 |
| high_quality_architectural/199 | legacy | 28.24% | 78.24% | 76.50% | 97.25% | +48.26 |
| colorful/13438 | legacy | 28.06% | 69.87% | 66.71% | 91.74% | +38.64 |
| high_quality_architectural/20003 | legacy | 18.43% | 20.45% | 21.82% | 96.06% | +3.39 |
| high_quality_architectural/9185 | legacy | 17.71% | 11.70% | 12.78% | 79.55% | -4.93 |
| high_quality_architectural/5642 | legacy | 21.79% | 46.50% | 43.92% | 85.63% | +22.13 |
| high_quality_architectural/5039 | legacy | 32.85% | 54.29% | 53.74% | 92.61% | +20.88 |
| high_quality_architectural/5760 | legacy | 37.37% | 28.83% | 31.59% | 94.52% | -5.78 |
| high_quality_architectural/1778 | legacy | 44.73% | 48.85% | 49.70% | 95.64% | +4.97 |
| high_quality_architectural/1165 | legacy | 31.96% | 0.00% | 29.04% | 94.33% | -2.92 |
| high_quality_architectural/1814 | legacy | 45.49% | 59.22% | 56.68% | 89.55% | +11.19 |
| high_quality/6058 | legacy | unavailable | unavailable | unavailable | unavailable | unavailable |
| high_quality_architectural/7974 | legacy | 22.39% | 46.18% | 44.81% | 85.82% | +22.42 |
| high_quality/7790 | legacy | 16.48% | 81.30% | 78.90% | 98.67% | +62.41 |
| colorful/12625 | independent | 24.84% | 58.95% | 59.80% | 92.50% | +34.96 |
| colorful/2586 | independent | 24.86% | 26.76% | 25.16% | 91.98% | +0.30 |
| colorful/11397 | independent | 24.10% | 64.90% | 59.86% | 92.60% | +35.76 |
| colorful/12981 | independent | 42.22% | 72.67% | 67.99% | 93.87% | +25.78 |
| high_quality/337 | independent | 22.60% | 53.70% | 53.57% | 90.68% | +30.97 |
| high_quality/3638 | independent | 67.80% | 71.65% | 73.36% | 92.88% | +5.56 |
| high_quality/5858 | independent | 27.26% | 68.58% | 68.80% | 93.49% | +41.55 |
| high_quality/9803 | independent | 35.00% | 50.10% | 47.64% | 88.84% | +12.63 |
| high_quality_architectural/9531 | independent | 21.34% | 43.29% | 46.29% | 90.84% | +24.96 |
| high_quality_architectural/2149 | independent | 18.44% | 16.92% | 18.09% | 89.26% | -0.35 |
| high_quality_architectural/6596 | independent | 24.55% | 56.83% | 53.97% | 92.86% | +29.43 |
| high_quality_architectural/6123 | independent | 24.97% | 39.70% | 42.65% | 91.37% | +17.68 |

## 8. Performance and desktop preservation

Hardware: Windows CPU, Intel Core i5-1335U, 12 logical processors, approximately 15.65 GiB physical RAM. Research workers use two Torch threads / one OpenCV thread, concurrency one; no GPU inference. No performance change was deployed.

| Held-out worker phase / 76 cases | Minimum s | Median s | Maximum s |
|---|---:|---:|---:|
| Image decode | 0.030 | 0.058 | 0.180 |
| Checkpoint load (after Python/framework imports) | 0.027 | 0.078 | 0.229 |
| Tiled neural inference | 0.192 | 0.654 | 2.548 |
| Probability resampling/blending | 0.112 | 0.663 | 2.584 |
| B existing extraction | 0.393 | 2.926 | 14.559 |
| B conversion | 0.004 | 0.061 | 0.570 |
| C experimental extraction | 0.164 | 0.517 | 2.428 |
| C normalization/fusion/conversion | 0.018 | 0.114 | 1.781 |
| Worker total incl. Python imports, both branches, diagnostic D and artifacts | 7.574 | 12.543 | 43.953 |

Worker peak RSS: minimum 313.6 MiB, median 403.0 MiB, maximum 833.3 MiB. All 76 held-out requests completed; **0/76 timeouts** at a 240-second deadline. These are serial bounded measurements, not simultaneous-load guarantees. Phase sums exclude/import other time and are not a clean standalone-C service profile.

Three fresh validation-source browser import/apply/3D-preview trials used the unchanged installed HTTP/UI service with intercepted isolated C replies, the same two-thread policy and disposable browser storage. No research code was installed. The worker runs both B/C branches but displays C, omits persistent correction-store/review overlays, and does not include human review or service/native launch time. The inherited `research-hybrid` label in JSON refers to this route harness; **no YOLOX inference occurs**.

| Validation source | HTTP request s | Automated import-to-preview s | Peak worker MiB |
|---|---:|---:|---:|
| colorful/14935 | 16.955 | 18.181 | 359.8 |
| high_quality/4550 | 21.134 | 22.831 | 469.1 |
| high_quality_architectural/3195 | 26.612 | 28.606 | 628.4 |

All three experimental trials rendered valid replies with 0 timeouts. A separate [fresh installed-production control](../.verification/stage6a/production-performance-v1/results.json) used the same three source files, same 15 m width text, same disposable browser workflow and inherited two-thread OMP/MKL limits, with the original production API and complete overlay/correction payload. Research C explicitly uses two Torch / one OpenCV thread; installed OpenCV threading remains unchanged. The research worker also computes both B/C branches. Payload sizes, scale interpretation, pipeline work and OpenCV settings differ, so these are **observational timings, not an isolated or guaranteed speedup**.

| Same-source installed production control | HTTP request s | Automated import-to-preview s | Timeout |
|---|---:|---:|---:|
| colorful/14935 | 44.048 | 49.814 | False |
| high_quality/4550 | 47.188 | 51.908 | False |
| high_quality_architectural/3195 | 59.400 | 65.130 | False |

Production control timeouts: 0/3; valid replies: 3/3. Passive sampling observed up to **505.5 MiB** for Python children of the disposable production service. This excludes Node/browser/whole-system memory; sampling cadence may miss a short-lived child. The unchanged installed application also passed actual native offline acceptance; packaged production inference took **55.669 seconds** on a separate rendered acceptance fixture with ordinary four-thread settings. Repeated payload-equivalent trials and controlled simultaneous load are required before deployment.

Canonical, development build-tree, portable and installed runtime identities, 338 payload files per runtime and three executable hashes match the pre-stage state. Native tests exercised real packaged offline inference, correction synchronization, undo/redo, invalid recovery, save/reopen, exact original-image bytes, correction history, material settings, migration/export and backup recovery under a disposable data override. Existing user project directories were never opened or changed.

## 9. Verification and reproducibility

- Python Stage5A–5G, visibility and Stage6A regression suite: **187 passed**, including 32 Stage6A cases. Tests cover source-edge coverage, large/aspect-ratio plans, rotated/seam remapping, thin/thick walls, multiroom corners, intersections, no gap/parallel merge, protected IDs/properties/handedness, deterministic union, declared scale and native oracle frame.
- Additional existing geometry, normalization, multi-storey, annotation, quality, real-evaluation, image-pipeline, model-selection and split compatibility tests: **101 passed**. Combined Python total: **288 passed**. See the fixture exception below.
- Existing frontend suite: **613 passed**; TypeScript check and lint passed. Frontend output includes the existing Vite native-config CommonJS/ESM warning. Existing backend suite: **22 passed**, one existing Starlette/httpx deprecation warning.
- Existing frontend basic + strict validators exercised on **304 A/B/C/D outputs**; six additional opt-in numeric contract checks passed. C 76/76 strict acceptance is distinguished from architectural completeness.
- Offline inspector automation: 76 drawings, six panels, cohort/style filters, error ordering, A/experimental 3D views, orbit, no page errors or remote requests.
- Native installed Tauri/WebView2 acceptance and four runtime integrity checks passed.
- One fresh validation replay reproduced **bit-identical float32 tile probabilities, segmentation PNG and C walls/rooms/openings** with the same selected checkpoint. This is a repeated example, not a claim of multiple full independent benchmark replications.

**Test scope exception:** the optional additional compatibility batch included `test_cv_pipeline.py`, whose module-scoped `trained` fixture calls `baseline.model.train` once: a scikit-learn HistGradientBoostingClassifier fitted to six synthetic sheets (1,500 sampled pixels per class, no augmentation copies). It completed before the attempted interruption. Its temporary `m.joblib` stays under `.verification/stage6a/pytest-compatibility-v1`; it was not evaluated as a Stage6A candidate, used on held-out drawings, copied into any runtime or selected for inference. This fixture should have been excluded from a blanket no-training test run. **No neural-network training occurred.** Research training-run counts exclude this explicitly disclosed classical test fixture; future no-training checks should omit its two fixture-dependent tests. The original 187-test stage suite has no such fit.

PowerShell examples (repository root; use the already validated local research environment):

```powershell
$env:PYTHONPATH='ai'
$env:PYTHONDONTWRITEBYTECODE='1'
& .verification/stage5e/env/Scripts/python.exe -m pytest ai/tests/test_stage5a.py ai/tests/test_stage5b.py ai/tests/test_stage5c.py ai/tests/test_stage5d.py ai/tests/test_stage5e.py ai/tests/test_stage5f.py ai/tests/test_stage5g.py ai/tests/test_stage5g_visibility.py ai/tests/test_stage6a.py -q --disable-warnings
# Research workers reject existing output folders; use a fresh stage6a-scoped directory.
& .verification/stage5e/env/Scripts/python.exe ai/tools/stage6a_worker.py --split validation --index 0 --coverage tiles1024 --output .verification/stage6a/replay-review-01
& .verification/stage5e/env/Scripts/python.exe tools/stage6a_verify.py
```

The final verifier is read-only and checks frozen source, source/evidence hashes, retained split reservations, prior sealed Stage5G evidence, source ZIP checkpoints and production inputs. Source ZIPs were taken before significant work and after completion; no unrelated dirty workspace changes were staged or reset. Research files reside in new Stage6A modules/tools and `.verification/stage6a`; no production entry point imports them.

## 10. Limitations and recommended Stage 6B

Full-source observation is fixed within the verified resource envelope; reliable structural understanding is still incomplete. C preserves more fragments, exact collinear normalization rarely applies, crossings/real gaps remain unresolved, wall thickness varies, window false positives remain high, and strict D conflicts expose unsupported polygon/semantic overlap representations. Room segmentation gains do not prove wall-bounded closed rooms. Rotation tests verify transforms/coverage, not model rotation robustness. Alpha/transparent images, EXIF-oriented photographs, beyond-budget drawings, verified floor assignments/physical scale and commercial/regional generalization need separate validation before any integration.

Recommended next sequence, subject to new approval:

1. **Stage6B structural evidence and junction diagnostics:** preserve full coverage, isolate photometry versus tiling versus extraction changes on validation data, and add permissioned full-frame wall/junction/room-closure references. Investigate evidence-backed endpoint/line-width recovery without guessed gap closure; compare on a new untouched evaluation cohort.
2. **Shared geometry contract:** reconcile basic, correction and reconstruction validators for bounded numerical precision and annotated overlaps/room holes. Protect existing corrections, store proposed changes before application, and require matched frontend/native tests. Do not erase role/material differences to force unions.
3. **Opening association and human review:** validate segment-spanning apertures and ambiguous geometry against known source support; keep unsupported proposals for explicit review. Measure user effort in actual tasks before claiming a reduction. Do not relax hard rules using these test drawings.
4. **Equivalent runtime trial before integration:** repeated paired production/C trials on identical inputs, thread counts and complete correction-store payloads, including native startup and controlled load. Keep research-only data/weights out of commercial builds.

**Stop point:** Stage6A diagnosis, isolated implementation and evaluation are complete. No Stage6B work, retraining, model promotion or production integration has begun. Await review and new authorization.
