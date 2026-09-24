# GIS data sources for Guyana: parcels, boundaries and elevation

Research date: **24 September 2026** (Milestone 7). Findings are limited to what the sources' own public pages
state. Where a page did not say something, this document says "not stated" rather than guessing. Recheck before
relying on any of it.

Classification used:

- **AUTHORITATIVE**: the legally mandated publisher of that information.
- **POSSIBLY USEFUL**: could help, but is not authoritative for land parcels, or its terms still need
  confirming.
- **BACKGROUND ONLY**: context such as maps, roads and buildings, never property boundaries.
- **NOT SUITABLE**: unclear authority or licence, or it doesn't contain what we need.

## Summary

**No authoritative Guyanese land-parcel dataset is publicly available** as a download or API.

- The mandated agency, the Guyana Lands and Surveys Commission (GL&SC), provides maps, plans and GIS services
  **on request**. Its website does not publish parcel data, an API or licence terms.
- The Central Housing & Planning Authority (CH&PA) runs house-lot applications and allocations through login
  portals, with no public parcel data.

The app therefore connects **no official parcel data**. It ships a provider architecture that is ready for it,
and uses clearly labelled demo, test and user-supplied parcels in the meantime.

For elevation, free global DEMs exist. They are 30–90 m resolution **surface** models (they include buildings
and trees) with metre-level vertical error. Around a Georgetown house lot they show essentially no real relief.
They are usable as clearly labelled context, not as site survey data.

## Parcel and land sources

| # | Organisation / dataset | Class | What it contains | Access | Licence / redistribution |
|---|---|---|---|---|---|
| 1 | **Guyana Lands and Surveys Commission (GL&SC)**: maps and plans, GIS services | **AUTHORITATIVE** (as the agency) but **no public parcel data** | GL&SC is Guyana's mandated National Mapping and Geospatial Agency (CEPAL/UN-GGIM presentation, 2019). Its site lists maps, plans, aerial photos, photo-mosaics, and GIS services: digitising, georeferencing (G$3,000–7,000 per item), large-format scanning (G$4,000), spatial analysis and training | On request, in person or by email (region4office@glsc.gov.gy). No download, API or online parcel viewer found | **Not stated**. GuyNode, an independent portal, says it does not host GL&SC material "where redistribution is restricted". Treat it as restricted until GL&SC gives written terms |
| 2 | GL&SC **National Gazetteer** (gazetteer.glsc.gov.gy) | AUTHORITATIVE for **place names**, not parcels | 6,625 named places and features with coordinates | Online search application. No API or bulk download found | Not stated |
| 3 | GL&SC **public lands / land administration** (leases, transfers, renewals) | AUTHORITATIVE for state-land leases | Administrative services | In person | n/a. No public data |
| 4 | **Central Housing & Planning Authority (CH&PA)**: house-lot allocation, Applicant and Partner portals | AUTHORITATIVE for **allocations**, but **no public parcel data** | Applications, allocations, housing drives. The portals are login-based | Account login. No public GIS or API found | Not stated |
| 5 | Guyana national SDI / geoportal | Not found | A 2019 SDI action plan set a national discovery geoportal as a high priority (target early 2020) and mentioned a GL&SC "parcel-based land information system" in development. We found **no public geoportal** today | n/a | n/a |
| 6 | ArcGIS Online web map "Government of Guyana Housing Schemes" (item 394e7738…) | **NOT SUITABLE** | Snippet: housing schemes developed by CH&PA 2000–2013. Owned by a **personal account** ("mejaikarran"), created and last modified 1 Mar 2013 | Public web map | **No licence or access information**. Unknown authority. Scheme outlines at best, not lot parcels |
| 7 | **GuyNode** (guynode.com) | BACKGROUND ONLY | An "independent, non-commercial educational project": admin boundaries, environmental and infrastructure layers from open global sources | Downloads | Per layer (open licences for global and OSM data). Explicitly does **not** host GL&SC data. No parcels |
| 8 | **OCHA HDX, Guyana subnational administrative boundaries (COD-AB)** | BACKGROUND ONLY | Regions and lower administrative units | Download (the page refused automated access during research) | Licence not verified here. HDX CODs are commonly CC BY-IGO; confirm before use. Not parcels |
| 9 | **OpenStreetMap** (already used for tiles, search and surroundings) | BACKGROUND ONLY | Roads, building footprints, some `landuse`. OSM does **not** hold cadastral parcels for Guyana, and OSM data is not land-allocation data | Overpass, Nominatim, tiles | ODbL 1.0, attribution and share-alike. Never to be presented as property boundaries |

### What official integration needs (not doable from here)

1. A written data agreement with GL&SC (and/or CH&PA) covering:
   - the dataset (cadastral parcels or allocated scheme lots);
   - format (Shapefile, GeoJSON, GeoPackage or a WFS/REST API);
   - coordinate reference system;
   - update frequency and version identifiers;
   - accuracy statement;
   - licence: commercial use, redistribution, attribution text.
2. A server-side endpoint or file location, set by environment variable. The app's `/api/parcels/official` route
   and `OfficialParcelProvider` are the connection point. Credentials stay on the server.
3. The provider's CRS. Guyana commonly uses:
   - **WGS 84 / UTM 21N (EPSG:32621)**
   - **PSAD56 / UTM 21N (EPSG:24821)**
   - **CSG67 / UTM 21N (EPSG:3312)**
   - WGS 84 geographic (EPSG:4326)

   Anything other than EPSG:4326 must be re-projected on the server, with the datum transformation GL&SC
   specifies, before it reaches the app. The app only accepts WGS 84 (RFC 7946 GeoJSON).

## Elevation (terrain) sources

| # | Dataset | Class | Resolution / type | Access | Licence |
|---|---|---|---|---|---|
| E1 | **Terrain Tiles** (Mapzen/Tilezen "Joerd"; AWS Open Data `elevation-tiles-prod`) | **POSSIBLY USEFUL: used in the app, labelled as coarse context** | Global mosaic of public DEMs (SRTM, GMTED2010, ETOPO1 and national DEMs elsewhere). Terrarium PNG, Web Mercator, up to zoom 15. The source resolution over Guyana is SRTM-class (~30–90 m); higher zooms only interpolate | Public HTTPS, no key | Mostly public domain (SRTM, GMTED, ETOPO1 from USGS/NOAA). Requested credit: "SRTM data courtesy of the U.S. Geological Survey" (and USGS/NOAA for GMTED/ETOPO1). Attribution "reasonable to the medium" |
| E2 | **Copernicus DEM GLO-30 / GLO-90** (ESA/EU; AWS `copernicus-dem-30m`) | POSSIBLY USEFUL (future) | 30 m (GLO-30) / 90 m. A **DSM**: it includes buildings, infrastructure and vegetation. Cloud-Optimised GeoTIFF | Public S3, STAC | "Free basis for the general public" under the Copernicus DEM licence. Confirm the exact commercial and attribution terms on the licence page before adopting. Needs GeoTIFF decoding |
| E3 | NASA SRTM / NASADEM (USGS/NASA) | POSSIBLY USEFUL | 1 arc-second (~30 m). A DSM-like radar surface | NASA Earthdata (login) | Public domain |
| E4 | OpenTopography Global DEM API | POSSIBLY USEFUL | Serves SRTM, NASADEM, Copernicus and ALOS | **API key required**. It would be proxied server-side | Per dataset |
| E5 | GL&SC topographic surveys / photo-mosaics | AUTHORITATIVE, not public | Survey-grade where it exists | On request | Not stated |

**Accuracy warning, shown in the app.** A single house lot is 15 × 30 m, smaller than one DEM cell. Coastal
Georgetown is at or below high-tide level and nearly flat. Global DEMs there have several metres of vertical
error and include buildings and trees. At lot scale, any relief they show is noise, not ground shape. The app:

- labels DEM terrain "coarse, not survey-grade";
- keeps the lot as a level graded pad;
- never invents elevation. Flat is the default, and DEM loads only on request.

## What the app uses (Milestone 7)

| Need | Source used | Status label in the app |
|---|---|---|
| Official parcels | **None available.** `OfficialParcelProvider` reports "not connected" | "Official data: not connected" |
| Test parcels | Bundled `test-parcels.geojson`: made-up polygons created for this project (irregular shape, MultiPolygon) | **TEST DATA** |
| Demo parcel | DEMO-001 (Milestone 5) | **DEMO LOCATION** |
| User-supplied parcel | A GeoJSON file the user imports: validated, never trusted as official | **USER FILE (UNVERIFIED)** |
| Terrain | Flat (default), or Terrain Tiles DEM on request | "Flat: no elevation data" / "DEM: coarse, not survey-grade" |
| Background | OpenStreetMap (tiles, search, surroundings) | "© OpenStreetMap contributors" |

## Sources consulted

- GL&SC: https://glsc.gov.gy/, https://lands.glsc.gov.gy/services/gis,
  https://lands.glsc.gov.gy/services/maps-Plans-Gazetteer, https://glsc.gov.gy/services/maps/,
  https://glsc.gov.gy/services/public-lands/, https://gazetteer.glsc.gov.gy/
- CH&PA: https://chpa.gov.gy/, https://chpa.gov.gy/applicant-portal/
- Guyana SDI (CEPAL, Sept 2019): https://www.cepal.org/sites/default/files/presentations/guyana-spatial-data-infrastructure.pdf
- ArcGIS item: https://www.arcgis.com/sharing/rest/content/items/394e7738a4fc4e96a0abcb148e2d6293
- GuyNode: https://guynode.com/about.html
- HDX COD-AB Guyana: https://data.humdata.org/dataset/cod-ab-guy
- Guyana CRS usage: https://github.com/digidem/guyana-coordinates, https://epsg.io/32621, https://epsg.io/24821,
  https://epsg.io/3312
- Terrain Tiles: https://registry.opendata.aws/terrain-tiles/,
  https://github.com/tilezen/joerd/blob/master/docs/attribution.md,
  https://github.com/tilezen/joerd/blob/master/docs/formats.md
- Copernicus DEM: https://registry.opendata.aws/copernicus-dem/, https://copernicus-dem-30m.s3.amazonaws.com/readme.html
