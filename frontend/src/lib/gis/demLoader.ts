/**
 * Browser-side DEM loading: fetch Terrarium tiles through our server route
 * (/api/terrain-tile, which caches and identifies the app), decode the PNG
 * pixels exactly (no colour management), and sample a grid around the site.
 */
import type { HouseModel } from "../houseModel";
import type { SiteModel } from "../projectModel";
import { footprintCenter, houseToSite } from "../placement";
import { sitePlacement } from "../projectModel";
import type { DemTerrainSpec } from "../terrain";
import { DEM_ZOOM, type SiteBounds, TERRARIUM_TILE_SIZE, type TileId, decodeTerrarium, gridHeightAt, sampleDemGrid, tilesForBounds, validateDemGrid } from "./dem";

export const DEM_PROVENANCE = {
  provider: "terrain-tiles",
  dataset: "Terrain Tiles (Tilezen, AWS Open Data) — SRTM-class global DEM",
  licence: "Public domain (SRTM/GMTED/ETOPO1, U.S. Geological Survey / NOAA)",
  attribution: "Elevation: Terrain Tiles (Tilezen/AWS); SRTM data courtesy of the U.S. Geological Survey",
  authoritative: false as const,
  accuracy:
    "Source resolution ≈30–90 m with several metres of vertical error; a surface model (includes buildings and trees). Not survey-grade — at house-lot scale, relief is mostly noise.",
};

/** How far around the lot to sample terrain (m). */
export const DEM_MARGIN = 80;

export async function fetchTerrariumTile(t: TileId): Promise<Float32Array> {
  const res = await fetch(`/api/terrain-tile?z=${t.z}&x=${t.x}&y=${t.y}`);
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(body?.error ?? `Elevation tile ${t.z}/${t.x}/${t.y} is unavailable.`);
  }
  const bmp = await createImageBitmap(await res.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const canvas: OffscreenCanvas | HTMLCanvasElement =
    typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(bmp.width, bmp.height) : Object.assign(document.createElement("canvas"), { width: bmp.width, height: bmp.height });
  const ctx = canvas.getContext("2d", { willReadFrequently: true }) as CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D | null;
  if (!ctx) throw new Error("This browser can't decode elevation tiles.");
  ctx.drawImage(bmp, 0, 0);
  const { width, height } = bmp;
  const { data } = ctx.getImageData(0, 0, width, height);
  bmp.close(); // after this, bmp.width/height read as 0
  if (width !== TERRARIUM_TILE_SIZE || height !== TERRARIUM_TILE_SIZE) throw new Error(`Unexpected elevation tile size ${width} × ${height}.`);
  return decodeTerrarium(data, width, height);
}

/** Sample a DEM grid around the lot and package it (with provenance) for the SiteModel. */
export async function loadDemTerrain(site: SiteModel, house: HouseModel, resolution = 4, now = new Date().toISOString()): Promise<DemTerrainSpec> {
  if (!site.location || !site.orientation) throw new Error("Pick a location on the map first.");
  const geo = { location: site.location, orientation: site.orientation };
  const xs = site.lot.polygon.map((p) => p[0]);
  const zs = site.lot.polygon.map((p) => p[1]);
  const bounds: SiteBounds = {
    minX: Math.floor(Math.min(...xs) - DEM_MARGIN),
    minZ: Math.floor(Math.min(...zs) - DEM_MARGIN),
    maxX: Math.ceil(Math.max(...xs) + DEM_MARGIN),
    maxZ: Math.ceil(Math.max(...zs) + DEM_MARGIN),
  };
  const ids = tilesForBounds(bounds, geo, DEM_ZOOM);
  if (ids.length > 9) throw new Error("The site area needs too many elevation tiles.");
  const tiles = new Map<string, Float32Array>();
  for (const t of ids) tiles.set(`${t.z}/${t.x}/${t.y}`, await fetchTerrariumTile(t));
  const grid = sampleDemGrid(bounds, resolution, geo, (t) => tiles.get(`${t.z}/${t.x}/${t.y}`) ?? null, DEM_ZOOM);
  const houseCentre = houseToSite(footprintCenter(house), sitePlacement(site));
  const referenceElevation = Math.round(gridHeightAt(grid, houseCentre) * 100) / 100;
  // Never hand back data that would make the project invalid.
  const issues = validateDemGrid(grid);
  if (issues.length || !Number.isFinite(referenceElevation)) throw new Error(`The elevation data could not be read correctly (${issues[0] ?? "no height under the house"}).`);
  return {
    provider: "dem",
    source: "terrain-tiles",
    zoom: DEM_ZOOM,
    resolution,
    grid,
    referenceElevation,
    basis: { origin: { ...site.location.origin }, frontBearing: site.orientation.frontBearing },
    provenance: { ...DEM_PROVENANCE, retrievedAt: now },
  };
}
