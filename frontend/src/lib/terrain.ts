/**
 * Terrain abstraction: TerrainProvider → TerrainData → ground mesh.
 *
 * Only a flat provider exists. It does not claim to know the real ground:
 * its data is marked `placeholder`, and the UI says so. A future provider
 * backed by a licensed elevation source (see docs/MAP_DATA.md) can return
 * a real height grid through the same interface without touching the
 * renderer's callers.
 *
 * All heights are in the site frame (metres, relative to the house's
 * finished floor at y = 0), never raw geographic elevations.
 */
import type { Vec2 } from "./houseModel";
import type { SiteModel } from "./projectModel";

export type TerrainKind = "flat";

/** What the SiteModel stores about terrain: just which provider to use. */
export interface TerrainSpec {
  provider: TerrainKind;
}

export interface TerrainBounds {
  minX: number;
  minZ: number;
  maxX: number;
  maxZ: number;
}

export interface TerrainData {
  /** Provider id, for display and debugging. */
  provider: string;
  /** True when heights are not measured data (e.g. the flat placeholder). */
  placeholder: boolean;
  /** Human-readable source, shown in the UI. */
  source: string;
  bounds: TerrainBounds;
  /** Grid resolution: `cols × rows` samples covering `bounds` (row-major, z rows). */
  cols: number;
  rows: number;
  /** Heights (m, site frame). */
  heights: Float32Array;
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

/** Synchronous flat terrain, so the first frame already has ground. */
export function flatTerrain({ site, bounds }: TerrainRequest): TerrainData {
  const heights = new Float32Array(4).fill(site.groundLevel);
  return {
    provider: "flat",
    placeholder: true,
    source: "Flat placeholder — no elevation data",
    bounds,
    cols: 2,
    rows: 2,
    heights,
  };
}

const PROVIDERS: Record<TerrainKind, TerrainProvider> = { flat: new FlatTerrainProvider() };

export function terrainProviderFor(spec: TerrainSpec | null | undefined): TerrainProvider {
  return PROVIDERS[spec?.provider ?? "flat"] ?? PROVIDERS.flat;
}

/** Bilinear height at a site-frame point (clamped to the grid). */
export function heightAt(t: TerrainData, [x, z]: Vec2): number {
  const { bounds: b, cols, rows, heights } = t;
  const u = clamp01((x - b.minX) / (b.maxX - b.minX || 1)) * (cols - 1);
  const v = clamp01((z - b.minZ) / (b.maxZ - b.minZ || 1)) * (rows - 1);
  const i0 = Math.floor(u);
  const j0 = Math.floor(v);
  const i1 = Math.min(cols - 1, i0 + 1);
  const j1 = Math.min(rows - 1, j0 + 1);
  const fu = u - i0;
  const fv = v - j0;
  const h = (i: number, j: number) => heights[j * cols + i];
  return (h(i0, j0) * (1 - fu) + h(i1, j0) * fu) * (1 - fv) + (h(i0, j1) * (1 - fu) + h(i1, j1) * fu) * fv;
}

/** True when every sample has the same height (the renderer then uses a plain plane). */
export function isFlat(t: TerrainData): boolean {
  return t.heights.every((h) => h === t.heights[0]);
}

function clamp01(v: number) {
  return Math.min(1, Math.max(0, v));
}
