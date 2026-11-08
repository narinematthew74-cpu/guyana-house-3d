# Stage 7B isolated room topology

This directory contains a research schema and offline inspector assets. It adds no production entry point, model classes, neural training, project migration or release build.

The typed implementation is `ai/ghai/realworld/stage7b_scene.py`; `scene.schema.json` is its generated JSON Schema. Runtime validation additionally checks canonical IDs against the unchanged Stage 7A taxonomy, unique identities, finite source geometry, coordinate frames and relationship references. Invalid polygons may be retained as review evidence; the projection adapter refuses them. Polygon and MultiPolygon geometry retain interior rings. Relationship geometry is referenced through its object IDs; geometric relationships remain review hypotheses, not calibrated probabilities.

`stage7b_topology.py` preserves room masks as exact pixel-cell unions, records image/wall support and extracts relationship hypotheses without fabricating walls. A development-only comparison rejected automatic projection of additional support-gated regions. The frozen candidate projects only regions geometrically corresponding to baseline extraction; other regions remain in the scene graph for review. No floor-area or bounding-box-only rule removes these retained candidates.

The 3D adapter returns a disposable HouseModel copy and a separate `roomGroups` map. Holed regions are triangulated and area-checked. **A mesh part is not a semantic room.** The normal application does not understand that sidecar grouping; importing the disposable model for native testing can produce excessive room counts and labels. Do not use this adapter to modify a real project or silently import it into production. Segmentation holes may be symbol occlusions rather than architectural voids; geometric preservation does not establish their meaning.

Use the existing Windows development interpreter, from the repository root:

```powershell
backend/.venv/Scripts/python.exe -m pytest ai/tests/test_stage7b.py --basetemp=.verification/stage7b/new-test-temp -q
backend/.venv/Scripts/python.exe ai/tools/stage7b_report.py
backend/.venv/Scripts/python.exe ai/tools/stage7b_inspect.py
node tools/stage7b-inspector-smoke.mjs
```

Reporting and inspection replay saved outputs; they do not rerun inference. The development environment uses Shapely's constrained Delaunay triangulation, available in the existing Shapely 2.1.2 / GEOS 3.13.1 installation. No dependency was installed or added to the packaged application.

The completed reservation/freeze tools intentionally refuse overwrite. They are not commands to reset an existing stage. `stage7b_run.py` and `stage7b_topology_run.py` run bounded workers and skip completed outputs; incomplete outputs require investigation. New algorithms need a new version/workspace and development data, not tuning against the now-observed final cases. The immutable protocol lives in `.verification/stage7b/frozen.json`; source annotations and checkpoints remain in their original locations.

The data comprise six development drawings and 24 fresh official test drawings, with historical reproduction on the previous 12. Known exact/near-duplicate families and cross-partition families are quarantined. Unknown family links remain possible; this is not a certified external-domain test. The family manifest is an evaluation/planning artifact, not permission to train. All CubiCasa-derived evidence remains CC BY-NC-SA 4.0, noncommercial research only. Original labels, geometry, provenance and licenses survive the separate native-annotation adapter.

The offline inspector is `.verification/stage7b/index.html`. It shows originals, raw segmentation, candidate/review regions, missing/merged-instance diagnostics, graph hypotheses, and actual production/full-coverage/experimental floor and wall geometry. It makes no network requests or project writes. Native testing uses separate temporary application profiles.

See `docs/AI_STAGE7B_ROOM_TOPOLOGY_REPORT.md` for measured results, compatibility limits and the promotion decision.
