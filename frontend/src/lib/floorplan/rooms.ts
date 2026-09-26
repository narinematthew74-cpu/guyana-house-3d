/**
 * Rooms and exterior walls from the wall centre-line graph (plan metres).
 *
 * The walls' centre-lines are split where they meet or cross and form a
 * planar graph. Every bounded face of that graph is an enclosed region —
 * a room outline that follows wall centre-lines, as HouseModel rooms do.
 * A wall is exterior when one of its sides faces the unbounded (outside) face.
 *
 * If the file has shapes explicitly marked as rooms, those outlines are used
 * instead of the faces. Room names come from text: the non-measurement texts
 * whose anchor lies inside the room, in reading order. Nothing is guessed;
 * a room with no text stays unnamed.
 */
import type { Vec2 } from "../houseModel";
import type { NormalizedPlan } from "./normalizedPlan";
import type { DetectedWall } from "./walls";
import { WALL_RULES } from "./walls";
import { looksLikeMeasurement } from "./dimensions";
import { cross, dist, dot, pointInPolygon, signedArea, sub } from "./planMath";

export const ROOM_RULES = {
  /** Faces smaller than this are numerical slivers, not rooms (m²). */
  minArea: 0.05,
} as const;

export interface DetectedRoom {
  polygon: Vec2[];
  /** Name from labels inside the room, or null. */
  name: string | null;
  labels: string[];
  rule: "wall-enclosure" | "marked-shape";
  sources: string[];
}

export interface RoomDetection {
  rooms: DetectedRoom[];
  /** Per wall index: true when the wall borders the outside. */
  exterior: boolean[];
  warnings: string[];
}

interface Node {
  p: Vec2;
  out: number[]; // half-edge ids
}
interface HalfEdge {
  from: number;
  to: number;
  wall: number;
  twin: number;
  angle: number;
  face: number;
}

export function detectRooms(metric: NormalizedPlan, walls: DetectedWall[]): RoomDetection {
  const warnings: string[] = [];
  const tol = WALL_RULES.tol;

  // --- Split walls at every junction/crossing -------------------------------
  const cuts: number[][] = walls.map(() => [0, 1]);
  for (let i = 0; i < walls.length; i++) {
    for (let j = i + 1; j < walls.length; j++) {
      const hit = segmentHit(walls[i], walls[j], tol);
      if (hit) {
        cuts[i].push(hit.ti);
        cuts[j].push(hit.tj);
      }
    }
  }
  const nodes: Node[] = [];
  const grid = new Map<string, number[]>();
  const nodeAt = (p: Vec2): number => {
    const gx = Math.floor(p[0] / (tol * 2));
    const gz = Math.floor(p[1] / (tol * 2));
    for (let dx = -1; dx <= 1; dx++) {
      for (let dz = -1; dz <= 1; dz++) {
        for (const k of grid.get(`${gx + dx},${gz + dz}`) ?? []) if (dist(nodes[k].p, p) <= tol) return k;
      }
    }
    nodes.push({ p, out: [] });
    const key = `${gx},${gz}`;
    grid.set(key, [...(grid.get(key) ?? []), nodes.length - 1]);
    return nodes.length - 1;
  };
  const edges: HalfEdge[] = [];
  const seen = new Set<string>();
  walls.forEach((w, wi) => {
    const ts = [...new Set(cuts[wi].map((t) => Math.round(t * 1e9) / 1e9))].sort((a, b) => a - b);
    for (let k = 0; k + 1 < ts.length; k++) {
      const a = nodeAt(lerp(w.start, w.end, ts[k]));
      const b = nodeAt(lerp(w.start, w.end, ts[k + 1]));
      if (a === b) continue;
      const key = a < b ? `${a}-${b}` : `${b}-${a}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const e1 = edges.length;
      edges.push({ from: a, to: b, wall: wi, twin: e1 + 1, angle: 0, face: -1 }, { from: b, to: a, wall: wi, twin: e1, angle: 0, face: -1 });
      nodes[a].out.push(e1);
      nodes[b].out.push(e1 + 1);
    }
  });
  for (const e of edges) {
    const d = sub(nodes[e.to].p, nodes[e.from].p);
    e.angle = Math.atan2(d[1], d[0]);
  }
  for (const n of nodes) n.out.sort((x, y) => edges[x].angle - edges[y].angle);

  // --- Trace faces: arrive at v by (u→v), leave by the next edge clockwise from (v→u).
  const faces: { edges: number[]; area: number }[] = [];
  for (let s = 0; s < edges.length; s++) {
    if (edges[s].face !== -1) continue;
    const loop: number[] = [];
    let e = s;
    for (let guard = 0; guard <= edges.length && edges[e].face === -1; guard++) {
      edges[e].face = faces.length;
      loop.push(e);
      const at = nodes[edges[e].to];
      const k = at.out.indexOf(edges[e].twin);
      e = at.out[(k - 1 + at.out.length) % at.out.length];
    }
    faces.push({ edges: loop, area: signedArea(loop.map((x) => nodes[edges[x].from].p)) });
  }
  // With this rule (x right, z down), bounded faces have positive signed area and
  // each connected group of walls has one negative (outside) face.
  const exterior = walls.map(() => false);
  for (const f of faces) {
    if (f.area >= ROOM_RULES.minArea) continue;
    for (const e of f.edges) exterior[edges[e].wall] = true;
  }

  // --- Rooms ------------------------------------------------------------------
  const marked = metric.paths.filter((p) => p.role === "room" && p.closed && p.points.length >= 3);
  let rooms: DetectedRoom[];
  if (marked.length) {
    rooms = marked.map((p) => ({ polygon: p.points, name: null, labels: [], rule: "marked-shape" as const, sources: [p.id] }));
  } else {
    rooms = faces
      .filter((f) => f.area >= ROOM_RULES.minArea)
      .map((f) => ({
        polygon: startTopLeft(simplify(f.edges.map((x) => nodes[edges[x].from].p))),
        name: null,
        labels: [],
        rule: "wall-enclosure" as const,
        sources: [...new Set(f.edges.map((x) => `wall:${edges[x].wall}`))],
      }))
      .filter((r) => r.polygon.length >= 3);
  }

  // --- Labels -----------------------------------------------------------------
  const labels = metric.texts.filter((t) => t.role !== "dimension" && !looksLikeMeasurement(t.text));
  for (const r of rooms) {
    const inside = labels.filter((t) => pointInPolygon(t.at, r.polygon)).sort((a, b) => a.at[1] - b.at[1] || a.at[0] - b.at[0]);
    r.labels = inside.map((t) => t.text);
    if (inside.length) r.name = inside.map((t) => t.text).join(" ");
    if (inside.length > 1) warnings.push(`Room labels ${inside.map((t) => `"${t.text}"`).join(", ")} are in one enclosed area; they were joined as "${r.name}".`);
  }
  const unnamed = rooms.filter((r) => !r.name).length;
  if (unnamed) warnings.push(`${unnamed} enclosed area(s) have no label inside and are left unnamed.`);
  rooms.sort((a, b) => minKey(a.polygon) - minKey(b.polygon));
  return { rooms, exterior, warnings };
}

/** Where two wall centre-lines meet: parameters on each (0–1), or null. Includes T-junctions within `tol`. */
function segmentHit(a: DetectedWall, b: DetectedWall, tol: number): { ti: number; tj: number } | null {
  const r = sub(a.end, a.start);
  const s = sub(b.end, b.start);
  const lr = Math.hypot(r[0], r[1]);
  const ls = Math.hypot(s[0], s[1]);
  const den = cross(r, s);
  if (Math.abs(den) < 1e-9 * lr * ls) return null; // parallel: collinear pieces don't create faces
  const q = sub(b.start, a.start);
  const ti = cross(q, s) / den;
  const tj = cross(q, r) / den;
  const ea = tol / lr;
  const eb = tol / ls;
  if (ti < -ea || ti > 1 + ea || tj < -eb || tj > 1 + eb) return null;
  return { ti: Math.min(1, Math.max(0, ti)), tj: Math.min(1, Math.max(0, tj)) };
}

const lerp = (a: Vec2, b: Vec2, t: number): Vec2 => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

/** Drop spikes (a→b→a) and collinear middle points; the outline is unchanged. */
function simplify(poly: Vec2[]): Vec2[] {
  let pts = poly.slice();
  let changed = true;
  while (changed && pts.length >= 3) {
    changed = false;
    for (let i = 0; i < pts.length && pts.length >= 3; i++) {
      const a = pts[(i - 1 + pts.length) % pts.length];
      const b = pts[i];
      const c = pts[(i + 1) % pts.length];
      const ab = sub(b, a);
      const bc = sub(c, b);
      const collinear = Math.abs(cross(ab, bc)) <= 1e-9 * (Math.hypot(ab[0], ab[1]) * Math.hypot(bc[0], bc[1]) + 1e-12);
      if (dist(a, b) < 1e-9 || dist(a, c) < 1e-9 || (collinear && dot(ab, bc) > 0)) {
        pts.splice(i, 1);
        changed = true;
        i--;
      }
    }
  }
  if (pts.length < 3) pts = [];
  return pts;
}

/** Rotate the vertex list to start at the top-left vertex (smallest z, then x); shape and winding unchanged. */
function startTopLeft(poly: Vec2[]): Vec2[] {
  if (!poly.length) return poly;
  let k = 0;
  poly.forEach((p, i) => {
    if (p[1] < poly[k][1] - 1e-9 || (Math.abs(p[1] - poly[k][1]) <= 1e-9 && p[0] < poly[k][0])) k = i;
  });
  return [...poly.slice(k), ...poly.slice(0, k)];
}

function minKey(poly: Vec2[]): number {
  const z = Math.min(...poly.map((p) => p[1]));
  const x = Math.min(...poly.filter((p) => Math.abs(p[1] - z) < 1e-6).map((p) => p[0]));
  return z * 1e6 + x;
}
