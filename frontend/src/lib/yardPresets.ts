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
import { exteriorBounds, pointInPolygon } from "./geometry";
import { houseToSite, placedBounds } from "./placement";
import { SLAB_PAD } from "./details";
import {
  type FenceRun,
  type FenceStyle,
  type Gate,
  type GateStyle,
  type GroundFinish,
  type Pavement,
  type SiteModel,
  type SiteSurface,
  type Walkway,
  sitePlacement,
} from "./projectModel";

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
  /** Height of chain-link fences (mesh roll height). */
  fenceHeight: ChainLinkHeight;
  /** Concrete yard slabs: the front yard, a strip behind the house, or both. */
  yardSlab: YardSlab;
  /** Width of the paths (m) as a string id, or each path's own width. */
  pathWidth: PathWidth;
  /** A concrete path down one side of the house to the back. */
  sidePath: SidePath;
}

export type ChainLinkHeight = "4ft" | "5ft" | "6ft";
export type YardSlab = "none" | "front" | "back" | "front-back";
export type PathWidth = "as-drawn" | "0.9" | "1.2" | "1.5";
export type SidePath = "none" | "left" | "right";

export const DEFAULT_YARD_OPTIONS: YardOptions = {
  lot: "sample",
  frontFence: "block-grill",
  boundaryFence: "chain-link-concrete",
  wallColor: "#ece5d6",
  gate: "grill-double",
  steelColor: "#1f2326",
  drain: "concrete",
  driveway: "concrete",
  paths: "pavers-brick-charcoal",
  fenceHeight: "5ft",
  yardSlab: "none",
  pathWidth: "as-drawn",
  sidePath: "none",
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
    { id: "chain-link-concrete", label: "Chain-link on concrete posts" },
    { id: "chain-link", label: "Chain-link on steel pipe posts" },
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
  fenceHeight: [
    { id: "4ft", label: "4 ft" },
    { id: "5ft", label: "5 ft (most common)" },
    { id: "6ft", label: "6 ft" },
  ] satisfies Choice<ChainLinkHeight>[],
  yardSlab: [
    { id: "none", label: "None (ground finish)" },
    { id: "front", label: "Front yard concreted" },
    { id: "back", label: "Back slab (3 m behind house)" },
    { id: "front-back", label: "Front yard + back slab" },
  ] satisfies Choice<YardSlab>[],
  pathWidth: [
    { id: "as-drawn", label: "As drawn" },
    { id: "0.9", label: "0.9 m (3 ft)" },
    { id: "1.2", label: "1.2 m (4 ft)" },
    { id: "1.5", label: "1.5 m (5 ft)" },
  ] satisfies Choice<PathWidth>[],
  sidePath: [
    { id: "none", label: "None" },
    { id: "left", label: "Down the left side (from the street)" },
    { id: "right", label: "Down the right side (from the street)" },
  ] satisfies Choice<SidePath>[],
  apron: [
    { id: "0", label: "None" },
    { id: "0.6", label: "0.6 m (2 ft)" },
    { id: "0.9", label: "0.9 m (3 ft)" },
    { id: "1.2", label: "1.2 m (4 ft)" },
  ],
  ground: [
    { id: "grass", label: "Kept lawn" },
    { id: "worn-grass", label: "Worn grass (bare patches)" },
    { id: "white-sand", label: "White sand" },
  ] satisfies Choice<GroundFinish>[],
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

/** Typical overall heights (m) per fence style (chain-link: the 5 ft roll). */
export const FENCE_HEIGHT: Record<FenceStyle, number> = {
  "chain-link": 1.6, // 5 ft mesh + top rail
  "chain-link-concrete": 1.6, // 5 ft mesh on a low kerb
  "block-wall": 1.8,
  "block-grill": 1.8,
  "steel-grill": 1.8,
  "zinc-sheet": 1.83, // 6 ft sheets
  "wood-paling": 1.5,
};

/** Chain-link fence height (m) for each mesh roll height: roll + clearance / kerb. */
export const CHAIN_LINK_HEIGHT: Record<ChainLinkHeight, number> = { "4ft": 1.3, "5ft": 1.6, "6ft": 1.9 };

export function isChainLink(style: FenceStyle): boolean {
  return style === "chain-link" || style === "chain-link-concrete";
}

/** Fence height for a style with the chosen chain-link height. */
export function fenceHeightFor(style: FenceStyle, chain: ChainLinkHeight): number {
  return isChainLink(style) ? CHAIN_LINK_HEIGHT[chain] : FENCE_HEIGHT[style];
}

/** Depth of the back slab behind the house apron (m). */
export const BACK_SLAB_DEPTH = 3;
/** Slabs stop this far short of the lot line (fence kerbs, posts). */
const SLAB_INSET = 0.2;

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
  const fr = frontLine(lot);
  const placement = sitePlacement(base);
  const hb = placedBounds(house, placement);
  const planFront = exteriorBounds(house).minZ;
  const apronEdge = SLAB_PAD + base.apron.width;
  const notes: string[] = [];

  // Paths: walkways are attached to the house (plan frame). Move them onto
  // the site, run the front ones (ending in front of the house) out to the
  // lot's front line, and re-finish them.
  const setWidth = o.pathWidth === "as-drawn" ? null : Number(o.pathWidth);
  const walkways: Walkway[] = base.walkways.map((w) => ({
    ...w,
    width: setWidth ?? w.width,
    finish: o.paths,
    points: w.points.map((p, i) => {
      const [x, z] = houseToSite(p, placement);
      const isFrontEnd = i === w.points.length - 1 && p[1] < planFront;
      return isFrontEnd
        ? ([clamp(x, fr.minX + 0.3, fr.maxX - 0.3), fr.z] as Vec2)
        : ([clamp(x, box.minX + 0.3, box.maxX - 0.3), clamp(z, box.minZ, box.maxZ)] as Vec2);
    }),
  }));
  const frontWalkXs = walkways
    .filter((w) => Math.abs(w.points[w.points.length - 1][1] - fr.z) < 1e-6)
    .map((w) => w.points[w.points.length - 1][0]);

  // Driveway: beside the house if there's room, otherwise up to the front of
  // it — and only where it stays inside the lot (irregular lots may not fit one).
  const driveRect = (x: number, endZ: number): Vec2[] => [
    [x - DRIVEWAY_WIDTH / 2, fr.z],
    [x + DRIVEWAY_WIDTH / 2, fr.z],
    [x + DRIVEWAY_WIDTH / 2, endZ],
    [x - DRIVEWAY_WIDTH / 2, endZ],
  ];
  const insideLot = (poly: Vec2[]) => poly.every(([x, z]) => pointInPolygon([clamp(x, fr.minX + 0.01, fr.maxX - 0.01), Math.max(z, fr.z + 0.01)], lot));
  const sideRoom = fr.maxX - (hb.maxX + apronEdge);
  const options: { x: number; endZ: number }[] = [];
  if (sideRoom >= DRIVEWAY_WIDTH + 0.4) {
    options.push({
      x: Math.min(fr.maxX - 0.3 - DRIVEWAY_WIDTH / 2, hb.maxX + apronEdge + 0.2 + DRIVEWAY_WIDTH / 2),
      endZ: Math.min(box.maxZ - 1, hb.minZ + (hb.maxZ - hb.minZ) * 0.6),
    });
  }
  options.push({ x: hb.maxX - 0.4 - DRIVEWAY_WIDTH / 2, endZ: hb.minZ - apronEdge });
  const drive = o.driveway === "none" ? null : (options.find((c) => c.endZ > fr.z + 1 && insideLot(driveRect(c.x, c.endZ))) ?? null);
  if (o.driveway !== "none" && !drive) notes.push("No driveway: there isn't room for a 3 m driveway inside this lot's boundary.");
  const driveX = drive?.x ?? 0;
  const pavements: Pavement[] = drive ? [{ id: "driveway", finish: o.driveway as SiteSurface, polygon: driveRect(drive.x, drive.endZ) }] : [];

  // Concrete yard slabs, clipped to the lot and kept off the house + apron.
  const inset = { minX: box.minX + SLAB_INSET, maxX: box.maxX - SLAB_INSET, minZ: box.minZ + SLAB_INSET, maxZ: box.maxZ - SLAB_INSET };
  const slab = (id: string, r: { minX: number; maxX: number; minZ: number; maxZ: number }, what: string) => {
    const clipped = clipToRect(lot, { minX: Math.max(r.minX, inset.minX), maxX: Math.min(r.maxX, inset.maxX), minZ: Math.max(r.minZ, inset.minZ), maxZ: Math.min(r.maxZ, inset.maxZ) });
    if (clipped.length >= 3 && Math.abs(signedArea(clipped)) >= 1) pavements.push({ id, finish: "concrete", polygon: clipped });
    else notes.push(`No ${what}: there isn't room for it inside this lot.`);
  };
  if (o.yardSlab === "front" || o.yardSlab === "front-back") {
    slab("slab-front", { minX: -Infinity, maxX: Infinity, minZ: -Infinity, maxZ: hb.minZ - apronEdge }, "front yard slab");
  }
  if (o.yardSlab === "back" || o.yardSlab === "front-back") {
    const z0 = hb.maxZ + apronEdge;
    slab("slab-back", { minX: hb.minX - apronEdge, maxX: hb.maxX + apronEdge, minZ: z0, maxZ: z0 + BACK_SLAB_DEPTH }, "back slab");
  }

  // Side path: from the front path, round the front corner of the apron and
  // down the chosen side of the house to behind it.
  if (o.sidePath !== "none") {
    const start = walkways.find((w) => Math.abs(w.points[w.points.length - 1][1] - fr.z) < 1e-6);
    const pathWidth = setWidth ?? start?.width ?? 1.2;
    const off = apronEdge + pathWidth / 2;
    // Left / right as seen from the street (the lot-line labels use the same
    // convention): left is the +x side.
    const sideX = o.sidePath === "left" ? hb.maxX + off : hb.minX - off;
    const driveBeside = drive !== null && drive.x - DRIVEWAY_WIDTH / 2 > hb.maxX && o.sidePath === "left";
    const frontZ = hb.minZ - off;
    const backZ = Math.min(hb.maxZ + off, box.maxZ - SLAB_INSET - pathWidth / 2);
    const pts: Vec2[] | null = start
      ? [
          [start.points[start.points.length - 1][0], frontZ],
          [sideX, frontZ],
          [sideX, backZ],
        ]
      : null;
    const fits =
      pts !== null &&
      backZ > frontZ + 1 &&
      pts.every((p) => pointInPolygon(p, lot)) &&
      sideX - pathWidth / 2 >= box.minX + SLAB_INSET &&
      sideX + pathWidth / 2 <= box.maxX - SLAB_INSET;
    if (driveBeside) notes.push("No side path on the left: the driveway already runs down that side.");
    else if (pts && fits) walkways.push({ id: `walk-side-${o.sidePath}`, points: pts, width: pathWidth, finish: o.paths });
    else notes.push(start ? `No side path: there isn't room down the ${o.sidePath} side of the house.` : "No side path: the house has no front path to start it from.");
  }

  // Fences: front along the frontage; boundary round the rest of the lot line.
  const fences: FenceRun[] = [];
  const gates: Gate[] = [];
  const along = (x: number) => x - fr.minX;
  if (o.frontFence !== "none") {
    fences.push({
      id: "fence-front",
      style: o.frontFence,
      points: fr.front,
      height: fenceHeightFor(o.frontFence, o.fenceHeight),
      color: isMasonry(o.frontFence) ? o.wallColor : o.steelColor,
      accentColor: o.steelColor,
    });
    if (o.gate !== "none" && drive) {
      gates.push({
        id: "gate-drive",
        style: o.gate,
        fenceId: "fence-front",
        offset: along(driveX),
        width: DRIVE_GATE_WIDTH,
        color: o.steelColor,
      });
    }
    frontWalkXs.forEach((x, i) => {
      // Skip a pedestrian gate that would overlap the driveway gate.
      if (gates.some((g) => Math.abs(g.offset - along(x)) < (g.width + PEDESTRIAN_GATE_WIDTH) / 2 + 0.4)) return;
      gates.push({
        id: `gate-walk-${i}`,
        style: "grill-single",
        fenceId: "fence-front",
        offset: along(x),
        width: PEDESTRIAN_GATE_WIDTH,
        color: o.steelColor,
      });
    });
    // Without a gate, leave the driveway open through the fence.
    if (o.gate === "none" && drive) {
      gates.push({
        id: "opening-drive",
        style: "opening",
        fenceId: "fence-front",
        offset: along(driveX),
        width: DRIVE_GATE_WIDTH,
        color: o.steelColor,
      });
    }
    // Keep gates on the fence (a narrow frontage may not fit them all).
    const len = fr.maxX - fr.minX;
    for (let i = gates.length - 1; i >= 0; i--) {
      const g = gates[i];
      if (g.offset - g.width / 2 < 0.2 || g.offset + g.width / 2 > len - 0.2) {
        gates.splice(i, 1);
        notes.push(`The ${g.id.startsWith("gate-walk") ? "pedestrian gate" : "driveway gate"} doesn't fit on this frontage and was left out.`);
      }
    }
  }
  if (o.boundaryFence !== "none") {
    fences.push({
      id: "fence-boundary",
      style: o.boundaryFence,
      points: fr.boundary,
      height: fenceHeightFor(o.boundaryFence, o.fenceHeight),
      color: isMasonry(o.boundaryFence) ? o.wallColor : o.steelColor,
      accentColor: o.steelColor,
    });
  }

  // Street drain along the front, outside the lot, with bridges at the gates.
  let drain: SiteModel["drain"] = null;
  if (o.drain !== "none") {
    const width = o.drain === "concrete" ? 0.6 : 1.4; // 2 ft square drain / earth trench
    const depth = o.drain === "concrete" ? 0.9 : 0.5;
    const z = fr.z - VERGE - width / 2;
    const x0 = fr.minX - STREET_RUN;
    const bridges = [];
    if (drive) bridges.push({ id: "bridge-drive", offset: driveX - x0, width: DRIVE_GATE_WIDTH + 0.4 });
    frontWalkXs.forEach((x, i) => {
      if (!drive || Math.abs(x - driveX) > (DRIVE_GATE_WIDTH + 1.6) / 2) bridges.push({ id: `bridge-walk-${i}`, offset: x - x0, width: 1.2 });
    });
    drain = { kind: o.drain, line: [[x0, z], [fr.maxX + STREET_RUN, z]], width, depth, bridges };
  }

  return {
    ...base,
    lot: { ...base.lot, polygon: lot },
    walkways,
    pavements,
    fences,
    gates,
    drain,
    street: { width: 6 },
    ...(notes.length ? { yardNotes: notes } : {}),
  };
}

/**
 * The lot's street frontage: the edge along the front (−z side) of the lot,
 * returned running +x, plus the rest of the boundary as one polyline from
 * the front's right end back round to its left end. Works for rectangles
 * (same result as before) and irregular polygons.
 */
export function frontLine(lot: Vec2[]): { z: number; minX: number; maxX: number; front: Vec2[]; boundary: Vec2[] } {
  const n = lot.length;
  const minZ = Math.min(...lot.map((p) => p[1]));
  let best = -1;
  let bestScore = Infinity;
  for (let i = 0; i < n; i++) {
    const a = lot[i];
    const b = lot[(i + 1) % n];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (len < 0.5 || Math.abs(b[1] - a[1]) > 0.05 * len) continue; // must run across the front
    const score = (a[1] + b[1]) / 2 - minZ;
    if (score < bestScore - 1e-9) {
      bestScore = score;
      best = i;
    }
  }
  if (best < 0) best = 0;
  const a = lot[best];
  const b = lot[(best + 1) % n];
  const forward = a[0] <= b[0];
  const walk: Vec2[] = [];
  for (let k = 0; k < n; k++) {
    const idx = forward ? (best + 1 + k) % n : (best - k + n) % n;
    walk.push(lot[idx]);
  }
  const front: Vec2[] = forward ? [a, b] : [b, a];
  const z = (a[1] + b[1]) / 2;
  return { z, minX: front[0][0], maxX: front[1][0], front, boundary: walk };
}

/** Where the street's near edge is (for rendering the road beyond the drain). */
export function streetEdgeZ(site: SiteModel): number {
  if (!site.drain) return frontLine(site.lot.polygon).z - VERGE - 0.6;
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

/** Clip a polygon to an axis-aligned rectangle (Sutherland–Hodgman). */
export function clipToRect(poly: Vec2[], r: { minX: number; maxX: number; minZ: number; maxZ: number }): Vec2[] {
  const planes: ((p: Vec2) => number)[] = [(p) => p[0] - r.minX, (p) => r.maxX - p[0], (p) => p[1] - r.minZ, (p) => r.maxZ - p[1]];
  let out = poly;
  for (const d of planes) {
    if (!out.length) break;
    const input = out;
    out = [];
    for (let i = 0; i < input.length; i++) {
      const a = input[i];
      const b = input[(i + 1) % input.length];
      const da = d(a);
      const db = d(b);
      if (da >= 0) out.push(a);
      if (da >= 0 !== db >= 0) {
        const t = da / (da - db);
        out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
      }
    }
  }
  // Drop repeated points.
  return out.filter((p, i) => {
    const q = out[(i + 1) % out.length];
    return Math.hypot(p[0] - q[0], p[1] - q[1]) > 1e-6;
  });
}

function signedArea(poly: Vec2[]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x0, z0] = poly[i];
    const [x1, z1] = poly[(i + 1) % poly.length];
    a += x0 * z1 - x1 * z0;
  }
  return a / 2;
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}
