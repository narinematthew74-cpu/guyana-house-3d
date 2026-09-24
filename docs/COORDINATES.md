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

## Sun

The sun is a fixed, illustrative daylight direction, not a solar simulation.
It is defined geographically: azimuth ≈ 48.5° (north-east), elevation ≈ 46°.
It is rotated into the site frame by the site's bearing, so shadows fall the
right way for the site's orientation. A real date/time sun position can
replace this later without changing the frames.
