# Coordinate systems

Raw latitude/longitude never enter the Three.js scene. Every conversion goes
through `frontend/src/lib/geo.ts` and `frontend/src/lib/placement.ts`, and
both are unit-tested (`geo.test.ts`, `placement.test.ts`).

```
 Geographic (WGS84 lat/lon, EPSG:4326)          ← map, parcels, search
        │  geoToEnu / enuToGeo      (origin = site.location.origin)
        ▼
 Local ENU (metres East / North / Up of the origin)
        │  enuToSite / siteToEnu    (site.orientation.frontBearing)
        ▼
 Site frame  = Three.js world                   ← SiteModel, lot, yard, terrain
        ▲
        │  houseToSite / siteToHouse (site.housePlacement)
 House plan frame                               ← HouseModel (never modified)
```

## 1. Geographic

WGS84 degrees, `{ lat, lon }`, plus an optional ground elevation (m above
mean sea level) in `SiteModel.location`. Only `EPSG:4326` is accepted. The
map (Leaflet) works in these coordinates; Web Mercator is only its display
projection.

## 2. Local ENU

A flat tangent plane at the site origin: metres East (`e`) and North (`n`).
The conversion uses the WGS84 ellipsoid's metres-per-degree at the origin
latitude (`metersPerDegree`). Tested against the ellipsoid radii of curvature
to within 0.5 m per degree (0.0005 %). Over a house lot the error is far below
a millimetre, and it stays under a centimetre within about 1 km of the origin.
It is not meant for distances of many kilometres; use a proper projection
(e.g. UTM zone 21N, EPSG:32621, which covers most of Guyana) if that is ever
needed.

## 3. Site frame (= Three.js world)

- Units: metres. `+y` is up. The house's finished floor is `y = 0`. The natural
  ground is at `site.groundLevel` (−0.15 m by default).
- Points in `SiteModel` are `[x, z]`.
- **The lot's street frontage faces `−z`.** Looking down from above with `−z` at
  the top of the screen, `+x` is to the right. From the street, looking into the
  lot, `+x` is on your left.
- `site.orientation.frontBearing` ties this frame to the compass. It is the
  direction the frontage faces, in degrees clockwise from **true** north
  (0 = faces north, 90 = east). With bearing θ:

  ```
  x =  e·cosθ − n·sinθ          e =  x·cosθ − z·sinθ
  z = −(e·sinθ + n·cosθ)        n = −x·sinθ − z·cosθ
  ```

  With θ = 0, `+x` is east and `−z` is north — an ordinary north-up map.
- A site without a location has no known orientation. The app then assumes
  θ = 0 and labels it "assumed". This matches how the sun was aimed before
  Milestone 5, so existing projects render exactly as before.
- `site.lot`, pavements, fences, gates, drain and terrain are in this frame.
  `site.apron` and `site.walkways` are attached to the house (see below).

### Origin for parcels with real boundaries (Milestone 7)

For a GIS parcel (GeoJSON test, user or official data), `siteFromGeoParcel` (lib/siteSetup.ts):

1. Takes the outer ring of the largest polygon part.
2. Converts it to ENU metres on a tangent plane at the parcel's centroid.
3. Uses the chosen **street-frontage edge** (`parcel.frontEdge`; a guess until the user confirms it):
   - **origin** = the midpoint of that edge (WGS84 is stored in `site.location`);
   - **frontBearing** = the edge's outward normal.
4. Converts every vertex into the site frame, which puts the frontage on `z = 0`, running `+x`, with the lot
   behind it (`+z`).

The original WGS84 geometry is kept in `site.parcel.geometry` for provenance. Vertices round-trip to under 1 cm
(tested). Irregular and multi-part lots are supported. Only the largest part is used as the buildable lot
(`site.lot.polygon`); the other parts (`site.lot.otherParts`) are drawn as outlines and are never buildable, and
the largest part's holes (`site.lot.holes`) are excluded areas the house may not overlap or touch. The frontage
guess is deterministic (same data → same edge) and the source parcel object is never modified.

### Is the house on the lot? (the canonical check)

`placement.placementIssue(house, placement, site.lot)` → `lib/polygon.ts footprintParcelIssue`. It is used by the
move/rotate controls, the automatic placement search and `validateSiteModel`, so they can never disagree.

- **Footprint:** the plan-frame bounding rectangle of the exterior walls *including their full thickness*
  (`exteriorBounds`), rotated and moved by `housePlacement`. Rotation is exact. For a rectangular house this is
  the outer wall outline; for an L/U-shaped plan it is a conservative envelope (it may refuse a spot the real
  walls would just fit, never the reverse). The roof overhang (eaves) is *not* part of it — the walls, not the
  eaves, must be on the lot; `footprintInSite(…, pad)` can add padding for other uses.
- **Inside** means: every footprint vertex inside the lot polygon, no lot vertex inside the footprint (catches
  concave notches between corners), and every footprint edge more than `PLACEMENT_EPSILON` = **1 cm** from every
  lot edge. Touching the lot line counts as *outside*.
- **Holes:** the footprint may not overlap, contain, lie inside, or come within 1 cm of a hole.
- This is geometric validity only — no setbacks, zoning or other regulations are applied.

## 4. House plan frame

`HouseModel` coordinates are unchanged: metres, `[x, z]`, front wall on the
`−z` side. `site.housePlacement = { position: [x, z], rotation }` maps the
plan into the site frame:

```
site = R(rotation) · plan + position
```

- `rotation` is in degrees **clockwise seen from above**, like a compass
  bearing, about the plan origin. In Three.js it is
  `group.rotation.y = −rotation·π/180`.
- The UI rotates about the footprint centre (`rotatePlacementAboutCenter`),
  so the house turns in place.
- An imported floor plan (Milestone 8) arrives in this frame without mirroring: the drawing's right is +x and its
  down is +z (so its top faces −z, the street side, before any rotation). The origin is the walls' outer corner.
  The only conversion from drawing units is `planToMetres` ([FLOOR_PLAN_IMPORT.md](FLOOR_PLAN_IMPORT.md)).
- Missing placement = identity, so the plan and site frames coincide. That is
  every project made before Milestone 5, including the sample project.
- Walkway points are in the plan frame because they lead from the house's
  doors. The yard layout moves them with the house and runs front paths out
  to the lot's front line. `applyYardOptions` returns a resolved layout in
  which *everything*, walkways included, is in the site frame.

## What uses what

| Consumer | Frame |
| --- | --- |
| Leaflet map, parcel boundaries, search results | Geographic |
| `SiteModel.lot`, yard, drain, street, terrain, Three.js world, shadows | Site |
| `HouseModel`, house meshes (inside a placed `<group>`), room labels | House plan |
| Walk-mode collision | Site (wall blockers are transformed by `blockersToSite`) |
| Sun direction | ENU, rotated into the site frame by `enuDirectionToSite` |
| DEM terrain grid | Sampled on a site-frame grid (lib/gis/dem.ts): each node → WGS84 → Web Mercator pixel of the elevation tile |

## Elevation

- DEM heights are absolute metres above sea level (approximate; from an SRTM-class global DEM, EGM96-type
  geoid).
- In the scene they are relative: `y = (H − referenceElevation) + groundLevel`, where `referenceElevation` is the
  DEM height under the house footprint when loaded. The house floor stays at `y = 0`.
- `site.groundLevel` is the ground relative to the floor. It can be adjusted, as "floor height above ground".
- The lot and a 6 m margin are a level graded pad at `groundLevel`. The DEM surface blends back in over 10 m,
  because at lot scale the DEM shows no real relief.

## Sun and moon (Day / Night)

The key light is a fixed, illustrative direction, not a solar or lunar
simulation. Both are defined geographically in `lib/lighting.ts` and rotated
into the site frame by the site's bearing, so shadows fall the right way for
the site's orientation:

- **Day:** the sun at azimuth ≈ 48.5° (north-east), elevation ≈ 28°: a low,
  warm, "golden hour" angle chosen for long soft shadows and depth (it was
  46° up before the visual upgrade).
- **Night:** the moon at azimuth ≈ 315° (north-west), elevation ≈ 40°.

A real date/time sun position can replace these later without changing the
frames.
