/**
 * Planar polygon operations in site/plan metres — pure, no project types.
 *
 * The one canonical containment check for putting a building footprint on a
 * lot lives here (`footprintParcelIssue` / `footprintFitsParcel`); placement,
 * site validation and the placement search all use it.
 *
 * Safety rule (documented tolerance): a footprint is only "inside" when every
 * part of it is at least `PLACEMENT_EPSILON` metres away from the lot
 * boundary and from every hole boundary. Touching the lot line — or coming
 * within 1 cm of it — counts as NOT inside: on a construction site the wall
 * face must not sit on or over the property line. This is geometric
 * validity only, not a setback or building-regulation check.
 */
import type { Vec2 } from "./houseModel";

/** 1 cm: below survey/placement precision, far above floating-point noise. */
export const PLACEMENT_EPSILON = 0.01;

/** Ray-casting point-in-polygon (boundary points are unreliable here — use distances for that). */
export function pointInRing([x, z]: Vec2, ring: Vec2[]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, zi] = ring[i];
    const [xj, zj] = ring[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

/** Shortest distance from a point to a segment. */
export function pointSegmentDistance(p: Vec2, a: Vec2, b: Vec2): number {
  const dx = b[0] - a[0];
  const dz = b[1] - a[1];
  const len2 = dx * dx + dz * dz;
  const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / len2));
  return Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dz));
}

/** Do two segments properly cross or touch (including collinear overlap)? */
export function segmentsIntersect(p1: Vec2, p2: Vec2, q1: Vec2, q2: Vec2): boolean {
  const orient = (a: Vec2, b: Vec2, c: Vec2) => {
    const v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    return Math.abs(v) < 1e-12 ? 0 : Math.sign(v);
  };
  const onSeg = (a: Vec2, b: Vec2, c: Vec2) =>
    Math.min(a[0], b[0]) - 1e-12 <= c[0] && c[0] <= Math.max(a[0], b[0]) + 1e-12 && Math.min(a[1], b[1]) - 1e-12 <= c[1] && c[1] <= Math.max(a[1], b[1]) + 1e-12;
  const d1 = orient(q1, q2, p1);
  const d2 = orient(q1, q2, p2);
  const d3 = orient(p1, p2, q1);
  const d4 = orient(p1, p2, q2);
  if (d1 !== d2 && d3 !== d4 && d1 !== 0 && d2 !== 0 && d3 !== 0 && d4 !== 0) return true;
  if (d1 === 0 && onSeg(q1, q2, p1)) return true;
  if (d2 === 0 && onSeg(q1, q2, p2)) return true;
  if (d3 === 0 && onSeg(p1, p2, q1)) return true;
  if (d4 === 0 && onSeg(p1, p2, q2)) return true;
  return false;
}

/** Shortest distance between two segments (0 when they intersect). */
export function segmentDistance(p1: Vec2, p2: Vec2, q1: Vec2, q2: Vec2): number {
  if (segmentsIntersect(p1, p2, q1, q2)) return 0;
  return Math.min(pointSegmentDistance(p1, q1, q2), pointSegmentDistance(p2, q1, q2), pointSegmentDistance(q1, p1, p2), pointSegmentDistance(q2, p1, p2));
}

/** Shortest distance between the boundaries of two closed rings. */
export function ringBoundaryDistance(a: Vec2[], b: Vec2[]): number {
  let best = Infinity;
  for (let i = 0; i < a.length; i++) {
    const a1 = a[i];
    const a2 = a[(i + 1) % a.length];
    for (let j = 0; j < b.length; j++) {
      best = Math.min(best, segmentDistance(a1, a2, b[j], b[(j + 1) % b.length]));
      if (best === 0) return 0;
    }
  }
  return best;
}

/** Signed shoelace area (sign = winding). */
export function signedRingArea(ring: Vec2[]): number {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return s / 2;
}

/** Does a closed ring cross itself (non-adjacent edges intersect)? */
export function ringSelfIntersects(ring: Vec2[]): boolean {
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if ((i + 1) % n === j || (j + 1) % n === i) continue;
      if (segmentsIntersect(ring[i], ring[(i + 1) % n], ring[j], ring[(j + 1) % n])) return true;
    }
  }
  return false;
}

/** Most points allowed in one lot ring (the self-crossing check is O(n²)); matches the GeoJSON import limit. */
export const MAX_RING_POINTS = 1000;

/** Problems with a lot ring as a polygon (not with what's built on it). */
export function ringIssues(ring: unknown, label: string): string[] {
  if (!Array.isArray(ring) || ring.length < 3) return [`${label} needs at least 3 points`];
  if (ring.length > MAX_RING_POINTS) return [`${label} has more than ${MAX_RING_POINTS} points`];
  if (!ring.every((p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === "number" && Number.isFinite(v)))) {
    return [`${label} must be [x, z] number pairs`];
  }
  const r = ring as Vec2[];
  // Self-crossing first: a bow-tie's signed area can be ~0 and would be misreported.
  if (ringSelfIntersects(r)) return [`${label} crosses itself`];
  if (Math.abs(signedRingArea(r)) < 1e-6) return [`${label} has no area`];
  return [];
}

export type FootprintIssue = "outside" | "on-boundary" | "overlaps-hole";

export interface ParcelArea {
  /** The buildable lot outline. */
  outer: Vec2[];
  /** Excluded areas inside the outer ring. */
  holes?: Vec2[][];
  /**
   * Other, separate parts of a multi-part parcel. By this app's semantics
   * only the largest part (the active lot, `outer`) is buildable; the other
   * parts are shown but never count as buildable area, and a footprint is
   * never allowed to span between parts.
   */
  otherParts?: Vec2[][];
}

/**
 * Why a footprint (a closed polygon, e.g. the rotated exterior-wall
 * rectangle) is not safely inside the parcel — or null when it is.
 *
 * Checks, all with `eps` clearance:
 *  1. every footprint vertex is inside the outer ring;
 *  2. no footprint edge crosses, touches or comes within `eps` of an outer
 *     edge (catches concave cut-outs between vertices);
 *  3. no outer-ring vertex lies inside the footprint;
 *  4. for each hole: no edge contact, no hole vertex inside the footprint
 *     (hole inside or partly under the house), no footprint vertex inside
 *     the hole (house inside the hole).
 * Cost: O((f + n) · f) per ring — fine for parcels (tens of vertices).
 */
export function footprintParcelIssue(footprint: Vec2[], parcel: ParcelArea, eps = PLACEMENT_EPSILON): FootprintIssue | null {
  const { outer, holes = [] } = parcel;
  if (footprint.length < 3 || outer.length < 3) return "outside";
  if (!footprint.every((p) => pointInRing(p, outer))) return "outside";
  if (outer.some((p) => pointInRing(p, footprint))) return "outside";
  if (ringBoundaryDistance(footprint, outer) <= eps) {
    // Either crossing the boundary (part of the house outside) or sitting on it.
    return crossesRing(footprint, outer) ? "outside" : "on-boundary";
  }
  for (const hole of holes) {
    if (hole.length < 3) continue;
    if (ringBoundaryDistance(footprint, hole) <= eps) return "overlaps-hole";
    if (hole.some((p) => pointInRing(p, footprint))) return "overlaps-hole";
    if (footprint.some((p) => pointInRing(p, hole))) return "overlaps-hole";
  }
  return null;
}

/** True when the footprint is safely inside the buildable parcel area. */
export function footprintFitsParcel(footprint: Vec2[], outer: Vec2[], holes: Vec2[][] = [], otherParts: Vec2[][] = [], eps = PLACEMENT_EPSILON): boolean {
  return footprintParcelIssue(footprint, { outer, holes, otherParts }, eps) === null;
}

/** Does any edge of `a` properly cross an edge of `b` (not just touch)? */
function crossesRing(a: Vec2[], b: Vec2[]): boolean {
  // A point slightly outside `b` near a footprint vertex/edge means crossing.
  const outsideSample = (p: Vec2) => !pointInRing(p, b);
  for (let i = 0; i < a.length; i++) {
    const p = a[i];
    const q = a[(i + 1) % a.length];
    for (let k = 1; k < 8; k++) {
      const t = k / 8;
      if (outsideSample([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t])) return true;
    }
  }
  return false;
}
