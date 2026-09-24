/**
 * Elevation (DEM) sampling for a site, from "Terrarium" terrain tiles
 * (Tilezen/Mapzen Terrain Tiles on AWS Open Data — see
 * docs/GIS_DATA_SOURCES.md). Pure functions: tile maths, PNG-pixel
 * decoding and grid sampling. Fetching/decoding images lives in
 * demLoader.ts (browser only).
 *
 * The grid is sampled in the SITE frame (metres), so terrain enters the 3D
 * scene the same way as everything else: WGS84 → local ENU → site frame.
 */
import type { Vec2 } from "../houseModel";
import { type LatLon, type SiteLocation, type SiteOrientation, siteToGeo } from "../geo";

export const TERRARIUM_TILE_SIZE = 256;
/** Highest zoom Terrain Tiles serve (≈4.8 m/pixel at Guyana's latitude; the source data is coarser). */
export const DEM_ZOOM = 15;

export interface TileId {
  z: number;
  x: number;
  y: number;
}

/** WGS84 → fractional Web Mercator tile coordinates at zoom z. */
export function lonLatToTile({ lat, lon }: LatLon, z: number): { x: number; y: number } {
  const n = 2 ** z;
  const x = ((lon + 180) / 360) * n;
  const r = (lat * Math.PI) / 180;
  const y = ((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * n;
  return { x, y };
}

/** Terrarium PNG pixels (RGBA) → elevations in metres: (R·256 + G + B/256) − 32768. */
export function decodeTerrarium(rgba: ArrayLike<number>, width: number, height: number): Float32Array {
  const out = new Float32Array(width * height);
  for (let i = 0; i < width * height; i++) {
    const o = i * 4;
    out[i] = rgba[o] * 256 + rgba[o + 1] + rgba[o + 2] / 256 - 32768;
  }
  return out;
}

/** The inverse, for tests: metres → RGB. */
export function encodeTerrarium(v: number): [number, number, number] {
  const w = v + 32768;
  return [Math.floor(w / 256), Math.floor(w % 256), Math.floor((w - Math.floor(w)) * 256)];
}

export interface SiteBounds {
  minX: number;
  minZ: number;
  maxX: number;
  maxZ: number;
}

/** The tiles needed to cover a site-frame rectangle. */
export function tilesForBounds(b: SiteBounds, site: { location: SiteLocation; orientation: SiteOrientation }, z = DEM_ZOOM): TileId[] {
  const corners: Vec2[] = [
    [b.minX, b.minZ],
    [b.maxX, b.minZ],
    [b.maxX, b.maxZ],
    [b.minX, b.maxZ],
  ];
  const t = corners.map((c) => lonLatToTile(siteToGeo(c, site.location, site.orientation), z));
  // One pixel of margin for bilinear sampling across tile edges.
  const pad = 1 / TERRARIUM_TILE_SIZE;
  const x0 = Math.floor(Math.min(...t.map((q) => q.x)) - pad);
  const x1 = Math.floor(Math.max(...t.map((q) => q.x)) + pad);
  const y0 = Math.floor(Math.min(...t.map((q) => q.y)) - pad);
  const y1 = Math.floor(Math.max(...t.map((q) => q.y)) + pad);
  const out: TileId[] = [];
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) out.push({ z, x, y });
  return out;
}

export type TileLookup = (t: TileId) => Float32Array | null;

/** Bilinear elevation at a WGS84 point from decoded tiles; null where a tile is missing. */
export function sampleElevation(p: LatLon, z: number, tiles: TileLookup): number | null {
  const size = TERRARIUM_TILE_SIZE;
  const t = lonLatToTile(p, z);
  // Global pixel coordinates, pixel centres at +0.5.
  const gx = t.x * size - 0.5;
  const gy = t.y * size - 0.5;
  const x0 = Math.floor(gx);
  const y0 = Math.floor(gy);
  const fx = gx - x0;
  const fy = gy - y0;
  const px = (x: number, y: number): number | null => {
    const tx = Math.floor(x / size);
    const ty = Math.floor(y / size);
    const data = tiles({ z, x: tx, y: ty });
    if (!data) return null;
    return data[(y - ty * size) * size + (x - tx * size)];
  };
  const a = px(x0, y0);
  const b = px(x0 + 1, y0);
  const c = px(x0, y0 + 1);
  const d = px(x0 + 1, y0 + 1);
  if (a === null || b === null || c === null || d === null) return null;
  return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy;
}

export interface DemGrid extends SiteBounds {
  cols: number;
  rows: number;
  /** Absolute elevations (m, approx. above mean sea level), row-major along z. */
  heights: number[];
}

/** Largest grid the app will sample (keeps the mesh and the saved project small). */
export const MAX_GRID_NODES = 160 * 160;

/** Sample a regular site-frame grid at `resolution` metres. Throws if any sample is missing. */
export function sampleDemGrid(
  b: SiteBounds,
  resolution: number,
  site: { location: SiteLocation; orientation: SiteOrientation },
  tiles: TileLookup,
  z = DEM_ZOOM,
): DemGrid {
  if (!(resolution > 0)) throw new Error("resolution must be positive");
  const cols = Math.max(2, Math.round((b.maxX - b.minX) / resolution) + 1);
  const rows = Math.max(2, Math.round((b.maxZ - b.minZ) / resolution) + 1);
  if (cols * rows > MAX_GRID_NODES) throw new Error(`A ${cols} × ${rows} grid is too large; use a coarser resolution.`);
  const heights: number[] = [];
  for (let j = 0; j < rows; j++) {
    const zz = b.minZ + ((b.maxZ - b.minZ) * j) / (rows - 1);
    for (let i = 0; i < cols; i++) {
      const xx = b.minX + ((b.maxX - b.minX) * i) / (cols - 1);
      const h = sampleElevation(siteToGeo([xx, zz], site.location, site.orientation), z, tiles);
      if (h === null) throw new Error("Elevation tiles are missing for part of the site.");
      heights.push(Math.round(h * 100) / 100);
    }
  }
  return { ...b, cols, rows, heights };
}

/** Bilinear height in a DemGrid at a site-frame point (clamped to the grid). */
export function gridHeightAt(g: DemGrid, [x, z]: Vec2): number {
  const u = Math.min(1, Math.max(0, (x - g.minX) / (g.maxX - g.minX || 1))) * (g.cols - 1);
  const v = Math.min(1, Math.max(0, (z - g.minZ) / (g.maxZ - g.minZ || 1))) * (g.rows - 1);
  const i0 = Math.floor(u);
  const j0 = Math.floor(v);
  const i1 = Math.min(g.cols - 1, i0 + 1);
  const j1 = Math.min(g.rows - 1, j0 + 1);
  const fu = u - i0;
  const fv = v - j0;
  const h = (i: number, j: number) => g.heights[j * g.cols + i];
  return (h(i0, j0) * (1 - fu) + h(i1, j0) * fu) * (1 - fv) + (h(i0, j1) * (1 - fu) + h(i1, j1) * fu) * fv;
}

export function validateDemGrid(g: unknown): string[] {
  const e: string[] = [];
  const o = g as Partial<DemGrid>;
  if (!o || typeof o !== "object") return ["terrain.grid must be an object"];
  for (const k of ["minX", "minZ", "maxX", "maxZ"] as const) if (!Number.isFinite(o[k])) e.push(`terrain.grid.${k} must be a number`);
  if (!(Number.isInteger(o.cols) && o.cols! >= 2 && Number.isInteger(o.rows) && o.rows! >= 2)) e.push("terrain.grid needs at least 2 × 2 samples");
  else if (!Array.isArray(o.heights) || o.heights.length !== o.cols! * o.rows!) e.push("terrain.grid.heights must have cols × rows values");
  else if (!o.heights.every((h) => Number.isFinite(h) && h > -500 && h < 9000)) e.push("terrain.grid.heights must be plausible elevations in metres");
  if (Number.isFinite(o.maxX) && Number.isFinite(o.minX) && !(o.maxX! > o.minX!)) e.push("terrain.grid.maxX must exceed minX");
  if (Number.isFinite(o.maxZ) && Number.isFinite(o.minZ) && !(o.maxZ! > o.minZ!)) e.push("terrain.grid.maxZ must exceed minZ");
  return e;
}
