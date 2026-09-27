/**
 * Material presets per surface, modelled on finishes sold and used in Guyana.
 * A preset only describes appearance (colour, roughness, metalness and a
 * procedural finish, optionally a photo texture), so switching presets never
 * touches geometry.
 *
 * Sources (see README "Material sources"): tile sizes and ranges from the
 * A. Ally & Sons and Gafoors online catalogues; paint lines and named colours
 * from Harris Paints (incl. Troweltex fine/medium/coarse), Sissons (Weather
 * Guard, Super Matt, Roofcote, Floor paint) and Berger Caribbean; hardwoods
 * from Cummings Wood Products / Floor It; SPC vinyl from Guyana Flooring;
 * pavers from Bestcrete (ABS Guyana). Named paint colours are approximations
 * of the manufacturers' colour cards, not exact matches.
 */
import type { Finish } from "./textures";
import type { SiteSurface } from "./projectModel";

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
  /** Where this option comes from (shown as a tooltip). */
  source?: string;
  /**
   * Optional photo-scanned texture (CC0, downloaded by "Get Photo
   * Textures.cmd"). Used when present; otherwise the procedural finish is.
   */
  photo?: PhotoTexture;
}

export interface PhotoTexture {
  source: "polyhaven";
  id: string;
  /** Real-world size of one texture tile (m), if the download has no dimensions. */
  tileMeters: number;
  /** Multiplies the photo colour (to shift it toward a local product colour). */
  tint?: string;
  /** Rotate the texture 90° (e.g. to run roof ribs down the slope). */
  rotate90?: boolean;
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

/**
 * Colour-coated steel: the metal is fully covered by the paint system, so the
 * surface is a dielectric (metalness ≈ 0 — a metallic value greys the colour
 * out) with a satin finish and a thin, fairly rough clear topcoat, so the
 * sun draws soft highlights along the ribs without mirroring the sky.
 */
const PAINTED_SHEET = { roughness: 0.4, metalness: 0.05, clearcoat: 0.25, clearcoatRoughness: 0.32 };
const acrylic = (
  id: string,
  label: string,
  color: string,
  sheen: "matte" | "low-sheen",
  source?: string,
  group?: string,
): MaterialPreset => ({
  id,
  label,
  group: group ?? (sheen === "matte" ? "Exterior acrylic – matte" : "Exterior acrylic – low sheen"),
  color,
  roughness: sheen === "matte" ? 0.92 : 0.72,
  metalness: 0,
  finish: { kind: "paint", texture: "smooth" },
  source,
});
const troweltex = (id: string, label: string, color: string, grade: "fine" | "medium" | "coarse", source: string): MaterialPreset => ({
  id,
  label,
  group: "Textured coating",
  color,
  roughness: 0.95,
  metalness: 0,
  finish: { kind: "paint", texture: "troweltex", grade },
  source,
});
type TileSize = number | [number, number];
const tile = (
  id: string,
  label: string,
  group: string,
  color: string,
  size: TileSize,
  pattern: "plain" | "speckle" | "marble" | "stone" | "wood",
  gloss: "matte" | "satin" | "polished",
  grout: string,
  source?: string,
  stagger: 0 | 0.5 | 0.33 = 0,
): MaterialPreset => ({
  id,
  label,
  group,
  color,
  roughness: gloss === "polished" ? 0.08 : gloss === "satin" ? 0.22 : 0.45,
  metalness: 0,
  clearcoat: gloss === "polished" ? 0.85 : gloss === "satin" ? 0.45 : 0.15,
  clearcoatRoughness: gloss === "polished" ? 0.04 : 0.12,
  finish: { kind: "tile", tileSize: size, groutColor: grout, pattern, stagger },
  source,
});
const boards = (id: string, label: string, color: string, source: string, width = 0.1): MaterialPreset => ({
  id,
  label,
  group: "Wood & vinyl",
  color,
  roughness: 0.38,
  metalness: 0,
  clearcoat: 0.4,
  clearcoatRoughness: 0.2,
  finish: { kind: "wood", boardWidth: width },
  source,
});
const AALLY = "A. Ally & Sons tile catalogue";
const GAFOORS = "Gafoors tile catalogue";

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
    { id: "roofcote-venetian-red", label: "Painted zinc – Venetian Red (Roofcote)", group: "Painted on site (roof paint)", color: "#8b3326", roughness: 0.55, metalness: 0.15, finish: corrugated("painted", 0.35), source: "Sissons Roofcote anti-rust roof paint (A. Ally & Sons); colour approximate" },
    { id: "roofcote-middle-green", label: "Painted zinc – Middle Green (Roofcote)", group: "Painted on site (roof paint)", color: "#3d6a45", roughness: 0.55, metalness: 0.15, finish: corrugated("painted", 0.35), source: "Sissons Roofcote anti-rust roof paint (A. Ally & Sons); colour approximate" },
    { id: "roofcote-aluminium", label: "Painted zinc – Aluminium (Roofcote)", group: "Painted on site (roof paint)", color: "#b7babc", roughness: 0.45, metalness: 0.55, finish: corrugated("painted", 0.3), source: "Sissons Roofcote anti-rust roof paint (A. Ally & Sons); colour approximate" },
    {
      id: "photo-galv-corrugated",
      label: "Galvanized corrugated – photo scan",
      group: "Photo textures",
      color: "#b4babe",
      roughness: 0.4,
      metalness: 0.85,
      finish: corrugated("galvanized", 0.3),
      photo: { source: "polyhaven", id: "corrugated_iron", tileMeters: 2, rotate90: true },
      source: "Poly Haven 'corrugated_iron' (CC0); falls back to the procedural sheet until downloaded",
    },
    {
      id: "photo-rusty-corrugated",
      label: "Rusty old zinc – photo scan",
      group: "Photo textures",
      color: "#8f7a66",
      roughness: 0.7,
      metalness: 0.4,
      finish: corrugated("galvanized", 1),
      photo: { source: "polyhaven", id: "rusty_corrugated_iron", tileMeters: 2, rotate90: true },
      source: "Poly Haven 'rusty_corrugated_iron' (CC0); falls back to the procedural weathered sheet",
    },
  ],
  walls: [
    // Paint colours are kept at realistic reflectance: even "brilliant white"
    // exterior paint reflects ~80 %, not 100 %, so it doesn't blow out in sun.
    acrylic("acrylic-off-white", "Off-white / linen", "#dfd8ca", "matte"),
    acrylic("acrylic-warm-grey", "Warm light grey", "#cfc9bd", "matte"),
    acrylic("acrylic-white", "Brilliant white", "#e7e6e1", "matte"),
    acrylic("acrylic-cream", "Cream", "#efe0bb", "low-sheen"),
    acrylic("acrylic-pastel-blue", "Pastel blue", "#b9d3e4", "low-sheen"),
    acrylic("acrylic-pastel-green", "Pastel mint green", "#c4e0c9", "low-sheen"),
    acrylic("acrylic-pastel-yellow", "Pastel yellow", "#f2e2a0", "low-sheen"),
    acrylic("acrylic-peach", "Peach", "#f2c9ae", "low-sheen"),
    acrylic("acrylic-turquoise", "Caribbean turquoise", "#86cbc6", "low-sheen", "Common bright pastel exterior colour"),
    acrylic("acrylic-coral", "Coral", "#ee9a85", "low-sheen", "Common bright pastel exterior colour"),
    acrylic("sissons-cottage-clay", "Cottage Clay", "#c9a78c", "matte", "Sissons Weather Guard (A. Ally & Sons); colour approximate", "Named paint colours"),
    acrylic("sissons-rosy-dawn", "Rosy Dawn", "#e8bdb2", "matte", "Sissons Weather Guard (A. Ally & Sons); colour approximate", "Named paint colours"),
    acrylic("harris-norfolk-cream", "Norfolk Cream", "#f1e3c2", "low-sheen", "Harris Paints colour; colour approximate", "Named paint colours"),
    acrylic("harris-new-wheat", "New Wheat", "#e6d2a6", "low-sheen", "Harris Paints colour; colour approximate", "Named paint colours"),
    acrylic("harris-duckegg", "Duckegg Green", "#c2dacd", "low-sheen", "Harris Paints colour; colour approximate", "Named paint colours"),
    acrylic("harris-peach-cascade", "Peach Cascade", "#f4c9a8", "low-sheen", "Harris Paints colour; colour approximate", "Named paint colours"),
    acrylic("harris-light-camel", "Light Camel", "#d4b894", "low-sheen", "Harris Paints colour; colour approximate", "Named paint colours"),
    acrylic("sissons-sunflower", "Sunflower", "#f0c63e", "matte", "Sissons Super Matt; colour approximate", "Named paint colours"),
    acrylic("sissons-litchfield-yellow", "Litchfield Yellow", "#ecd67a", "matte", "Sissons Super Matt; colour approximate", "Named paint colours"),
    acrylic("sissons-caribbean-green", "Caribbean Green", "#4fa487", "matte", "Sissons Super Matt; colour approximate", "Named paint colours"),
    troweltex("troweltex-white", "Troweltex coarse – white", "#e5e3dc", "coarse", "Harris Troweltex Textured Finish, coarse grade"),
    troweltex("troweltex-sand", "Troweltex coarse – sand", "#e2d3b4", "coarse", "Harris Troweltex Textured Finish, coarse grade"),
    troweltex("troweltex-medium-natural", "Troweltex medium – natural", "#e9e4d8", "medium", "Harris Troweltex Textured Finish, medium grade (natural base)"),
    troweltex("troweltex-fine-white", "Troweltex fine – white", "#e6e4de", "fine", "Harris Troweltex Textured Finish, fine grade"),
    troweltex("berger-trowelon-cream", "Trowel-On coarse – cream", "#eee0bf", "coarse", "Berger Trowel-On (Berger Caribbean)"),
    {
      id: "exposed-block",
      label: "Exposed concrete block (unplastered)",
      group: "Other wall finishes",
      color: "#9f9d97",
      roughness: 0.9,
      metalness: 0,
      finish: { kind: "tile", tileSize: [0.406, 0.203], groutColor: "#8d8a83", pattern: "block", stagger: 0.5 },
      photo: { source: "polyhaven", id: "concrete_block_wall", tileMeters: 2 },
      source: "6\"×8\"×16\" Bestcrete blocks (ABS Guyana); photo: Poly Haven 'concrete_block_wall'",
    },
    {
      id: "wood-siding-white",
      label: "Painted wood boards – white",
      group: "Other wall finishes",
      color: "#e4e3dd",
      roughness: 0.6,
      metalness: 0,
      finish: { kind: "wood", boardWidth: 0.15 },
      source: "Tongue & groove hardwood wall panelling (Cummings Wood Products), painted",
    },
    {
      id: "white-stucco-photo",
      label: "White stucco – photo scan",
      group: "Photo textures",
      color: "#e5e3dd",
      roughness: 0.9,
      metalness: 0,
      finish: { kind: "paint", texture: "troweltex", grade: "fine" },
      photo: { source: "polyhaven", id: "white_stucco", tileMeters: 1.5 },
      source: "Poly Haven 'white_stucco' (CC0)",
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
      label: "Porcelain 60×60 – beige",
      group: "Tile – porcelain",
      color: "#dccfb8",
      roughness: 0.18,
      metalness: 0,
      clearcoat: 0.5,
      clearcoatRoughness: 0.08,
      finish: { kind: "tile", tileSize: 0.6, groutColor: "#b9ae9c", pattern: "speckle" },
    },
    {
      id: "porcelain-marble-60",
      label: "Porcelain 60×60 – white marble look",
      group: "Tile – porcelain",
      color: "#ecebe7",
      roughness: 0.1,
      metalness: 0,
      clearcoat: 0.8,
      clearcoatRoughness: 0.05,
      finish: { kind: "tile", tileSize: 0.6, groutColor: "#c9c7c2", pattern: "marble" },
    },
    {
      id: "ceramic-grey-40",
      label: "Ceramic 40×40 – grey",
      group: "Tile – ceramic",
      color: "#9d9b96",
      roughness: 0.3,
      metalness: 0,
      clearcoat: 0.35,
      clearcoatRoughness: 0.15,
      finish: { kind: "tile", tileSize: 0.4, groutColor: "#7d7a74", pattern: "speckle" },
    },
    tile("ceramic-43-beige-stone", "Ceramic 43×43 – beige stone look", "Tile – ceramic", "#cdbb9c", 0.43, "stone", "matte", "#b5a68b", `${AALLY} (17×17 in range)`),
    tile("ceramic-43-grey-stone", "Ceramic 43×43 – grey stone look", "Tile – ceramic", "#aaa8a3", 0.43, "stone", "matte", "#8f8c86", `${AALLY} (17×17 in range)`),
    tile("ceramic-45-cream", "Ceramic 45×45 – cream", "Tile – ceramic", "#e3dac7", 0.45, "speckle", "satin", "#c7bda9", `${GAFOORS} (#730025)`),
    tile("ceramic-55-grey-rect", "Ceramic 55×55 rectified – light grey", "Tile – ceramic", "#c8c7c3", 0.55, "stone", "satin", "#b3b1ac", `${GAFOORS} (HD rectified #730761)`),
    tile("ceramic-60-beige-stone", "Ceramic 60×60 – beige stone, matte", "Tile – ceramic", "#cab795", 0.6, "stone", "matte", "#b2a283", `${AALLY} (24×24 range)`),
    tile("ceramic-60-grey-stone", "Ceramic 60×60 – grey stone, matte", "Tile – ceramic", "#9f9e9a", 0.6, "stone", "matte", "#86847f", `${AALLY} (24×24 range)`),
    { ...tile("nonskid-46-grey", "Non-skid 46×46 – grey (porch / bath)", "Tile – ceramic", "#8f8e8a", 0.46, "speckle", "matte", "#77756f", `${AALLY} (N/Skid 18×18)`), roughness: 0.7, clearcoat: 0 },
    tile("porcelain-60-white-splash", "Porcelain 60×60 – white splash, polished", "Tile – porcelain", "#ebeae6", 0.6, "speckle", "polished", "#cfcdc8", `${AALLY} (#63018 White Splash)`),
    tile("porcelain-74-calacata", "Polished 74×74 – Calacata marble look", "Tile – porcelain", "#f0ece4", 0.74, "marble", "polished", "#d9d3c8", `${GAFOORS} (Ceramic Polished #73034)`),
    tile("porcelain-60x120-statuario", "Porcelain 60×120 – Statuario grey, polished", "Tile – porcelain", "#d7d7d4", [0.6, 1.2], "marble", "polished", "#bdbcb8", `${GAFOORS} (#730-140)`, 0.5),
    tile("porcelain-60x120-cream", "Porcelain 60×120 – Corsica cream, polished", "Tile – porcelain", "#e3d7c1", [0.6, 1.2], "stone", "polished", "#cbbfa9", `${GAFOORS} (#730-140)`, 0.5),
    tile("porcelain-plank-20x120-brown", "Wood-look plank 20×120 – brown", "Tile – porcelain", "#8a6446", [1.2, 0.2], "wood", "matte", "#6e5038", `${GAFOORS} (Porcelain Plank #8020)`, 0.33),
    tile("ceramic-plank-15x60-amber", "Wood-look plank 15×60 – amber", "Tile – ceramic", "#a57a51", [0.6, 0.154], "wood", "matte", "#7f5d3d", `${AALLY} (Tennessee Amber 6×24 in)`, 0.5),
    {
      id: "purpleheart-boards",
      label: "Purpleheart boards (varnished)",
      group: "Wood & vinyl",
      color: "#5e3139",
      roughness: 0.38,
      metalness: 0,
      clearcoat: 0.4,
      clearcoatRoughness: 0.2,
      finish: { kind: "wood", boardWidth: 0.1 },
      source: "Guyanese hardwood T&G flooring (Cummings Wood Products)",
    },
    boards("greenheart-boards", "Greenheart boards", "#5c5638", "Guyanese hardwood (Cummings Wood Products)"),
    boards("demerara-oak-boards", "Demerara Oak boards (semi-gloss)", "#7b5b3d", "Floor It, Georgetown"),
    boards("crabwood-boards", "Crabwood boards", "#7d4b34", "Guyanese hardwood (Cummings Wood Products)"),
    { ...tile("spc-light-oak", "SPC vinyl plank – light oak", "Wood & vinyl", "#b99b75", [1.22, 0.18], "wood", "matte", "#9c8062", "Guyana Flooring UltraCore SPC (6 mm)", 0.33), roughness: 0.5, clearcoat: 0.2 },
    {
      id: "painted-concrete-green",
      label: "Painted concrete – floor green (oil)",
      group: "Concrete",
      color: "#4e6a4a",
      roughness: 0.32,
      metalness: 0,
      clearcoat: 0.5,
      clearcoatRoughness: 0.2,
      finish: { kind: "concrete" },
      source: "Sissons Floor Green oil-base floor paint (A. Ally & Sons)",
    },
    {
      id: "painted-concrete-red",
      label: "Painted concrete – porch red",
      group: "Concrete",
      color: "#8a3b2d",
      roughness: 0.34,
      metalness: 0,
      clearcoat: 0.5,
      clearcoatRoughness: 0.2,
      finish: { kind: "concrete" },
      source: "Harris Ulttima Porch & Patio Enamel",
    },
    {
      id: "terrazzo-photo",
      label: "Terrazzo – photo scan",
      group: "Photo textures",
      color: "#d9d3c7",
      roughness: 0.2,
      metalness: 0,
      clearcoat: 0.6,
      clearcoatRoughness: 0.08,
      finish: { kind: "tile", tileSize: 0.6, groutColor: "#cfc9bd", pattern: "speckle" },
      photo: { source: "polyhaven", id: "terrazzo_tiles", tileMeters: 1.2 },
      source: "Poly Haven 'terrazzo_tiles' (CC0)",
    },
  ],
};

export type MaterialSelection = Record<Surface, string>;

export const DEFAULT_SELECTION: MaterialSelection = {
  walls: "acrylic-off-white",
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
 * Site finishes: lawn (kept, worn or rough verge — the renderer varies it),
 * white sand fill, outdoor broom-finished concrete for the apron, slabs,
 * walkways, fence posts and door steps, and the asphalt road.
 */
export const SITE_PRESETS = {
  grass: {
    id: "site-grass",
    label: "Lawn",
    group: "Site",
    color: "#5f7c38",
    roughness: 0.97,
    metalness: 0,
    finish: { kind: "grass" },
    photo: { source: "polyhaven", id: "leafy_grass", tileMeters: 2 },
  },
  sand: {
    id: "site-white-sand",
    label: "White sand",
    group: "Site",
    color: "#eeeadf",
    roughness: 0.96,
    metalness: 0,
    finish: { kind: "sand" },
  },
  concrete: {
    id: "site-concrete",
    label: "Broom-finished concrete",
    group: "Site",
    color: "#b3ada2",
    roughness: 0.86,
    metalness: 0,
    finish: { kind: "concrete", polished: false },
    photo: { source: "polyhaven", id: "brushed_concrete", tileMeters: 2 },
  },
  asphalt: {
    id: "site-asphalt",
    label: "Asphalt road",
    group: "Site",
    color: "#4a4a47",
    roughness: 0.9,
    metalness: 0,
    finish: { kind: "asphalt" },
  },
} satisfies Record<string, MaterialPreset>;

const paver = (id: string, label: string, color: string, pattern: "brick" | "slab"): MaterialPreset => ({
  id,
  label,
  group: "Site",
  color,
  roughness: 0.85,
  metalness: 0,
  finish: { kind: "pavers", pattern, jointColor: "#b9aa8b" },
  source: "Bestcrete interlocking pavers (ABS Guyana): Brick 198×100 mm, Pathway 398×398 mm; colour approximate",
});

/** Finishes for driveways, paths and yard slabs (SiteSurface ids). */
export const SITE_SURFACE_PRESETS: Record<SiteSurface, MaterialPreset> = {
  concrete: SITE_PRESETS.concrete,
  "pavers-brick-charcoal": paver("pavers-brick-charcoal", "Brick pavers – charcoal grey", "#5d5d5b", "brick"),
  "pavers-brick-terracotta": paver("pavers-brick-terracotta", "Brick pavers – baked terracotta", "#a65a3d", "brick"),
  "pavers-brick-sandstone": paver("pavers-brick-sandstone", "Brick pavers – sand stone", "#c9b089", "brick"),
  "pavers-brick-grey": paver("pavers-brick-grey", "Brick pavers – concrete grey", "#9d9b95", "brick"),
  "pavers-brick-mauve": paver("pavers-brick-mauve", "Brick pavers – desert mauve", "#9a807a", "brick"),
  "pavers-slab-grey": paver("pavers-slab-grey", "Pathway slabs – grey", "#a3a19b", "slab"),
  "pavers-slab-sandstone": paver("pavers-slab-sandstone", "Pathway slabs – sand stone", "#cbb592", "slab"),
};
