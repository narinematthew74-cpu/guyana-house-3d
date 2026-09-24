/**
 * Terrain: TerrainProvider → TerrainData → terrain mesh.
 *
 * Two kinds, in the fallback order the product rules set:
 *   dem   — an elevation grid sampled from a real DEM (Terrain Tiles),
 *           stored in the SiteModel with its provenance so a project reloads
 *           offline. Coarse (30–90 m source data): labelled "not survey-grade".
 *   flat  — level ground at the site's ground level; the default whenever no
 *           elevation data is loaded. Labelled as a placeholder.
 * Nothing here invents elevation.
 *
 * Heights in TerrainData are in the site frame (metres, house floor = 0).
 * A DEM's absolute elevations are mapped so that the DEM height under the
 * house (`referenceElevation`) sits at the site's ground level; the lot
 * itself is treated as a level graded pad (see terrainMeshData).
 */
import type { Vec2 } from "./houseModel";
import type { LatLon } from "./geo";
import type { SiteModel } from "./projectModel";
import { type DemGrid, gridHeightAt, validateDemGrid } from "./gis/dem";

export interface DemProvenance {
  provider: string;
  dataset: string;
  retrievedAt: string;
  licence: string;
  attribution: string;
  authoritative: false;
  /** Honest accuracy note shown with the data. */
  accuracy: string;
}

export type TerrainSpec =
  | { provider: "flat" }
  | {
      provider: "dem";
      source: "terrain-tiles";
      zoom: number;
      /** Grid spacing (m). */
      resolution: number;
      grid: DemGrid;
      /** DEM elevation (m) under the house when loaded — mapped to the site's ground level. */
      referenceElevation: number;
      /** The location/orientation the grid was sampled for. */
      basis: { origin: LatLon; frontBearing: number };
      provenance: DemProvenance;
    };

export type DemTerrainSpec = Extract<TerrainSpec, { provider: "dem" }>;

export interface TerrainBounds {
  minX: number;
  minZ: number;
  maxX: number;
  maxZ: number;
}

export interface TerrainData {
  provider: string;
  kind: "flat" | "dem";
  /** True when heights are not measured data (the flat placeholder). */
  placeholder: boolean;
  /** Human-readable source, shown in the UI. */
  source: string;
  bounds: TerrainBounds;
  cols: number;
  rows: number;
  /** Heights (m, site frame), row-major along z. */
  heights: Float32Array;
  /** DEM only: absolute elevation range (m) and the reference under the house. */
  elevationRange?: { min: number; max: number };
  referenceElevation?: number;
}

export interface TerrainRequest {
  site: SiteModel;
  bounds: TerrainBounds;
}

export interface TerrainProvider {
  id: string;
  getTerrain(req: TerrainRequest): Promise<TerrainData>;
}

/** Level ground at the site's ground level — a placeholder, not survey data. */
export class FlatTerrainProvider implements TerrainProvider {
  readonly id = "flat";

  getTerrain(req: TerrainRequest): Promise<TerrainData> {
    return Promise.resolve(flatTerrain(req));
  }
}

/** Terrain from a DEM grid stored in the SiteModel. Falls back to flat if the grid is invalid. */
export class DemTerrainProvider implements TerrainProvider {
  readonly id = "dem";

  getTerrain(req: TerrainRequest): Promise<TerrainData> {
    const spec = req.site.terrain;
    if (spec?.provider !== "dem" || validateDemGrid(spec.grid).length) return Promise.resolve(flatTerrain(req));
    return Promise.resolve(demTerrain(spec, req.site.groundLevel));
  }
}

/** Synchronous flat terrain, so the first frame already has ground. */
export function flatTerrain({ site, bounds }: TerrainRequest): TerrainData {
  return {
    provider: "flat",
    kind: "flat",
    placeholder: true,
    source: "Flat placeholder — no elevation data",
    bounds,
    cols: 2,
    rows: 2,
    heights: new Float32Array(4).fill(site.groundLevel),
  };
}

/** A stored DEM grid → site-frame heights (reference elevation → ground level). */
export function demTerrain(spec: DemTerrainSpec, groundLevel: number): TerrainData {
  const g = spec.grid;
  const heights = new Float32Array(g.heights.length);
  let min = Infinity;
  let max = -Infinity;
  g.heights.forEach((h, i) => {
    heights[i] = h - spec.referenceElevation + groundLevel;
    min = Math.min(min, h);
    max = Math.max(max, h);
  });
  return {
    provider: "dem",
    kind: "dem",
    placeholder: false,
    source: `${spec.provenance.dataset} — coarse DEM, not survey-grade`,
    bounds: { minX: g.minX, minZ: g.minZ, maxX: g.maxX, maxZ: g.maxZ },
    cols: g.cols,
    rows: g.rows,
    heights,
    elevationRange: { min, max },
    referenceElevation: spec.referenceElevation,
  };
}

const PROVIDERS: Record<TerrainSpec["provider"], TerrainProvider> = { flat: new FlatTerrainProvider(), dem: new DemTerrainProvider() };

export function terrainProviderFor(spec: TerrainSpec | null | undefined): TerrainProvider {
  return PROVIDERS[spec?.provider ?? "flat"] ?? PROVIDERS.flat;
}

/** Bilinear height at a site-frame point (clamped to the grid). */
export function heightAt(t: TerrainData, p: Vec2): number {
  return gridHeightAt({ ...t.bounds, cols: t.cols, rows: t.rows, heights: t.heights as unknown as number[] }, p);
}

/** True when every sample has the same height (the renderer then uses a plain plane). */
export function isFlat(t: TerrainData): boolean {
  return t.heights.every((h) => h === t.heights[0]);
}

export function validateTerrainSpec(t: unknown): string[] {
  if (!t || typeof t !== "object") return ["terrain must be an object"];
  if ((t as { provider?: unknown }).provider === "flat") return [];
  const s = t as Partial<DemTerrainSpec> & { provider?: string };
  if (s.provider !== "dem") return [`Unknown terrain provider "${String(s.provider)}"`];
  const e = validateDemGrid(s.grid).map((m) => `site.${m}`);
  if (!Number.isFinite(s.referenceElevation)) e.push("site.terrain.referenceElevation must be a number");
  if (!s.provenance || typeof s.provenance.dataset !== "string") e.push("site.terrain.provenance is required for DEM terrain");
  else if (s.provenance.authoritative !== false) e.push("site.terrain.provenance.authoritative must be false for this source");
  return e;
}

// ---------------------------------------------------------------------------
// Mesh data (pure): a regular grid with the lot area left to the site pad.
// ---------------------------------------------------------------------------

export interface TerrainMeshData {
  positions: Float32Array;
  uvs: Float32Array;
  indices: Uint32Array;
  /** Cells skipped because the flat site pad covers them. */
  skippedCells: number;
}

/**
 * Terrain mesh around a site. The lot and its surrounds (`pad`) are a level
 * graded pad drawn by the site renderer at `groundLevel`, so:
 *  - cells whose centre lies inside the pad are skipped,
 *  - vertices inside the pad sit 2 cm below ground level (no z-fighting),
 *  - heights blend from ground level at the pad edge to the DEM over `blend` m.
 * UVs are in metres, (x, −z) like the site ground (so the world AO map lines up).
 */
export function terrainMeshData(t: TerrainData, pad: TerrainBounds | null, groundLevel: number, blend = 10): TerrainMeshData {
  const { cols, rows, bounds: b } = t;
  const positions = new Float32Array(cols * rows * 3);
  const uvs = new Float32Array(cols * rows * 2);
  const outside = (x: number, z: number) =>
    pad ? Math.hypot(Math.max(pad.minX - x, 0, x - pad.maxX), Math.max(pad.minZ - z, 0, z - pad.maxZ)) : Infinity;
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) {
      const k = j * cols + i;
      const x = b.minX + ((b.maxX - b.minX) * i) / (cols - 1);
      const z = b.minZ + ((b.maxZ - b.minZ) * j) / (rows - 1);
      const d = outside(x, z);
      const raw = t.heights[k];
      const w = d === 0 ? 0 : smoothstep(0, blend, d);
      const y = d === 0 ? groundLevel - 0.02 : groundLevel + (raw - groundLevel) * w;
      positions.set([x, y, z], k * 3);
      uvs.set([x, -z], k * 2); // same (x, −z) convention as the site ground
    }
  }
  const idx: number[] = [];
  let skipped = 0;
  for (let j = 0; j < rows - 1; j++) {
    for (let i = 0; i < cols - 1; i++) {
      const cx = b.minX + ((b.maxX - b.minX) * (i + 0.5)) / (cols - 1);
      const cz = b.minZ + ((b.maxZ - b.minZ) * (j + 0.5)) / (rows - 1);
      if (pad && outside(cx, cz) === 0) {
        skipped++;
        continue;
      }
      const a = j * cols + i;
      const c = a + cols;
      // Counter-clockwise seen from above (+y) so faces point up.
      idx.push(a, c, a + 1, a + 1, c, c + 1);
    }
  }
  return { positions, uvs, indices: Uint32Array.from(idx), skippedCells: skipped };
}

function smoothstep(e0: number, e1: number, x: number) {
  const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0)));
  return t * t * (3 - 2 * t);
}
