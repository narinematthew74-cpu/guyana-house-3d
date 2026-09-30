# Architecture and responsibilities

This page says which part of the system does what today, and where future work should go.

## Next.js app (`frontend/`): the product today

Everything the user uses runs here.

- **Browser UI:** the map, the 3D viewer, the site and yard controls, and project management.
- **Source of truth in the browser:**
  - `HouseModel` (the architecture);
  - `SiteModel` (the site, in local metres);
  - `ProjectModel` / the saved `ProjectDocument` (types in `frontend/src/lib/*.ts`, which is the canonical data
    contract; see [CONTRACT.md](CONTRACT.md)).
- **Pure domain logic** (`src/lib`, no React and no three.js), all unit-tested:
  - coordinate conversion ([COORDINATES.md](COORDINATES.md));
  - the canonical lot-containment check (`polygon.ts` / `placement.ts`);
  - GeoJSON validation;
  - parcel normalisation;
  - yard layout;
  - the DEM maths;
  - validation, migrations and persistence.
- **Floor-plan import** (`src/lib/floorplan/`, [FLOOR_PLAN_IMPORT.md](FLOOR_PLAN_IMPORT.md)): a pure, deterministic
  pipeline that runs in the browser (SVG → PlanDrawing → HouseModel). It is designed so that other vector sources
  (PDF, DXF) can feed the same `PlanDrawing` later. Raster/AI recognition is a separate pipeline (`ai/`, see
  [AI_NORMALIZED_PLAN.md](AI_NORMALIZED_PLAN.md)) that ends in the same HouseModel. The
  imported house replaces the project's house only through the validated `projectWithImportedHouse` edit.
- **Persistence:** browser `localStorage` via `ProjectRepository` ([PERSISTENCE.md](PERSISTENCE.md)). There is no
  server-side storage and there are no accounts.
- **Backend-for-frontend / GIS proxy:** thin server routes under `src/app/api/`. They exist so API keys and upstream
  usage policies stay on the server:

  | Route | Upstream | Safeguards |
  | --- | --- | --- |
  | `/api/geocode` | Nominatim (OSMF policy) | Guyana only; identifying User-Agent; 1 request per 1.1 s; at most 20 waiting; cache of 500 entries for 24 h |
  | `/api/osm-context` | Overpass API | Guyana only, radius-limited; one at a time, at most 5 waiting; cache of 100 entries for 24 h |
  | `/api/terrain-tile` | Terrain Tiles (AWS Open Data) | Guyana tiles only; cache of 200 tiles for 24 h |
  | `/api/parcels/official` | *none configured* | Reports "not connected" unless an operator sets `OFFICIAL_PARCELS_*` server-side. The API key is never sent to the browser. It never fabricates data. |

  Caches and queues are bounded (`lib/ttlCache.ts`), so memory use does not grow with traffic.
  Environment variables are documented in `frontend/.env.example`. Only `NEXT_PUBLIC_*` values reach the browser,
  and none of them is a secret.

## FastAPI (`backend/`): legacy/demo today, heavy processing later

- **Current endpoints are legacy/demo.** `/api/health`, `/api/houses[/sample]` and `/api/projects[/sample]` serve
  the bundled sample files. The frontend does **not** call them: it bundles the same sample.
- The backend's lasting value today is `app/models.py`, the Pydantic mirror of the contract. It is drift-tested
  against the TypeScript types, and `contract/project.schema.json` is generated from it.
- **Intended future role** (none of this is implemented):
  - server-side processing that does not belong in the browser, such as raster/scanned floor-plan recognition
    (images, scanned PDF, AI/CV). The `ai/` package already defines that path offline: labelled shapes →
    semantic `NormalizedPlan` → deterministic HouseModel conversion (`ai/ghai/to_house.py`), see
    [AI_ROADMAP.md](AI_ROADMAP.md);
  - heavier GIS work (reprojection, large datasets, licensed official parcel services under a data agreement);
  - batch or long-running compute.

  Anything added there must speak the same contract, i.e. accept and return `ProjectDocument` / `HouseModel` JSON
  that the frontend validates.

## Rules that cut across both

- Geographic data is converted to local site metres before it reaches Three.js.
- Parcel data keeps its provenance. Nothing is shown as official without an authoritative source.
- Validation is geometric only (the house is inside the lot and off its holes; the lot polygon is well formed).
  It is **not** a legal, zoning, setback or permit check.

## Testing

| Layer | How | Where |
| --- | --- | --- |
| Domain logic (geometry, GIS, validation, persistence) | Vitest unit tests | `frontend/src/lib/__tests__/` |
| Editing workflow: new project → parcel → move → rotate → save → reload → invalid edits refused | Vitest **integration** test through the same pure functions the UI calls (`lib/projectEdits.ts`, the repository, the loader) | `workflow.test.ts` |
| Floor-plan import: parser, transforms, units, walls, openings, rooms, dimensions, scale, ten SVG fixtures, SVG → HouseModel → project → renderer geometry → save/reload, failed imports leave the project unchanged | Vitest unit + integration | `floorplan*.test.ts`, `fixtures/floorplans/` |
| TS ↔ Pydantic contract | Shared fixtures in both test suites, plus a schema check | `contract.test.ts`, `backend/tests/test_contract.py` |
| API | pytest + FastAPI `TestClient` | `backend/tests/` |
| Type safety, lint, production build | `tsc`, ESLint, `next build` | `Run Checks.cmd` |

**Browser end-to-end tests: not present.** The project has no browser test framework, and adding one (for example
Playwright plus its browser download) is a new dependency outside this hardening pass. The workflow above is
therefore covered at the integration level without a browser. React wiring, map clicks and WebGL rendering are
only checked manually.
