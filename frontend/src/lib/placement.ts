/**
 * Where the house sits on its site.
 *
 * HouseModel stays in its own plan frame and is never modified. A
 * `HousePlacement` maps plan coordinates into the site frame:
 *
 *   site = R(rotation) · plan + position
 *
 * `rotation` is in degrees clockwise seen from above (like a compass
 * bearing), about the plan origin; `position` is where the plan origin lands
 * in the site frame. The identity placement (0, 0, 0°) reproduces the
 * pre-placement scene exactly.
 */
import type { HouseModel, Vec2 } from "./houseModel";
import { type Blocker, type Bounds, exteriorBounds } from "./geometry";
import type { WalkWorld } from "./storeys";
import { type FootprintIssue, PLACEMENT_EPSILON, footprintParcelIssue } from "./polygon";

export interface HousePlacement {
  position: Vec2;
  /** Degrees clockwise seen from above. */
  rotation: number;
}

export const IDENTITY_PLACEMENT: HousePlacement = { position: [0, 0], rotation: 0 };

const DEG = Math.PI / 180;

/** Three.js rotation.y (radians, counter-clockwise from above) for a placement. */
export function placementRotationY(p: HousePlacement): number {
  const r = -p.rotation * DEG;
  return r === 0 ? 0 : r;
}

export function isIdentityPlacement(p: HousePlacement | null | undefined): boolean {
  return !p || (p.position[0] === 0 && p.position[1] === 0 && p.rotation % 360 === 0);
}

/** House plan → site frame. */
export function houseToSite([x, z]: Vec2, p: HousePlacement): Vec2 {
  const a = placementRotationY(p);
  const c = Math.cos(a);
  const s = Math.sin(a);
  // Same convention as THREE.Object3D.rotation.y.
  return [clean(x * c + z * s + p.position[0]), clean(-x * s + z * c + p.position[1])];
}

/** Site frame → house plan. */
export function siteToHouse([x, z]: Vec2, p: HousePlacement): Vec2 {
  const a = placementRotationY(p);
  const c = Math.cos(a);
  const s = Math.sin(a);
  const dx = x - p.position[0];
  const dz = z - p.position[1];
  return [clean(dx * c - dz * s), clean(dx * s + dz * c)];
}

/** Rotate a plan-frame direction into the site frame (no translation). */
export function houseDirToSite(d: Vec2, p: HousePlacement): Vec2 {
  return houseToSite(d, { position: [0, 0], rotation: p.rotation });
}

/** A walk-mode yaw (camera rotation.y) in the house frame → site frame. */
export function houseYawToSite(yaw: number, p: HousePlacement): number {
  return yaw + placementRotationY(p);
}

/**
 * The house footprint used for every lot check, as a site-frame polygon
 * (4 corners, in order).
 *
 * It is the plan-frame axis-aligned bounding box of the exterior walls
 * *including their full thickness* (`exteriorBounds`: every exterior wall
 * end ± half its thickness), then rotated and translated by the placement,
 * so rotation is exact. For a rectangular house this is the true outer wall
 * outline. For an L- or U-shaped plan it is a conservative envelope: it can
 * report "doesn't fit" for a placement whose real walls would just fit, but
 * never the reverse. `pad` grows it on every side (e.g. by the eaves); lot
 * checks use pad 0 — the walls, not the roof overhang, must be on the lot.
 */
export function footprintInSite(house: HouseModel, p: HousePlacement, pad = 0): Vec2[] {
  const b = exteriorBounds(house);
  return rectCorners(b, pad).map((c) => houseToSite(c, p));
}

/** Axis-aligned site-frame bounds of the placed house (optionally padded, e.g. by the eaves). */
export function placedBounds(house: HouseModel, p: HousePlacement, pad = 0): Bounds {
  const pts = footprintInSite(house, p, pad);
  return {
    minX: Math.min(...pts.map((q) => q[0])),
    maxX: Math.max(...pts.map((q) => q[0])),
    minZ: Math.min(...pts.map((q) => q[1])),
    maxZ: Math.max(...pts.map((q) => q[1])),
  };
}

/** Wall blockers (for walk-mode collision) moved into the site frame. */
export function blockersToSite(blockers: Blocker[], p: HousePlacement): Blocker[] {
  if (isIdentityPlacement(p)) return blockers;
  return blockers.map((b) => ({ ...b, center: houseToSite(b.center, p), dir: houseDirToSite(b.dir, p) }));
}

/** Walk-mode floors and stairs moved into the site frame. */
export function walkWorldToSite(world: WalkWorld, p: HousePlacement): WalkWorld {
  if (isIdentityPlacement(p)) return world;
  return {
    floors: world.floors.map((f) => ({
      ...f,
      blockers: blockersToSite(f.blockers, p),
      areas: f.areas ? f.areas.map((ring) => ring.map((q) => houseToSite(q, p))) : null,
    })),
    stairs: world.stairs.map((s) => ({
      ...s,
      start: houseToSite(s.start, p),
      dir: houseDirToSite(s.dir, p),
      normal: houseDirToSite(s.normal, p),
      sides: blockersToSite(s.sides, p),
    })),
  };
}

/** The plan-frame centre of the house's exterior walls. */
export function footprintCenter(house: HouseModel): Vec2 {
  const b = exteriorBounds(house);
  return [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
}

/**
 * A placement that puts the house centred across a rectangular-ish lot, with
 * its front wall `frontSetback` metres behind the lot's front line (the
 * lot's minimum z). Used when a house is first put on a parcel.
 */
export function defaultPlacement(house: HouseModel, lot: Vec2[], frontSetback = 6): HousePlacement {
  const b = exteriorBounds(house);
  const lx = lot.map((q) => q[0]);
  const lz = lot.map((q) => q[1]);
  const cx = (Math.min(...lx) + Math.max(...lx)) / 2;
  const front = Math.min(...lz) + frontSetback;
  return { position: [clean(cx - (b.minX + b.maxX) / 2), clean(front - b.minZ)], rotation: 0 };
}

/** Move the house by [dx, dz] metres in the site frame. */
export function translatePlacement(p: HousePlacement, dx: number, dz: number): HousePlacement {
  return { position: [round(p.position[0] + dx), round(p.position[1] + dz)], rotation: p.rotation };
}

/** Rotate the house by `deg` clockwise about the centre of its footprint (which stays put). */
export function rotatePlacementAboutCenter(house: HouseModel, p: HousePlacement, deg: number): HousePlacement {
  const c = footprintCenter(house);
  const before = houseToSite(c, p);
  const rotation = normalizeDeg(p.rotation + deg);
  const after = houseToSite(c, { position: [0, 0], rotation });
  return { position: [round(before[0] - after[0]), round(before[1] - after[1])], rotation };
}

/** A lot: either a bare outer ring or the SiteModel lot shape (with holes / other parts). */
export type LotShape = Vec2[] | { polygon: Vec2[]; holes?: Vec2[][]; otherParts?: Vec2[][] };

/**
 * Why the placed house footprint is not safely on the lot, or null when it
 * is. The one canonical check (lib/polygon.ts `footprintParcelIssue`): every
 * footprint vertex and edge against every lot and hole edge, concave lots
 * and holes handled, only the main lot polygon buildable, and touching the
 * lot line (within `PLACEMENT_EPSILON`, 1 cm) counts as not inside.
 */
export function placementIssue(house: HouseModel, p: HousePlacement, lot: LotShape, eps = PLACEMENT_EPSILON): FootprintIssue | null {
  const fp = footprintInSite(house, p);
  if (!fp.every((q) => Number.isFinite(q[0]) && Number.isFinite(q[1]))) return "outside";
  const shape = Array.isArray(lot) ? { polygon: lot } : lot;
  return footprintParcelIssue(fp, { outer: shape.polygon, holes: shape.holes, otherParts: shape.otherParts }, eps);
}

/** True when the house's exterior walls are safely inside the buildable lot. See `placementIssue`. */
export function houseFitsLot(house: HouseModel, p: HousePlacement, lot: LotShape): boolean {
  return placementIssue(house, p, lot) === null;
}

/** A readable sentence for a placement problem. */
export function placementIssueMessage(issue: FootprintIssue): string {
  switch (issue) {
    case "outside":
      return "House footprint extends outside the lot";
    case "on-boundary":
      return `House footprint touches the lot boundary (walls must be at least ${PLACEMENT_EPSILON * 100} cm inside)`;
    case "overlaps-hole":
      return "House footprint overlaps an excluded area (hole) in the lot";
  }
}

export interface EdgeClearance {
  /** Index of the lot edge (lot[i] → lot[i+1]). */
  edge: number;
  /** Which lot line, as seen from the street looking into the lot. */
  label: "front" | "back" | "left" | "right" | "side";
  /** Shortest distance (m) from the house's exterior walls to that lot line; negative = over the line. */
  distance: number;
}

/**
 * Distance from the house footprint to each lot line. Front/back/side labels
 * follow the site convention (the street frontage faces −z); sides are
 * named as seen from the street. These are plain
 * measurements — no building regulations are applied.
 */
export function lotClearances(house: HouseModel, p: HousePlacement, lot: Vec2[]): EdgeClearance[] {
  const corners = footprintInSite(house, p);
  const signedArea = lot.reduce((s, a, i) => {
    const b = lot[(i + 1) % lot.length];
    return s + (a[0] * b[1] - b[0] * a[1]);
  }, 0);
  return lot.map((a, i) => {
    const b = lot[(i + 1) % lot.length];
    const ex = b[0] - a[0];
    const ez = b[1] - a[1];
    const len = Math.hypot(ex, ez) || 1;
    // Outward normal of this edge.
    const sign = signedArea > 0 ? 1 : -1;
    const nx = (sign * ez) / len;
    const nz = (sign * -ex) / len;
    // Signed distance of the nearest corner to the edge line (positive = inside).
    const d = Math.min(...corners.map((q) => -((q[0] - a[0]) * nx + (q[1] - a[1]) * nz)));
    // From the street looking into the lot (+z), +x is on the left.
    const label: EdgeClearance["label"] = nz < -0.7 ? "front" : nz > 0.7 ? "back" : nx > 0.7 ? "left" : nx < -0.7 ? "right" : "side";
    return { edge: i, label, distance: round(d, 3) };
  });
}

function rectCorners(b: Bounds, pad: number): Vec2[] {
  return [
    [b.minX - pad, b.minZ - pad],
    [b.maxX + pad, b.minZ - pad],
    [b.maxX + pad, b.maxZ + pad],
    [b.minX - pad, b.maxZ + pad],
  ];
}

function normalizeDeg(d: number): number {
  const r = round(d % 360, 6);
  return r < 0 ? r + 360 : r;
}

function round(v: number, digits = 4): number {
  const f = 10 ** digits;
  return clean(Math.round(v * f) / f);
}

function clean(v: number): number {
  return Math.abs(v) < 1e-12 ? 0 : v;
}
