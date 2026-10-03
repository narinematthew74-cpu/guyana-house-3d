# NormalizedPlan and the AI data formats

Three formats sit between a drawing and the app. All are pydantic models in
`ai/ghai/schemas.py`; JSON Schemas are exported to `ai/schemas/` (a test fails if they are
stale). Every format rejects unknown fields.

> Naming: the SVG importer's intermediate format (drawing primitives: lines, paths, text)
> is called **`PlanDrawing`** (`frontend/src/lib/floorplan/planDrawing.ts`). **NormalizedPlan**
> means the semantic plan described here.

## 1. Sheet annotation — `ghx.annotation/1`

One file per drawing sheet (page), in **image pixels** (x right, y down), made by a person
(CVAT import), the synthetic generator, or a model.

- `planId`, `sheetId`, `sheetKind` (floor_plan, elevation, section, roof_plan, site_plan…),
  `level` (L0 ground, L1 first floor…, roof, site), `image` {file, width, height, sha256}
- `taxonomyVersion`, `producedBy` {kind: human | model | conversion, name, tool…}
- `metresPerPixel` (null when unknown), `warnings`
- `objects[]`: `id`, `label` (taxonomy), `geometry` {type polygon|polyline|box|points,
  points}, `attributes`, optional `level` override, `confidence` (required for model output,
  normally null for humans), `reviewStatus` (unreviewed, needs_review, accepted, corrected,
  rejected), `occluded`, `note`
- `relationships[]` (optional, annotated): located_on, labels, dimension_measures,
  stair_connects_levels, same_object_across_sheets
- `defaultDimensionUnit`: only when the sheet states it (e.g. "ALL DIMENSIONS IN MM")

Validation (`ghai/validate.py`): label exists; geometry type allowed; polygons ≥ 3 points,
not self-crossing, non-zero area; boxes ordered; points inside the image (2 px slack);
attribute names/values valid; required attributes that are unknown → *needs review*;
confidence rules; relationship ends exist; taxonomy version matches.

## 2. NormalizedPlan — `ghx.normalized-plan/1`

The architectural reading of a whole plan (all sheets), built by `ghai/normalize.py`.
Still in pixels per sheet; nothing is converted to metres or "fixed" here.

| field | content |
|---|---|
| `source` | planId, producedBy kinds, taxonomyVersion, createdAt |
| `sheets[]` | id, kind, level, file, sha256, size, `scale` {metresPerPixel, status known/estimated/unknown, basis} |
| `levels[]` | id (L0…), name, index, elevationM, heightM (null unless known), sheetIds |
| `walls[]` | polygon, centre-line + thicknessPx (from the minimum-area rectangle of the band), wallType |
| `rooms[]` | polygon, name (from the room or its label), roomType |
| `doors[]`, `windows[]` | box (+ polygon), doorType / windowType |
| `stairs[]` | polygon, stairType, fromLevel, toLevel |
| `columns`, `beams`, `openings`, `slabs`, `railings`, `floors`, `ceilings` | label + geometry |
| `dimensions[]` | line, valueText, valueM |
| `text[]` | box, content, role (text, room_label, drawing_title, scale_indicator) |
| `annotations[]` | north arrow, scale, title, symbols |
| `relationships[]` | type, source, target, confidence, `origin` annotated/derived |
| `confidence` | overall (mean model confidence, or null for human work) + method |
| `warnings[]`, `reviewStatus` | |

Every object carries `id` (`<sheetId>:<objectId>`), `sheet`, `level`, `confidence`,
`reviewStatus`, `attributes`, `unknown` (required attributes still unknown) and `sourceIds`.

### Multi-storey

- A level exists when a sheet or object refers to it; levels are ordered L0 < L1 < L2 < L3 < roof.
- `sheet_shows_level` links sheets to levels; `level_above` links consecutive building levels.
- A stair drawn with direction *up* on L0 connects L0→L1; *down* on L1 connects L1→L0
  (`stair_connects_levels`, origin *derived*). With direction unknown and no from/to level,
  the stair stays unconnected — nothing is guessed.
- The same stair drawn on two sheets is two objects; linking them
  (`same_object_across_sheets`) is annotated, not inferred, in v1.

### Relationship graph (`ghai/graph.py`)

Derived deterministically from the geometry (origin `derived`); annotated edges take precedence.

| edge | meaning |
|---|---|
| `located_on` door/window/opening → wall | the item's centre lies in the wall band |
| `bounds` wall → room | a room edge runs along the wall's face |
| `contains` room → door/window/opening | the item sits on the stretch of wall that bounds that room |
| `connects` room → room or `exterior`, `via` door/opening | the rooms on both sides of a door (or one room and the outside) |
| `belongs_to` room/stair → level | |
| `labels` room_label → room | label centre inside the room; its text becomes the room name if the room has none |
| `dimension_measures` text → dimension | length text written beside a dimension line (annotated or OCR) |
| `stair_connects_levels`, `level_above`, `sheet_shows_level` | multi-storey structure |

`Graph(plan)` answers questions like `walls_of(room)`, `openings_of(room)`, `neighbours(room)`,
`rooms_on("L1")`, `stair_levels(stair)`. Doors or windows in no wall produce a warning.

### Dimensions

`PlanDimension` keeps what the drawing says and what it means:
`valueText` ("10'-6\""), `value` (10.5), `unit` (ft), `valueM` (3.2004), `parse`
(`parsed` / `unit_from_sheet` / `no_unit` / `unparsed` / `annotated_mm`), `textSource`
(annotation / ocr) and a confidence. A bare number ("3600") gets **no unit** unless the sheet
states one — then `parse` says so. Dimension lines without a value take the nearest length text
beside them. Parsers: `ghai/dimensions.py` (feet-inches with fractions, mm/cm/m, scales such as
1:100 or 1/4" = 1'-0").

### Scale

Known when the sheet has `metresPerPixel` (stated scale, scale bar, or synthetic). Otherwise
estimated from annotated dimensions (median of value_m ÷ pixel length) and marked
`estimated` with a warning; with neither, `unknown` — and conversion to metres is refused.

## 3. NormalizedPlan → HouseModel (`ghai/to_house.py`)

Deterministic, one level at a time, into the same `HouseModel` the SVG importer produces:

1. Take the level's floor-plan sheet; require a known or estimated scale.
2. Wall centre-lines × metresPerPixel → metres (x → x, image y → plan z). Snap walls within
   2° of an axis, extend/trim ends to meet neighbours, drop walls under 0.1 m.
3. `wallType` unknown → inferred exterior/interior from which sides touch rooms (or the
   convex hull), **with a warning per wall**.
4. Origin moves to the outer corner of the building (`HouseResult.origin_m` records where).
5. Doors/windows → openings on their wall (annotated relationship first, else nearest wall):
   width = extent along the wall (or the stated `width_mm`), offset = centre along the wall;
   narrower than 0.3 m, overlapping, or taller than the wall → skipped with a warning.
6. Rooms keep polygons and names; unnamed rooms become their type or "Room n".
7. Heights, sills, roof are **assumptions** (wall 2.7 m, door 2.1 m, window 1.2 m at 0.9 m,
   25° gable) listed in `house.source.assumptions`; `source.kind = "normalized-plan"`.
8. The result is checked by `validate_house` (mirrors the app's `validateHouseModel`), and a
   test loads the committed output with the app's own `readProjectDocument`.

Only one level becomes a HouseModel today because the app's HouseModel is single-storey;
the NormalizedPlan already carries the other levels for the multi-storey model (AI-8).
