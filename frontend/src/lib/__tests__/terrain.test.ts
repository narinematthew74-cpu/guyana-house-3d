import { describe, expect, it } from "vitest";
import projectFile from "../../data/sample-project.json";
import house from "../../data/sample-house.json";
import type { HouseModel } from "../houseModel";
import type { SiteModel } from "../projectModel";
import { validateSiteModel } from "../projectModel";
import {
  DEM_ZOOM,
  MAX_GRID_NODES,
  TERRARIUM_TILE_SIZE,
  decodeTerrarium,
  encodeTerrarium,
  gridHeightAt,
  lonLatToTile,
  sampleDemGrid,
  sampleElevation,
  tilesForBounds,
  validateDemGrid,
} from "../gis/dem";
import { DemTerrainProvider, type DemTerrainSpec, FlatTerrainProvider, demTerrain, flatTerrain, heightAt, isFlat, terrainMeshData, terrainProviderFor } from "../terrain";
import { DEMO_001 } from "../parcels";
import { siteFromParcel } from "../siteSetup";

const base = projectFile.site as unknown as SiteModel;
const model = house as unknown as HouseModel;
const geo = { location: DEMO_001.location, orientation: DEMO_001.orientation };

/** Synthetic tiles: elevation = a linear ramp in global pixel x (so bilinear sampling is exact). */
function rampTiles(z: number, slopePerPixel = 0.01, offset = 1) {
  // Each tile is built once and reused, like the real loader's tile cache
  // (building a 256 × 256 tile for every sample made this test slow).
  const cache = new Map<string, Float32Array>();
  return (t: { z: number; x: number; y: number }) => {
    if (t.z !== z) return null;
    const key = `${t.x}/${t.y}`;
    const hit = cache.get(key);
    if (hit) return hit;
    const a = new Float32Array(TERRARIUM_TILE_SIZE * TERRARIUM_TILE_SIZE);
    for (let py = 0; py < TERRARIUM_TILE_SIZE; py++)
      for (let px = 0; px < TERRARIUM_TILE_SIZE; px++) a[py * TERRARIUM_TILE_SIZE + px] = offset + slopePerPixel * ((t.x * TERRARIUM_TILE_SIZE + px) % 1000);
    cache.set(key, a);
    return a;
  };
}

describe("DEM tile maths and decoding", () => {
  it("converts lon/lat to Web Mercator tiles (known values)", () => {
    expect(lonLatToTile({ lat: 0, lon: 0 }, 1)).toEqual({ x: 1, y: 1 });
    expect(lonLatToTile({ lat: 0, lon: -180 }, 3).x).toBe(0);
    expect(lonLatToTile({ lat: 85.0511287798, lon: 0 }, 2).y).toBeCloseTo(0, 6);
    // DEMO-001 at z15: x = (121.845115°/360°)·2¹⁵ ≈ 11090.6; y = (1 − ln(tan φ + sec φ)/π)/2·2¹⁵ ≈ 15763.2 (worked by hand).
    const g = lonLatToTile(DEMO_001.location.origin, DEM_ZOOM);
    expect(Math.floor(g.x)).toBe(11090);
    expect(Math.floor(g.y)).toBe(15763);
  });

  it("decodes Terrarium pixels (and round-trips encode → decode)", () => {
    for (const v of [0, 1.5, -2.25, 123.75, 8848]) {
      const [r, g, b] = encodeTerrarium(v);
      expect(decodeTerrarium([r, g, b, 255], 1, 1)[0]).toBeCloseTo(v, 2);
    }
    expect(decodeTerrarium([128, 0, 0, 255], 1, 1)[0]).toBe(0);
  });

  it("lists the tiles covering a site area", () => {
    const tiles = tilesForBounds({ minX: -80, minZ: -80, maxX: 95, maxZ: 110 }, geo);
    expect(tiles.length).toBeGreaterThan(0);
    expect(tiles.length).toBeLessThan(5);
    expect(tiles.every((t) => t.z === DEM_ZOOM)).toBe(true);
  });

  it("samples elevations bilinearly and reports missing tiles", () => {
    const tiles = rampTiles(DEM_ZOOM);
    const h = sampleElevation(DEMO_001.location.origin, DEM_ZOOM, tiles);
    expect(h).not.toBeNull();
    expect(sampleElevation(DEMO_001.location.origin, DEM_ZOOM, () => null)).toBeNull();
  });

  it("samples a grid in site metres with the requested resolution", () => {
    const b = { minX: -20, minZ: -20, maxX: 20, maxZ: 40 };
    const g = sampleDemGrid(b, 4, geo, rampTiles(DEM_ZOOM));
    expect(g.cols).toBe(11);
    expect(g.rows).toBe(16);
    expect(g.heights.length).toBe(11 * 16);
    expect(validateDemGrid(g)).toEqual([]);
    expect(gridHeightAt(g, [-20, -20])).toBeCloseTo(g.heights[0], 6);
    expect(() => sampleDemGrid(b, 4, geo, () => null)).toThrow();
    expect(() => sampleDemGrid({ minX: 0, minZ: 0, maxX: 5000, maxZ: 5000 }, 1, geo, rampTiles(DEM_ZOOM))).toThrow();
    expect(MAX_GRID_NODES).toBe(25600);
  }, 20000);

  it("rejects implausible grids", () => {
    expect(validateDemGrid({ minX: 0, minZ: 0, maxX: 1, maxZ: 1, cols: 2, rows: 2, heights: [1, 2, 3] }).length).toBe(1);
    expect(validateDemGrid({ minX: 0, minZ: 0, maxX: 1, maxZ: 1, cols: 2, rows: 2, heights: [1, 2, 3, 99999] }).length).toBe(1);
    expect(validateDemGrid(null).length).toBe(1);
  });
});

describe("terrain providers", () => {
  const bounds = { minX: -10, minZ: -10, maxX: 10, maxZ: 10 };

  it("flat is the labelled fallback", async () => {
    const t = await new FlatTerrainProvider().getTerrain({ site: base, bounds });
    expect(t.kind).toBe("flat");
    expect(t.placeholder).toBe(true);
    expect(isFlat(t)).toBe(true);
    expect(heightAt(t, [3, 4])).toBeCloseTo(base.groundLevel, 6);
    expect(terrainProviderFor(null).id).toBe("flat");
  });

  const spec: DemTerrainSpec = {
    provider: "dem",
    source: "terrain-tiles",
    zoom: 15,
    resolution: 10,
    grid: { minX: -10, minZ: -10, maxX: 10, maxZ: 10, cols: 3, rows: 3, heights: [1, 1.5, 2, 1, 1.5, 2, 1, 1.5, 2.5] },
    referenceElevation: 1.5,
    basis: { origin: { ...DEMO_001.location.origin }, frontBearing: 14.5 },
    provenance: { provider: "terrain-tiles", dataset: "Terrain Tiles", retrievedAt: "2026-09-24", licence: "Public domain", attribution: "USGS", authoritative: false, accuracy: "coarse" },
  };

  it("DEM terrain maps the reference elevation to ground level and keeps the absolute range", async () => {
    const site = { ...base, terrain: spec };
    const t = await new DemTerrainProvider().getTerrain({ site, bounds });
    expect(t.kind).toBe("dem");
    expect(t.placeholder).toBe(false);
    expect(heightAt(t, [0, 0])).toBeCloseTo(base.groundLevel, 6); // 1.5 m under the house → ground level
    expect(heightAt(t, [10, 10])).toBeCloseTo(base.groundLevel + 1, 6);
    expect(t.elevationRange).toEqual({ min: 1, max: 2.5 });
    expect(terrainProviderFor(spec).id).toBe("dem");
    expect(demTerrain(spec, -0.15).referenceElevation).toBe(1.5);
  });

  it("an invalid stored grid falls back to flat", async () => {
    const bad = { ...spec, grid: { ...spec.grid, heights: [1, 2] } };
    const t = await new DemTerrainProvider().getTerrain({ site: { ...base, terrain: bad }, bounds });
    expect(t.kind).toBe("flat");
  });

  it("the SiteModel validates DEM terrain and its provenance", () => {
    const site = { ...siteFromParcel(DEMO_001, model, base), terrain: spec };
    expect(validateSiteModel(site, model)).toEqual([]);
    const claimed = { ...site, terrain: { ...spec, provenance: { ...spec.provenance, authoritative: true } } } as unknown as SiteModel;
    expect(validateSiteModel(claimed, model).some((e) => /authoritative/.test(e))).toBe(true);
    expect(validateSiteModel({ ...site, terrain: { provider: "lidar" } } as unknown as SiteModel, model).some((e) => /Unknown terrain provider/.test(e))).toBe(true);
  });
});

describe("terrain mesh", () => {
  const t = demTerrain(
    {
      provider: "dem",
      source: "terrain-tiles",
      zoom: 15,
      resolution: 10,
      grid: { minX: -40, minZ: -40, maxX: 40, maxZ: 40, cols: 9, rows: 9, heights: Array.from({ length: 81 }, (_, i) => 2 + (i % 9) * 0.25) },
      referenceElevation: 2,
      basis: { origin: { lat: 6.8, lon: -58.15 }, frontBearing: 0 },
      provenance: { provider: "t", dataset: "t", retrievedAt: "x", licence: "x", attribution: "x", authoritative: false, accuracy: "x" },
    },
    -0.15,
  );

  it("builds a grid mesh with upward faces and metre UVs", () => {
    const m = terrainMeshData(t, null, -0.15);
    expect(m.positions.length).toBe(81 * 3);
    expect(m.indices.length).toBe(8 * 8 * 6);
    expect(m.uvs[0]).toBe(-40);
    // First triangle's normal points up.
    const p = (k: number) => [m.positions[k * 3], m.positions[k * 3 + 1], m.positions[k * 3 + 2]];
    const [a, b, c] = [p(m.indices[0]), p(m.indices[1]), p(m.indices[2])];
    const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    expect(u[2] * v[0] - u[0] * v[2]).toBeGreaterThan(0);
  });

  it("leaves the lot pad to the site renderer and blends to ground level at its edge", () => {
    const pad = { minX: -10, minZ: -10, maxX: 10, maxZ: 10 };
    const m = terrainMeshData(t, pad, -0.15, 10);
    expect(m.skippedCells).toBe(4);
    expect(m.indices.length).toBe((64 - 4) * 6);
    // The node at the pad corner (10, 10) is flattened just under ground level.
    const k = 5 * 9 + 5;
    expect(m.positions[k * 3 + 1]).toBeCloseTo(-0.17, 6);
    // Far from the pad the DEM height is kept.
    expect(m.positions[(8 * 9 + 8) * 3 + 1]).toBeCloseTo(t.heights[80], 5);
  });

  it("a flat terrain gives a flat mesh at ground level", () => {
    const f = flatTerrain({ site: base, bounds: { minX: 0, minZ: 0, maxX: 10, maxZ: 10 } });
    const m = terrainMeshData(f, null, base.groundLevel);
    for (let i = 1; i < m.positions.length; i += 3) expect(m.positions[i]).toBeCloseTo(base.groundLevel, 6);
  });
});
