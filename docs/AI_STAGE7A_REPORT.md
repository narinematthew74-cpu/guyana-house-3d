# Stage 7A — Architectural symbol library and room-discovery diagnostics

Date: 2026-10-27. Stage 7A implementation and isolated evaluation are complete. **No training, checkpoint replacement, production processing change or deployment was performed.** The generalized roadmap was not recreated.

The implementation establishes traceable room-loss diagnostics, a 209-entry architectural vocabulary, a validated semantic view of the existing CubiCasa annotations, and a frozen evaluation on 12 previously unused official test drawings. The new room-discovery candidate failed the real-drawing accuracy comparison and is **not recommended for deployment**. Preserved Stage 6A full coverage improved aggregate room scores on this small cohort, but regressed on some drawings and remains experimental.

## 1. Implemented components

- `ai/ghai/realworld/stage7a_rooms.py`: bounded probability-field validation, connected-region diagnostics, structural-evidence separation, stable room-evidence identifiers, polygon/hole retention, explicit review reasons, and disposable HouseModel projection. No serving or desktop entry point imports this module.
- `ai/ghai/realworld/stage7a_evaluation.py`: source-coordinate room projection, grouped native Space matching, hole-aware boundary diagnostics and visual comparisons. Reference data is used only for scoring.
- `ai/ghai/realworld/stage7a_symbols.py`: taxonomy definitions and conservative CubiCasa mappings.
- `ai/tools/stage7a_prepare.py`, `stage7a_run.py`, `stage7a_case.py`: metadata-only reservation, pre-evaluation code/protocol hashes, sequential bounded workers and versioned case artifacts. Existing coverage, inference, conversion and reconstruction evaluators are reused.
- `ai/tools/stage7a_map_annotations.py`: streamed, separate annotation view with exact geometry/attribute preservation and round-trip verification.
- `ai/tools/stage7a_report.py`: aggregate and per-case diagnostics, source-coverage measurements, retained-evidence analysis and an offline inspection index.
- `ai/tests/test_stage7a.py` and `test_stage7a_trace.py`: 18 new non-training tests.

The existing `ai/taxonomy/labels.v1.json`, production extractor, project schemas and desktop UI are unchanged. The experimental projection deep-copies its input, preserves original rooms separately, and leaves walls, openings, scale and source properties unchanged. It requires an explicit disposable benchmark operation and refuses registered upper floors. It is not a correction merge or a project-save action.

## 2. Why multiple rooms can become one

The actual production path is image preparation/rectification/deskew/content selection → five-class U-Net probabilities → `nn/extract.py` → `SheetAnnotation` → `normalize.py` → `to_house.py` → existing HouseModel renderer.

| Stage | Mechanism and observed evidence | Diagnostic implemented |
|---|---|---|
| Preprocessing | Largest-region/content selection can exclude another building region or another floor shown on the sheet. Four of the 12 test drawings had reference room pixels outside the production inference view. | Exact source/prepared transforms, back-projected coverage, missing reference room pixels, full-image coverage comparison. |
| Segmentation | The network predicts a generic room class, not individual room identities. Weak or missing partitions connect spaces; furniture and annotations can introduce false boundaries and holes. | Raw room-pixel/component counts and source-aligned masks. No desired-room-count input or label-driven invented partition. |
| Extraction | Room morphology uses a 3×3 opening, then a minimum component area of `max(50, 8 × wall_thickness²)` pixels. Contour simplification and invalid contours can lose regions. The existing external-contour extraction does not retain holes. Production gray-assisted closure differs from Stage 6A extraction with `gray=None`. | Raw, opened, area-eligible and separated counts; candidate geometry, holes, rejection reasons and legacy-area warnings. |
| Normalization/validation | Normalization preserves supplied room objects; it does not discover missing rooms. Geometric validity does not prove correct room identity. | Extracted versus normalized versus reconstructed counts, invalid reference/prediction handling, existing geometry validator output. |
| Reconstruction | `to_house.py` skips degenerate room polygons and polygons below 0.5 m² at the supplied scale. An incorrect or illustrative scale can therefore remove rooms. | Per-object pixel areas, scale status and IDs below the physical-area threshold. Nine production and 18 full-coverage extracted regions were below that threshold across this cohort; these counts do not establish that every region was a real room. |
| 3D view | The viewer renders the supplied room array. It cannot recover discarded predictions. | Actual HouseModel room counts and projected geometry are scored, not just neural masks. Existing renderer/correction persistence was tested natively. |

A deterministic test demonstrates **three room annotations → three normalized rooms → one reconstructed room** solely because two polygons fall below 0.5 m² at 0.02 m/pixel. The same annotations retain all three at 0.05 m/pixel. This isolates a scale-sensitive mechanism; it does not justify changing scale to obtain a preferred room count.

None of the 12 fresh real drawings produced exactly one production room. Thus the specific user-observed drawing was not reproduced, and this report does not assign it a definitive cause. The tests establish several plausible, separately observable mechanisms rather than a plan-specific patch.

## 3. Isolated discovery behavior

The candidate uses only existing five-class probabilities. It applies a small structural-evidence barrier from predicted walls, doors and windows, retains room components of at least 16 source pixels for review, and records areas below the legacy extraction threshold. It does not create physical walls, use ground truth to split regions, interpret source ink as a wall, infer room names, or force a requested number of rooms.

The research projection retains positive-area, valid, hole-free candidates without the production 0.5 m² cutoff. That is an ablation under uncertain scale, not a proposed production minimum. Holed or invalid regions remain in structured review evidence and are withheld from HouseModel projection. A raw mean room softmax is labeled uncalibrated; confidence remains null. Original images and inference probabilities are not edited.

This bundles boundary separation, a lower review-area floor and a different projection rule. Its score must not be attributed to one component alone. The original model remains the same in every variant. The fixed source-pixel kernel is resolution-sensitive; synthetic scale tests are limited, not evidence of universal invariance.

## 4. Symbol catalog and annotation mapping

See [Architectural symbol catalog](ARCHITECTURAL_SYMBOL_CATALOG.md), [machine-readable taxonomy](../ai/taxonomy/architectural-symbols.stage7a.v1.json), and [CubiCasa source mapping](../ai/taxonomy/cubicasa-stage7a-mapping.v1.json).

There are **209 entries in 14 families**, including an unknown entry: walls, doors, apertures/openings, windows, stairs/vertical circulation, columns, roofs, rooms, open areas, fixtures, furniture, annotations, site elements and other structure. Entries document geometric forms, drawing conventions, common confusions, review status and recognition limitations. Regional vocabulary includes verandas, undercrofts, exterior stairs and louver windows without claiming trained regional recognition. Explicit relationships separate apertures from leaves, boundaries from use labels, and measured dimensions from unparsed text.

The inventory contains **236 native source group labels**. Of these, 154 map to a taxonomy category; 82 remain unknown, including decorative/UI/container groups and unverified placeholders. These are group labels, not 236 independently recognized object classes. All **311,211 converted polygon parts in 4,976 examples** receive a conservative taxonomy ID, often coarse or unspecified. This does not imply full subtype recognition.

The separate `.verification/stage7a/mapped-annotations.jsonl` retains native geometry, holes, multipart group identity, original class, source labels, attributes, image/annotation hashes, original partition and license. A streamed round trip checks every object and preserves the source conversion checksum:

`efd80fe76b2dd39f7089595a8e27f06c92e0b1e1757f5268753d853cee8a9b1a`

Native Door and Window polygons map to aperture categories, not invented swing leaves. Outdoor Veranda/Balcony/Porch labels remain outdoor. OpenToBelow is a void. PlaceFor/SpaceFor fixture placeholders remain unknown. Original labels and unparsed tokens remain available for later review. Existing rejected/supplementary examples were not silently added or repaired.

The dataset remains **CC BY-NC-SA 4.0, noncommercial research only**. No dataset was downloaded. The new view is not registered for training; every record explicitly disallows training. No commercial rights are inferred. Original dataset files and official partitions remain unchanged.

## 5. Independent benchmark protocol

Twelve official test drawings were reserved by metadata hash before the first result: four each from `colorful`, `high_quality`, and `high_quality_architectural`. Selection excluded sources present in archived Stage 5B–6C results, prior pools/reservations, the reserved 64 drawings, and known duplicate families. All selected class references were eligible. The initial reservation and frozen implementation hashes are under `.verification/stage7a/`.

This is previously unevaluated data **within the same CubiCasa source**, not an independently acquired external dataset. The inherited duplicate audit cannot exclude every unknown near duplicate. No permissioned new Guyanese/Caribbean or photographed-plan corpus was available. Some sheets contain multiple floor views; they are scored in source-sheet coordinates, not claimed as correctly registered multi-storey buildings.

All variants used the selected production checkpoint, SHA-256:

`c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`

- **A:** unchanged production preprocessing, extraction and reconstruction.
- **B:** preserved Stage 6A full coverage, 1024-pixel tiles with 256-pixel overlap and sine blending, plus its existing experimental reconstruction.
- **C:** B with the isolated room-discovery/projection candidate.

No thresholds were adjusted after seeing these test results. No result selector chooses among the variants. B changes more than coverage alone, so its gains cannot be attributed solely to cropping prevention.

Room instances use native grouped Space polygons, including outdoors, with one-to-one polygon IoU ≥ 0.5. Reference holes are preserved for instance/boundary scoring. Occupancy scores reuse the prior ≤1024-pixel evaluator for historical comparability; that legacy rasterizer does not subtract native holes. These two metrics have different reference semantics. Physical scale is the existing illustrative 15 m full-image span, not verified dimensions. Footprint accuracy, genuine room closure, complete-house correctness and regional generalization remain unmeasured.

## 6. Actual results

All 12 reserved examples completed, with 143 native Space instances in total.

| Metric | A: production | B: preserved coverage | C: room candidate |
|---|---:|---:|---:|
| Predicted rooms | 156 | 102 | 141 |
| Matched Space instances | 41 | 50 | 18 |
| Instance precision | 0.263 | 0.490 | 0.128 |
| Instance recall | 0.287 | 0.350 | 0.126 |
| Instance F1 | 0.274 | 0.408 | 0.127 |
| Mean reconstructed room occupancy IoU | 0.614 | 0.748 | 0.074 |
| Mean reconstructed wall occupancy IoU | 0.395 | 0.587 | 0.587 |
| Mean room-boundary distance, ≤1024px reference | 24.60 px | 12.27 px | 82.83 px |
| Cases passing geometric validity | 12/12 | 12/12 | 12/12 |

F1/precision/recall are pooled instance scores; occupancy and boundary values are per-drawing means. All outputs can be geometrically valid while architecturally inaccurate. Equal B/C wall scores are expected: C leaves B's walls and openings unchanged, verified by exact comparisons.

The candidate retained 69 holed regions and withheld 79 regions in total, including invalid polygons. **78.7% of valid candidate area was withheld** from HouseModel projection. Before representability withholding, the valid polygon-with-holes evidence matched 43 spaces (F1 0.258); the projected candidate matched only 18. That diagnostic is not a deployable HouseModel score. Even before withholding, it underperformed B, so adding hole support alone would not establish a successful discovery method. Smaller review regions also admitted non-room artifacts.

Full coverage observed every source pixel in 12/12 cases. Production's mean source coverage was 73.8%; cropped whitespace alone is not a recognition error, but four cases lost reference room pixels. On `colorful/11399`, production excluded much of a second floor view; B improved F1 from 0.357 to 0.625. On the handwritten/dimension-heavy `high_quality_architectural/239`, production F1 was 0.800 while B and C were 0.000: the experimental path merged spaces and admitted exterior annotation regions. Both examples were visually inspected.

| Native style, four drawings each | A mean room F1 | B mean room F1 | C mean room F1 |
|---|---:|---:|---:|
| colorful | 0.448 | 0.605 | 0.202 |
| high_quality | 0.257 | 0.354 | 0.177 |
| high_quality_architectural | 0.278 | 0.214 | 0.063 |

The offline [inspection index](../.verification/stage7a/index.html) contains every original, native reference, A/B/C projection, and retained candidate evidence. Orange evidence is withheld, not deleted. Each case links its actual HouseModels, object-level matches/misses, warnings and performance JSON. Licensed images remain in local research evidence, outside distributables.

## 7. Runtime and compatibility

Sequential CPU workers used two PyTorch threads, a four-minute per-case deadline, 12-million-pixel/196-tile bounds, a 3 GiB worker RSS guard and a minimum 768 MiB available-memory guard. No timed-out or partial case was hidden.

- Mean unchanged production inference pipeline: **17.65 s**.
- Mean full-coverage inference/resampling: **3.72 s**, excluding its model load and reconstruction.
- Mean room discovery plus disposable projection: **1.04 s**.
- Mean complete A/B/C case including diagnostics: **32.14 s**.
- Maximum observed process peak RSS: **676,134,912 bytes**, approximately **645 MiB**.
- Timeouts: **0/12**.

These timings measure different scopes and do not prove that B is a faster desktop import. Some regression tests ran concurrently; measurements are not exclusive-machine throughput or a sustained-load study. The separate native packaged-app smoke measured one production inference at **52.934 s**; its fixture, runtime and UI timing scope differ from the research cohort.

No frontend, backend, Rust, packaged interpreter or production model files were changed. Research modules remain excluded by existing packaging rules. The normal Windows application continues to use the selected checkpoint and existing preprocessing. No new public build was created.

## 8. Tests and integrity

- **215 Python tests passed** across the new candidate and existing coverage, reconstruction, annotation, normalization, geometry, taxonomy, public-dataset, multi-storey and Stage 6C compatibility tests. Five additional trace/coordinate tests passed: **220 distinct selected Python tests** in total. No fitting/training test was invoked.
- **627 frontend tests passed** across 41 files; TypeScript checking passed. Existing Vite configuration warning remains informational.
- **22 backend tests passed**; existing Starlette/httpx deprecation warning remains.
- **Native Windows/Tauri/WebView2 acceptance passed** with external browser traffic blocked: packaged local inference, review, 3D application, material edits, correction reclassification, undo/redo, invalid-geometry recovery, pointer-added wall, exact original-image export, pending-edit close, reopen, history/scale persistence and backup recovery. The test used its own data profile, not user projects. No uncaught page errors occurred.
- Existing verification confirmed **172 protected prior files, 1,165 prior evidence files, four runtime payload identities and three release/portable/installed executable hashes**. Stage 7A additionally checks its pre-change protected inventory and production taxonomy. Installed/portable compatibility here is verified by identity; the current native behavioral rerun used the build-tree release executable, not three separate launches.
- All 4,976 mapped annotation records were round-trip verified without changing source geometry, attributes or partitions.

Intermediate failures are retained: the first Python regression process failed during shared Windows temporary-directory cleanup; rerunning with a dedicated Stage 7A `--basetemp` passed. The first scale-diagnostic fixture lacked the wall required by the converter; adding that explicit fixture wall made the test pass. These were test-harness/fixture issues, not production fixes.

One raw case field, `preprocessingTrace.visibleSourceFraction`, was mislabeled during capture: it measures the prepared frame. The report generator independently back-projects visibility through the saved matrix; **`summary.json` → `cases[].sourceCoverageFraction` is the authoritative source-frame measurement**. The raw frozen artifacts remain unchanged, with this limitation recorded rather than silently rewritten.

## 9. Reproduction, evidence and remaining work

Use the existing `backend/.venv/Scripts/python.exe`; no system dependency changes are needed. Evidence resides in `.verification/stage7a/`: `initial.json`, `reservation.json`, `protocol.json`, `frozen.json`, per-case outputs, `summary.json`, mapping validation, test logs, native acceptance and final integrity receipt. The pre-change source archive is referenced by `initial.json`; prior-stage work and unrelated working-tree changes were preserved.

The final integrity receipt is `completion-v2.json`. It excludes the finish command's still-open stdout log from content hashing; the first receipt is retained for audit. Source and experiment evidence are otherwise checked against their recorded hashes.

The reservation and freeze tools refuse overwrites. `stage7a_run.py` skips completed cases and refuses partial-output replacement. `stage7a_report.py` regenerates summaries/visuals from existing outputs without inference. To conduct a new algorithm experiment, use a new version/workspace and development data; do not retune on these 12 now-observed test drawings. Existing official test partitions remain in force, and this stage creates no training loader or dataset admission.

Recommended next development is an isolated spatial evidence representation that can preserve holes, multipart spaces, ambiguous transitions and floor/view identity before any HouseModel conversion. Follow that with validation-only tests of structural boundary support and measured-scale handling. Stronger wall/room evidence and nuisance-symbol separation are needed; generic connected components are not room semantics. Preserve uncertain candidates for review and measure human correction effort before claiming a benefit. No user-effort study was run here.

Do not promote C. Do not promote B based on this small aggregate gain: its architectural-style regressions and absent external/regional validation remain material. Any training, production processing change or deployment requires a separately reviewed stage.
