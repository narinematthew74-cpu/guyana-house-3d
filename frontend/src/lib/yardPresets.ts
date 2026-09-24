/**
 * Yard presets: turn a handful of choices from the side panel ("block wall
 * with grill in front, chain-link round the sides, concrete drain with a
 * bridge…") into concrete SiteModel data — fences, gates, drain, bridges,
 * driveway and paths — laid out for the lot and house.
 *
 * The SiteModel stays the source of truth: presets only write data, and the
 * renderer draws whatever the SiteModel says. Dimensions follow what is
 * sold and built in Guyana (5 ft 12.5-gauge chain-link, 6"×8"×16" block
 * walls with pillars, steel "grill" gates, square concrete street drains
 * with a concrete "bridge" into the yard, Bestcrete-style pavers).
 */
import type { HouseModel, Vec2 } from "./houseModel";
import { exteriorBounds } from "./geometry";
import { houseToSite, placedBounds } from "./placement";
import { SLAB_PAD } from "./details";
import { type FenceRun, type FenceStyle, type Gate, type GateStyle, type SiteModel, type SiteSurface, type Walkway, sitePlacement } from "./projectModel";

export type LotPreset = "sample" | "50x100ft";

export interface YardOptions {
  lot: LotPreset;
  frontFence: FenceStyle | "none";
  boundaryFence: FenceStyle | "none";
  /** Paint colour for block walls. */
  wallColor: string;
  gate: GateStyle | "none";
  /** Paint colour for steel gates / grill work. */
  steelColor: string;
  drain: "concrete" | "earth" | "none";
  driveway: SiteSurface | "none";
  paths: SiteSurface;
}

export const DEFAULT_YARD_OPTIONS: YardOptions = {
  lot: "sample",
  frontFence: "block-grill",
  boundaryFence: "chain-link",
  wallColor: "#ece5d6",
  gate: "grill-double",
  steelColor: "#1f2326",
  drain: "concrete",
  driveway: "concrete",
  paths: "pavers-brick-charcoal",
};

type Choice<T extends string> = { id: T; label: string };

/** Choices shown in the Yard panel, with Guyanese names. */
export const YARD_CHOICES = {
  lot: [
    { id: "sample", label: "Sample lot (22 × 22 m)" },
    { id: "50x100ft", label: "50 × 100 ft house lot (CH&PA size)" },
  ] satisfies Choice<LotPreset>[],
  fence: [
    { id: "none", label: "No fence" },
    { id: "chain-link", label: "Chain-link, 5 ft galvanized" },
    { id: "block-wall", label: "Block wall, plastered & painted" },
    { id: "block-grill", label: "Low block wall + steel grill" },
    { id: "steel-grill", label: "Steel grill fence" },
    { id: "zinc-sheet", label: "Zinc sheet fence" },
    { id: "wood-paling", label: "Wooden paling fence" },
  ] satisfies Choice<FenceStyle | "none">[],
  gate: [
    { id: "none", label: "No gate (open driveway)" },
    { id: "grill-double", label: "Steel grill, double swing" },
    { id: "grill-sliding", label: "Steel grill, sliding" },
    { id: "solid-double", label: "Solid steel sheet, double swing" },
  ] satisfies Choice<Exclude<GateStyle, "grill-single" | "opening"> | "none">[],
  drain: [
    { id: "concrete", label: "Square concrete drain + bridge" },
    { id: "earth", label: "Earth trench + bridge" },
    { id: "none", label: "No drain" },
  ] satisfies Choice<"concrete" | "earth" | "none">[],
  surface: [
    { id: "concrete", label: "Concrete (broom finish)" },
    { id: "pavers-brick-charcoal", label: "Brick pavers – charcoal grey" },
    { id: "pavers-brick-terracotta", label: "Brick pavers – baked terracotta" },
    { id: "pavers-brick-sandstone", label: "Brick pavers – sand stone" },
    { id: "pavers-brick-grey", label: "Brick pavers – concrete grey" },
    { id: "pavers-brick-mauve", label: "Brick pavers – desert mauve" },
    { id: "pavers-slab-grey", label: "Pathway slabs 40×40 – grey" },
    { id: "pavers-slab-sandstone", label: "Pathway slabs 40×40 – sand stone" },
  ] satisfies Choice<SiteSurface>[],
  wallColor: [
    { id: "#ece5d6", label: "Off-white" },
    { id: "#f3f2ee", label: "Brilliant white" },
    { id: "#efe0bb", label: "Cream" },
    { id: "#b9d3e4", label: "Pastel blue" },
    { id: "#c4e0c9", label: "Mint green" },
    { id: "#f2c9ae", label: "Peach" },
    { id: "#b7b4ae", label: "Grey" },
  ],
  steelColor: [
    { id: "#1f2326", label: "Black" },
    { id: "#f2f2ee", label: "White" },
    { id: "#2f5b3d", label: "Green" },
    { id: "#9da3a8", label: "Silver / aluminium" },
    { id: "#7a2a22", label: "Oxide red" },
  ],
};

/** Typical overall heights (m) per fence style. */
export const FENCE_HEIGHT: Record<FenceStyle, number> = {
  "chain-link": 1.6, // 5 ft mesh + top rail
  "block-wall": 1.8,
  "block-grill": 1.8,
  "steel-grill": 1.8,
  "zinc-sheet": 1.83, // 6 ft sheets
  "wood-paling": 1.5,
};

export const DRIVE_GATE_WIDTH = 3.6; // ~12 ft double gate
export const PEDESTRIAN_GATE_WIDTH = 1.0;
export const DRIVEWAY_WIDTH = 3.0;
/** Grass verge between the lot line and the street drain. */
const VERGE = 0.8;
/** How far the drain and street run past the lot on each side. */
const STREET_RUN = 40;

interface Box {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

/**
 * The lot rectangle for a preset. The street is on the site's front (−z)
 * side. A lot that came from a parcel is fixed: presets never move it.
 */
export function lotForPreset(base: SiteModel, house: HouseModel, preset: LotPreset): Vec2[] {
  if (preset === "sample" || base.parcel) return base.lot.polygon;
  const b = placedBounds(house, sitePlacement(base));
  const width = 50 * 0.3048;
  const depth = 100 * 0.3048;
  const cx = (b.minX + b.maxX) / 2;
  const front = b.minZ - 6; // ~20 ft front yard
  return [
    [cx - width / 2, front],
    [cx + width / 2, front],
    [cx + width / 2, front + depth],
    [cx - width / 2, front + depth],
  ];
}

/**
 * Lay out the yard for the chosen options. The result is a resolved layout
 * for rendering: every coordinate in it — walkways included — is in the
 * site frame.
 */
export function applyYardOptions(base: SiteModel, house: HouseModel, o: YardOptions): SiteModel {
  const lot = lotForPreset(base, house, o.lot);
  const box = bbox(lot);
  const placement = sitePlacement(base);
  const hb = placedBounds(house, placement);
  const planFront = exteriorBounds(house).minZ;
  const apronEdge = SLAB_PAD + base.apron.width;

  // Paths: walkways are attached to the house (plan frame). Move them onto
  // the site, run the front ones (ending in front of the house) out to the
  // lot's front line, and re-finish them.
  const walkways: Walkway[] = base.walkways.map((w) => ({
    ...w,
    finish: o.paths,
    points: w.points.map((p, i) => {
      const [x, z] = houseToSite(p, placement);
      const isFrontEnd = i === w.points.length - 1 && p[1] < planFront;
      return [clamp(x, box.minX + 0.3, box.maxX - 0.3), isFrontEnd ? box.minZ : clamp(z, box.minZ, box.maxZ)] as Vec2;
    }),
  }));
  const frontWalkXs = walkways
    .filter((w) => Math.abs(w.points[w.points.length - 1][1] - box.minZ) < 1e-6)
    .map((w) => w.points[w.points.length - 1][0]);

  // Driveway: beside the house if there's room, otherwise up to the front of it.
  const sideRoom = box.maxX - (hb.maxX + apronEdge);
  const besideHouse = sideRoom >= DRIVEWAY_WIDTH + 0.4;
  const driveX = besideHouse
    ? Math.min(box.maxX - 0.3 - DRIVEWAY_WIDTH / 2, hb.maxX + apronEdge + 0.2 + DRIVEWAY_WIDTH / 2)
    : hb.maxX - 0.4 - DRIVEWAY_WIDTH / 2;
  const driveEndZ = besideHouse ? Math.min(box.maxZ - 1, hb.minZ + (hb.maxZ - hb.minZ) * 0.6) : hb.minZ - apronEdge;
  const pavements =
    o.driveway === "none"
      ? []
      : [
          {
            id: "driveway",
            finish: o.driveway,
            polygon: [
              [driveX - DRIVEWAY_WIDTH / 2, box.minZ],
              [driveX + DRIVEWAY_WIDTH / 2, box.minZ],
              [driveX + DRIVEWAY_WIDTH / 2, driveEndZ],
              [driveX - DRIVEWAY_WIDTH / 2, driveEndZ],
            ] as Vec2[],
          },
        ];

  // Fences: front along the lot line; boundary round the sides and back.
  const fences: FenceRun[] = [];
  const gates: Gate[] = [];
  if (o.frontFence !== "none") {
    fences.push({
      id: "fence-front",
      style: o.frontFence,
      points: [
        [box.minX, box.minZ],
        [box.maxX, box.minZ],
      ],
      height: FENCE_HEIGHT[o.frontFence],
      color: isMasonry(o.frontFence) ? o.wallColor : o.steelColor,
      accentColor: o.steelColor,
    });
    if (o.gate !== "none" && o.driveway !== "none") {
      gates.push({
        id: "gate-drive",
        style: o.gate,
        fenceId: "fence-front",
        offset: driveX - box.minX,
        width: DRIVE_GATE_WIDTH,
        color: o.steelColor,
      });
    }
    frontWalkXs.forEach((x, i) => {
      // Skip a pedestrian gate that would overlap the driveway gate.
      if (gates.some((g) => Math.abs(g.offset - (x - box.minX)) < (g.width + PEDESTRIAN_GATE_WIDTH) / 2 + 0.4)) return;
      gates.push({
        id: `gate-walk-${i}`,
        style: "grill-single",
        fenceId: "fence-front",
        offset: x - box.minX,
        width: PEDESTRIAN_GATE_WIDTH,
        color: o.steelColor,
      });
    });
    // Without a gate, leave the driveway open through the fence.
    if (o.gate === "none" && o.driveway !== "none") {
      gates.push({
        id: "opening-drive",
        style: "opening",
        fenceId: "fence-front",
        offset: driveX - box.minX,
        width: DRIVE_GATE_WIDTH,
        color: o.steelColor,
      });
    }
  }
  if (o.boundaryFence !== "none") {
    fences.push({
      id: "fence-boundary",
      style: o.boundaryFence,
      points: [
        [box.maxX, box.minZ],
        [box.maxX, box.maxZ],
        [box.minX, box.maxZ],
        [box.minX, box.minZ],
      ],
      height: FENCE_HEIGHT[o.boundaryFence],
      color: isMasonry(o.boundaryFence) ? o.wallColor : o.steelColor,
      accentColor: o.steelColor,
    });
  }

  // Street drain along the front, outside the lot, with bridges at the gates.
  let drain: SiteModel["drain"] = null;
  if (o.drain !== "none") {
    const width = o.drain === "concrete" ? 0.6 : 1.4; // 2 ft square drain / earth trench
    const depth = o.drain === "concrete" ? 0.9 : 0.5;
    const z = box.minZ - VERGE - width / 2;
    const x0 = box.minX - STREET_RUN;
    const bridges = [];
    if (o.driveway !== "none") bridges.push({ id: "bridge-drive", offset: driveX - x0, width: DRIVE_GATE_WIDTH + 0.4 });
    frontWalkXs.forEach((x, i) => {
      if (Math.abs(x - driveX) > (DRIVE_GATE_WIDTH + 1.6) / 2) bridges.push({ id: `bridge-walk-${i}`, offset: x - x0, width: 1.2 });
    });
    drain = { kind: o.drain, line: [[x0, z], [box.maxX + STREET_RUN, z]], width, depth, bridges };
  }

  return {
    ...base,
    lot: { polygon: lot },
    walkways,
    pavements,
    fences,
    gates,
    drain,
    street: { width: 6 },
  };
}

/** Where the street's near edge is (for rendering the road beyond the drain). */
export function streetEdgeZ(site: SiteModel): number {
  const box = bbox(site.lot.polygon);
  if (!site.drain) return box.minZ - VERGE - 0.6;
  const z = site.drain.line[0][1];
  return z - site.drain.width / 2 - (site.drain.kind === "concrete" ? 0.1 : 0) - 0.5;
}

export function isMasonry(style: FenceStyle): boolean {
  return style === "block-wall" || style === "block-grill";
}

export function bbox(poly: Vec2[]): Box {
  const xs = poly.map((p) => p[0]);
  const zs = poly.map((p) => p[1]);
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}
