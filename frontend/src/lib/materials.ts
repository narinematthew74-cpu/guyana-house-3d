/**
 * Material presets per surface, modelled on finishes commonly sold and used
 * in Guyana. A preset only describes appearance (colour, roughness,
 * metalness and a procedural finish), so switching presets never touches
 * geometry.
 *
 * Roof sheets: plain galvanized and Aluzinc sheets in corrugated and
 * trapezoidal (5-rib) profiles, plus pre-painted (colour-coated) sheets, as
 * stocked by local hardware stores. Walls: exterior acrylic emulsions and a
 * Troweltex-style coarse textured coating. Floors: polished concrete,
 * porcelain / ceramic tile and local hardwood boards.
 */
import type { Finish } from "./textures";

export type Surface = "walls" | "floor" | "roof";

export interface MaterialPreset {
  id: string;
  label: string;
  /** Dropdown group heading. */
  group: string;
  /** Base colour (sRGB hex). */
  color: string;
  roughness: number;
  metalness: number;
  finish: Finish;
  /** Optional clear-coat for polished / glazed surfaces (0–1). */
  clearcoat?: number;
  clearcoatRoughness?: number;
  /** Normal map intensity multiplier (1 = physically-scaled relief). */
  normalScale?: number;
}

const corrugated = (coating: "galvanized" | "aluzinc" | "painted", weathering = 0): Finish => ({
  kind: "roof-sheet",
  profile: "corrugated",
  coating,
  weathering,
});
const trapezoidal = (coating: "galvanized" | "aluzinc" | "painted", weathering = 0): Finish => ({
  kind: "roof-sheet",
  profile: "trapezoidal",
  coating,
  weathering,
});

const PAINTED_SHEET = { roughness: 0.42, metalness: 0.25, clearcoat: 0.3, clearcoatRoughness: 0.35 };
const acrylic = (id: string, label: string, color: string, sheen: "matte" | "low-sheen"): MaterialPreset => ({
  id,
  label,
  group: sheen === "matte" ? "Exterior acrylic – matte" : "Exterior acrylic – low sheen",
  color,
  roughness: sheen === "matte" ? 0.92 : 0.72,
  metalness: 0,
  finish: { kind: "paint", texture: "smooth" },
});

export const MATERIAL_PRESETS: Record<Surface, MaterialPreset[]> = {
  roof: [
    {
      id: "galv-corrugated",
      label: "Galvanized corrugated – new",
      group: "Galvanized & Aluzinc (unpainted)",
      color: "#b4babe",
      roughness: 0.36,
      metalness: 0.9,
      finish: corrugated("galvanized"),
    },
    {
      id: "galv-corrugated-weathered",
      label: "Galvanized corrugated – weathered",
      group: "Galvanized & Aluzinc (unpainted)",
      color: "#a3a8aa",
      roughness: 0.42,
      metalness: 0.8,
      finish: corrugated("galvanized", 0.85),
    },
    {
      id: "aluzinc-corrugated",
      label: "Aluzinc corrugated",
      group: "Galvanized & Aluzinc (unpainted)",
      color: "#c6cacc",
      roughness: 0.26,
      metalness: 0.95,
      finish: corrugated("aluzinc"),
    },
    {
      id: "aluzinc-trapezoidal",
      label: "Aluzinc trapezoidal (5-rib)",
      group: "Galvanized & Aluzinc (unpainted)",
      color: "#c6cacc",
      roughness: 0.26,
      metalness: 0.95,
      finish: trapezoidal("aluzinc"),
    },
    { id: "painted-blue", label: "Pre-painted – blue", group: "Pre-painted sheets", color: "#2d5f93", ...PAINTED_SHEET, finish: trapezoidal("painted") },
    { id: "painted-red", label: "Pre-painted – red", group: "Pre-painted sheets", color: "#9b2a22", ...PAINTED_SHEET, finish: trapezoidal("painted") },
    { id: "painted-green", label: "Pre-painted – green", group: "Pre-painted sheets", color: "#2f6b45", ...PAINTED_SHEET, finish: trapezoidal("painted") },
    { id: "painted-charcoal", label: "Pre-painted – charcoal", group: "Pre-painted sheets", color: "#3a3d40", ...PAINTED_SHEET, finish: trapezoidal("painted") },
    { id: "painted-red-corrugated", label: "Pre-painted corrugated – red (aged)", group: "Pre-painted sheets", color: "#9b2a22", ...PAINTED_SHEET, finish: corrugated("painted", 0.6) },
  ],
  walls: [
    acrylic("acrylic-white", "Brilliant white", "#f3f2ee", "matte"),
    acrylic("acrylic-off-white", "Off-white / linen", "#ece5d6", "matte"),
    acrylic("acrylic-cream", "Cream", "#efe0bb", "low-sheen"),
    acrylic("acrylic-pastel-blue", "Pastel blue", "#b9d3e4", "low-sheen"),
    acrylic("acrylic-pastel-green", "Pastel mint green", "#c4e0c9", "low-sheen"),
    acrylic("acrylic-pastel-yellow", "Pastel yellow", "#f2e2a0", "low-sheen"),
    acrylic("acrylic-peach", "Peach", "#f2c9ae", "low-sheen"),
    {
      id: "troweltex-white",
      label: "Textured coating – white (Troweltex-style)",
      group: "Textured coating",
      color: "#f1efe9",
      roughness: 0.95,
      metalness: 0,
      finish: { kind: "paint", texture: "troweltex" },
    },
    {
      id: "troweltex-sand",
      label: "Textured coating – sand (Troweltex-style)",
      group: "Textured coating",
      color: "#e2d3b4",
      roughness: 0.95,
      metalness: 0,
      finish: { kind: "paint", texture: "troweltex" },
    },
  ],
  floor: [
    {
      id: "concrete-polished",
      label: "Polished concrete – natural grey",
      group: "Concrete",
      color: "#a9a7a1",
      roughness: 0.28,
      metalness: 0,
      clearcoat: 0.6,
      clearcoatRoughness: 0.12,
      finish: { kind: "concrete" },
    },
    {
      id: "concrete-polished-warm",
      label: "Polished concrete – warm tint",
      group: "Concrete",
      color: "#b8a996",
      roughness: 0.3,
      metalness: 0,
      clearcoat: 0.55,
      clearcoatRoughness: 0.14,
      finish: { kind: "concrete" },
    },
    {
      id: "porcelain-beige-60",
      label: "Porcelain tile 60×60 – beige",
      group: "Tile",
      color: "#dccfb8",
      roughness: 0.18,
      metalness: 0,
      clearcoat: 0.5,
      clearcoatRoughness: 0.08,
      finish: { kind: "tile", tileSize: 0.6, groutColor: "#b9ae9c", pattern: "speckle" },
    },
    {
      id: "porcelain-marble-60",
      label: "Porcelain tile 60×60 – white marble look",
      group: "Tile",
      color: "#ecebe7",
      roughness: 0.1,
      metalness: 0,
      clearcoat: 0.8,
      clearcoatRoughness: 0.05,
      finish: { kind: "tile", tileSize: 0.6, groutColor: "#c9c7c2", pattern: "marble" },
    },
    {
      id: "ceramic-grey-40",
      label: "Ceramic tile 40×40 – grey",
      group: "Tile",
      color: "#9d9b96",
      roughness: 0.3,
      metalness: 0,
      clearcoat: 0.35,
      clearcoatRoughness: 0.15,
      finish: { kind: "tile", tileSize: 0.4, groutColor: "#7d7a74", pattern: "speckle" },
    },
    {
      id: "purpleheart-boards",
      label: "Purpleheart boards (varnished)",
      group: "Hardwood",
      color: "#5e3139",
      roughness: 0.38,
      metalness: 0,
      clearcoat: 0.4,
      clearcoatRoughness: 0.2,
      finish: { kind: "wood", boardWidth: 0.1 },
    },
  ],
};

export type MaterialSelection = Record<Surface, string>;

export const DEFAULT_SELECTION: MaterialSelection = {
  walls: "acrylic-white",
  floor: "porcelain-beige-60",
  roof: "galv-corrugated",
};

export function getPreset(surface: Surface, id: string): MaterialPreset {
  const presets = MATERIAL_PRESETS[surface];
  return presets.find((p) => p.id === id) ?? presets[0];
}

/** Presets grouped for <optgroup> rendering, in catalogue order. */
export function groupedPresets(surface: Surface): { group: string; presets: MaterialPreset[] }[] {
  const groups: { group: string; presets: MaterialPreset[] }[] = [];
  for (const p of MATERIAL_PRESETS[surface]) {
    let g = groups.find((x) => x.group === p.group);
    if (!g) groups.push((g = { group: p.group, presets: [] }));
    g.presets.push(p);
  }
  return groups;
}

/**
 * Site finishes (not user-selectable yet): lawn and outdoor broom-finished
 * concrete for the apron, walkways and door steps.
 */
export const SITE_PRESETS = {
  grass: {
    id: "site-grass",
    label: "Lawn",
    group: "Site",
    color: "#6f8f3e",
    roughness: 0.95,
    metalness: 0,
    finish: { kind: "grass" },
  },
  concrete: {
    id: "site-concrete",
    label: "Broom-finished concrete",
    group: "Site",
    color: "#b3ada2",
    roughness: 0.86,
    metalness: 0,
    finish: { kind: "concrete", polished: false },
  },
} satisfies Record<string, MaterialPreset>;
