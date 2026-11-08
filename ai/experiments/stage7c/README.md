# Stage 7C room identities — isolated research

This experiment does not modify the selected checkpoint, production inference, project schema, packaged application or saved user projects. It has no training entry point. CubiCasa-derived examples remain **noncommercial research only, CC BY-NC-SA 4.0**.

`room-instances.schema.json` separates ArchitecturalRoom, ArchitecturalSpace, RoomCandidate and FloorSurface. Rooms are proposed instances until explicitly confirmed. A surface owns polygon geometry with holes and references one semantic entity. Render triangles have no room identity. Original scene candidates, model provenance, source image hash, frame, evidence and correction history remain available.

The document contains an unchanged copy of the baseline structural house for rendering walls/openings. Its legacy `rooms` array is baseline evidence, **not the Stage 7C semantic-room collection**. Do not import the document as a production HouseModel, flatten floor meshes into `rooms`, or write it to a production project repository. This design requires a future separately approved integration.

Development compares identity consolidation, two wall-support filters and subtraction of existing wall bands. No wall is inserted to obtain a desired room count. No new physical-area threshold is introduced. New segmentation regions without a surviving baseline room stay review candidates. This is intentionally conservative and still inherits baseline small-space loss; it is not proof that small rooms are fully recovered. Unknown segmentation holes are preserved geometrically, not certified as architectural voids.

## Review prototype

From the repository root, using the existing development environment:

```powershell
node tools/stage7c-build-viewer.mjs
backend/.venv/Scripts/python.exe ai/tools/stage7c_viewer.py --cohort development --index 3 --session my-review-1
```

Open the `url` in `.verification/stage7c/reviews/my-review-1/session.json`. Use a new session name each time. The server binds to an ephemeral loopback port and requires a session token; it exposes no project or inference endpoints. Stop it with Ctrl+C. No internet connection is needed.

Select a region on the plan or from the list. Confirm, reject, split with two drawn points, merge multiple selected regions, or reclassify an open space. Split/merge changes semantic regions only and never manufactures physical walls. Undo/redo is transactional. Save and reopen write/read explicit numbered snapshots under the research session directory. Original drawings and production projects are untouched. The existing Stage 3 correction audit is reused; its bounding boxes are explicitly marked as envelopes. Full holes/multipart geometry remains authoritative in the research document. These snapshots are **not approved training examples**.

The viewer reuses existing `planPolygonGeometry`, wall-piece and opening-fill helpers. It draws one label per semantic entity and leaves false candidates visible for review. It does not implement the production roof, slab, multi-storey editing, or complete-house approval workflow. The shared camera uses one source frame for production and full-coverage comparisons. Native verification uses test-only route fulfillment inside the existing WebView2 origin; it does not relax native navigation restrictions or add a production feature.

## Evaluation and reproduction

`ai/tools/stage7c_prepare.py` checkpoints prior files and reserves 18 new metadata-selected official test images after excluding known prior families. Six previous official validation examples are used for development; the previous 24 final images are regression-only. Three reserved final drawings have invalid native room polygons and are retained but excluded consistently from all room scores; no replacement examples are selected. Unknown duplicate families remain a limitation.

The completed preparation/freeze tools refuse overwrite. `frozen.json` preserves the algorithm/gates and records two infrastructure amendments: a runner syntax correction before fresh inference, and explicit handling of invalid references after the first validation failure. Neither changed thresholds or room algorithms. `stage7c_continue.py` resumes bounded comparison workers; completed evidence is never replaced. Do not use final scores to tune a new version.

Useful read-only replay/test commands:

```powershell
backend/.venv/Scripts/python.exe -m pytest ai/tests/test_stage7c.py ai/tests/test_stage7c_review.py -q --basetemp=.verification/stage7c/new-review-test-temp
backend/.venv/Scripts/python.exe ai/tools/stage7c_report.py
backend/.venv/Scripts/python.exe ai/tools/stage7c_diagnostics.py
backend/.venv/Scripts/python.exe ai/tools/stage7c_visualize.py
node tools/stage7c-mesh-audit.mjs
node tools/stage7c-review-smoke.mjs --session=another-browser-test
```

Room precision/recall use native grouped Space annotations at polygon IoU 0.5, including outdoor spaces. Merge/split overlap definitions are inherited unchanged from Stage 7B. Wall/opening geometry remains byte-equivalent to full coverage. Room adjacency accuracy, physical dimensions, complete-house accuracy and human time savings are unavailable and must not be invented.

Read `docs/AI_STAGE7C_ROOM_INSTANCE_REPORT.md` and `docs/benchmarks/stage7c-v1/per-drawing.csv` before interpreting improvements. No deployment or further model training is authorized by these tools.
