# Floor-plan import (SVG), Milestone 8

The importer turns an SVG floor plan into the app's canonical `HouseModel`. It is **deterministic**: it follows
fixed, documented rules, and it does not use AI, computer vision, OCR or guesswork. When a drawing doesn't match a
rule, the importer reports what it skipped and imports nothing for that part. It never makes up a wall, an opening,
a room, a dimension or a scale.

- In the app: press **Import floor plan** in the top bar, choose an `.svg`, and review the result. Calibrate the
  scale if the importer asks. Then tick the review box and press **Apply to house**.
- In code: call `importSvgFloorPlan(text, options)` in `frontend/src/lib/floorplan/importSvg.ts`. It is a pure
  function with no DOM and no network access.

## Pipeline

```
SVG text
  │  parseSvg()                 xml.ts, svgDocument.ts: safe XML parser, limits, viewBox, width/height, CSS classes
  ▼
SvgDocument
  │  normalizeSvgGeometry()     svgNormalize.ts, svgTransform.ts, svgPath.ts: transforms, styles, curves → primitives
  ▼
PlanDrawing                     planDrawing.ts: paths, arcs, circles, texts in drawing units (y down); no SVG syntax
  │  extractDimensions()        dimensions.ts
  │  determineScale()           scale.ts: declared / dimensions / manual, never guessed
  │  planToMetres()             the ONE drawing-units → metres conversion
  │  detectWalls()              walls.ts
  │  detectOpenings()           openings.ts
  │  detectRooms()              rooms.ts: wall-graph faces, exterior walls, labels
  ▼
toHouseModel()                  toHouseModel.ts: ids, origin, assumptions, validateHouseModel
  ▼
FloorPlanImportResult           house + scale + dimensions + features + warnings + errors, for review
  ▼  (user reviews and applies)
projectWithImportedHouse()      projectEdits.ts: validated; the project is unchanged if anything fails
```

Every later source should produce a `PlanDrawing` and reuse everything below it:

- a vector-PDF adapter would flip PDF's y-up axis to y-down in its own adapter;
- a DXF adapter would do the same for its own format;
- raster/scanned plans go through the separate AI dataset pipeline (`ai/`, [AI_NORMALIZED_PLAN.md](AI_NORMALIZED_PLAN.md)),
  which produces labelled shapes and a semantic `NormalizedPlan`, then the same `HouseModel`.

No second house representation exists. Three.js only renders the `HouseModel`.

## Supported SVG

| Feature | Support |
| --- | --- |
| `<line>`, `<polyline>`, `<polygon>`, `<rect>` | Yes. Rounded `rx`/`ry` corners are read as sharp corners, with a warning. |
| `<path>` | All commands: `M L H V C S Q T A Z`, absolute and relative. Curves are flattened into 16 segments. A circular arc (from `A`, or a Bézier curve whose points lie on one circle to within 0.5 %) is also kept as an arc, for door swings. |
| `<circle>`, `<ellipse>` | Circles are kept as circles. Ellipses, and circles under non-uniform scaling, become polygons. |
| `<text>` with `<tspan>` | Yes. The text is placed at its first `x`/`y`, and whitespace is collapsed. |
| `<g>`, `<a>` | Treated as groups. Links are never followed. |
| `transform` | `matrix`, `translate`, `scale`, `rotate` (including a rotation centre), `skewX`, `skewY`. Lists and nested groups are applied in SVG order. |
| Styles | The `stroke`, `stroke-width`, `fill`, `display` and `visibility` attributes; inline `style`; `<style>` rules with **single-class** selectors (`.wall { … }`). Stroke and fill are inherited from groups. |
| Units | `viewBox`; `width`/`height` in px, pt, pc, mm, cm or in (these give the paper size only). |

**Not supported:**

- These are skipped and listed in the result:
  - `<use>` references are not expanded;
  - `<image>` is never loaded;
  - `<foreignObject>`;
  - `<script>` is never run;
  - nested `<svg>`;
  - `<textPath>`;
  - `<switch>`;
  - unknown elements;
  - invalid transforms.
- `<defs>`, `<symbol>`, gradients, patterns, masks, markers and filters are ignored, because they don't draw
  anything themselves.
- `clip-path` is ignored, with a warning. The full geometry is read.
- `display:none` and hidden elements are skipped, with a count.
- A stroke with `vector-effect: non-scaling-stroke` has no measurable width, so it is ignored for wall thickness.
- `%` lengths are not supported.
- CSS other than single-class rules is ignored, with a count.

## Coordinates

```
SVG user space (x right, y DOWN), after all transforms = "drawing units"      (PlanDrawing)
   │  × metresPerUnit                         planToMetres(): the only scale step, no axis flip
   ▼
plan metres (x right, z = drawing y)                                          (detectors)
   │  − origin (the walls' outer corner)      toHouseModel()
   ▼
HouseModel plan frame (metres, [x, z]; seen from above, −z is the top)      (canonical)
   │  housePlacement (position, clockwise rotation)    docs/COORDINATES.md
   ▼
site frame = Three.js world (+y up)
```

- No axis inversion is needed. The HouseModel plan frame, seen from above, has −z at the top, just as SVG has −y at
  the top. So the drawing is never mirrored. The top of the drawing becomes the side of the house that faces the
  street (−z) when the house is first placed; rotate the house on the lot if the drawing's front is elsewhere.
- The origin is deterministic: `(0, 0)` is the outer corner of the walls, the same corner `exteriorBounds` gives.
- Floor-plan coordinates are local and architectural. Geographic coordinates never enter this pipeline.

## Scale

The importer keeps three things apart:

- **drawing units**, the SVG user units;
- **paper size**, from `width="420mm"` plus a `viewBox`;
- **real-world metres**.

It never assumes that one unit is one metre. Paper size is **never** used as the building's size.

Scale sources, in order:

1. **Manual calibration.** In the review screen, pick a line whose length you know and enter its real length. This
   gives `metresPerUnit = real ÷ drawn`.
2. **Declared in the file**, on the root `<svg>`:
   - `data-plan-units="mm|cm|m|in|ft"` means one drawing unit is one of these units in reality (a 1:1
     model-space export);
   - `data-plan-scale="1:100"` with a physical `width` (mm, cm, in, pt or pc) and a `viewBox` means
     real size = paper size × 100.
3. **Dimensions.** Each dimension's stated length is divided by its drawn length. All parsed dimensions must agree
   to within 1 %.

If the declared scale and the dimensions differ by more than 2 %, or the dimensions disagree with each other, the
status is `conflict`. With no source at all it is `unknown`. In both cases the result is `needs-scale`: no house is
built until you calibrate.

## Roles: how the importer knows what a shape is

Only shapes whose **own or ancestor** names mark them are interpreted. The names checked are `data-role`,
`data-layer`, `inkscape:label`, `id` and `class`. Matching uses whole words, case-insensitively, with trailing
digits ignored:

| Role | Words |
| --- | --- |
| wall | `wall`, `walls` (e.g. `A-WALL`, `walls`, `wall-3`) |
| door | `door`, `doors` |
| window | `window`, `windows`, `glaz`, `glazing` (e.g. `A-GLAZ`) |
| room | `room`, `rooms` |
| dimension | `dimension`, `dimensions`, `dim`, `dims` |

- Unmarked geometry is never turned into walls, doors, windows or rooms.
- A drawing with no wall-marked shapes is refused, with an explanation.
- A name that mentions two roles (e.g. `id="wall" class="door"`) is ignored, with a warning.
- A shape's **symbol** is itself when it carries the role, otherwise its innermost enclosing group. The parts of one
  door, window or dimension are kept together by symbol.

## Walls (`walls.ts`)

Tolerances: 5 mm and 0.5°. A plausible wall thickness is 0.05–0.6 m.

- **C: filled thin rectangle.** A filled 4-corner rectangle whose short side is a plausible thickness, and whose
  long side is at least twice that. It becomes one wall along the long axis; thickness = the short side.
- **B: thick stroke.** A stroked line, polyline or outline whose stroke width is a plausible thickness. Each
  straight edge becomes a wall centre-line; thickness = the stroke width. A stroke wider than 0.6 m is reported,
  not used.
- **A: face lines.** Thinner lines are wall faces. Two parallel lines 0.05–0.6 m apart become one wall on their
  midline, with thickness = their separation, when they overlap by at least 50 % and their ends are no further
  apart than the separation.
  - Lines are paired nearest first, longest first, so each face pairs with its own wall's other face, not a wall
    across a corridor.
  - A long face may pair with several shorter pieces on the opposite face (a face broken where another wall joins).
  - Lines with no partner are counted and reported.

**Cleanup.** It runs before pairing, is conservative, and every step is counted in `result.cleanup`:

- edges shorter than 5 mm are removed;
- direction is normalised;
- exact duplicates (including reversed ones) are removed;
- collinear pieces that overlap or touch are merged, but **only when their stroke widths are equal**.

Nothing else is repaired. Gaps are not closed, near-misses are not snapped, and walls are not extended.

**Junction snapping.** A wall end that lies inside another wall is moved onto that wall's centre-line. "Inside"
means the end is within half the other wall's thickness + 5 mm of where the two centre-lines cross. This closes L
corners and T-junctions, because HouseModel walls meet at centre-lines. Walls meeting at less than 10° are not
snapped.

Walls shorter than 0.1 m are dropped, with a warning.

## Doors and windows (`openings.ts`)

**Door.** A door is read from a door symbol with a circular swing arc:

- the arc sweeps 90° ± 5°;
- its radius is 0.5–1.5 m;
- its centre (the hinge) and one end (the closed leaf) lie on a wall and run along it;
- its other end (the open leaf) is off the wall.

Width = the radius. The swing side comes from the open end. An arc that is off a wall, has the wrong sweep or size,
or could be closed at either end is reported and not imported. So is a door symbol with no arc.

**Window.** A window symbol is split into clusters of touching parts. A cluster is imported when every point lies
inside one wall's thickness band and the cluster runs along that wall to within 2°. Width = its extent along the
wall.

**Opening in a wall.** When a door or window sits in the gap between two collinear wall pieces of equal thickness,
the pieces are joined into one wall and the gap becomes the opening.

- A window must cover the whole gap.
- A door leaf may be hinged at one jamb and cover part of the gap. That is how double doors (two arcs) become two
  adjacent doors.
- A gap with no symbol stays a gap; it may be a passage.

**Hinge side.** HouseModel hinges a door at `offset − width/2`, the wall-start side. The importer turns each wall
so that the drawn hinges are kept. If one wall has doors hinged on both sides, some are shown on the other jamb,
with a warning.

**Heights.** A floor plan has no heights. Door height (2.1 m), window height (1.2 m) and the HouseModel's default
sill (0.9 m) are **assumptions**. They are listed in the review screen and in `house.source.assumptions`.

## Rooms (`rooms.ts`)

- The wall centre-lines are split where they meet or cross, forming a planar graph.
- Every bounded face of 0.05 m² or more is a room outline. It follows the wall centre-lines, like the hand-written
  sample house. Irregular (non-rectangular) outlines are preserved exactly: only spikes and collinear midpoints are
  removed.
- A wall is **exterior** when one of its sides borders the outside face.
- If the drawing has closed shapes marked as rooms, their outlines are used instead of the faces.
- **Names** come from texts whose anchor lies inside the room:
  - measurement or area texts (`12'-6"`, `3.5 m`, `12 m²`, `10' x 12'`) and dimension texts are excluded;
  - several labels in one room are joined in reading order, with a warning;
  - label text is kept as written, including its case; only whitespace is collapsed;
  - a room with no label is named `Unnamed N` and flagged in the review.
- Walls that enclose nothing give no rooms.

## Dimensions (`dimensions.ts`)

A dimension symbol (a group marked as a dimension) with **exactly one** text is one dimension. Its dimension line
is the longest straight edge in the group; extension lines and ticks are shorter. A group with several texts is
reported as unresolved (group each dimension separately).

Supported text formats:

- feet and inches:
  - `10'-0"`, `12'-6"`, `12' 6"`, `12'6"`;
  - `10'`, `6"`;
  - `12'-6 1/2"`, `1/2"`;
  - `3 ft 6 in`;
  - typographic `′ ″ ’ ”`;
- metric with a unit: `3000 mm`, `3000mm`, `300 cm`, `3.5 m`.

Not supported: numbers without a unit, comma separators (`3,500`, which is ambiguous), and ranges or products.
These are shown as "not a supported format" and never used for scale.

Each dimension is recorded as `{ start, end, drawingLength, text, measured: { metres, unit } | null, source }`,
where `source` is `deterministic` or `unresolved`.

## HouseModel mapping (`toHouseModel.ts`)

- Walls become `walls[]` (`w1…`, in geometric order), with `exterior` from the room graph.
  - `defaults.wallThickness` is the most common thickness; other walls carry their own `thickness`.
  - `defaults.wallHeight` is an assumption (the current house's wall height when imported from the app).
- Doors and windows become `openings[]` (`d1…`, `win1…`), with `offset` from the wall start and `width`.
  - Openings that would run past a wall end, or overlap another opening, are dropped with a warning.
- Rooms become `rooms[]` (`r1…`).
- The roof is an assumption (the current house's roof when imported from the app).
- **One small model addition:** the optional `HouseModel.source` records where the house came from and what was
  assumed:

  ```
  source: { kind: "svg-import", fileName, contentHash, importedAt, metresPerUnit, scaleBasis, assumptions[] }
  ```

  It is backwards-compatible (absent on existing houses), mirrored in Pydantic, and covered by the contract
  fixtures ([CONTRACT.md](CONTRACT.md)).
- The result must pass `validateHouseModel`. If it doesn't, the import status is `failed` and no house is returned.

## Import result

`FloorPlanImportResult`:

- `status`: `failed`, `needs-scale` or `ready`;
- `house`;
- `source` (file name, bytes, elements, content hash);
- `plan` (the PlanDrawing);
- `scale` (status, metres per unit, basis, candidates);
- `dimensions`;
- `frame` (drawing units → house coordinates);
- `features` (per wall, opening and room: the rule that found it, bridged or not, labels);
- `cleanup` counts;
- `calibration` candidates;
- `unsupported`;
- `warnings` and `errors`;
- `requiresReview`.

`ready` means that a valid HouseModel was built. It does **not** mean that the house is architecturally complete:
`requiresReview` is always true for a built house.

## Safety: a failed import can't corrupt a project

- The importer never touches a project. It returns data only.
- **Apply to house** is disabled until the status is `ready` and you tick "I have checked…".
- Applying goes through `projectWithImportedHouse`, which:
  - validates the house;
  - re-fits the site: on a parcel, the house is placed where it fits (refused if it fits nowhere); on the local
    site, the lot is re-sized around the house; front walkways are re-derived from the new front doors;
  - validates the whole project.

  On any failure the project is returned unchanged and the reason is shown. The workspace then runs its normal
  validated `change()`, which refuses invalid projects and autosaves only valid ones.
- Applying replaces the current house in the open project; the dialog says so. To keep the old house, create a new
  project first.

## Security

- The SVG is parsed by our own XML parser (`xml.ts`), never by the browser's DOM, and it is never inserted into the
  page.
  - DOCTYPEs with an internal subset (entity declarations) are refused.
  - Only the five predefined entities and numeric character references are decoded, so entity-expansion attacks are
    impossible.
- Scripts, event attributes (`onclick`…), `<foreignObject>`, `<image>` and `<use>` are never read or run. No URL in
  the file is ever fetched.
- The review preview is drawn by React from the importer's own numbers and strings, and text is escaped.
- Limits (`limits.ts`): each one is reported by name when it is hit.

  | Limit | Value |
  | --- | --- |
  | File size | 5 MB |
  | Elements | 20 000 |
  | Nesting depth | 64 |
  | Commands per path | 20 000 |
  | Points after flattening curves | 200 000 |
  | Wall-layer edges | 5 000 |
  | Characters per text | 200 |

  Wall pairing groups lines by angle and offset first; pairing, junction snapping and the room graph's
  intersection test are at most O(walls²), which the wall-edge limit bounds.

## Example

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10000 8000" data-plan-units="mm">
  <g id="walls" fill="none" stroke="#000" stroke-width="200">
    <rect x="100" y="100" width="9800" height="7800"/>
  </g>
  <g id="doors" fill="none" stroke="#000" stroke-width="20">
    <g><path d="M 3000 100 L 3000 -800 A 900 900 0 0 1 3900 100"/></g>
  </g>
  <text x="4500" y="4000">LIVING</text>
</svg>
```

This gives four 0.2 m exterior walls (a 10 m × 8 m house), one 0.9 m door, and one room named "LIVING". The test
fixtures in `frontend/src/lib/__tests__/fixtures/floorplans/` show every supported pattern.

## What M8 does not recognise

- Unmarked drawings: there are no layer or group names to go by.
- Walls drawn in ways other than A, B and C:
  - hatch-only walls;
  - curved walls (arcs in the wall layer are flattened into straight pieces, not paired);
  - walls whose faces don't overlap by 50 %;
  - mitred corners with unequal face lengths beyond the separation.
- Door symbols other than a 90° arc, such as sliding or pocket doors, openings shown only as a gap, or doors in a
  flat layer without an arc.
- Windows drawn outside the wall band, or in plan-view bays.
- Room names from anything but text inside the room; multi-storey plans, stairs, levels and floor elevations.
- Furniture, fixtures, hatches and annotations other than dimensions: they are kept in the PlanDrawing but not
  interpreted.
- Vector PDF and DXF: future milestones that would reuse the PlanDrawing. Scanned/raster plans: see the `ai/`
  pipeline ([AI_ROADMAP.md](AI_ROADMAP.md)).

## Next steps (M8.1 / M9)

- A vector-PDF adapter that produces a PlanDrawing (same detectors).
- An editable review: accept or reject individual walls, openings and rooms; drag to fix; choose a door's hinge
  side.
- Two-point calibration by clicking on the preview.
- Roof and height editing for imported houses (today these are assumptions).
- Optional role mapping in the UI, for drawings whose layer names aren't in the vocabulary (e.g. "these lines are
  walls").
