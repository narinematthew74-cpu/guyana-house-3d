# guyana-house-3d

Turn floor plans into an interactive 3D house you can orbit and walk through in the browser.

**Current status: Milestone 1** — a working 3D viewer driven by a hard-coded `HouseModel` JSON.
Floor-plan import (PDF / SVG / images) comes in later milestones.

## What's in Milestone 1

- **HouseModel JSON** as the single source of truth — walls, doors, windows, rooms, gable roof and a walk-mode spawn point ([`frontend/src/data/sample-house.json`](frontend/src/data/sample-house.json)).
- **3D viewer** (Next.js + React Three Fiber + Drei) that builds every mesh from that JSON.
- **Orbit mode** — drag to rotate, right-drag to pan, scroll to zoom.
- **Walk mode** — first-person at eye height (1.6 m), with wall collision. You can walk through doorways but not through walls.
- **Material selector** for walls, floor and roof. Changing a material only updates colour/roughness/metalness on shared materials; geometry is never rebuilt.
- **FastAPI backend** that serves the same HouseModel (`GET /api/houses/sample`), ready for later milestones.
- Unit tests for the geometry/model logic (Vitest) and the API (pytest).

## Project structure

```
guyana-house-3d/
├── frontend/                   Next.js 16 + TypeScript app
│   └── src/
│       ├── app/                Next.js App Router (page + layout)
│       ├── components/
│       │   ├── HouseViewer.tsx     UI panel, Canvas, orbit/walk switching
│       │   ├── HouseScene.tsx      Renders a HouseModel as meshes
│       │   └── WalkControls.tsx    First-person movement + collision
│       ├── data/sample-house.json  The hard-coded HouseModel
│       └── lib/
│           ├── houseModel.ts   HouseModel types + validation
│           ├── geometry.ts     Pure HouseModel → geometry functions (no three.js)
│           ├── materials.ts    Material presets per surface
│           └── __tests__/      Vitest unit tests
└── backend/                    FastAPI app
    ├── app/main.py             API routes
    ├── app/models.py           Pydantic mirror of HouseModel
    └── tests/                  pytest tests
```

### How it fits together

```
sample-house.json ──► validateHouseModel() ──► geometry.ts (pure functions)
                                                  │  wall boxes split around openings
                                                  │  roof triangles, door leaves, glass
                                                  │  2D collision blockers
                                                  ▼
                        HouseScene.tsx (meshes) + WalkControls.tsx (collision)
                                                  ▲
                        materials.ts presets ─────┘  (appearance only)
```

The geometry layer has no three.js dependency, so it's easy to test and can later move to the backend.

## Requirements

- Node.js 20+ (22 recommended) and npm
- Python 3.10+ (only for the backend)

## Run the frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

| Command             | What it does                  |
| ------------------- | ----------------------------- |
| `npm run dev`       | Start the dev server          |
| `npm test`          | Run unit tests (Vitest)       |
| `npm run typecheck` | TypeScript check              |
| `npm run lint`      | ESLint                        |
| `npm run build`     | Production build              |

### Controls

| Mode  | Controls |
| ----- | -------- |
| Orbit | Left-drag rotate · right-drag pan · scroll zoom |
| Walk  | W/A/S/D or arrow keys move · ←/→ turn · drag to look · Shift run · Esc back to orbit |

"Show roof" in the side panel hides the roof so you can see the room layout from above.

## Run the backend (optional in Milestone 1)

The frontend bundles the sample house, so it runs without the backend.

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Endpoints:

- `GET /api/health` → `{"status": "ok"}`
- `GET /api/houses` → list of available houses
- `GET /api/houses/sample` → the sample HouseModel
- Interactive docs: http://localhost:8000/docs

Run the tests with `pytest` from the `backend/` folder.

## The HouseModel format

All units are meters. Plan coordinates are `[x, z]`; in 3D, `y` is up and the floor is at `y = 0`.

| Field      | Meaning |
| ---------- | ------- |
| `defaults` | Default `wallHeight` and `wallThickness` |
| `walls[]`  | Centreline `start`/`end`, `exterior` flag, optional `thickness`/`height` |
| `openings[]` | Door or window on a wall: `wallId`, `offset` (from wall start to opening centre), `width`, `height`, `sillHeight` (windows), `swing` (doors: 1, -1, or 0 for an open archway) |
| `rooms[]`  | `name` and floor `polygon` |
| `roof`     | Gable roof: `pitchDeg`, `overhang`, `ridgeAxis` (`x`, `z` or `auto`) |
| `spawn`    | Walk-mode start `position` and `yawDeg` |

The TypeScript definition is in `frontend/src/lib/houseModel.ts`, and the Pydantic mirror is in `backend/app/models.py`. Keep them in sync.

## Not in Milestone 1

AI floor-plan recognition, PDF/SVG/image import, multiple floors, authentication, payments and marketplace features are intentionally out of scope for now.
