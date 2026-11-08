# Architectural symbol catalog — Stage 7A

Research vocabulary; no new model predictions or production classes. 209 entries in 14 families. Unknown means unresolved, never absent.

## Coordinate and semantic contract

Retain original source label, group identity, polygon parts and holes, source image hash, pixel coordinate frame, transforms, floor/view identity, scale status and licensing. Apertures, leaf artwork, spatial use and structural role are separate. Room labels alone do not establish enclosure. Materials, load-bearing roles, roof shape and floor connections require explicit evidence. Confidence is null unless calibrated; raw model scores must be labeled.

## Wall

Structural boundary band or centerline; role/material require explicit evidence.

Variants: unspecified, solid, hatched, double_line, single_line, curved, diagonal, exterior, interior, partition, load_bearing, retaining, demolition, proposed.

Conventions: line weights; poche; dashed existing/proposed conventions vary.

Common confusions: dimension lines, cabinets, railings, hatching.

## Door

Door leaf/symbol; aperture is a separately related object.

Variants: unspecified, single_swing, double_swing, sliding, pocket, folding, pivot, revolving, overhead, fire_exit, unknown_swing.

Conventions: quarter-circle swing is common but not necessary; dashed leaves and sliding tracks.

Common confusions: window, swing arc, furniture arc.

## Opening

Traversable or glazed aperture in a supported boundary.

Variants: unspecified, door_aperture, window_aperture, open_passage, archway, wall_void, unknown.

Conventions: gap, jamb marks, lintel dashes; never require a swing arc.

Common confusions: missing wall prediction, open-plan transition.

## Window

Glazed opening symbol; frame/leaf and aperture are distinct.

Variants: unspecified, fixed, casement, sliding, awning, hopper, louver, bay, corner, ribbon, curtain_wall, skylight.

Conventions: parallel thin strokes, crosses, interrupted wall bands; convention varies.

Common confusions: door, radiator, dimension chain.

## Stair

Vertical circulation with explicit direction/level evidence when known.

Variants: unspecified, straight, l_shaped, u_shaped, spiral, curved, winder, landing, external, ramp, escalator, elevator.

Conventions: tread repetition, break lines, up/down arrows; spiral center not a column assumption.

Common confusions: hatching, shelving, repeated windows.

## Column

Independent support footprint; structural material is unknown unless stated.

Variants: unspecified, square, rectangular, circular, irregular, pier, pile, pilaster.

Conventions: filled/outlined circles or rectangles; grid intersections are context only.

Common confusions: wall junction, furniture leg, filled symbol.

## Roof

Roof-plan/elevation evidence; not inferable from every floor plan.

Variants: unspecified, gable, hip, flat, shed, mansard, ridge, valley, eave, parapet, dormer, skylight, gutter, downpipe, slope_arrow.

Conventions: ridge/valley/slope arrows; dashed overhangs on floor plans.

Common confusions: floor boundary, site line, dimension leader.

## Room

Spatial region; enclosure, use and floor registration are separate attributes.

Variants: unspecified, living, bedroom, kitchen, bathroom, toilet, dining, office, hall, corridor, entry, storage, closet, utility, laundry, garage, sauna, service, commercial, meeting, retail, classroom, unknown.

Conventions: room names, floor finishes and boundaries; names are not sufficient geometry.

Common confusions: outdoor area, merged open-plan space, disconnected room island.

## Open Area

Partially bounded or outdoor space; do not invent enclosing walls.

Variants: unspecified, porch, veranda, balcony, terrace, courtyard, patio, undercroft, carport, open_plan, garden, unknown.

Conventions: railings/posts instead of walls; shared open transitions.

Common confusions: interior room, missing segmentation, building footprint.

## Fixture

Installed architectural or plumbing object; does not itself define a partition.

Variants: unspecified, toilet, basin, sink, shower, bathtub, urinal, bidet, floor_drain, cooktop, oven, refrigerator, dishwasher, washing_machine, dryer, sauna_bench, fireplace, chimney, water_heater, counter, cabinet, electrical_panel, light, switch, socket, hvac, duct, fan.

Conventions: plan-view pictograms, abbreviated labels, fixture-specific arcs.

Common confusions: wall bands, window rectangles, stair treads.

## Furniture

Movable furniture evidence; no automatic structural interpretation.

Variants: unspecified, bed, sofa, chair, armchair, table, dining_table, desk, wardrobe, shelf, bench, stool, bookcase, tv, rug, unknown.

Conventions: faint/thin outline, rounded cushions, repeated seating; built-in status may be unknown.

Common confusions: partitions, stairs, plumbing fixtures.

## Annotation

Nonstructural drawing information; preserve overlap with structural evidence.

Variants: unspecified, text, room_label, linear_dimension, angular_dimension, dimension_chain, extension_line, leader, scale_bar, scale_text, north_arrow, grid, level_marker, section_marker, elevation_marker, detail_marker, hatch, revision_cloud, break_line, title_block, legend, door_tag, window_tag, sheet_boundary.

Conventions: metric/imperial notation, rotated text, decimal commas, ticks/arrowheads; not a universal legend.

Common confusions: walls, columns, curved rooms, fixtures.

## Site

Site-plan context; separate from building-floor geometry.

Variants: unspecified, boundary, fence, gate, path, driveway, road, parking, tree, contour, drainage, septic, water_tank, well, pool, retaining_wall.

Conventions: dashed setbacks, contours, tree circles and utility abbreviations.

Common confusions: exterior walls, rooms, roof lines.

## Structure

Other building evidence requiring explicit category and provenance.

Variants: unspecified, beam, foundation, slab, railing, balustrade, shaft, void, expansion_joint, unknown.

Conventions: overhead dashes, section hatching, safety rails; floor/view identity matters.

Common confusions: wall, window, room hole, annotation.

## Regional and source conventions

Guyanese/Caribbean review should explicitly cover verandas, raised floors and undercrofts, exterior stairs, concrete columns, louver windows, timber partitions, and mixed metric/imperial dimensions. These are vocabulary requirements, not claims of validated regional recognition. No new permissioned regional corpus was available for this stage. Color does not consistently encode classes. Photographed/skewed, scanned, site, roof, elevation and multi-storey sheets require registration and view identification before geometric comparison.

## CubiCasa mapping

The adjacent machine-readable mapping inventories every observed source group label, including unsupported decorative and UI groups. Native Door and Window polygons map to apertures, not inferred swing leaves. Outdoor subtypes retain outdoor status. OpenToBelow maps to a void. Placeholder appliances remain unknown. Original geometry stays in the unchanged conversion, referenced by its hash; no annotation is rewritten. Unknown/unspecified subtypes need review. Raw group counts and converted polygon-part counts must not be interpreted as unique architectural object counts.

Files: `ai/taxonomy/architectural-symbols.stage7a.v1.json`, `ai/taxonomy/cubicasa-stage7a-mapping.v1.json`. Existing `labels.v1.json` is unchanged. Research source rights remain CC BY-NC-SA 4.0; no commercial deployment authorization is inferred.

The separate local semantic view `.verification/stage7a/mapped-annotations.jsonl` contains all 4,976 validated converted examples and 311,211 polygon parts. `ai/tools/stage7a_map_annotations.py` preserves geometry, holes, attributes, grouping, source hashes and official splits, then checks them in a streamed round trip. See `.verification/stage7a/mapping-validation.json`. Coarse or unspecified mappings are not fine-grained recognition. Decorative/unconverted source groups stay in the original source and label inventory; they are not invented as polygon instances. This view is not admitted to training.
