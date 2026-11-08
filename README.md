# guyana-house-3d

## Windows desktop development

Stage 1 is implemented and tested. Run **`Open App.cmd`** to launch the built Windows app. The generated installer is in `frontend/src-tauri/target/release/bundle/nsis/`.

The current priority is a reliable local Windows app for architectural floor-plan recognition and editable 3D reconstruction. Stage 1 adds a Tauri shell, a private local inference service, bundled CPU Python/PyTorch, disk projects and images, preferences, and previous-save recovery. See [desktop setup](docs/DESKTOP.md) and [Stage 1 verification](docs/DESKTOP_STAGE1_STATUS.md). The browser workflow remains available. Public hosting work below is historical and is not the current delivery target.


Stage 2 adds reproducible recognition benchmarks and an offline error inspector. Run **`AI Benchmark.cmd`**, or use **B** in **`AI Dataset Tools.cmd`**. See the [Stage 2 benchmark report](docs/AI_STAGE2_BENCHMARK_REPORT.md) for measured results and coverage gaps, and the [benchmark guide](ai/benchmarks/README.md) for reproduction. The selected serving model is unchanged.

Stage 3 adds geometric floor-plan correction with undo/redo, validation, and a local 3D preview. Open **Floor-plan corrections, AI feedback and training examples**, correct detections, then **Preview corrected 3D** and **Apply 3D update**. Import reviews can be saved before replacing the current house. Corrections never trigger inference or training. See the [Stage 3 correction report](docs/AI_STAGE3_CORRECTION_REPORT.md) for verification and limitations. Restart through **`Open App.cmd`** to use the newest prepared desktop build; older installers retain their original bundled version.

Turn floor plans into an interactive 3D house you can orbit and walk through in the browser.

**Earlier browser status: local 3D app, multi-floor AI import and human review; public deployment in preparation.** Accounts and cloud projects have an optional implementation, but no hosting account is connected and the app has not been published. See [`docs/PUBLIC_DEPLOYMENT.md`](docs/PUBLIC_DEPLOYMENT.md) for the deployment setup and outstanding verification.

The latest public-data fine-tuning run is complete and remains experimental after mixed image-test results. See [the model comparison](docs/AI_MODEL_COMPARISON.md) and [completion status](docs/COMPLETION_STATUS.md) for the selection decision, verification and remaining launch requirements.

### What works today

- A 3D viewer (orbit + walk mode) for the project's house, with a large catalogue of materials based on what is
  sold in Guyana, and yard & site tools: ground treatment, fences (including chain-link on concrete posts),
  gates, drain, driveway, concrete apron and yard slabs, and paths. New projects start from a built-in sample house.
- **Import floor plan (SVG)**: walls, doors, windows, rooms and dimensions are read from an SVG whose layers or
  groups name them. The importer uses fixed rules; it never guesses. The scale comes from the file or its
  dimensions, or you calibrate it. You review the result before it replaces the house. Details:
  [`docs/FLOOR_PLAN_IMPORT.md`](docs/FLOOR_PLAN_IMPORT.md).
- **Import plans with AI (pictures):** a photo, scan or screenshot of the ground-floor plan, and optionally the
  first- and second-floor plans, is read by the local AI (walls, doors, windows, rooms) into **one** editable
  house with all its floors. You give each plan's overall width for the scale. Upper floors are lined up over the
  ground floor by fixed rules, and a stair is only built where both drawings settle it (the AI does not recognise
  stairs yet); otherwise the review says *Stair connection could not be confirmed. Review required.* Everything is
  reviewed before it replaces the house.
- **Multi-storey houses:** upper floors, straight stairs you can walk up in walk mode, guard rails, columns
  (raised "bottom houses"), and a level selector that cuts the house away above a floor. Two-storey and raised
  sample houses are available for new projects.
- A Guyana map (OpenStreetMap tiles, place search) for putting the house on a lot. The lots available are:
  **test** parcels (made up), **demo** DEMO-001, and **your own GeoJSON file** (shown as unverified).
  The house can be moved and rotated; every position is checked so the outer walls stay fully inside the
  lot (at least 1 cm from the lot line) and off any excluded area (hole) in the parcel.
- Optional coarse elevation (a public SRTM-class DEM) and neighbouring buildings/roads from OpenStreetMap.
- Projects are saved in this browser automatically and can be exported/imported as `.project.json` files.
- AI detections can be selected, moved, resized, added, removed and reclassified over the source drawing. Preview and explicitly apply valid corrections to the house without another inference. Original predictions, drawings and correction history are preserved; training remains separate. See [Stage 3](docs/AI_STAGE3_CORRECTION_REPORT.md).
- Optional, consent-based correction contributions have a private cloud queue and independent offline curation gate. See [the feedback learning workflow](docs/AI_FEEDBACK_LEARNING.md). Corrections do not automatically enter training.
- When Supabase is configured, Settings provides accounts and projects use cloud saving, owner isolation, revision conflict checks and browser backups. This integration still needs live service verification before public release.
- Geometric checks only: the app does **not** check setbacks, zoning, permits or ownership.

### Remaining work and limitations

- **Official parcel data.** No public government parcel source exists; the "Official" provider is a
  server-side connection point that reports "not connected" unless an operator configures a licensed source.
- Reading PDF or DXF plans, elevations, sections, roof, site, fence and drainage sheets; reading text on plans
  (OCR: room names, dimensions); recognising stairs in pictures. Unmarked SVGs (no wall/door/window layer names)
  are not interpreted.
- Unsupported drawing structures (stairs, columns and roof information) still require their existing 3D tools; automatic recognition and correction reconstruction for these classes are pending. L-shaped or spiral stairs remain unsupported. Legacy reviews without drawing registration require explicit scale and object links before correction reconstruction.
- Survey-grade terrain; solar simulation; trees/planting; furniture.
- Public hosting and live account/storage verification. Sharing, payments, marketplace, cost estimates, permits or any
  regulatory checks.
- The FastAPI backend only serves the sample house/project (legacy/demo endpoints); see
  [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

Milestone-by-milestone history follows below.

## Quick start (Windows)

Double-click **`Start Viewer.cmd`** in this folder. It installs dependencies the first time, starts the viewer and
opens it in your browser. Keep that window open while you use the viewer; close it to stop.

Double-click **`Run Checks.cmd`** to run the project's real checks (npm install, Vitest, typecheck, ESLint,
`next build`, backend pytest). Results are written to `checks-report.txt`.

There is also a published web version of the viewer (private to the owner's Claude account, no install):
https://claude.ai/artifact/AYCeaBap1XFDakXMYoeD3E. It is a static build of this frontend and is republished each milestone.

## What's in Milestone 1

- **HouseModel JSON** as the single source of truth — walls, doors, windows, rooms, gable roof and a walk-mode spawn point ([`frontend/src/data/sample-house.json`](frontend/src/data/sample-house.json)).
- **3D viewer** (Next.js + React Three Fiber + Drei) that builds every mesh from that JSON.
- **Orbit mode** — drag to rotate, right-drag to pan, scroll to zoom.
- **Walk mode** — first-person at eye height (1.6 m), with wall collision. You can walk through doorways but not through walls.
- **Material selector** for walls, floor and roof. Changing a material only updates colour/roughness/metalness on shared materials; geometry is never rebuilt.
- **FastAPI backend** that serves the same sample HouseModel (`GET /api/houses/sample`). These endpoints are demo/legacy; see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- Unit tests for the geometry/model logic (Vitest) and the API (pytest).

## What's in Milestone 2

- **Realistic, locally relevant materials.** All textures are generated procedurally in code
  (`frontend/src/lib/textures.ts`) with colour, normal and roughness/metalness maps, tiled at real-world scale.
  Nothing is downloaded, and there are no image files to license.
  - **Roof:** corrugated (76 mm pitch, ~18 mm deep) and trapezoidal 5-rib sheets. Galvanized sheets have the typical
    zinc spangle; Aluzinc has a finer, brighter spangle. There is a weathered option with run-off streaks and white rust.
    Pre-painted (colour-coated) sheets come in blue, red, green and charcoal.
  - **Walls:** exterior acrylic in matte / low sheen (white, off-white, cream, pastels, peach) and a coarse
    Troweltex-style textured coating.
  - **Floor:** polished concrete (grey / warm), porcelain 60×60 (beige, marble look), ceramic 40×40 and purpleheart boards.
- **Lighting:** a high tropical sun with soft filtered shadows fitted to the house. The sky dome is used as the
  environment map, so metal and polished surfaces reflect the sky. There is also a soft contact shadow where the slab
  meets the ground.
- **Walk mode:** 1.62 m eye height, eased acceleration and look smoothing, a slight head bob, wall collision with
  sliding, and a 70° field of view.
- **Roof toggle:** hides the roof, gable ends and ceilings together for an open plan view.
- **Room labels:** placed at each room's area centroid (kept inside L-shaped rooms), shown in the plan view only,
  so they no longer float over the roof.

Switching materials still never rebuilds geometry. Each surface has one material instance whose maps and
parameters are swapped.

## What's in Milestone 3 (visual quality + site foundation)

- **Lighting:** a procedural high-dynamic-range sky (gradient, sun glow, soft clouds) is used for both the visible
  sky and the environment lighting and reflections. The sun is ~46° up with soft 4096² PCF shadows fitted to the
  house. AgX tone mapping and light distance haze are on.
- **Baked ambient occlusion** (`lib/ao.ts`) is computed from the model, so it costs nothing per frame:
  - floors darken where they meet walls, and more in corners
  - walls darken at the floor and ceiling edges
  - the ground darkens where it meets the slab and under the eaves
- **Architectural detail** (`lib/details.ts`) is derived from the existing HouseModel, with no format change:
  - aluminium window frames with meeting rails, glass, and projecting sills
  - door linings and architraves on both faces
  - fascia boards, barge boards and a ridge cap
  - a concrete step outside each exterior door
- **Materials:** roof normal-map anti-aliasing (no moiré on distant corrugations), reflective glass, outdoor
  broom-finished concrete, and procedural lawn with large-scale colour variation so the texture doesn't visibly repeat.
- **Site / yard foundation:** a new `ProjectModel { site: SiteModel, house: HouseModel }`. The yard has a lawn, a
  concrete apron around the house, walkways and a concrete edging along the lot boundary.

## What's in Milestone 4 (Guyanese yard + big material catalogue)

- **Yard presets** (side panel → *Yard*). Each choice writes real SiteModel data (fences, gates, drain, driveway):
  - **Lot:** the sample lot, or a **50 × 100 ft** CH&PA house lot.
  - **Fences** (front, and sides & back separately):
    - 5 ft galvanized chain-link on pipe posts
    - plastered block wall with pillars and caps
    - low block wall with steel grill
    - steel grill fence
    - zinc sheet fence on timber posts
    - wooden paling fence
  - **Gates:** steel grill double swing, sliding, or solid sheet, plus a pedestrian gate at the front path. Wall and
    steel colours are selectable.
  - **Street drain:** a square concrete drain (~2 ft) or an earth trench along the road, with concrete "bridges" into
    the yard at the gates, and an asphalt street.
  - **Driveway and paths:** broom-finished concrete, or Bestcrete-style pavers (Brick 198×100 mm in five colours,
    Pathway 40×40 slabs).
- **Material catalogue:** 67 options (14 roof, 27 wall, 26 floor), most tied to a real local product (hover an option to see its source):
  - **Floors:**
    - Ceramic 43×43 / 45×45 / 55×55 / 60×60 and non-skid tiles
    - Porcelain 60×60, polished 74×74 Calacata, 60×120 Statuario / cream
    - Wood-look planks
    - Purpleheart, Greenheart, Demerara Oak and Crabwood boards
    - SPC vinyl plank
    - Polished concrete, and painted concrete (floor green, porch red)
  - **Walls:**
    - Named Sissons / Harris paint colours (approximate) and Caribbean pastels
    - Troweltex fine / medium / coarse and Berger Trowel-On
    - Exposed block and painted wood boards
  - **Roof:** Roofcote-painted zinc (Venetian Red, Middle Green, Aluminium), plus photo-scan galvanized and rusty zinc.
- **Photo textures (optional):** double-click **`Get Photo Textures.cmd`** to download free CC0 photo textures from
  Poly Haven (~15 MB) into `frontend/public/textures/`. Materials that have one (lawn, yard concrete, photo zinc,
  exposed block, white stucco, terrazzo) use it automatically; without the download everything falls back to the
  procedural textures.

## What's in Milestone 5 (geographic / map foundation)

- **[ MAP ] [ 3D VIEW ] tabs.** Both views stay mounted, so switching keeps your camera, materials, yard choices
  and house position. The 3D render loop pauses while the map is showing.
- **Guyana map** (Leaflet + OpenStreetMap tiles): zoom, pan, place search inside Guyana, town quick-jump buttons.
- **DEMO-001**, a 50 × 100 ft *test* lot at arbitrary Georgetown coordinates. It is labelled **DEMO LOCATION**
  everywhere it appears: it is not a surveyed or government parcel. No official parcel data exists in the app.
- **Use this lot → 3D** puts the house on the parcel, 6 m back from the front line and centred across the lot.
  The map shows the house footprint (in green) on the lot.
- **House position** controls (3D view → *Site*):
  - move 0.5 m toward the street, toward the back, left or right
  - turn 15° or 90° about the footprint centre
  - reset
  - A move that would cross the lot line is refused. Live distances to each lot line are listed.
- **Survey overlay** in 3D:
  - lot boundary with edge lengths in m and ft
  - dashed house footprint
  - distance labels to each lot line
  - north arrow
  - parcel badge
- **Orientation:** a located site knows which way its frontage faces. The sun turns with it (a fixed daylight
  direction, not a solar simulation).
- **Terrain:** a `TerrainProvider` interface with only a flat placeholder, labelled as such.
- The sample project and its 50 × 100 ft yard preset work exactly as before.
- Conventions: [`docs/COORDINATES.md`](docs/COORDINATES.md). Providers, licences and limits:
  [`docs/MAP_DATA.md`](docs/MAP_DATA.md).

## What's in Milestone 6 (saving projects + surroundings)

- **Projects are saved automatically** in this browser, 0.8 s after each change and when the page closes.
  Reloading reopens the last project exactly as it was. That covers:
  - name
  - map location, DEMO parcel and orientation
  - house position and rotation
  - wall, floor and roof materials
  - every yard choice (fences, gates, drain, driveway, paths)
  - loaded surroundings
  - the camera, which is kept separately as view state
- **Projects ▾** menu: new project, save now, export to a `.project.json` file, import a file, and open or
  delete saved projects. Click the project name to rename it.
- **Imports are validated** before loading. Damaged files, files from a newer app version and non-project
  files are refused with the reasons. A stored project that fails to load is never overwritten.
- **Surroundings:** on a located site, **Load surroundings** pulls nearby buildings and roads from
  OpenStreetMap and shows them as simple blocks.
  - Heights come from OSM tags where they exist; otherwise they are **estimated at 6 m** and counted as such.
  - They are saved with the project.
  - The panel shows the attribution and the counts.
- Details: [`docs/PERSISTENCE.md`](docs/PERSISTENCE.md) and [`docs/MAP_DATA.md`](docs/MAP_DATA.md).

## What's in Milestone 7 (GIS foundation: parcels, GeoJSON, terrain)

- **Research: no public official parcel data exists.** GL&SC and CH&PA publish no parcel download, API or licence.
  The app therefore connects none, and says so on the map ("Official (government): not connected"). Details are
  in [`docs/GIS_DATA_SOURCES.md`](docs/GIS_DATA_SOURCES.md).
- **Parcel providers:** Official (a server route, not connected), Your file (GeoJSON you import), Test (made-up
  GeoJSON) and Demo (DEMO-001). They are shown and prioritised in that order.
  - Every parcel is normalised into one format: WGS84 geometry, **calculated** area / centroid / approximate
    size, **supplied** values, and **provenance** (source, id, date, version, licence, authoritative or not).
- **GeoJSON:** Point, Polygon and MultiPolygon are accepted with strict validation. The app rejects:
  - rings that aren't closed, cross themselves, have too few points or no area;
  - holes outside their polygon;
  - projected (UTM) coordinates and a non-WGS84 CRS;
  - latitude/longitude written in the wrong order;
  - files over 10 MB.
- **Irregular and multi-part lots in 3D:**
  - Fences follow the real boundary.
  - Edge lengths are marked "calc.".
  - You choose which edge faces the street (the data doesn't say).
  - The house is placed where it fits, or the lot is refused if the house doesn't fit.
  - A driveway or gates are left out, with a note, when they don't fit.
- **Terrain:** flat by default. **Load elevation** samples a DEM grid (2, 4 or 8 m spacing) from Terrain Tiles
  (SRTM-class, public domain) through a server proxy.
  - It is labelled "coarse, not survey-grade".
  - The lot stays a level graded pad.
  - Buildings and roads in the surroundings follow the terrain.
  - The house floor height above the ground is adjustable.
- **Saved-file format version 2**, with a migration from Milestone 6 files.

## Visual upgrade: Day / Night (after Milestone 8)

- **Day / Night toggle** (3D view → *View*). It's a view setting and is not saved into the project.
  - **Day:** a low, warm late-day sun (about 28° up) with long soft shadows, a deeper blue sky with a warm horizon
    haze, and lower exposure so whites no longer blow out. The fill light is kept low, so shaded sides have depth.
  - **Night:** a deep navy sky with stars, soft cool moonlight with soft shadows, and warm light inside the house:
    a lamp in each room, glowing windows, and a wall lamp at the entrance. The house becomes the warm focal point.
- **Materials:**
  - Wall paints are toned to real-world reflectance (white paint reflects about 80 %, not 100 %).
  - New projects use a matte warm **off-white**, and there is a new **Warm light grey**.
  - Painted walls get a subtle large-scale colour and roughness variation.
  - Pre-painted roof sheets are a proper satin paint finish, so blue, red and green stay rich and pick up soft
    highlights along the ribs.
  - The lawn is darker and more varied.
- All lighting values are in one table, `frontend/src/lib/lighting.ts`, so the look can be tuned in one place.
- **Performance:**
  - Day adds no lights.
  - Night adds up to 6 room lamps and 2 door lamps, all without shadows. Measured with software rendering, day runs
    at the same frame rate as before and night about 28 % slower. A graphics card should show much less
    difference; this hasn't been measured.

## Phase 1: product / UI foundation

- The app now opens on **Home**, inside a slim sidebar: Home · New Project · My Projects · Editor · Material Library
  · AI Plan Assistant · Settings. The Map/3D workspace you know is the **Editor**.
- **New Project:** give a name and a project type, and optionally add an **SVG ground-floor plan** to the project's
  drawing package. Other sheet types and PDF/PNG/JPG are shown as *not yet*.
- **Editor:**
  - A view toolbar: Orbit/Walk, Day/Night, Roof, Fences, Reset view, and Level (ground floor only for now).
  - **Point at anything and click to edit:** walls, windows, doors, rooms, roof, fences, gates, drain, bridges,
    driveway, slabs, paths, apron and the lot.
  - The inspector on the right shows the object's properties. Only real edits are enabled.
- **Material Library:** browse roofing, walls, floors and outdoor/site finishes. Windows and doors are coming later.
- **AI Plan Assistant:** a placeholder. No AI is implemented.
- Structure, integration points and what was left out: [`docs/PHASE1_UI.md`](docs/PHASE1_UI.md).

## Phase 2: real-plan AI dataset + annotation pipeline

Infrastructure for teaching the app to read real (scanned, photographed, hand-drawn) plans — not a finished AI.

- `ai/` Python package `ghai`: versioned label taxonomy (walls, openings, rooms, doors, windows, stairs, dimensions,
  text…, with `unknown` everywhere), a house-level dataset registry with rights rules enforced in code, CVAT
  (self-hosted, MIT) import/export, annotation validator, preprocessing that never edits originals, and a
  deterministic NormalizedPlan → HouseModel bridge whose output the app opens like any project.
- Multi-storey plans are represented (levels, stairs connecting levels) even though the HouseModel is single-storey.
- A baseline wall/door/window/room detector, trained and evaluated on **synthetic** drawings only, with overlays and an
  honest report (`ai/evaluation/reports/`). **Real plans ingested: 0** — collecting them (with written permission) is
  the next milestone.
- How to add a plan: [`ai/README.md`](ai/README.md). Rights: [`docs/AI_DATA_RIGHTS.md`](docs/AI_DATA_RIGHTS.md).
  Labels: [`docs/AI_LABEL_TAXONOMY.md`](docs/AI_LABEL_TAXONOMY.md). Formats:
  [`docs/AI_NORMALIZED_PLAN.md`](docs/AI_NORMALIZED_PLAN.md). Plan: [`docs/AI_ROADMAP.md`](docs/AI_ROADMAP.md).
- The SVG importer's intermediate type was renamed `NormalizedPlan` → `PlanDrawing` so the name now means one thing.

### Phase 2.1: ready for 1,000+ real plans

- **Requirement:** production training needs ≥ 1,000 unique, permissioned, accepted houses (target 1,200–1,500),
  split ≈ 900 / 150 / 150 at house level. [`docs/AI_DATASET.md`](docs/AI_DATASET.md)
- **Registry:** stable ids (`SRC-0001`, `HP-000001`, `HP-000001-D01`), one record per house with all its documents,
  rights, duplicates, quality, annotation state and split; `python -m ghai intake` registers a house (interactive or
  from a form) and checks format, integrity, rights, duplicates, redaction and quality without touching originals.
- **No leakage:** house-level splits, related houses kept together, assignments locked forever, the test set only in
  logged final evaluations. **Duplicates:** sha256 + perceptual hashes (resized, recompressed, screenshot, rotated,
  mirrored copies) + metadata.
- **Quality:** automatic image/house checks, annotation states (unannotated → annotating → self_reviewed →
  expert_reviewed → accepted / rejected), quality scores and an acceptance gate; only accepted houses enter the frozen
  training manifests. `python -m ghai dataset-report` tracks progress.
- **Beyond pixels:** dimension/scale parsing (feet-inches, mm, 1:100), an OCR foundation (optional tesseract), and a
  relationship graph (wall bounds room, room contains window, door connects rooms, stair connects levels).
  [`docs/AI_ARCHITECTURE.md`](docs/AI_ARCHITECTURE.md)
- **Resolution robustness:** input normalised to a canonical scale, degraded training copies, and a robustness suite
  (512–2048 px, DPI, JPEG, blur, noise, line weight, fading, skew, shadow, screenshot, phone photo).
- Real houses registered: **0**. Synthetic houses are kept in a separate registry and never counted.

### Phase 2.2: training on public datasets

- **Train AI.cmd** (repo root) → *1 Do everything*: installs PyTorch (CUDA build when an NVIDIA GPU is found), runs a
  self-test, downloads and prepares ResPlan, trains a U-Net, writes validation + one logged test report with overlays,
  and runs the model on unseen plans through NormalizedPlan → HouseModel. Runs live in `ai/runs/` (not committed).
- **Licences first:** every public dataset is in a provenance registry with its licence, upstream source and group
  (`commercial_compatible` / `research_only` / `synthetic`); the default training profile never reads research-only
  data, and `release-check` refuses models trained on it. [`docs/AI_DATASET_SOURCES.md`](docs/AI_DATASET_SOURCES.md)
- **Adapters → TrainingExample:** ResPlan, FloorplanQA, CubiCasa5K (research only), FloorplanVLM (research only,
  derived from CubiCasa5K), our synthetic plans; unknown source categories are kept, raw data is never modified.
- **No leakage:** canonical splits kept, near-duplicates removed from validation/test, duplicate-aware group splits,
  selection on validation, test set only in logged final reports. [`docs/AI_TRAINING.md`](docs/AI_TRAINING.md)
- Public-data scores are not Guyanese accuracy; the Guyanese fine-tune appears once accepted real plans exist.

## Map & land selection

- The MAP tab has a **Mark your lot** panel for putting the house on a real piece of land, especially in Guyana:
  1. **Find the place:** search, or use a quick-jump chip (Georgetown, New Amsterdam, …), then zoom in to street
     level.
  2. **Draw the lot:**
     - **Draw a rectangle:** click where the lot is. Set frontage × depth in ft or m, or use a quick size
       (50 × 100 ft and others). Drag **✥** to move it and **↻** to turn it, or use the ⟲/⟳ buttons. The red
       edge is the street side.
     - **Trace corners:** click each corner in order, then click the first corner or press **Finish**. Pick
       the street side by clicking that edge, or from the list.
  3. **Check it:** area (m² and ft²) is calculated as you draw. Crossing edges, repeated corners, and lots that
     are too small or too large are refused with a clear message.
  4. **Confirm lot:** the house is placed inside the lot and the 3D view opens. If the house doesn't fit, you're
     told and nothing changes.
- **What's stored in the SiteModel:**
  - **lot boundary:** `site.lot.polygon`, in site metres, converted exactly from the drawn lat/lon;
  - **centre coordinates:** `site.location`, with the site origin at the middle of the street edge;
  - **orientation:** `site.orientation.frontBearing`, marked `source: "user"`;
  - **the drawn shape and its provenance:** `site.parcel`, status `drawn`.
- The yard tools refit to the new lot: fences, gates, drain, driveway, apron, slabs, paths and ground treatment.
  Your ground and apron choices carry over. Day/Night lighting follows the lot's real orientation.
- **A drawn lot is your own sketch.** It's labelled **DRAWN BY YOU (NOT SURVEYED)** on the map, in the header,
  in the side panel and in 3D. It's never treated as official, and it's only as accurate as the base map.
- The existing options still work: test and demo parcels, your own GeoJSON parcel file, and **Back to sample
  lot**.

## Yard & site tools (after the Day / Night upgrade)

Everything is in the 3D view's side panel → *Yard*, and every choice is saved with the project.

- **Ground inside the lot:**
  - Three choices: **kept lawn**, **worn grass** (bare, trodden earth patches) or **white sand**.
  - Outside the lot, the ground is always a darker, rougher verge, so the lot line reads clearly.
  - Concrete and ground textures get a second, turned lookup plus a large-scale variation, so their small texture
    tiles no longer repeat visibly.
  - Stored as `site.ground.finish`.
- **Fencing:**
  - **Chain-link on concrete posts**, the most common boundary fence locally, is the new default for the sides and
    back. It has:
    - precast concrete posts about 2.7 m apart;
    - heavier straining posts with raking struts at the corners and beside gates;
    - a low concrete kerb along the bottom;
    - galvanised chain-link tied to three line wires.
  - **Chain-link height**: 4, 5 or 6 ft. 5 ft is the same height as before.
  - **Show fences** (*View*) hides fences and gates without changing the project. With fences hidden, the lot
    corners show concrete boundary marks and the lot line gets a low edging.
- **Concrete & paths:**
  - **Apron round the house**: none, 0.6, 0.9 or 1.2 m. Stored as `site.apron.width`.
  - **Yard slab**: the front yard concreted up to the house apron, a 3 m slab behind the house, or both. Slabs are
    clipped to the lot, stop 0.2 m short of the lot line, and never overlap the house.
  - **Path width**: as drawn, or 0.9, 1.2 or 1.5 m.
  - **Side path**: a path from the front path round the house to the back, on the left or right as seen from the
    street.
  - Paved surfaces are drawn as slabs with a visible concrete edge, not as flat decals.
  - Anything that doesn't fit the lot is left out, and the panel says so.
- **How it's stored:**
  - Ground and apron are plain SiteModel fields.
  - The other choices are yard options (`fenceHeight`, `yardSlab`, `pathWidth`, `sidePath`) that
    `applyYardOptions` turns into SiteModel `fences`, `pavements` (`slab-front`, `slab-back`) and `walkways`. That
    way they always refit when the house or lot moves.
- **Older project files** load unchanged:
  - The new options are simply missing and take defaults that match the old look.
  - A saved fence choice is kept.
  - Only projects with no saved yard choices at all pick up the new concrete-post default.
- **Performance:** measured with software rendering, the frame rate is the same as before (the lot is cut out of
  the verge rather than drawn on top of it).

## What's in Milestone 8 (deterministic SVG floor-plan import)

- **Import floor plan** button → choose an SVG → review → calibrate (if needed) → **Apply to house**.
- A source-independent intermediate format, `PlanDrawing` (called `NormalizedPlan` before Phase 2), sits between
  the file and the house. The SVG is parsed by our own safe XML parser. Transforms, curves and styles are resolved
  there. Future vector PDF or DXF importers are meant to produce the same format. (Raster/AI recognition uses the
  semantic `NormalizedPlan` of the `ai/` pipeline instead — see docs/AI_NORMALIZED_PLAN.md.)
- **Scale is never guessed.** It comes from a declaration in the file (`data-plan-units`, or `data-plan-scale` with
  the paper size), from agreeing dimensions (`10'-0"`, `12'-6"`, `3000 mm`, `3.5 m` …), or from your calibration.
  Paper size alone is never used.
- **Walls** come from thick strokes, filled thin rectangles or pairs of parallel face lines. Cleanup is
  conservative: duplicates are removed and collinear pieces merged, and every step is counted. Corners and
  T-junctions are joined at centre-lines.
- **Doors** come from 90° swing arcs hinged on a wall. **Windows** come from symbols lying in a wall. A symbol in a
  wall gap joins the wall and becomes the opening.
- **Rooms** are the enclosed areas of the wall graph, or shapes marked as rooms. Their names come from the labels
  inside.
- The result is the canonical `HouseModel`, with a new optional `source` field: provenance plus the listed
  assumptions (heights, roof). A failed import, or one the user refuses, never changes the project. Scripts,
  external resources and embedded HTML in the SVG are never read.
- Ten SVG test fixtures and 95 new tests. [`docs/FLOOR_PLAN_IMPORT.md`](docs/FLOOR_PLAN_IMPORT.md) documents
  the rules, units, limits, security and what is not recognised.

## What's in Milestone 7.5 (hardening: geometry, validation, contract)

No new features. Fixes and safeguards:

- **One canonical "is the house on the lot?" check** (`lib/polygon.ts`, used through `placement.placementIssue`)
  for moving/rotating, automatic placement and project validation. The old check only tested the four
  footprint corners, so it accepted a house cut through by a concave lot notch or sitting over a parcel hole.
  Now every vertex and edge is checked, holes are excluded, only the largest part of a multi-part parcel is
  buildable, and touching the lot line (within 1 cm) counts as outside.
- Broken lot geometry (self-crossing rings, holes outside the lot, non-numbers) is rejected with clear errors.
- The automatic placement search is bounded (at most 10 000 grid positions per rotation) and no longer runs on
  every render.
- Server caches for place search, OpenStreetMap and elevation tiles are bounded (size + 24 h expiry), and
  upstream request queues are capped.
- The TypeScript ↔ Pydantic data contract is documented and drift-tested, with a generated JSON Schema:
  [`docs/CONTRACT.md`](docs/CONTRACT.md). Responsibilities of Next.js vs FastAPI:
  [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Material sources

These are the Guyanese suppliers and brands the catalogue is based on. Useful for adding more options:

| Supplier / brand | What they list | Link |
| --- | --- | --- |
| A. Ally & Sons | Largest online tile catalogue with GYD prices (17×17 in to 28×28 in, planks), paints (Sissons, Harris, Dutch Boy), chain-link, water tanks | https://www.aallyandsons.com |
| Gafoors (Gafsons) | Tiles (Brazilian ceramic, Indian porcelain), paint, roofing & ridging, water tanks | https://shopgafoors.com |
| Harris Paints | Troweltex (fine/medium/coarse), Ulttima emulsions, porch & patio enamel; stores in Georgetown | https://championsofcolour.com |
| Berger Paints Caribbean | WeatherProof, Everglow, Trowel-On textures, floor paint | https://www.bergerpaintscaribbean.com |
| ABS Guyana / Bestcrete | Concrete & clay blocks, interlocking pavers (Brick, Tri-Hex, Pathway, Woodgrain; 5 colours) | https://buildwithabs.com/guyana |
| Cummings Wood Products | Guyanese hardwood T&G flooring & panelling (Purpleheart, Greenheart, Crabwood, Mora…) | https://cwpgy.com |
| Floor It (Georgetown) | Tiles, SPC flooring, Demerara Oak hardwood flooring, wall panels | https://www.flooritgy.com |
| Guyana Flooring | Porcelain tile, UltraCore SPC vinyl | https://www.guyanaflooring.com |
| National Hardware | Hardware, ceramics, paint, chain-link, aluzinc (site not reachable during research) | nationalhardwareguyana.com |

**Texture and model libraries** (all free for commercial use):

| Library | Licence | Good for |
| --- | --- | --- |
| Poly Haven | CC0 | Textures (corrugated iron, concrete, block, pavers, grass, laterite soil, planks), HDRI skies, plant scans. Used by `Get Photo Textures.cmd`. https://polyhaven.com |
| ambientCG | CC0 | Large PBR texture library (tiles, terrazzo, metal, fences). https://ambientcg.com |
| ShareTextures, 3dtextures.me | CC0 | More PBR textures |
| Quaternius, Kenney | CC0 | Low-poly palms, trees and nature kits (for future landscaping) |

To add a photo texture to a material, give its preset a `photo: { source: "polyhaven", id, tileMeters }` and add the
id to `tools/get-photo-textures.ps1`.

## Project structure

```
guyana-house-3d/
├── frontend/                   Next.js 16 + TypeScript app
│   └── src/
│       ├── app/                Next.js App Router: page + layout, and server routes
│       │                       /api/geocode, /api/osm-context, /api/terrain-tile, /api/parcels/official
│       ├── components/
│       │   ├── ProjectWorkspace.tsx Open project, autosave, MAP / 3D VIEW tabs
│       │   ├── FloorPlanImport.tsx  SVG floor-plan import: review, calibrate, apply
│       │   ├── ProjectMenu.tsx     New / save / export / import / open / delete
│       │   ├── SurroundingsScene.tsx OpenStreetMap buildings + roads as blocks
│       │   ├── MapView.tsx         Leaflet map, search, parcels, site footprint
│       │   ├── HouseViewer.tsx     UI panel, Canvas, orbit/walk switching
│       │   ├── SitePanel.tsx       Site info, house move/rotate, lot-line distances
│       │   ├── SiteOverlay.tsx     Lot lines, dimensions, north arrow in 3D
│       │   ├── HouseScene.tsx      Renders a HouseModel (walls, roof, details, AO)
│       │   ├── SiteScene.tsx       Renders the SiteModel (lawn, apron, paths, steps)
│       │   ├── Lighting.tsx        Sun, shadows, environment, tone mapping, haze
│       │   ├── SkyDome.tsx         Procedural HDR sky shader
│       │   ├── surfaceMaterials.ts Presets → three.js textures/materials
│       │   ├── meshUtils.ts        Geometry helpers (meter-scale UVs)
│       │   └── WalkControls.tsx    First-person movement + collision
│       ├── data/
│       │   ├── sample-house.json   The hard-coded HouseModel
│       │   ├── sample-project.json The site + a reference to the house
│       │   └── sampleProject.ts    Combines them into a ProjectModel
│       └── lib/
│           ├── projectModel.ts ProjectModel / SiteModel types + validation
│           ├── geo.ts          WGS84 ↔ local ENU ↔ site-frame conversion
│           ├── placement.ts    House plan frame → site frame (move/rotate), lot-fit check
│           ├── polygon.ts      Canonical polygon containment (footprint vs lot, holes)
│           ├── projectEdits.ts Pure UI edits: put house on a parcel, move/rotate
│           ├── ttlCache.ts     Bounded caches / request queues for server routes
│           ├── floorplan/      SVG → PlanDrawing → HouseModel importer (docs/FLOOR_PLAN_IMPORT.md)
│           ├── parcels.ts      ParcelProvider interface + DEMO-001
│           ├── terrain.ts      TerrainProvider interface + flat placeholder
│           ├── siteSetup.ts    Parcel → SiteModel
│           ├── geocode.ts      Place-search helpers
│           ├── mapConfig.ts    Tile provider settings from env vars
│           ├── projectDocument.ts Saved-file format, versions, migrations, validation
│           ├── projectRepository.ts ProjectRepository interface + localStorage version
│           ├── projectFactory.ts New projects
│           ├── surroundings.ts OpenStreetMap → site-frame buildings/roads
│           ├── gis/geojson.ts  GeoJSON parsing + strict validation
│           ├── gis/parcel.ts   Normalised Parcel, calculated measures, provenance
│           ├── gis/providers.ts Parcel providers (official / user / test / demo)
│           ├── gis/dem.ts      DEM tile maths, Terrarium decoding, grid sampling
│           ├── gis/demLoader.ts Browser DEM loading via /api/terrain-tile
│           ├── houseModel.ts   HouseModel types + validation
│           ├── details.ts      Window/door/roof trim detail from the model
│           ├── yardPresets.ts  Yard choices → SiteModel data (fences, gates, drain…)
│           ├── yard.ts         Fence / gate / drain geometry from the SiteModel
│           ├── ao.ts           Baked ambient occlusion
│           ├── geometry.ts     Pure HouseModel → geometry functions (no three.js)
│           ├── materials.ts    Guyana material catalogue per surface
│           ├── textures.ts     Procedural PBR texture generators (pure TS)
│           └── __tests__/      Vitest unit tests
└── backend/                    FastAPI app
    ├── app/main.py             API routes
    ├── app/models.py           Pydantic mirror of HouseModel / ProjectModel
    ├── app/schema.py           Writes/checks contract/project.schema.json
    └── tests/                  pytest tests (API + contract drift)
contract/                       Shared contract fixtures + generated JSON Schema (docs/CONTRACT.md)
ai/                             Floor-plan dataset & annotation pipeline, baseline model (ai/README.md)
    ├── ghai/                   Python package: schemas, taxonomy, CVAT, validation, NormalizedPlan → HouseModel, baseline
    ├── taxonomy/labels.v1.json Versioned label taxonomy
    ├── datasets/               Dataset root (only the registry is committed)
    └── tests/                  pytest (run by Run Checks.cmd)
docs/                           Architecture, contract, coordinates, floor-plan import, map data, persistence, GIS sources, AI
```

### How it fits together

```
ProjectModel
 ├── SiteModel  ──► SiteScene.tsx (lawn, apron, walkways, steps, ground AO)
 └── HouseModel ──► (below)

sample-house.json ──► validateHouseModel() ──► geometry.ts (pure functions)
                                                  │  wall boxes split around openings
                                                  │  roof triangles, door leaves, glass
                                                  │  2D collision blockers
                                                  ▼
                        HouseScene.tsx (meshes) + WalkControls.tsx (collision)
                                                  ▲
                        materials.ts presets ─► textures.ts ─┘  (appearance only)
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

> **Windows PowerShell:** if you see *"running scripts is disabled on this system"*, run
> `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` once, or use `npm.cmd` instead of `npm`.
> Windows PowerShell 5.1 also doesn't support `&&`, so run commands on separate lines.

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

"Show roof" in the side panel hides the roof, gable ends and ceilings so you can see the room layout from above, with room labels.

### Adding a material

Add a preset to `MATERIAL_PRESETS` in `frontend/src/lib/materials.ts`. Give it a base colour, roughness and
metalness, plus a `finish` (`roof-sheet`, `paint`, `concrete`, `tile` or `wood`) that tells `textures.ts` which
generator to use. It appears in the dropdown automatically, grouped by its `group`.

## Run the backend (optional; demo endpoints only)

The frontend bundles the sample house and does not call the backend. The current endpoints are legacy/demo
(see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)).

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
- `GET /api/projects` → list of projects
- `GET /api/projects/sample` → the sample ProjectModel (site + embedded house)
- Interactive docs: http://localhost:8000/docs

Run the tests with `pytest` from the `backend/` folder.

## Stage 4A AI preparation

Environment diagnostics, permission-gated dataset staging, offline preprocessing comparisons and proposed training gates are documented in [the Stage 4A report](docs/AI_STAGE4A_PREPARATION_REPORT.md) and [setup guide](docs/AI_STAGE4A_SETUP.md). `AI Dataset Tools.cmd` offers **P** for environment checks and **G** for preparation commands. Stage 4B training and model replacement require separate explicit approval.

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
| `source`   | Optional. Set on imported houses: file name, content hash, scale and how it was set, and the assumptions made |

The TypeScript definition in `frontend/src/lib/houseModel.ts` is canonical; the Pydantic mirror is in
`backend/app/models.py`. How they are kept in sync: [`docs/CONTRACT.md`](docs/CONTRACT.md).

## The ProjectModel / SiteModel format

A project wraps the (unchanged) HouseModel with its site. The site frame is metres, `[x, z]`, floor at y = 0, with
the street frontage facing −z. The house is placed in it by `housePlacement` (identity when absent). See
[`docs/COORDINATES.md`](docs/COORDINATES.md).

| Field                  | Meaning |
| ---------------------- | ------- |
| `site.lot.polygon`     | Lot boundary (property line); the buildable area |
| `site.lot.holes`       | Optional. Excluded areas inside the lot (the house may not overlap or touch them) |
| `site.lot.otherParts`  | Optional. Other parts of a multi-part parcel (shown, never buildable) |
| `site.ground.finish`   | Ground inside the lot: `grass`, `worn-grass` or `white-sand` |
| `site.apron.width`     | Concrete apron around the house, in meters (0 = none) |
| `site.walkways[]`      | Concrete paths: centreline `points`, `width` |
| `site.groundLevel`     | Ground height relative to the house floor (e.g. −0.15) |
| `site.pavements[]`     | Paved areas (driveway, yard slabs `slab-front` / `slab-back`): `polygon`, `finish` (`concrete` or a paver id) |
| `site.fences[]`        | Fence runs: `style` (`chain-link`, `chain-link-concrete`, `block-wall`, `block-grill`, `steel-grill`, `zinc-sheet`, `wood-paling`), `points`, `height`, `color`, optional `accentColor` (grill on block-grill) |
| `site.gates[]`         | Gates in a fence: `style`, `fenceId`, `offset` along the fence, `width`, `color` |
| `site.drain`           | Street drain: `kind` (`concrete`/`earth`), `line`, `width`, `depth`, `bridges[]` |
| `site.street`          | Road beyond the drain: `width` |
| `site.location`        | Optional. WGS84 origin of the site frame: `{ crs: "EPSG:4326", origin: { lat, lon }, elevation }` |
| `site.orientation`     | Optional. `frontBearing` (degrees clockwise from true north the frontage faces), `source` |
| `site.housePlacement`  | Optional. `{ position: [x, z], rotation }`: house plan → site (rotation in degrees clockwise) |
| `site.terrain`         | Optional. `{ provider: "flat" }` or `{ provider: "dem", grid, provenance, … }` (coarse DEM) |
| `site.parcel`          | Optional. Where the lot came from: `id`, `status` (`official`/`user`/`test`/`demo`), `label`, `source`, `provenance`, WGS84 `geometry`, `calculated` / `supplied` measures, `part`, `frontEdge` |
| `site.surroundings`    | Optional. OpenStreetMap buildings/roads converted to the site frame, with attribution |

`walkways` and `apron` are attached to the house: walkway points are in the house plan frame and move with it.

On disk, `sample-project.json` stores the site and a `houseId`. The frontend (`data/sampleProject.ts`) and the
backend (`/api/projects/{id}`) both combine it with the house file. Types: `frontend/src/lib/projectModel.ts`,
`backend/app/models.py`.

## Not yet included

See "Not implemented" at the top: AI floor-plan recognition, PDF/DXF/image import, official (government) parcel
data, survey-grade terrain, solar simulation, trees and planting, multiple floors, accounts, authentication,
payments and marketplace features are intentionally out of scope for now.
