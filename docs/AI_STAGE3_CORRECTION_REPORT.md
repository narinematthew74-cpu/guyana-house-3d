# Stage 3 — intelligent floor-plan correction

Implementation and verification: 21–22 October 2026. This extends the existing React/Next.js, Three.js, Tauri and Python architecture. No dependencies were installed, no paid services were added, and no model training or checkpoint replacement was performed.

## 1. Editing capabilities

The existing AI detection review is now a geometric editor over the preserved prepared drawing. It supports selection from the drawing or object list; dragging; numeric position and size; vertex editing, insertion and removal; manually drawn rectangles, wall polylines and room polygons; deletion; reclassification; room names; wall thickness and exterior status; explicit opening-to-wall links; and explicit endpoint snapping within 12 drawing pixels. Existing acceptance, uncertainty, symbol-version links, advanced attributes and feedback export remain available.

Corrections are structured source-pixel geometry and attributes. Original predictions are immutable. Undo/redo changes the active correction cursor and retains all events, including abandoned redo branches. A wall edit and movement of its known attached openings form one undo group. Corrections are saved separately from the last valid house, so an invalid draft does not damage working 3D geometry.

Practical workflow:

1. Import an image with AI and provide its scale as before.
2. Select detections in the import review or the project's **Floor-plan corrections, AI feedback and training examples** panel.
3. Drag, edit or add geometry and save the correction. Use **Exterior wall** and **Supporting wall** when needed.
4. Choose **Preview corrected 3D**, inspect errors/warnings and the roof-hidden preview, then **Apply 3D update**.
5. For an import draft, also confirm the existing comparison checkbox and apply the imported house. Until then, the current house is retained.
6. Save/reopen normally. Optionally mark geometry reviewed and export the reviewed correction candidate package.

If initial reconstruction fails, the detections and edits remain available. Single-ground-floor recovery can build solely from corrected objects after scale/alignment is supplied and the user explicitly accepts display defaults. Outside walls must be identified by the user. Defaults are disclosed: 2.7 m walls, 0.2 m fallback thickness, and an unverified display-only gable roof at 25 degrees with 0.6 m overhang. These are not architectural predictions.

## 2. Deterministic 2D-to-3D reconstruction

Pipeline: original upload → immutable predictions → active correction history → validated geometry → explicit 3D update. The correction module has no inference, model, network or training dependency.

The existing Python converter now exports its actual prepared-sheet scale, origin, registered floor and source-object-to-house identifiers. Its original geometry conversion remains unchanged. Multi-floor review metadata comes from the registered multi-floor reconstruction. New corrected entities use deterministic source-derived identifiers. Existing entities retain their identifiers; ordering follows the baseline with deterministic placement of new objects.

Only changed, linked entities are rebuilt. Unrelated walls, rooms, floors, stairs, columns, site data, finishes, roof settings and other project properties survive. Existing wall heights, compatible opening heights/sills/swings and manually configured room names are preserved where possible. Accepting or flagging unchanged evidence does not reset independently edited 3D geometry. Reclassification of an unchanged opening preserves its exact wall placement and width.

Before an entity is first rebuilt, a separate snapshot retains its current 3D properties. Undo restores original spatial geometry while retaining compatible independent edits; deletion and reclassification can recover original type-specific properties from that snapshot after save/reload. This avoids resetting heights, names or optional defaults merely because the 2D geometry is restored. Recovery considers the current import's active drawing, retaining earlier source histories without applying them to the new house.

The drawing origin is frozen so moving an outside wall does not unexpectedly recenter the house. Explicit scale/alignment changes reproject linked geometry. Openings are processed after walls and retain known support links; otherwise a unique nearby wall is required. Ambiguous support requires a user selection. Removing a supporting wall blocks reconstruction until its openings are repaired, reassigned or deleted.

Legacy projects without registration require explicit scale, alignment and links to existing 3D entities, or an explicit declaration that an object was not generated. There is no guessed matching of sequential IDs. Repeating recognition for the same drawing/model/pipeline retains the saved correction state and corresponding house; a different source retains older evidence without applying its corrections to the new drawing.

## 3. Geometry validation and confidence

Blocking errors include invalid/out-of-drawing shapes, malformed room rings, duplicate or overlapping collinear walls, implausible wall length/thickness, missing/ambiguous opening support, openings extending beyond their walls, invalid opening dimensions/heights, invalid house geometry and missing floor registration. Project validation additionally checks placement on the site before committing.

Disconnected endpoints, room boundaries distant from walls, room overlap and estimated scale produce explicit review warnings. These checks are geometric heuristics, not structural-engineering approval. Nearby endpoint snapping is an explicit action. Bent or ambiguous wall polygons are retained and rejected for conversion rather than silently straightened; users can supply a centerline.

Available detector scores are displayed as uncalibrated scores. Missing scores remain unavailable. Rule warnings are not converted to probabilities or confidence percentages. Marking an object uncertain remains visible in the review queue and export.

## 4. Persistence and dataset separation

Project review state stores original predictions, model/pipeline versions, source hashes/page/document references, per-sheet source/license/permission information, coordinate frames, stable bindings, baseline house, append-only corrections, active undo/redo cursor, timestamps, review audit and approval status. New edits or provenance/alignment changes invalidate the reviewed flag.

The original uploaded bytes and prepared review image are stored as separate assets in existing browser IndexedDB or desktop image storage. JPEG, PNG and WebP are supported. Persistence strips embedded images from ordinary project JSON while retaining references. The existing desktop write tracking/close flush includes image writes.

An unapplied AI import is persisted as `ProjectModel.aiDraft`, separate from the applied house and its review. Drafts, including edits made when inference produced no house, survive project save/reload. Approved training data is a separate concern: correction exports use `ghx.reviewed-corrections/1`, include original/effective geometry, source metadata, history, inactive events, review status and available images, and explicitly set `trainingUse: false`. A reviewed flag is a local review record, not independent dataset approval or licensing clearance. Existing opt-in feedback contributions retain their consent gate and send only active legacy evidence.

## 5. Verification

- Frontend unit/integration suite: **613 passed across 40 files**. This includes **44 correction-engine tests** covering geometric edits, attachment movement, undo/redo, exact ordering, deterministic identifiers/reconstruction, explicit scale changes, recovery, unsupported geometry, independent 3D properties, unrelated floors, project documents and separate import drafts.
- TypeScript, full ESLint and final production build: **passed**. The final import component was also linted after the recovery footer fix. Logs: `.verification/stage3-typecheck.log`, `stage3-lint.log`, `stage3-final-import-lint.log` and `stage3-desktop-build.log`.
- Python safe evaluation/reconstruction suite: **324 passed, 1 skipped**. The three training-related test modules were explicitly excluded. Exact single/multi-floor registration bindings were added to existing converter tests; the original fixture house output remains unchanged. Log: `.verification/stage3-no-training-tests.log`.
- Native Windows acceptance: **passed all 11 checks** on the staged Tauri/WebView2 app, with external browser network access blocked and isolated test data. This included real packaged CPU inference, authenticated local-service checks, browser-export migration, actual WebGL rendering/material editing, structured correction, pointer drawing, exact undo/redo, blocked invalid geometry, reviewed export, original bytes, native close/reopen flushing, settings and backup restoration. Exactly one inference request served the entire recognition/correction/restart workflow; no uncaught page errors. Evidence: `.verification/stage3-desktop/report.json`, `correction-checks.json` and `.verification/stage3-native-test.log`.
- Browser acceptance: **passed**, using Chromium and the same bundled CPU runtime with external networking blocked. A ResPlan-derived rendering exercised actual recognition, an unapplied draft retained across reload, opening reclassification, 3D preview, pointer drawing, undo/redo, invalid geometry, reviewed export and exact original bytes. A separate generated fixture verified failed-import recovery, explicit exterior-wall requirements, source/license field preservation and reload. The real-derived case used one inference; the generated failure response was explicitly mocked and made no model call. Evidence: `.verification/stage3-browser/report.json` and `.verification/stage3-browser-final-test.log`.
- Final scale-only import acceptance: **passed**, with an explicitly generated/mock recognition fixture and **zero model calls**. It confirmed pending scale/alignment changes reach wall endpoints and opening width at final import even when the correction-event list is empty, then survive save/reload. Evidence: `.verification/stage3-alignment/report.json` and `.verification/stage3-alignment-test.log`.

The final staged frontend build is `lJPN9zKWKdMyMn0EjJC4O`; the existing Tauri shell was reused because no Rust shell changes were required. Both packaged Python imports were verified at the final location: PyTorch `2.14.1+cpu`, OpenCV `5.0.0`. The final import action always validates pending geometric or alignment changes; it does not depend on whether an object-edit event exists.

All four existing `.pt` files and `ai/runs/active-model.json` match the pre-stage SHA-256 snapshot (`.verification/stage3-model-integrity.json`). The staged serving checkpoint also matches selected run `R20261003-124349-commercial_compatible-quick`, SHA-256 `c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`. No training command was run in Stage 3.

Verification exposed two issues that were corrected: simultaneous cold native/browser inference exceeded the existing 180-second limit, so final tests run serially with final-path runtime import verification; and an undo operation restored geometry but reordered its opening in the saved array, fixed with canonical baseline ordering and a regression test.

A further browser attempt using `backend/.venv` failed with `Unknown C++ exception from OpenCV code`. Its log is preserved in `.verification/stage3-browser-dev-runtime-failure.log`. The same image successfully completed recognition using the verified bundled runtime, which is used for final browser acceptance. A preprocessing-only diagnostic also passed. The development-venv OpenCV failure has not been diagnosed; these results do not certify that environment for this input.

The default headless test shell's SwiftShader renderer consumed heavy CPU and stopped progressing after recognition. That test process tree was stopped without touching user application processes. Browser acceptance uses Chromium with the Windows D3D11 graphics backend. A separate fixture assertion initially required a window even though this example produced doors; it now tests either an available linked door or window without inventing a model detection. These test adjustments do not change application predictions or timeouts.

The pre-change source checkpoint is `guyana-house-3d-removed-files/checkpoints/pre-stage3-20261021-202016.zip`. The final source checkpoint is `guyana-house-3d-removed-files/checkpoints/stage3-correction-complete.zip`; its file count and SHA-256 are recorded in `.verification/stage3-checkpoint.json`. Existing uncommitted Stage 1/2 and user work was preserved. Generated runtimes, models, private image stores and verification data are outside these source-only archives.

Reproduction from the repository root (run GUI tests serially):

```powershell
npm --prefix frontend test -- --maxWorkers=2
npm --prefix frontend run typecheck
npm --prefix frontend run lint
node tools/prepare-desktop.mjs
backend/.venv/Scripts/python.exe tools/stage-desktop.py
node tools/desktop-smoke.mjs desktop-runtime/stage3/guyana-house-3d.exe --corrections
node tools/correction-browser-smoke.mjs
node tools/correction-alignment-smoke.mjs
```

The Python verification deliberately excludes training-related tests:

```powershell
$env:PYTHONPATH='ai'
backend/.venv/Scripts/python.exe -m pytest ai/tests --ignore=ai/tests/test_fine_tuning.py --ignore=ai/tests/test_feedback_training.py --ignore=ai/tests/test_cv_pipeline.py -q --tb=short -o tmp_path_retention_policy=all --basetemp=.verification/stage3-python-recheck-unique
```

Choose a fresh `--basetemp` directory for a later rerun. Do not use the full training test commands as part of this no-training stage.

## 6. Remaining limitations

- Real original permissioned Guyanese/Caribbean architectural scans were not available. Native acceptance uses the project's own generated RP-003 drawing; browser acceptance uses a locally rendered CC BY 4.0 ResPlan-derived layout. Neither is presented as an original scanned or Guyanese example, or as a new accuracy benchmark. No new dataset was downloaded; FloorPlanCAD remains quarantined pending license/annotation review.
- Recognition accuracy itself is unchanged. Bad predictions require corrections; Stage 2 coverage gaps remain.
- Room polygons remain explicit geometry. Moving a wall does not automatically infer new room boundaries; users edit vertices, and consistency checks highlight discrepancies. Endpoint warnings do not prove global structural connectivity.
- Curved walls, room holes, stairs, columns, roof information and dimensions are not newly recognized/reconstructed by this correction adapter. Unsupported corrections remain in evidence and block conversion when affected. Existing 3D tools remain available.
- New openings use disclosed type defaults (doors: 2.1 m height; windows: 1.2 m height, 0.9 m sill) unless compatible existing properties can be preserved. Roof geometry and heights still require architectural review.
- Failed-import recovery is limited to one ground-floor drawing with scale. Multi-floor correction works with existing registered floors; new floors are not silently registered. Legacy missing original-image assets cannot be recreated from the prepared image.
- Recovery handles invalid reconstruction after detections are available. Failures before predictions are produced still require resolving inference and reimporting; this stage does not fabricate missing model output.
- Assets remain in the existing image store rather than ordinary project JSON. Use reviewed-correction export to include available originals and prepared images. Losing/deleting the image store can leave old projects without their drawing assets.
- The staged Stage 3 executable/runtime is launched by `Open App.cmd`; previously generated NSIS/portable artifacts retain their old bundled version. No new installer/signing or clean-machine deployment certification is claimed. The existing user's running app and data are not replaced during verification.

## 7. Stage 4 recommendations (training requires approval)

First gather permissioned original Guyanese and Caribbean drawings with scale, building type, capture method and source/license evidence. Have a separate reviewer verify corrected geometry, unresolved uncertainty, openings and source rights before dataset conversion. Preserve original model predictions and the full correction audit.

Version exports and annotation conversion; validate rings, wall/opening links and scale. Deduplicate by drawing/building/source group before splitting. Preserve Stage 2 sealed evaluation data and source-level leakage guards; keep synthetic captures and real originals in separate reports. Evaluate both neural predictions and deterministic extraction/reconstruction independently, including multistorey registration and opening associations.

Use benchmark evidence to select targeted preprocessing, geometry and annotation improvements before proposing training. Propose a reproducible small experiment, compute budget, fixed validation/test sets, regression gates and manual checkpoint selection for user approval. No correction is automatically training data, and no model is automatically promoted.
