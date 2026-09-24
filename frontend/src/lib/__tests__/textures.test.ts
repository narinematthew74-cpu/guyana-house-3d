import { describe, expect, it } from "vitest";
import {
  ROOF_PROFILES,
  cellular,
  corrugatedHeight,
  fbm,
  generateTextureSet,
  heightToNormal,
  hexToRgb,
  trapezoidalHeight,
} from "../textures";
import { MATERIAL_PRESETS, type MaterialPreset, groupedPresets } from "../materials";

const SIZE = 64;

describe("roof sheet profiles", () => {
  it("corrugation is a 76 mm pitch, ~18 mm deep wave", () => {
    const { pitch, depth } = ROOF_PROFILES.corrugated;
    expect(pitch).toBeCloseTo(0.0762);
    expect(corrugatedHeight(0)).toBeCloseTo(0);
    expect(corrugatedHeight(pitch / 2)).toBeCloseTo(depth);
    expect(corrugatedHeight(pitch)).toBeCloseTo(0);
  });

  it("trapezoidal ribs reach full height at the rib centre and are flat-ish in the pan", () => {
    const { pitch, depth } = ROOF_PROFILES.trapezoidal;
    expect(trapezoidalHeight(pitch / 2)).toBeCloseTo(depth);
    expect(trapezoidalHeight(0)).toBeLessThan(0.004);
    // Periodic: one pitch later it's the same.
    expect(trapezoidalHeight(0.123 + pitch)).toBeCloseTo(trapezoidalHeight(0.123));
  });
});

describe("noise building blocks", () => {
  it("fbm is normalised and seamless across the tile edge", () => {
    const n = fbm(SIZE, SIZE, 4, 4, 3, 0.5, 1);
    let min = Infinity;
    let max = -Infinity;
    for (const v of n) {
      min = Math.min(min, v);
      max = Math.max(max, v);
    }
    expect(min).toBeCloseTo(0);
    expect(max).toBeCloseTo(1);
    // Left and right columns are neighbours when tiled: they should be close.
    let diff = 0;
    for (let y = 0; y < SIZE; y++) diff += Math.abs(n[y * SIZE] - n[y * SIZE + SIZE - 1]);
    expect(diff / SIZE).toBeLessThan(0.1);
  });

  it("fbm is deterministic for a seed", () => {
    expect(fbm(16, 16, 2, 2, 2, 0.5, 7)).toEqual(fbm(16, 16, 2, 2, 2, 0.5, 7));
  });

  it("cellular gives one id per cell and distances within range", () => {
    const c = cellular(SIZE, SIZE, 4, 4, 3);
    expect(Math.max(...c.f1)).toBeLessThan(1.5);
    expect(new Set(c.cellValue).size).toBeLessThanOrEqual(16);
    expect(new Set(c.cellValue).size).toBeGreaterThan(8);
  });

  it("a flat height field gives straight-up normals", () => {
    const n = heightToNormal(new Float32Array(16), 4, 4, 0.01, 0.01, 1);
    expect([n[0], n[1], n[2]]).toEqual([128, 128, 255]);
  });

  it("a slope tilts the normal against the rise", () => {
    const h = new Float32Array(16);
    for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) h[y * 4 + x] = x === 1 ? 0.01 : 0;
    const n = heightToNormal(h, 4, 4, 0.01, 0.01, 1);
    // Pixel (0,0): height rises to the right, so the normal leans to −x.
    expect(n[0]).toBeLessThan(128);
  });

  it("parses hex colours", () => {
    expect(hexToRgb("#ff8000")).toEqual([1, 128 / 255, 0]);
    expect(() => hexToRgb("red")).toThrow();
  });
});

describe("generateTextureSet", () => {
  const all = (["roof", "walls", "floor"] as const).flatMap((s) => MATERIAL_PRESETS[s]);

  it.each(all.map((p) => [p.id, p] as const))("%s produces valid maps", (_id, preset) => {
    const t = generateTextureSet(preset.finish, preset, SIZE);
    expect(t.width).toBe(SIZE);
    expect(t.height).toBe(SIZE);
    for (const map of [t.color, t.normal, t.orm]) expect(map.length).toBe(SIZE * SIZE * 4);
    expect(t.tileMeters[0]).toBeGreaterThan(0.3);
    expect(t.tileMeters[1]).toBeGreaterThan(0.3);
    // Normal map z (blue) should always point outwards.
    for (let i = 2; i < t.normal.length; i += 4) {
      if (t.normal[i] < 128) throw new Error(`inward normal at ${i}`);
    }
  });

  it("is deterministic", () => {
    const p = MATERIAL_PRESETS.roof[0];
    expect(generateTextureSet(p.finish, p, 32).color).toEqual(generateTextureSet(p.finish, p, 32).color);
  });

  it("unpainted metal roofs are metallic, paints are not", () => {
    const avgMetal = (id: string, surface: "roof" | "walls") => {
      const p = MATERIAL_PRESETS[surface].find((x) => x.id === id)!;
      const t = generateTextureSet(p.finish, p, 32);
      let sum = 0;
      for (let i = 2; i < t.orm.length; i += 4) sum += t.orm[i];
      return sum / (t.orm.length / 4) / 255;
    };
    expect(avgMetal("galv-corrugated", "roof")).toBeGreaterThan(0.7);
    expect(avgMetal("painted-blue", "roof")).toBeLessThan(0.4);
    expect(avgMetal("acrylic-white", "walls")).toBe(0);
  });

  it("weathering adds roughness to galvanized sheets", () => {
    const avgRough = (id: string) => {
      const p = MATERIAL_PRESETS.roof.find((x) => x.id === id)!;
      const t = generateTextureSet(p.finish, p, 64);
      let sum = 0;
      for (let i = 1; i < t.orm.length; i += 4) sum += t.orm[i];
      return sum / (t.orm.length / 4);
    };
    expect(avgRough("galv-corrugated-weathered")).toBeGreaterThan(avgRough("galv-corrugated"));
  });
});

describe("material catalogue", () => {
  it("offers corrugated and trapezoidal sheets, galvanized, Aluzinc and pre-painted", () => {
    const roofs = MATERIAL_PRESETS.roof.map((p) => p.finish);
    const kinds = new Set(roofs.map((f) => (f.kind === "roof-sheet" ? `${f.profile}/${f.coating}` : "")));
    expect(kinds).toContain("corrugated/galvanized");
    expect(kinds).toContain("corrugated/aluzinc");
    expect(kinds).toContain("trapezoidal/painted");
  });

  it("has a textured wall coating and both concrete and tile floors", () => {
    expect(MATERIAL_PRESETS.walls.some((p) => p.finish.kind === "paint" && p.finish.texture === "troweltex")).toBe(true);
    expect(MATERIAL_PRESETS.floor.some((p) => p.finish.kind === "concrete")).toBe(true);
    expect(MATERIAL_PRESETS.floor.some((p) => p.finish.kind === "tile")).toBe(true);
  });

  it("groups presets without losing any", () => {
    for (const s of ["roof", "walls", "floor"] as const) {
      const n = groupedPresets(s).reduce((sum, g) => sum + g.presets.length, 0);
      expect(n).toBe(MATERIAL_PRESETS[s].length);
    }
  });
});

describe("photo textures", () => {
  it("every photo texture in the catalogue is in the download script", async () => {
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    const script = readFileSync(fileURLToPath(new URL("../../../../tools/get-photo-textures.ps1", import.meta.url)), "utf8");
    const { SITE_PRESETS: site } = await import("../materials");
    const all: MaterialPreset[] = [...MATERIAL_PRESETS.roof, ...MATERIAL_PRESETS.walls, ...MATERIAL_PRESETS.floor, ...Object.values(site)];
    const ids = all.flatMap((p) => (p.photo ? [p.photo.id] : []));
    expect(ids.length).toBeGreaterThan(3);
    for (const id of ids) expect(script).toContain(`"${id}"`);
  });
});
