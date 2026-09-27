# Project persistence

Milestone 6 saves projects in the browser, and can export them to and import them from files.

## Source of truth

`ProjectModel` (`frontend/src/lib/projectModel.ts`) is the only thing saved. The Three.js scene is always
rebuilt from it:

```
ProjectModel ──► applyYardOptions() ──► SiteScene / HouseScene / SurroundingsScene (Three.js)
```

| Saved in the ProjectModel | Where |
| --- | --- |
| Name, id | `project.name`, `project.id` |
| The house | `project.house` (HouseModel, unchanged format) |
| Wall / floor / roof finishes | `project.finishes.materials`: **catalogue ids**, never texture data |
| Yard choices: lot preset, fences, chain-link height, gate, wall & steel paint, drain, driveway, yard slab, paths, path width, side path | `project.yard` |
| Lot, ground treatment (`ground.finish`), apron width, walkways, ground level | `project.site` |
| Location (lat/lon), front bearing, demo/official parcel info | `site.location`, `site.orientation`, `site.parcel` |
| House position and rotation | `site.housePlacement` |
| Neighbouring buildings and roads (OpenStreetMap, ODbL) | `site.surroundings`, in site-frame metres, with source, date and attribution |

Fences, gates, drain bridges, driveway, yard slabs and path paving are **derived** from `project.yard` plus the site by
`applyYardOptions()`. Saving the choices rather than the generated geometry keeps a single source of truth, and
the derivation is deterministic. A test checks that it rebuilds identically after a reload.

**Not saved in the project:**

- **Camera pose.** This is presentation state, stored separately per project (`ViewStateStore`).
- **Orbit/walk mode, Day/Night, roof and fence toggles, and overlay toggles.** These are UI state.
- **Three.js objects.** Never saved.
- **Texture images.** Never saved; the project refers to materials by catalogue id.

## Storage

```
ProjectRepository (interface: list / load / save / delete)
 └── LocalProjectRepository ── KeyValueStore ── window.localStorage
     (future: CloudProjectRepository behind the same interface)
```

The UI never calls `localStorage` directly. `ProjectWorkspace` only uses the repository.

localStorage keys:

| Key | Contents |
| --- | --- |
| `gh3d:project:<id>` | The project document |
| `gh3d:index` | The project list (rebuilt from the documents if it gets damaged) |
| `gh3d:view:<id>` | Camera for that project |
| `gh3d:last` | The last-opened project |

**Why localStorage.** A project is roughly:

- 8 KB with no surroundings;
- 50–150 KB with OpenStreetMap surroundings.

That is well inside the ~5 MB per-site quota. localStorage writes synchronously, so the last edit is also
written when the page closes. If the storage is full, the app says so ("Save failed") and suggests exporting.
If projects outgrow localStorage, an IndexedDB-backed `KeyValueStore` or repository can replace it without
touching the UI.

Projects stay in this browser on this computer. Clearing site data deletes them, so **export a file** to keep
a backup.

## Autosave

1. Any edit (placement, materials, yard, parcel, rename, surroundings) marks the project dirty.
2. The project is saved 0.8 s after the last change.
3. Closing or reloading the page (`pagehide` / `beforeunload`) saves immediately.

The header shows the save status: Saved, Unsaved changes, Saving… or Save failed. There's no undo/redo yet.
Each save is a full `ProjectModel` snapshot, so a future undo stack can sit on top of the same model without
changing storage.

## File format and versions

An exported file is named like `My-Georgetown-House.project.json`:

```json
{
  "kind": "guyana-house-3d/project",
  "projectSchemaVersion": 1,
  "savedAt": "2026-09-24T12:00:00.000Z",
  "project": { "schemaVersion": 1, "id": "p-…", "name": "…", "site": {}, "house": {}, "finishes": {}, "yard": {} }
}
```

This is how a file is read (`projectDocument.ts`):

1. **Size check.** Files over 5 MB are refused.
2. **`JSON.parse` only.** Nothing in a file is ever executed.
3. **Version detection.** A bare ProjectModel with no wrapper (the older format, e.g. `sample-project.json` style)
   is version 0.
4. **Newer versions are refused**, with a message to update the app. The app never guesses.
5. **Migrations run one version at a time.** `MIGRATIONS[v]` upgrades version *v* to *v+1*. Add a new entry for
   each schema change and never edit an old one.
6. **Structural check.** Types and finite numbers, before any model logic runs.
7. **Model rules** (`validateProjectModel`), e.g. the house must be inside the lot.

If a stored project fails to load, it is **left untouched** and the app shows the reasons. Unknown fields are
kept and saved back, not dropped.

If a material id or yard choice isn't known to this version, the saved value is kept. The scene shows the
default instead, with a warning. The same applies to photo textures that aren't downloaded: they fall back to
the procedural material.

**Importing** checks the file first. If a project with the same id already exists, you choose **Replace it** or
**Keep both** (the copy gets a new id).
