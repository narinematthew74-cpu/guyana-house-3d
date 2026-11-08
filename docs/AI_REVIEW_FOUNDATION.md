# Human feedback foundation

The actual AI importer now supplies immutable per-sheet annotation detections to an SVG review canvas. Human feedback is stored separately from HouseModel, inference and model weights. This milestone adds annotation review; house geometry continues through the existing validated house editor.

## Integration points inspected

| Concern | Existing implementation |
| --- | --- |
| AI import | `frontend/src/app/api/ai-plan/route.ts`, `ai/ghai/cli_public.py:cmd_plan_to_house` and `_plan_to_house_floors` |
| Detection objects | `ai/ghai/schemas.py:AnnotationObject`, `SheetAnnotation`; `ai/ghai/nn/extract.py` |
| NormalizedPlan | `ai/ghai/schemas.py:NormalizedPlan`, `ai/ghai/normalize.py:normalize` |
| Canonical house conversion | `ai/ghai/to_house.py:to_house`, `to_house_levels`; `frontend/src/lib/houseModel.ts` |
| Review preview | `frontend/src/components/AiPlanImport.tsx`, `frontend/src/lib/aiPlan.ts` |
| Drawing package/views | `drawingPackage.ts`, `ProjectWorkspace.tsx`, `shell/NewProjectPage.tsx`, existing HouseViewer |
| Persistence | `ProjectModel`, `projectDocument.ts`, `LocalProjectRepository` and its versioned project envelope |
| Model runs/evaluation | `ai/ghai/nn/runs.py`, `evaluate.py`, `realeval.py`; production checkpoint remains untouched |
| Tests | Frontend Vitest suites including canonical-plan fixtures; backend/contract pytest; AI pytest |

## Architecture

`ReviewStore` has its own `schemaVersion: 1` inside the project. It retains original detection objects and append-only human examples. Originals always come from the canonical stored sheet, never from a caller-modified sheet. Loading a project verifies original class, confidence, attributes, geometry and source provenance against that sheet.

Identity includes document ID, source SHA-256, model version and pipeline version. Replaced sources and new model/pipeline versions keep separate histories. New imports appear first in the preview; historical sheets remain available for provenance. Manual objects have human IDs, `humanCreated: true`, and null AI predictions/confidence. Retries use request IDs; collisions are rejected. Active-learning candidates resolve the latest correction while preserving earlier history.

The source canvas uses **prepared-sheet pixels**, matching the pipeline's annotation geometry after page rectification/deskew and crop/resize reversal. The importer saves the prepared raster before deleting its temporary working directory. The browser stores this raster separately in IndexedDB, keyed by source/model/pipeline/dimensions, and stores its reference in each example. Image bytes are excluded from canonical project JSON. No Three.js objects enter the feedback store.

Review actions support selection/highlighting, original-prediction inspection, acceptance, class/subtype/attribute/geometry correction, false-positive marking, uncertainty and missed objects. Manual objects can be rectangle-drawn or entered as polygon/polyline/point JSON. Polygon validation reuses the existing planar geometry validator, including self-intersection detection.

Every example defaults to pending validation. JSON exports are explicitly dataset candidates. No operation trains, changes a checkpoint, validates an example automatically, promotes a model or rewrites the segmentation architecture.

Symbol libraries have independently versioned records and six extensible packs. All packs initially have no symbols; regional conventions are not invented. Guyana entries require verified source provenance and verified visual examples. Symbol links retain the exact version used by a correction.

## Files changed for this milestone

New files:

- `frontend/src/lib/aiReview.ts`
- `frontend/src/lib/reviewAssets.ts`
- `frontend/src/lib/symbolLibrary.ts`
- `frontend/src/components/AiDetectionReview.tsx`
- `frontend/src/components/AiDetectionReview.module.css`
- `frontend/src/components/SymbolLibraryEditor.tsx`
- `frontend/src/lib/__tests__/aiReview.test.ts`
- `frontend/src/lib/__tests__/fixtures/ai/real-detections.json`
- `tools/review-browser.mjs`
- This document.

Modified files:

- `ai/ghai/nn/infer.py`
- `ai/ghai/cli_public.py`
- `frontend/src/app/api/ai-plan/route.ts`
- `frontend/src/lib/aiPlan.ts`
- `frontend/src/lib/projectModel.ts`
- `frontend/src/components/AiPlanImport.tsx`
- `frontend/src/components/ProjectWorkspace.tsx`
- `frontend/src/components/shell/NewProjectPage.tsx`
- `.gitignore` (local verification artifacts).

Existing uncommitted work in these and other files was preserved. No commit was made.

## Verification

Added 43 frontend tests covering native importer detections, both window/wall correction directions, door/room subtypes, all example polarities, missed door/window/stair/balcony, immutable originals, source provenance, model/pipeline/floor isolation, invalid geometry, retry collisions, symbol versions, active learning, export and persistence through the actual repository with a canonical two-storey project fixture. Repeat inference is also tested with changed predictions while preserving original evidence and feedback.

The real browser run uploads `ai/datasets/real-eval/images/RP-001.png` to the actual `/api/ai-plan` route. It does not mock inference. The pipeline returns 38 detections. Browser assertions cover selecting a real window, correcting it to wall, confidence and coverage toggles, a pointer-drawn missed stair, downloaded JSON, real project autosave/reload and successful decoding of the restored source drawing.

Production `model.pt` SHA-256 before and after the browser run:

`c4029d84a0471ee3ed96ebe040a8f3bfb0077418673cba9be8eef62688e0b1cc`

Browser evidence: `.verification/browser-review.json`, `actual-ai-review.png`, `browser-feedback.json`, `real-ai-reply.json`. Local artifacts are ignored by Git.

Independent reviewers:

| Reviewer | Final result |
| --- | --- |
| Architecture | PASS after preserving original snapshots on repeat inference |
| AI/data | PASS after integrity fixes |
| UI/UX | PASS after source-image persistence and accessible-label fixes |
| Tests | PASS; real pipeline/repository coverage verified |
| Regression | PASS: independent backend/schema execution and inspection of final root frontend/AI/browser outputs |

Agent tasks: `architecture_snapshot_review`, `data_review`, `ui_review`, `test_review`, `regression_review`. The first architecture agent (`architecture_review`) could not complete its file reads because its tool approval waited indefinitely; it was interrupted and replaced. The replacement independently inspected exact current file excerpts supplied by root and identified the repeat-inference defect before passing the fix. The regression agent's escalated AI retry similarly waited and was aborted; root ran the full AI suite successfully and supplied its actual outputs for review. These replaced/aborted attempts are not represented as successful independent executions.

Defects found and fixed:

- Explicit null geometry silently fell back to the original shape.
- Review mutations trusted caller-provided original detections.
- Reload validation omitted original AI attributes and several source provenance fields.
- Source imagery disappeared after project reload.
- Exact accessible selection of Class/Subtype controls failed in the real browser.
- Manual-addition retries were rejected instead of deduplicated.
- New source imports could appear after historical sheets in the preview.
- Repeat inference could replace original predictions underlying existing feedback; identity collisions now preserve the original sheet and history.
- Review document IDs could diverge from canonical NormalizedPlan sheet IDs; the route now preserves annotation IDs, and multi-floor review annotations use the final canonical sheet assignments.
- Self-crossing polygons with nonzero signed area could pass geometry validation.
- Guyana symbol entries could claim verification without verified visual examples.
- Native JSON fixture typing initially failed typecheck; the JSON boundary now undergoes runtime validation.

Commands executed (from the indicated directory):

```powershell
# frontend
npm.cmd install --no-save --package-lock=false @playwright/test
npm.cmd exec playwright install chromium
npm.cmd run dev -- --port 3100
npm.cmd test -- src/lib/__tests__/aiReview.test.ts
npm.cmd ci --ignore-scripts --no-audit --no-fund
npm.cmd test
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build

# repository root (browser while dev server was running)
node tools/review-browser.mjs
codex --yolo

# backend
.venv/Scripts/python.exe -m app.schema
.venv/Scripts/python.exe -m pytest -q

# ai
../backend/.venv/Scripts/python.exe -m pytest -q
../backend/.venv/Scripts/python.exe -m pytest -q -rs tests/test_dimensions_ocr_graph.py

# repository root
git diff --check
```

The temporary browser package was installed without manifest/lockfile changes. Locked dependencies were restored before final frontend checks. `codex --yolo` launched successfully in this repository and was then closed without assigning it work.

Final full-suite counts: frontend **507 passed in 30 files**, including existing viewer/geometry/persistence/contract tests; backend **22 passed**; AI **243 passed, 1 skipped**. The only AI skip is optional Tesseract OCR (`test_dimensions_ocr_graph.py:117`), confirmed separately with `-rs`. Total: **772 passed, 1 skipped**. Typecheck, lint, production build and contract schema all **PASS**. Build emits the existing warning about dynamic filesystem tracing at `existsSync(python)` in the AI route; backend emits the existing Starlette/httpx deprecation warning. The full check suite was repeated after reviewer signoff.

## Known limitations

- Feedback changes annotations, not HouseModel geometry. The existing house editor remains the validated path for building edits.
- Source rasters live in device-local IndexedDB. Project/feedback JSON exports carry provenance and image references, not bundled images; transferring to another browser requires keeping the original drawing. Storage failures are shown in the review UI.
- General attributes, existing-object geometry editing and symbol record editing use JSON. Manual addition has rectangle drawing; vertex handles, richer forms and visual symbol crop editing are future work.
- Unrecognized areas are unclassified coverage shading, not inferred missing-object predictions. Conflict highlighting uses overlap heuristics. Novelty/context/cross-document flags are supported, but comprehensive recognition of these conditions is not implemented.
- This foundation exports candidate feedback. Dataset asset packaging, independent validation workflows, training and model comparison/promotion remain future work.
- Some source/model/multiple-floor adversarial cases use controlled unit fixtures rather than additional full inference browser sessions.
