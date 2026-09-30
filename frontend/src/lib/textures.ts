/**
 * Procedural PBR texture generation for local building materials.
 *
 * Everything here is pure TypeScript (no DOM, no three.js), so it runs in the
 * browser, in Node tests, or later on a server. Each generator returns raw
 * RGBA pixel buffers for three maps plus the real-world size one texture tile
 * covers, so the renderer can tile it at true scale:
 *
 *   color  – sRGB albedo
 *   normal – tangent-space normal map (OpenGL convention, +Y = +v)
 *   orm    – R: unused (255), G: roughness, B: metalness  (three.js layout)
 *
 * All textures tile seamlessly: every noise and cell function is periodic.
 * Dimensions are in meters and come from real product profiles.
 */

export interface TextureSet {
  width: number;
  height: number;
  /** World size of one texture tile in meters: [along u, along v]. */
  tileMeters: [number, number];
  color: Uint8Array;
  normal: Uint8Array;
  orm: Uint8Array;
}

// ---------------------------------------------------------------------------
// Finishes (the data a material preset carries)
// ---------------------------------------------------------------------------

export type RoofProfile = "corrugated" | "trapezoidal";
export type RoofCoating = "galvanized" | "aluzinc" | "painted";

export type Finish =
  | {
      kind: "roof-sheet";
      profile: RoofProfile;
      coating: RoofCoating;
      /** 0 = new sheet, 1 = heavily weathered (streaks, white rust / chalking). */
      weathering: number;
    }
  | {
      kind: "paint";
      texture: "smooth" | "troweltex";
      /** Troweltex grade (Harris sells fine, medium and coarse). */
      grade?: "fine" | "medium" | "coarse";
    }
  | {
      kind: "concrete";
      /** false = outdoor broom-finished concrete (apron, walkways, steps). */
      polished?: boolean;
    }
  | { kind: "grass" }
  | { kind: "sand" }
  | {
      kind: "tile";
      /** Tile size in meters: 0.6 for 60×60 cm, or [0.2, 1.2] for a 20×120 cm plank. */
      tileSize: number | [number, number];
      groutColor: string;
      /** "block" = cast concrete units (exposed block walls). */
      pattern: "plain" | "speckle" | "marble" | "stone" | "wood" | "block";
      /** Row offset as a fraction of the tile length (0.5 = half bond for planks). */
      stagger?: 0 | 0.5 | 0.33;
    }
  | { kind: "wood"; boardWidth: number }
  | {
      kind: "pavers";
      /** Bestcrete-style "Brick" (198×100 mm, half bond) or "Pathway" slab (398×398 mm). */
      pattern: "brick" | "slab";
      jointColor: string;
    }
  | { kind: "asphalt" };

/** Base appearance shared with the preset (color is sRGB hex). */
export interface Appearance {
  color: string;
  roughness: number;
  metalness: number;
}

/**
 * Real profile dimensions (meters).
 * Corrugated: 76 mm (3") pitch, ~18 mm deep sinusoid — the classic "zinc" sheet.
 * Trapezoidal: 5-rib sheet, ~190 mm rib centres, ~25 mm rib height, with two
 * small stiffening ribs in each pan.
 */
export const ROOF_PROFILES = {
  corrugated: { pitch: 0.0762, depth: 0.018, ribsPerTile: 12 },
  trapezoidal: { pitch: 0.19, depth: 0.025, ribsPerTile: 5, ribTop: 0.03, flank: 0.028 },
} as const;

/** Sheet length covered by one texture tile along the slope (6 ft). */
const ROOF_TILE_LENGTH = 1.8288;

// ---------------------------------------------------------------------------
// Public entry point
// ---------------------------------------------------------------------------

export function generateTextureSet(
  finish: Finish,
  appearance: Appearance,
  size = 1024,
  seed = 1,
): TextureSet {
  switch (finish.kind) {
    case "roof-sheet":
      return roofSheet(finish, appearance, size, seed);
    case "paint":
      return finish.texture === "troweltex"
        ? troweltex(appearance, size, seed, finish.grade ?? "coarse")
        : smoothPaint(appearance, size, seed);
    case "concrete":
      return finish.polished === false
        ? broomConcrete(appearance, size, seed)
        : polishedConcrete(appearance, size, seed);
    case "grass":
      return grass(appearance, size, seed);
    case "sand":
      return sand(appearance, size, seed);
    case "tile":
      return tiles(
        {
          size: typeof finish.tileSize === "number" ? [finish.tileSize, finish.tileSize] : finish.tileSize,
          joint: finish.groutColor,
          pattern: finish.pattern === "block" ? "paver" : finish.pattern,
          stagger: finish.stagger ?? 0,
          jointWidth: 0.003,
          bevel: 0.0025,
          bevelDepth: 0.0008,
          toneVariation: finish.pattern === "wood" ? 0.12 : 0.025,
        },
        appearance,
        size,
        seed,
      );
    case "pavers":
      return tiles(
        {
          size: finish.pattern === "brick" ? [0.198, 0.1] : [0.398, 0.398],
          joint: finish.jointColor,
          pattern: "paver",
          stagger: finish.pattern === "brick" ? 0.5 : 0,
          jointWidth: 0.004,
          bevel: 0.006,
          bevelDepth: 0.004,
          toneVariation: 0.1,
        },
        appearance,
        size,
        seed,
      );
    case "asphalt":
      return asphalt(appearance, size, seed);
    case "wood":
      return woodBoards(finish, appearance, size, seed);
  }
}

// ---------------------------------------------------------------------------
// Generators
// ---------------------------------------------------------------------------

function roofSheet(
  f: Extract<Finish, { kind: "roof-sheet" }>,
  a: Appearance,
  size: number,
  seed: number,
): TextureSet {
  const prof = ROOF_PROFILES[f.profile];
  const tileU = prof.pitch * prof.ribsPerTile;
  const tileV = ROOF_TILE_LENGTH;
  const w = size;
  const h = size;
  const base = hexToRgb(a.color);
  const painted = f.coating === "painted";

  // Spangle: zinc crystals. Galvanized ≈ 8–15 mm, Aluzinc much finer.
  const spangleCell = f.coating === "galvanized" ? 0.011 : 0.004;
  const spangle = painted
    ? null
    : cellular(w, h, Math.round(tileU / spangleCell), Math.round(tileV / spangleCell), seed + 11);
  const orangePeel = fbm(w, h, 64, 64, 3, 0.5, seed + 3);
  // Streaks run down the slope: fine across the ribs, long along v.
  const streaks = fbm(w, h, 96, 3, 4, 0.55, seed + 5);
  const blotch = fbm(w, h, 6, 6, 4, 0.5, seed + 7);
  const weather = clamp01(f.weathering);

  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const u = (x / w) * tileU;
      const hp = f.profile === "corrugated" ? corrugatedHeight(u) : trapezoidalHeight(u);
      // Troughs collect run-off, so weathering concentrates there.
      const trough = 1 - hp / prof.depth;

      let shade = 1;
      let rough = a.roughness;
      let metal = a.metalness;
      let r = base[0];
      let g = base[1];
      let b = base[2];

      if (spangle) {
        const cell = spangle.cellValue[i];
        const contrast = f.coating === "galvanized" ? 0.1 : 0.05;
        shade += (cell - 0.5) * contrast;
        rough += (cell - 0.5) * (f.coating === "galvanized" ? 0.12 : 0.06);
        // Crystal boundaries catch a little less light.
        if (spangle.edge[i] < 0.08) shade -= 0.025;
      } else {
        shade += (orangePeel[i] - 0.5) * 0.03;
      }

      const streak = smoothstep(0.45, 0.8, streaks[i]) * trough * weather;
      const patch = smoothstep(0.55, 0.75, blotch[i]) * weather;
      if (painted) {
        // UV chalking lightens and dulls old paint; run-off darkens troughs.
        const chalk = patch * 0.2 + weather * 0.15;
        r = mix(r, 0.85, chalk * 0.35);
        g = mix(g, 0.85, chalk * 0.35);
        b = mix(b, 0.85, chalk * 0.35);
        shade -= streak * 0.12;
        rough += chalk * 0.3 + streak * 0.1;
      } else {
        // Dark run-off streaks and chalky white rust (zinc hydroxide/carbonate).
        shade -= streak * 0.22;
        const whiteRust = smoothstep(0.6, 0.85, blotch[i] * 0.6 + streaks[i] * 0.4) * weather * trough;
        r = mix(r, 0.82, whiteRust * 0.7);
        g = mix(g, 0.83, whiteRust * 0.7);
        b = mix(b, 0.8, whiteRust * 0.7);
        rough += streak * 0.25 + whiteRust * 0.45 + patch * 0.1;
        metal -= whiteRust * 0.55 + streak * 0.2;
      }

      writeRgb(color, i, r * shade, g * shade, b * shade);
      writeOrm(orm, i, rough, metal);
      // Micro relief: spangle is almost flat; paint has orange peel.
      height[i] = hp + (painted ? (orangePeel[i] - 0.5) * 0.00012 : 0);
    }
  }

  return {
    width: w,
    height: h,
    tileMeters: [tileU, tileV],
    color,
    normal: heightToNormal(height, w, h, tileU / w, tileV / h, 1),
    orm,
  };
}

/** Sinusoidal corrugation, 0 at the trough, depth at the crest. */
export function corrugatedHeight(u: number): number {
  const { pitch, depth } = ROOF_PROFILES.corrugated;
  return depth * 0.5 * (1 - Math.cos((2 * Math.PI * u) / pitch));
}

/** Trapezoidal rib centred in each pitch, with two shallow pan stiffeners. */
export function trapezoidalHeight(u: number): number {
  const { pitch, depth, ribTop, flank } = ROOF_PROFILES.trapezoidal;
  const t = mod(u, pitch) - pitch / 2; // −pitch/2 .. pitch/2, rib centred at 0
  const d = Math.abs(t);
  if (d <= ribTop / 2) return depth;
  if (d <= ribTop / 2 + flank) return depth * (1 - smoothstep(0, 1, (d - ribTop / 2) / flank));
  // Pan: two 3 mm stiffening ribs at ±~55% of the half pan.
  const pan = d - ribTop / 2 - flank;
  const panHalf = pitch / 2 - ribTop / 2 - flank;
  const s = Math.abs(pan - panHalf * 0.5) / 0.008;
  return s < 1 ? 0.003 * (0.5 + 0.5 * Math.cos(Math.PI * s)) : 0;
}

function smoothPaint(a: Appearance, size: number, seed: number): TextureSet {
  // Roller-applied acrylic: fine stipple, very slight tonal variation.
  const w = size;
  const h = size;
  const tile = 1.0;
  const stipple = fbm(w, h, 180, 180, 3, 0.5, seed + 1);
  const cloud = fbm(w, h, 5, 5, 4, 0.5, seed + 2);
  const base = hexToRgb(a.color);
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const shade = 1 + (cloud[i] - 0.5) * 0.035 + (stipple[i] - 0.5) * 0.02;
    writeRgb(color, i, base[0] * shade, base[1] * shade, base[2] * shade);
    writeOrm(orm, i, a.roughness + (stipple[i] - 0.5) * 0.08, 0);
    height[i] = (stipple[i] - 0.5) * 0.00035;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

function troweltex(
  a: Appearance,
  size: number,
  seed: number,
  grade: "fine" | "medium" | "coarse",
): TextureSet {
  // Textured coating: sand-sized aggregate plus trowel/roller ridges.
  // Coarse ≈ 3.6 mm grains, medium ≈ 2.5 mm, fine ≈ 1.6 mm with less relief.
  const w = size;
  const h = size;
  const tile = 0.8;
  const cells = grade === "coarse" ? 220 : grade === "medium" ? 320 : 480;
  const relief = grade === "coarse" ? 1 : grade === "medium" ? 0.7 : 0.45;
  const grains = cellular(w, h, cells, cells, seed + 21);
  const swirl = fbm(w, h, 10, 14, 5, 0.55, seed + 22);
  const ridgeNoise = fbm(w, h, 24, 8, 4, 0.5, seed + 23);
  const cloud = fbm(w, h, 4, 4, 3, 0.5, seed + 24);
  const base = hexToRgb(a.color);
  const height = new Float32Array(w * h);
  for (let i = 0; i < w * h; i++) {
    const grain = 1 - smoothstep(0, 0.9, grains.f1[i]); // dome per grain
    const ridge = 1 - Math.abs(Math.sin((swirl[i] * 7 + ridgeNoise[i] * 3) * Math.PI));
    height[i] = (grain * 0.0011 * (0.6 + grains.cellValue[i] * 0.8) + ridge * 0.0012) * relief;
  }
  const { min, max } = range(height);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const hn = (height[i] - min) / (max - min || 1);
    // Baked cavity darkening: dirt and shadow sit in the low spots.
    const shade = 0.86 + hn * 0.16 + (cloud[i] - 0.5) * 0.04;
    writeRgb(color, i, base[0] * shade, base[1] * shade, base[2] * shade);
    writeOrm(orm, i, a.roughness + (1 - hn) * 0.05, 0);
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

function polishedConcrete(a: Appearance, size: number, seed: number): TextureSet {
  const w = size;
  const h = size;
  const tile = 2.0;
  const mottle = fbm(w, h, 6, 6, 5, 0.55, seed + 31);
  const trowel = fbm(w, h, 3, 16, 3, 0.5, seed + 32);
  const fine = fbm(w, h, 160, 160, 2, 0.5, seed + 33);
  const agg = cellular(w, h, 260, 260, seed + 34); // ~7.7 mm cells
  const base = hexToRgb(a.color);
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    let shade = 1 + (mottle[i] - 0.5) * 0.16 + (trowel[i] - 0.5) * 0.05 + (fine[i] - 0.5) * 0.04;
    // "Salt and pepper" exposed fines from grinding: a few small light/dark flecks.
    const cv = agg.cellValue[i];
    if (agg.f1[i] < 0.28 && (cv > 0.86 || cv < 0.08)) shade += cv > 0.5 ? 0.12 : -0.14;
    writeRgb(color, i, base[0] * shade, base[1] * shade, base[2] * shade);
    // Polished but not uniform: burnished areas are glossier.
    writeOrm(orm, i, a.roughness + (mottle[i] - 0.5) * 0.18 + (fine[i] - 0.5) * 0.05, 0);
    height[i] = (fine[i] - 0.5) * 0.00005;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

function broomConcrete(a: Appearance, size: number, seed: number): TextureSet {
  // Outdoor slab: broom-textured across the path, slightly weathered, matte.
  const w = size;
  const h = size;
  const tile = 2.0;
  const mottle = fbm(w, h, 5, 5, 5, 0.55, seed + 61);
  const broom = fbm(w, h, 2, 420, 2, 0.5, seed + 62); // fine lines along u
  const pits = cellular(w, h, 300, 300, seed + 63);
  const stain = fbm(w, h, 3, 3, 4, 0.5, seed + 64);
  const base = hexToRgb(a.color);
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const pit = pits.f1[i] < 0.12 && pits.cellValue[i] > 0.7 ? 1 : 0;
    let shade = 1 + (mottle[i] - 0.5) * 0.16 + (broom[i] - 0.5) * 0.035 - pit * 0.12;
    shade -= smoothstep(0.6, 0.85, stain[i]) * 0.08; // rain / soil staining
    writeRgb(color, i, base[0] * shade, base[1] * shade, base[2] * shade * 0.98);
    writeOrm(orm, i, a.roughness + (broom[i] - 0.5) * 0.08, 0);
    height[i] = (broom[i] - 0.5) * 0.0006 - pit * 0.0006;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

function grass(a: Appearance, size: number, seed: number): TextureSet {
  // Tropical lawn seen from standing height: mixed blade colours, clumps,
  // a few dry / sandy patches. Tiles every 3 m; the renderer adds a second,
  // much larger variation on top so the repeat isn't visible.
  const w = size;
  const h = size;
  const tile = 3.0;
  const clumps = fbm(w, h, 24, 24, 4, 0.55, seed + 71);
  const blades = cellular(w, h, 280, 280, seed + 72); // ~11 mm cells ≈ tufts of blades
  const fineBlades = fbm(w, h, 200, 200, 2, 0.5, seed + 73);
  const patch = fbm(w, h, 4, 4, 5, 0.55, seed + 74);
  const hue = fbm(w, h, 10, 10, 3, 0.5, seed + 75);
  const base = hexToRgb(a.color);
  const dry: [number, number, number] = [0.55, 0.52, 0.3];
  const soil: [number, number, number] = [0.42, 0.35, 0.25];
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const tip = 1 - smoothstep(0.0, 0.55, blades.f1[i]);
    const blade = tip * (0.6 + blades.cellValue[i] * 0.8);
    let r = base[0] * (0.9 + hue[i] * 0.2);
    let g = base[1] * (0.94 + (1 - hue[i]) * 0.12);
    let b = base[2];
    const dryAmt = smoothstep(0.62, 0.85, patch[i]) * 0.6;
    r = mix(r, dry[0], dryAmt);
    g = mix(g, dry[1], dryAmt);
    b = mix(b, dry[2], dryAmt);
    const soilAmt = smoothstep(0.78, 0.95, patch[i] * 0.6 + (1 - clumps[i]) * 0.4) * 0.7;
    r = mix(r, soil[0], soilAmt);
    g = mix(g, soil[1], soilAmt);
    b = mix(b, soil[2], soilAmt);
    // Self-shadowing between blades: tips bright, base dark.
    const shade = 0.62 + blade * 0.38 + (fineBlades[i] - 0.5) * 0.18 + (clumps[i] - 0.5) * 0.22;
    writeRgb(color, i, r * shade, g * shade, b * shade);
    writeOrm(orm, i, a.roughness - blade * 0.1, 0);
    height[i] = blade * 0.004 + clumps[i] * 0.01;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 0.6),
    orm,
  };
}

function sand(a: Appearance, size: number, seed: number): TextureSet {
  // White sand fill: fine pale grains, darker mineral specks, a little leaf
  // litter and a soft trodden unevenness. Tiles every 2 m; the renderer adds
  // a larger variation on top.
  const w = size;
  const h = size;
  const tile = 2.0;
  const grains = cellular(w, h, 256, 256, seed + 91); // ~8 mm clusters of grains
  const fine = fbm(w, h, 256, 256, 2, 0.5, seed + 92);
  const trodden = fbm(w, h, 6, 6, 4, 0.55, seed + 93);
  const mottle = fbm(w, h, 3, 3, 4, 0.5, seed + 94);
  const specks = cellular(w, h, 80, 80, seed + 95);
  const base = hexToRgb(a.color);
  const mineral: [number, number, number] = [0.38, 0.35, 0.31];
  const leaf: [number, number, number] = [0.46, 0.34, 0.2];
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const grain = 1 - smoothstep(0.0, 0.7, grains.f1[i]);
    const shade = 0.93 + grain * grains.cellValue[i] * 0.1 + (fine[i] - 0.5) * 0.12 + (trodden[i] - 0.5) * 0.05;
    let r = base[0] * (1 + (mottle[i] - 0.5) * 0.05);
    let g = base[1];
    let b = base[2] * (1 - (mottle[i] - 0.5) * 0.1);
    const speck = specks.f1[i] < 0.1 && specks.cellValue[i] > 0.82 ? 0.75 : 0;
    r = mix(r, mineral[0], speck);
    g = mix(g, mineral[1], speck);
    b = mix(b, mineral[2], speck);
    const litter = specks.f1[i] < 0.28 && specks.cellValue[i] < 0.025 ? 0.85 : 0;
    r = mix(r, leaf[0], litter);
    g = mix(g, leaf[1], litter);
    b = mix(b, leaf[2], litter);
    writeRgb(color, i, r * shade, g * shade, b * shade);
    writeOrm(orm, i, a.roughness - grain * 0.06, 0);
    height[i] = trodden[i] * 0.003 + grain * 0.0008 + litter * 0.001;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

interface TileLayout {
  /** Tile / paver size [along u, along v] in meters. */
  size: [number, number];
  joint: string;
  pattern: "plain" | "speckle" | "marble" | "stone" | "wood" | "paver";
  stagger: 0 | 0.5 | 0.33;
  jointWidth: number;
  bevel: number;
  bevelDepth: number;
  toneVariation: number;
}

/**
 * Rectangular tiles, planks or pavers with joints, bevelled edges and
 * per-unit tone variation. One texture covers roughly 2.4 m so neighbouring
 * units differ without an obvious repeat; rows can be offset (half bond).
 */
function tiles(t: TileLayout, a: Appearance, size: number, seed: number): TextureSet {
  const [tw, th] = t.size;
  const nu = Math.max(1, Math.round(2.4 / tw));
  let nv = Math.max(1, Math.round(2.4 / th));
  // Keep the row offset periodic across the texture.
  if (t.stagger === 0.5 && nv % 2) nv += 1;
  if (t.stagger === 0.33) nv = Math.max(3, Math.round(nv / 3) * 3);
  const w = size;
  const h = size;
  const tileU = nu * tw;
  const tileV = nv * th;
  const mu = tileU / w;
  const mv = tileV / h;
  const base = hexToRgb(a.color);
  const jointRgb = hexToRgb(t.joint);
  const cloud = fbm(w, h, 8, 8, 5, 0.5, seed + 41);
  const turb = fbm(w, h, 3, 3, 4, 0.45, seed + 42);
  const grain = fbm(w, h, 6, 90, 5, 0.55, seed + 45); // long streaks along u
  const speck = cellular(w, h, Math.round(tileU / 0.004), Math.round(tileV / 0.004), seed + 43);
  const rng = mulberry32(seed + 44);
  const count = nu * nv;
  const tone = Array.from({ length: count }, () => 1 + (rng() - 0.5) * 2 * t.toneVariation);
  const angle = Array.from({ length: count }, () => rng() * Math.PI);
  const phase = Array.from({ length: count }, () => rng() * 10);

  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    const yw = (y + 0.5) * mv;
    const row = Math.min(nv - 1, Math.floor(yw / th));
    const shift = ((row * t.stagger) % 1) * tw;
    const ly = yw - row * th;
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const xs = mod((x + 0.5) * mu - shift, tileU);
      const col = Math.min(nu - 1, Math.floor(xs / tw));
      const lx = xs - col * tw;
      const edge = Math.min(lx, ly, tw - lx, th - ly) - t.jointWidth / 2;
      const id = row * nu + col;
      if (edge <= 0) {
        const s = 0.93 + cloud[i] * 0.12;
        writeRgb(color, i, jointRgb[0] * s, jointRgb[1] * s, jointRgb[2] * s);
        writeOrm(orm, i, 0.92, 0);
        height[i] = -t.bevelDepth * 1.5;
        continue;
      }
      let shade = tone[id] + (cloud[i] - 0.5) * 0.04;
      let r = base[0];
      let g = base[1];
      const b = base[2];
      let rough = a.roughness + (cloud[i] - 0.5) * 0.04;
      switch (t.pattern) {
        case "marble": {
          const ang = angle[id];
          const coord = (lx * Math.cos(ang) + ly * Math.sin(ang)) / Math.max(tw, th);
          const vein = Math.abs(Math.sin((coord * 2 + turb[i] * 1.6) * Math.PI));
          const v = 1 - smoothstep(0.0, 0.05, vein);
          const soft = 1 - smoothstep(0.0, 0.45, vein);
          shade -= v * 0.16 + soft * 0.07 + (turb[i] - 0.5) * 0.05;
          r = mix(r, r * 0.97, soft);
          g = mix(g, g * 0.975, soft);
          break;
        }
        case "speckle": {
          const cv = speck.cellValue[i];
          if (speck.f1[i] < 0.3 && cv > 0.8) shade -= 0.18 * (cv - 0.8) * 5;
          break;
        }
        case "stone": {
          // Printed stone look: cloudy mottling with darker patches.
          shade += (turb[i] - 0.5) * 0.18 + (cloud[i] - 0.5) * 0.06;
          if (speck.f1[i] < 0.25 && speck.cellValue[i] > 0.9) shade -= 0.1;
          break;
        }
        case "wood": {
          // Wood-look porcelain plank: grain streaks along the plank.
          const rings = 0.5 + 0.5 * Math.sin((grain[i] * 12 + phase[id] + (ly / th) * 1.5) * Math.PI);
          shade *= 0.88 + rings * 0.1 + (grain[i] - 0.5) * 0.1;
          break;
        }
        case "paver": {
          // Cast concrete: pitted aggregate texture, slightly rough.
          const pit = speck.f1[i] < 0.18 && speck.cellValue[i] > 0.75 ? 1 : 0;
          shade += (turb[i] - 0.5) * 0.1 - pit * 0.12;
          rough += pit * 0.05;
          break;
        }
      }
      writeRgb(color, i, r * shade, g * shade, b * shade);
      writeOrm(orm, i, rough, 0);
      height[i] = smoothstep(0, t.bevel, edge) * t.bevelDepth - (t.pattern === "paver" ? (1 - speck.f1[i]) * 0.0002 : 0);
    }
  }
  return {
    width: w,
    height: h,
    tileMeters: [tileU, tileV],
    color,
    normal: heightToNormal(height, w, h, mu, mv, 1),
    orm,
  };
}

function asphalt(a: Appearance, size: number, seed: number): TextureSet {
  // Road surface: dark binder with light aggregate showing through.
  const w = size;
  const h = size;
  const tile = 2.0;
  const stones = cellular(w, h, 300, 300, seed + 81); // ~6.7 mm stones
  const mottle = fbm(w, h, 5, 5, 5, 0.55, seed + 82);
  const fine = fbm(w, h, 200, 200, 2, 0.5, seed + 83);
  const base = hexToRgb(a.color);
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let i = 0; i < w * h; i++) {
    const stone = 1 - smoothstep(0.2, 0.6, stones.f1[i]);
    const light = stones.cellValue[i] > 0.55 ? stone * (0.25 + stones.cellValue[i] * 0.35) : 0;
    const shade = 1 + (mottle[i] - 0.5) * 0.25 + (fine[i] - 0.5) * 0.1 + light;
    writeRgb(color, i, base[0] * shade, base[1] * shade, base[2] * shade);
    writeOrm(orm, i, a.roughness - light * 0.2, 0);
    height[i] = stone * 0.0015;
  }
  return {
    width: w,
    height: h,
    tileMeters: [tile, tile],
    color,
    normal: heightToNormal(height, w, h, tile / w, tile / h, 1),
    orm,
  };
}

/**
 * Chain-link mesh (≈50 mm diamonds, 12.5 gauge ≈ 2.5 mm wire) as a colour
 * texture with alpha, for an alpha-tested vertical panel.
 */
export function generateChainLink(size = 256, color = "#b8bcbf"): TextureSet {
  const pitch = 0.05;
  const cells = 4;
  const tile = pitch * cells;
  const w = size;
  const h = size;
  const m = tile / w;
  const wire = 0.0013; // half the wire thickness
  const base = hexToRgb(color);
  const out = new Uint8Array(w * h * 4);
  const normal = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const X = (x + 0.5) * m;
      const Y = (y + 0.5) * m;
      // Distances to the two families of diagonal wires.
      const d1 = Math.abs(mod(X + Y + pitch / 2, pitch) - pitch / 2) / Math.SQRT2;
      const d2 = Math.abs(mod(X - Y + pitch / 2, pitch) - pitch / 2) / Math.SQRT2;
      const d = Math.min(d1, d2);
      const on = d < wire;
      // Round wire: normal tilts across the wire.
      const t = on ? d / wire : 0;
      const nz = Math.sqrt(Math.max(0, 1 - t * t));
      // Off-wire texels keep the wire colour (alpha 0), so mipmaps average to
      // the wire colour instead of darkening towards black at a distance.
      const shade = on ? 0.75 + 0.25 * nz : 0.85;
      const o = i * 4;
      out[o] = toByte(base[0] * shade);
      out[o + 1] = toByte(base[1] * shade);
      out[o + 2] = toByte(base[2] * shade);
      out[o + 3] = on ? 255 : 0;
      normal[o] = 128;
      normal[o + 1] = 128;
      normal[o + 2] = 255;
      normal[o + 3] = 255;
      writeOrm(orm, i, 0.45, 0.8);
    }
  }
  return { width: w, height: h, tileMeters: [tile, tile], color: out, normal, orm };
}

function woodBoards(
  f: Extract<Finish, { kind: "wood" }>,
  a: Appearance,
  size: number,
  seed: number,
): TextureSet {
  // Tongue-and-groove floor boards running along v, joints staggered.
  const boards = Math.max(1, Math.round(1 / f.boardWidth));
  const tileU = boards * f.boardWidth;
  const tileV = 2.4;
  const w = size;
  const h = size;
  const rng = mulberry32(seed + 51);
  const grain = fbm(w, h, 60, 3, 5, 0.55, seed + 52);
  const fine = fbm(w, h, 240, 12, 3, 0.5, seed + 53);
  const base = hexToRgb(a.color);
  // Each board column gets one butt joint at a random position.
  const joints = Array.from({ length: boards }, () => rng());
  const tones = Array.from({ length: boards * 2 }, () => 1 + (rng() - 0.5) * 0.16);
  const gapU = 0.0015 / tileU;
  const gapV = 0.0015 / tileV;
  const height = new Float32Array(w * h);
  const color = new Uint8Array(w * h * 4);
  const orm = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    const v = y / h;
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      const uBoards = (x / w) * boards;
      const col = Math.floor(uBoards);
      const fu = uBoards - col;
      const jd = mod(v - joints[col], 1);
      const segment = jd < 0.5 ? 0 : 1;
      const inGap =
        fu < gapU * boards || fu > 1 - gapU * boards || jd < gapV || jd > 1 - gapV;
      if (inGap) {
        writeRgb(color, i, base[0] * 0.35, base[1] * 0.35, base[2] * 0.35);
        writeOrm(orm, i, 0.9, 0);
        height[i] = -0.001;
        continue;
      }
      const tone = tones[col * 2 + segment];
      // Straight, fairly fine grain: purpleheart is a dense, even-textured wood.
      const rings = 0.5 + 0.5 * Math.sin((grain[i] * 10 + fu * 1.5) * Math.PI);
      const shade = tone * (0.9 + rings * 0.08 + (fine[i] - 0.5) * 0.06);
      writeRgb(color, i, base[0] * shade, base[1] * shade * 0.98, base[2] * shade);
      writeOrm(orm, i, a.roughness + (fine[i] - 0.5) * 0.06, 0);
      height[i] = (fine[i] - 0.5) * 0.00008;
    }
  }
  return {
    width: w,
    height: h,
    tileMeters: [tileU, tileV],
    color,
    normal: heightToNormal(height, w, h, tileU / w, tileV / h, 1),
    orm,
  };
}

// ---------------------------------------------------------------------------
// Building blocks (all periodic so textures tile)
// ---------------------------------------------------------------------------

export function mulberry32(seed: number): () => number {
  let t = seed >>> 0;
  return () => {
    t = (t + 0x6d2b79f5) >>> 0;
    let r = Math.imul(t ^ (t >>> 15), 1 | t);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

function hash2(x: number, y: number, seed: number): number {
  let h = (Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

/**
 * Periodic fractal value noise over a w×h grid, normalised to [0, 1].
 * `periodX`/`periodY` are the number of lattice cells across the texture at
 * the first octave; each octave doubles them.
 */
export function fbm(
  w: number,
  h: number,
  periodX: number,
  periodY: number,
  octaves: number,
  persistence: number,
  seed: number,
): Float32Array {
  const out = new Float32Array(w * h);
  const rowT = new Float32Array(w);
  const rowX0 = new Int32Array(w);
  let amp = 1;
  let px = Math.max(1, Math.round(periodX));
  let py = Math.max(1, Math.round(periodY));
  for (let o = 0; o < octaves; o++) {
    const s = seed * 131 + o * 17;
    // Lattice values for this octave, computed once.
    const lat = new Float32Array(px * py);
    for (let j = 0; j < py; j++) for (let k = 0; k < px; k++) lat[j * px + k] = hash2(k, j, s);
    for (let x = 0; x < w; x++) {
      const fx = (x / w) * px;
      const ix = Math.floor(fx);
      rowX0[x] = ix % px;
      rowT[x] = fade(fx - ix);
    }
    for (let y = 0; y < h; y++) {
      const fy = (y / h) * py;
      const iy = Math.floor(fy);
      const ty = fade(fy - iy);
      const r0 = (iy % py) * px;
      const r1 = ((iy + 1) % py) * px;
      const base = y * w;
      for (let x = 0; x < w; x++) {
        const x0 = rowX0[x];
        const x1 = x0 + 1 === px ? 0 : x0 + 1;
        const tx = rowT[x];
        const a = lat[r0 + x0];
        const b = lat[r0 + x1];
        const c = lat[r1 + x0];
        const d = lat[r1 + x1];
        out[base + x] += amp * (a + (b - a) * tx + (c - a) * ty + (a - b - c + d) * tx * ty);
      }
    }
    amp *= persistence;
    px *= 2;
    py *= 2;
  }
  const { min, max } = range(out);
  const span = max - min || 1;
  for (let i = 0; i < out.length; i++) out[i] = (out[i] - min) / span;
  return out;
}

export interface Cellular {
  /** Distance to the nearest feature point, in cell units (≈0..1.2). */
  f1: Float32Array;
  /** F2 − F1: small near cell boundaries. */
  edge: Float32Array;
  /** Random value per cell, constant across a cell. */
  cellValue: Float32Array;
}

/** Periodic Worley / Voronoi noise with one jittered point per grid cell. */
export function cellular(w: number, h: number, cellsX: number, cellsY: number, seed: number): Cellular {
  const cx = Math.max(1, cellsX);
  const cy = Math.max(1, cellsY);
  // Feature point offset and id per cell, computed once.
  const ptX = new Float32Array(cx * cy);
  const ptY = new Float32Array(cx * cy);
  const ids = new Float32Array(cx * cy);
  for (let j = 0; j < cy; j++) {
    for (let k = 0; k < cx; k++) {
      const c = j * cx + k;
      ptX[c] = hash2(k, j, seed);
      ptY[c] = hash2(k, j, seed + 7);
      ids[c] = hash2(k, j, seed + 13);
    }
  }
  const f1 = new Float32Array(w * h);
  const edge = new Float32Array(w * h);
  const cellValue = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    const gy = (y / h) * cy;
    const iy = Math.floor(gy);
    for (let x = 0; x < w; x++) {
      const gx = (x / w) * cx;
      const ix = Math.floor(gx);
      let d1 = Infinity;
      let d2 = Infinity;
      let id = 0;
      for (let oy = -1; oy <= 1; oy++) {
        const cyi = iy + oy;
        const wy = cyi < 0 ? cyi + cy : cyi >= cy ? cyi - cy : cyi;
        for (let ox = -1; ox <= 1; ox++) {
          const cxi = ix + ox;
          const wx = cxi < 0 ? cxi + cx : cxi >= cx ? cxi - cx : cxi;
          const c = wy * cx + wx;
          const ddx = gx - (cxi + ptX[c]);
          const ddy = gy - (cyi + ptY[c]);
          const d = ddx * ddx + ddy * ddy;
          if (d < d1) {
            d2 = d1;
            d1 = d;
            id = ids[c];
          } else if (d < d2) {
            d2 = d;
          }
        }
      }
      const i = y * w + x;
      const s1 = Math.sqrt(d1);
      f1[i] = s1;
      edge[i] = Math.sqrt(d2) - s1;
      cellValue[i] = id;
    }
  }
  return { f1, edge, cellValue };
}

/**
 * Height field (meters) → tangent-space normal map. `dx`/`dy` are the pixel
 * sizes in meters, so slopes are physically correct; `strength` exaggerates.
 */
export function heightToNormal(
  height: Float32Array,
  w: number,
  h: number,
  dx: number,
  dy: number,
  strength: number,
): Uint8Array {
  const out = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) {
    const yu = (y + 1) % h;
    const yd = (y - 1 + h) % h;
    for (let x = 0; x < w; x++) {
      const xr = (x + 1) % w;
      const xl = (x - 1 + w) % w;
      const sx = ((height[y * w + xr] - height[y * w + xl]) / (2 * dx)) * strength;
      const sy = ((height[yu * w + x] - height[yd * w + x]) / (2 * dy)) * strength;
      const len = Math.hypot(sx, sy, 1);
      const i = (y * w + x) * 4;
      out[i] = toByte((-sx / len) * 0.5 + 0.5);
      out[i + 1] = toByte((-sy / len) * 0.5 + 0.5);
      out[i + 2] = toByte((1 / len) * 0.5 + 0.5);
      out[i + 3] = 255;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------

export function hexToRgb(hex: string): [number, number, number] {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`Invalid hex colour "${hex}"`);
  const n = parseInt(m[1], 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

function writeRgb(buf: Uint8Array, i: number, r: number, g: number, b: number) {
  const o = i * 4;
  buf[o] = toByte(r);
  buf[o + 1] = toByte(g);
  buf[o + 2] = toByte(b);
  buf[o + 3] = 255;
}

function writeOrm(buf: Uint8Array, i: number, roughness: number, metalness: number) {
  const o = i * 4;
  buf[o] = 255;
  buf[o + 1] = toByte(roughness);
  buf[o + 2] = toByte(metalness);
  buf[o + 3] = 255;
}

function toByte(v: number): number {
  return Math.round(clamp01(v) * 255);
}

function clamp01(v: number): number {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function mix(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function smoothstep(e0: number, e1: number, x: number): number {
  const t = clamp01((x - e0) / (e1 - e0));
  return t * t * (3 - 2 * t);
}

function fade(t: number): number {
  return t * t * t * (t * (t * 6 - 15) + 10);
}

function mod(a: number, n: number): number {
  return ((a % n) + n) % n;
}

function range(arr: Float32Array): { min: number; max: number } {
  let min = Infinity;
  let max = -Infinity;
  for (let i = 0; i < arr.length; i++) {
    if (arr[i] < min) min = arr[i];
    if (arr[i] > max) max = arr[i];
  }
  return { min, max };
}
