# Phase 1 — Product / UI foundation (historical milestone)

This document describes the original UI milestone. Current image AI import, multi-storey support and annotation review are described in the root README and AI review documentation. Optional account/cloud integration is described in `PUBLIC_DEPLOYMENT.md`.

Phase 1 puts a simple application shell around the existing viewer, and builds the structure that the future AI
and the full object editor will plug into. **No AI is implemented.** Every screen shows only what really works;
anything planned is labelled "Not yet" or "Coming later".

## UI structure

```
AppShell (components/shell/AppShell.tsx) — slim sidebar + one section at a time (#hash)
├── Home            HomePage.tsx        New project · Upload plans · Open a project · recent projects · feature cards
├── New Project     NewProjectPage.tsx  name · project type · drawing package · create
├── My Projects     ProjectsPage.tsx    open · export · delete (confirm) · empty state
├── Editor          ProjectWorkspace    the existing Map / 3D workspace (unchanged underneath)
│                   └── HouseViewer     + view toolbar, hover → Edit, inspector
├── Material Library LibraryPage.tsx    browse the catalogue by category
├── AI Plan Assistant AssistantPage.tsx honest placeholder + the planned pipeline
└── Settings        SettingsPage.tsx    where data lives · accounts later · about
```

- **Routing.** Sections live in the URL hash (`#home`, `#new`, `#projects`, `#editor`, `#library`, `#assistant`,
  `#settings`), so back/forward and reload work without a router change. The editor is mounted only while it is
  shown (no 3D rendering in the background); it saves the last edit when you leave it.
- **Storage.** The shell and the workspace share one `ProjectRepository` (browser storage), so opening a project
  from My Projects or creating one on New Project simply sets it as the last project and opens the editor.
- **States.** `States.tsx` has the shared empty ("No projects yet"), loading and error ("Something went wrong" +
  Try again) states used by every page.
- **Responsive.** The sidebar collapses to icons in the editor and becomes a bottom bar on phones. The editor is
  designed for desktop first.

## Editor

- **View toolbar** (over the 3D view): Orbit / Walk, Day / Night, Roof, Fences, Reset view, and the **Level**
  selector. The level selector lists `houseLevels(house)` (lib/levels.ts): only "Ground floor" today.
- **Hover → Edit.**
  - Pointing at an object outlines it and shows a chip, e.g. "Exterior wall · Edit".
  - Clicking the object, or the chip's Edit button, selects it and opens the inspector. A drag (orbiting) never
    selects.
  - Esc closes the inspector.
  - Only in Orbit mode.
- **Inspector** (`Inspector.tsx`, right-hand side): renders the fields that `lib/inspector.ts` defines for the
  selected object.
  - Editable fields change the ProjectModel directly, so the 3D view updates at once. Every change is still
    validated by the workspace.
  - Everything else is shown read-only.
- **Left panel:** the existing site, materials and yard controls are unchanged.

## DesignObject integration point

`lib/designObjects.ts` turns the structured project (HouseModel + resolved SiteModel + house placement) into
**DesignObjects**. Each has:

- a reference `{ kind, id }`;
- a label;
- a level (a building level, or `"site"`);
- pick shapes in the site frame: oriented boxes and horizontal areas.

Picking (`pickDesignObject`) is a ray test against these shapes, not against Three.js meshes. So:

- hover and selection work the same for every kind, whatever the renderer draws;
- Three.js stays a rendering layer; nothing is read back from it;
- a new object kind needs three things: an entry in `collectDesignObjects`, an inspector definition in
  `inspectorFor`, and a renderer.

| Kind | Source | Editable today |
| --- | --- | --- |
| wall | `house.walls` | finish (all walls); size and position read-only |
| window / door | `house.openings` | width, height, sill (windows), leaf / swing (doors), all checked against the wall |
| room | `house.rooms` | name, floor finish (all floors) |
| roof | `house.roof` | roof sheets |
| fence / gate | yard options → `site.fences` / `site.gates` | style, chain-link height, driveway gate, steel paint |
| drain / bridge | `site.drain` | drain type |
| driveway / slab / path | `site.pavements` / `site.walkways` | surface, yard slab, path width |
| apron | `site.apron` | width |
| lot | `site.lot` + `site.ground` | ground treatment (the boundary is changed on the Map) |

Planned kinds (`FUTURE_DESIGN_OBJECT_KINDS`) are floor, ceiling, stair, railing, column, beam, plant, tree and
outdoor structure. They need the HouseModel to describe them first.

Finishes are still per surface (all walls / all floors / the roof), and the inspector says so. Per-object
finishes are the next step, together with the material library.

## Future AI integration point

1. **Input:** the **drawing package** (`lib/drawingPackage.ts`).
   - A project's plans are a set of related sheets: floor plans per level, elevations, sections, roof, site,
     fence and drainage plans.
   - `ProjectModel.drawings.sheets[]` records each sheet's metadata (file name, format, hash, and what it was
     used for). It never stores the file.
   - Today only an **SVG ground-floor plan** can be read, by the deterministic importer (`lib/floorplan`), with
     its review step.
2. **Output:** the AI step's job is to produce a reviewed **HouseModel + SiteModel**, the same structures the
   importer and the map already produce.
3. **Editing:** from there, DesignObjects, the inspector and the 3D view work unchanged. No renderer or UI rework
   is needed.
4. **Placeholder:** the AI Plan Assistant page shows the planned pipeline and never pretends a step works.

## Data changes (small, optional, backwards compatible)

- `ProjectModel.brief?: { projectType }`: single-, two-, three- or multi-storey, or other. For multi-storey
  types, the UI says only the ground floor is modelled for now.
- `ProjectModel.drawings?: { sheets: DrawingSheet[] }`: drawing-package metadata.
- Both are mirrored in the backend (pydantic) and the contract fixtures. Older files load unchanged.

## Not implemented (on purpose)

- AI or plan recognition of any kind: OCR, computer vision, PDF/PNG/JPG reading, image-to-3D.
- Multi-storey houses: there is a level selector, but only one level exists.
- Moving, rotating or resizing walls; a Move/Rotate/Measure tool rail. The inspector shows those values read-only.
- Per-object finishes, window and door products, stairs, columns, landscaping objects.
- Accounts, cloud save, sharing, payments, marketplace, estimating, permits, government parcel data.
