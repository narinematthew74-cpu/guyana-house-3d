# Map data, providers and licensing

Status as of **24 September 2026** (Milestone 5). Recheck these policies
before any public or commercial launch, because providers change them.

## Summary

| Piece | What we use | Licence / terms | API key | Commercial use |
| --- | --- | --- | --- | --- |
| Map library | [Leaflet](https://leafletjs.com) 1.9.4 (npm `leaflet`) | BSD-2-Clause | No | Yes |
| Base map tiles (dev default) | OpenStreetMap Standard tiles, `tile.openstreetmap.org` | Data © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright); service under the [OSMF Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/) | No | Allowed but **not recommended**: no SLA, and access can be withdrawn |
| Place search | Nominatim (public OSMF instance) through our `/api/geocode` route | Data ODbL; service under the [Nominatim Usage Policy](https://operations.osmfoundation.org/policies/nominatim/) | No | Limited: max 1 req/s, no autocomplete, no bulk geocoding |
| Surroundings (3D context) | OpenStreetMap buildings + roads via the public Overpass API, through our `/api/osm-context` route | Data ODbL ("© OpenStreetMap contributors"); Overpass instance usage guidance | No | Public instance: light use only; commercial use should self-host or use a paid Overpass |
| Parcels | **Demo only** (`DEMO-001`, made-up test coordinates), your own GeoJSON file, or a lot you draw on the map (labelled *not surveyed*) | n/a — our own test data / your data | n/a | n/a |
| Terrain | **Flat placeholder only** | n/a | n/a | n/a |
| Town quick-jump list | Town-centre coordinates to ~1 km (degrees/minutes) | Public facts, used only to move the map | n/a | n/a |

No map tiles, geographic datasets or parcel boundaries are stored in this
repository. The browser loads tiles live from the configured provider.

## Base map tiles

**Choice for development:** OpenStreetMap Standard tiles via Leaflet. They are
free and need no key or account, and the underlying data covers Guyana's
towns, roads and many buildings.

The OSMF Tile Usage Policy (checked 24 Sep 2026) requires:

- **Attribution.** "© OpenStreetMap contributors" must be clearly visible,
  normally in a map corner, linked to the copyright page. It must not be
  hidden. The app shows it in Leaflet's attribution control.
- **Identification.** Browsers must send a valid `Referer`, so don't set a
  restrictive `Referrer-Policy`. Non-browser clients need a unique
  `User-Agent`.
- **Caching.** Honour the HTTP cache headers, and never send `no-cache`.
  Leaflet and the browser do this by default.
- **No bulk or offline use.** No pre-seeding, scraping or "download for
  offline" features. The app only views tiles interactively.
- **No SLA.** Service is best effort and may be blocked without notice. The
  policy warns commercial services that access can be withdrawn.

**For production** (paying users, or heavy traffic), switch to one of:

1. A commercial tile provider (e.g. MapTiler, Stadia Maps, Thunderforest,
   Mapbox). Each needs an account and a key. Check its terms, attribution
   text and whether it allows browser keys restricted by domain.
2. Self-hosted tiles built from an OSM extract of Guyana (e.g. OpenMapTiles
   or Protomaps), with ODbL attribution.

Either way it is a configuration change, not a code change:

```
# frontend/.env.local  (never committed — .env* is git-ignored)
NEXT_PUBLIC_MAP_TILE_URL=https://example-provider/{z}/{x}/{y}.png?key=YOUR_DOMAIN_RESTRICTED_KEY
NEXT_PUBLIC_MAP_ATTRIBUTION=© Example Provider © OpenStreetMap contributors
NEXT_PUBLIC_MAP_MAX_ZOOM=20
```

> `NEXT_PUBLIC_*` values are **shipped to the browser**. Only put a key there
> if the provider issues *public, domain-restricted* browser keys. A secret
> key must stay on the server, behind a proxy route like `/api/geocode`.

If `NEXT_PUBLIC_MAP_TILE_URL` points at a custom provider and no attribution
is set, the map says "attribution not configured" rather than wrongly
crediting OSM (see `lib/mapConfig.ts`).

## Place search (geocoding)

`GET /api/geocode?q=…` (Next.js route handler,
`src/app/api/geocode/route.ts`) forwards the query to Nominatim, limited to
Guyana (`countrycodes=gy`). The Nominatim Usage Policy (checked
24 Sep 2026) sets these rules, and the app follows each one:

| Policy rule | How the app complies |
| --- | --- |
| Max 1 request per second | The server queues upstream calls at least 1.1 s apart |
| Identify the application | The server sends `User-Agent` from `GEOCODER_USER_AGENT` (a default is provided) |
| Cache results | In-memory cache, 24 h per query |
| No autocomplete / search-as-you-type | Search runs only when the user presses **Search** |
| No bulk or systematic queries, no grid of reverse lookups | Only user-typed searches; no reverse geocoding |
| Attribution (ODbL) | Results panel shows "Search © OpenStreetMap contributors, via Nominatim (ODbL)" |

Environment variables (server-side only, never shipped to the browser):

```
GEOCODER_USER_AGENT=guyana-house-3d/0.1 (contact: you@example.com)
NOMINATIM_URL=https://nominatim.openstreetmap.org   # or your own / a commercial instance
```

For production, run your own Nominatim or use a commercial geocoder, because
the public instance is not for heavy or commercial workloads. Services built
mainly around geocoding must run their own.

Without a server (for example the static web-link build) search shows
"Search is unavailable", and the town quick-jump buttons still work.

## Surroundings (neighbouring buildings and roads in 3D)

**Choice:** OpenStreetMap data from the Overpass API. The alternative, Google Photorealistic 3D Tiles, was
considered and not used. It needs a Google Cloud key with billing, and its terms forbid storing, caching or
recreating the models ("3D objects aren't extracted, traced, or otherwise derived … from Photorealistic 3D
Tiles"). Its detailed coverage of Georgetown is also unconfirmed.

How the app uses Overpass:

- **Only on a user action.** Nothing loads until **Load surroundings** is clicked.
- **Through our server route.** `/api/osm-context` sends one query at a time with an identifying `User-Agent`,
  caches for 24 h, and is limited to a radius of 250 m or less inside Guyana.
- **Usage limits.** The Overpass wiki gives guidance of under 10,000 queries and under 1 GB per day. Pause on
  429/504 responses. Commercial use should self-host or use a paid instance. Set `OVERPASS_URL` to switch.
- **ODbL data is stored in the project** (site-frame metres). The app always shows "© OpenStreetMap
  contributors (ODbL)" with it in the 3D view and records the retrieval date. Before *publicly distributing*
  data derived from OSM, check the ODbL share-alike terms.

Accuracy:

- **Buildings** are plain massing blocks.
- **Heights** come from `height` or `building:levels` × 3 m when mapped. Otherwise they are **estimated at
  6 m** (two storeys). The panel counts how many of each.
- **Road widths** are typical values for each road class, not measurements.
- Mapped buildings that overlap the project's lot are hidden, and counted.
- Missing buildings in OSM do not mean a plot is empty.

## Parcels (lot boundaries)

**There is no official parcel data in this app.**

- `DEMO-001` is a 50 × 100 ft rectangle at made-up coordinates in central Georgetown.
  - Its frontage is lined up with a real mapped street (Bent Street in OpenStreetMap, facing 14.5°), so the
    loaded surroundings line up around it.
  - The lot itself is invented. It is **not** a surveyed lot and **not** government-allocated.
  - It overlaps real mapped houses. In 3D those are hidden, and the panel says how many.
  - The UI labels it **DEMO LOCATION** everywhere it appears: map, tooltips, 3D scene and panels.
- What we found about Guyanese sources (24 Sep 2026):
  - The **Guyana Lands & Surveys Commission (GL&SC)** offers GIS,
    georeferencing and map/plan services on request, for a fee.
  - The **Central Housing & Planning Authority (CH&PA)** runs house-lot
    applications and allocations.
  - We found no public parcel API, bulk download or open licence from either.
  - Using their data would need an agreement that covers licence, update
    frequency, accuracy statement, coordinate reference system and
    permitted use.
- The code is ready for such a source, and nothing more:
  - `ParcelProvider` interface (`lib/parcels.ts`), with `DemoParcelProvider`
    as its only implementation.
  - `ParcelInfo.status` is `"demo" | "official"`.
  - An `"official"` parcel is rejected by validation (frontend and backend)
    unless it carries `source.url` and `source.retrievedAt` from the
    authoritative dataset.
  - Official data would arrive as WGS84 (or be re-projected from its native
    CRS, e.g. UTM 21N) and be converted with `geoToSite`
    (see `docs/COORDINATES.md`).
- Product rules, enforced in code review and tests:
  - Never claim a parcel is government-allocated without authoritative data.
  - Never fabricate boundaries.
  - Never scrape.

### Lots you draw yourself (Map & land selection)

- On the map (*Mark your lot*) you can draw a rectangle or trace the corners of your lot over the OpenStreetMap
  background, pick the street side and confirm it.
- The result is a parcel with status **`drawn`**. It is labelled **DRAWN BY YOU (NOT SURVEYED)** everywhere:
  - its provenance is `user-drawn`, not authoritative, with the date it was drawn;
  - it has no "supplied" measurements; area and sizes are calculated from what you drew.
- It is only as accurate as the drawing and the base map. It is not a survey, and it must not be used as a legal
  boundary.
- Nothing is sent anywhere: the drawn corners are saved only in the project.

## Terrain

Only `FlatTerrainProvider` exists. It returns level ground at
`site.groundLevel` and is marked `placeholder: true`, and the UI says
"Flat placeholder (no elevation data)". A real provider would need a
licensed elevation source with a stated vertical accuracy. Global DEMs
(e.g. SRTM or Copernicus GLO-30, both ~30 m) are too coarse for a single
house lot. A site survey would be the realistic source. That provider has
deliberately not been started.

## Published web link

The claude.ai web link is a static page with a strict content policy that
blocks external images. There, the map would show no tiles, and search is
unavailable because there is no server. The full map works when running
locally (`Start Viewer.cmd`).
