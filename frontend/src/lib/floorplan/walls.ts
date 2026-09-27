/**
 * Deterministic wall detection on a metric NormalizedPlan (plan metres).
 *
 * Only primitives marked as walls (role "wall": a wall layer/group/id/class)
 * are considered — unmarked lines are never turned into walls. Rules, in
 * order (docs/FLOOR_PLAN_IMPORT.md, "Walls"):
 *
 *  C  filled thin rectangle  → one wall along its long axis; thickness = short side.
 *  B  thick stroke            → each straight edge is a wall centre-line;
 *                               thickness = stroke width.
 *  A  face lines              → two parallel lines WALL_RULES.minThickness–
 *                               maxThickness apart that overlap along their
 *                               length → one wall on the midline; thickness =
 *                               their separation. A long face may pair with
 *                               several shorter collinear pieces opposite it
 *                               (a face broken where another wall meets it).
 *
 * Cleanup before pairing (each counted and reported): zero-length edges
 * removed, direction normalised, exact duplicates removed, collinear
 * overlapping/touching edges of the same stroke merged. After detection,
 * junction snapping moves a wall end onto the centre-line of a crossing wall
 * when it lies inside that wall (within half its thickness) — this closes
 * corners and T-junctions the way HouseModel expects (walls meet at
 * centre-lines). Nothing else is repaired.
 */
import type { Vec2 } from "../houseModel";
import { type NormalizedPlan, type PlanPath, pathEdges } from "./normalizedPlan";
import { FLOOR_PLAN_LIMITS } from "./limits";
import { add, angleDiff, canonicalDir, dist, dot, len, lineAngle, lineIntersection, mul, sub } from "./planMath";

export const WALL_RULES = {
  /** Plausible wall thickness range (m). Thinner/thicker marked lines are not walls. */
  minThickness: 0.05,
  maxThickness: 0.6,
  /** Positional tolerance (m). */
  tol: 0.005,
  /** Parallel/collinear tolerance (degrees). */
  angleTolDeg: 0.5,
  /** Shortest wall kept (m). */
  minLength: 0.1,
  /** Face lines must overlap by at least this share of the shorter face. */
  minFaceOverlap: 0.5,
  /** Walls meeting at less than this angle are not snapped to each other (degrees). */
  minJunctionAngleDeg: 10,
} as const;

export type WallRule = "filled-rectangle" | "stroke" | "face-pair";

export interface DetectedWall {
  start: Vec2;
  end: Vec2;
  thickness: number;
  rule: WallRule;
  /** Plan primitive ids this wall came from. */
  sources: string[];
}

export interface WallCleanup {
  zeroLength: number;
  duplicates: number;
  merged: number;
}

export interface WallDetection {
  walls: DetectedWall[];
  cleanup: WallCleanup;
  warnings: string[];
}

interface Edge {
  a: Vec2;
  b: Vec2;
  stroke: number | null;
  sources: string[];
}

export class WallDetectionError extends Error {}

export function detectWalls(metric: NormalizedPlan): WallDetection {
  const R = WALL_RULES;
  const warnings: string[] = [];
  const walls: DetectedWall[] = [];
  const strokeEdges: Edge[] = [];
  const faceEdges: Edge[] = [];
  let tooThick = 0;

  const candidates = metric.paths.filter((p) => p.role === "wall");
  const edgeCount = candidates.reduce((s, p) => s + p.points.length - (p.closed ? 0 : 1), 0);
  if (edgeCount > FLOOR_PLAN_LIMITS.maxWallEdges) {
    throw new WallDetectionError(`The wall layer has more than ${FLOOR_PLAN_LIMITS.maxWallEdges} edges; simplify the drawing or split it.`);
  }

  for (const p of candidates) {
    const rect = p.filled && !p.compound ? thinRectangle(p) : null;
    if (rect) {
      walls.push({ ...rect, rule: "filled-rectangle", sources: [p.id] });
      continue;
    }
    if (p.stroke !== null && p.stroke >= R.minThickness - R.tol) {
      if (p.stroke > R.maxThickness + R.tol) {
        tooThick++;
        continue;
      }
      for (const [a, b] of pathEdges(p)) strokeEdges.push({ a, b, stroke: p.stroke, sources: [p.id] });
      continue;
    }
    for (const [a, b] of pathEdges(p)) faceEdges.push({ a, b, stroke: null, sources: [p.id] });
  }
  if (tooThick) warnings.push(`${tooThick} wall-layer line(s) have a stroke wider than ${R.maxThickness} m and were not treated as walls.`);

  const cleanup: WallCleanup = { zeroLength: 0, duplicates: 0, merged: 0 };
  const strokes = cleanEdges(strokeEdges, cleanup);
  const faces = cleanEdges(faceEdges, cleanup);

  for (const e of strokes) walls.push({ start: e.a, end: e.b, thickness: e.stroke!, rule: "stroke", sources: e.sources });

  const { paired, unpaired } = pairFaces(faces);
  walls.push(...paired);
  if (unpaired) warnings.push(`${unpaired} thin wall-layer line(s) have no parallel partner ${R.minThickness}–${R.maxThickness} m away and were not interpreted as walls.`);

  const snapped = snapJunctions(walls);
  const kept = snapped.filter((w) => dist(w.start, w.end) >= R.minLength);
  if (kept.length < snapped.length) warnings.push(`${snapped.length - kept.length} wall piece(s) shorter than ${R.minLength} m were dropped.`);
  return { walls: kept.map(normaliseWall).sort(wallOrder), cleanup, warnings };
}

/** A filled rectangle whose short side is a plausible wall thickness and long side ≥ 2× it. */
function thinRectangle(p: PlanPath): Omit<DetectedWall, "rule" | "sources"> | null {
  if (!p.closed || p.points.length !== 4) return null;
  const [a, b, c, d] = p.points;
  const ab = sub(b, a);
  const bc = sub(c, b);
  const tol = WALL_RULES.tol;
  // Right angles and a parallelogram.
  if (Math.abs(dot(ab, bc)) > tol * (len(ab) + len(bc))) return null;
  if (dist(add(a, bc), d) > tol) return null;
  const abLong = len(ab) >= len(bc);
  const t = abLong ? len(bc) : len(ab);
  const l = abLong ? len(ab) : len(bc);
  if (t < WALL_RULES.minThickness - tol || t > WALL_RULES.maxThickness + tol || l < 2 * t) return null;
  const m = (p: Vec2, q: Vec2): Vec2 => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
  // The centre-line joins the midpoints of the two short sides.
  return abLong ? { start: m(d, a), end: m(b, c), thickness: t } : { start: m(a, b), end: m(c, d), thickness: t };
}

// ---------------------------------------------------------------------------
// Line grouping and cleanup
// ---------------------------------------------------------------------------

interface LineFrame {
  dir: Vec2;
  normal: Vec2;
  angle: number;
}

function frameOf(e: Edge): LineFrame {
  const dir = canonicalDir(e.a, e.b);
  return { dir, normal: [-dir[1], dir[0]], angle: lineAngle(e.a, e.b) };
}

/**
 * Group edges that lie on the same infinite line (angle within the angle
 * tolerance, perpendicular offset within `tol`). Deterministic: sort by
 * angle then offset; chain neighbours.
 */
function collinearGroups(edges: Edge[], tol: number): { frame: LineFrame; offset: number; members: number[]; cluster: number }[] {
  const items = edges.map((e, i) => ({ i, f: frameOf(e) }));
  // Put near-180° angles next to 0°.
  const key = (a: number) => (a > 180 - WALL_RULES.angleTolDeg ? a - 180 : a);
  items.sort((x, y) => key(x.f.angle) - key(y.f.angle) || x.i - y.i);
  const angleClusters: (typeof items)[] = [];
  for (const it of items) {
    const last = angleClusters[angleClusters.length - 1];
    if (last && angleDiff(last[last.length - 1].f.angle, it.f.angle) <= WALL_RULES.angleTolDeg) last.push(it);
    else angleClusters.push([it]);
  }
  const out: { frame: LineFrame; offset: number; members: number[]; cluster: number }[] = [];
  angleClusters.forEach((cluster, clusterIndex) => {
    const f = cluster[0].f;
    const withOffset = cluster.map((it) => ({ i: it.i, c: dot(f.normal, mid(edges[it.i])) })).sort((x, y) => x.c - y.c || x.i - y.i);
    let group: { i: number; c: number }[] = [];
    const flush = () => {
      if (group.length) out.push({ frame: f, offset: group.reduce((s, g) => s + g.c, 0) / group.length, members: group.map((g) => g.i), cluster: clusterIndex });
      group = [];
    };
    for (const w of withOffset) {
      if (group.length && w.c - group[group.length - 1].c > tol) flush();
      group.push(w);
    }
    flush();
  });
  return out;
}

const mid = (e: Edge): Vec2 => [(e.a[0] + e.b[0]) / 2, (e.a[1] + e.b[1]) / 2];

/** Remove zero-length edges and duplicates; merge collinear overlapping/touching edges with the same stroke. */
export function cleanEdges(edges: Edge[], counts: WallCleanup): Edge[] {
  const tol = WALL_RULES.tol;
  const live = edges.filter((e) => {
    if (dist(e.a, e.b) < tol) {
      counts.zeroLength++;
      return false;
    }
    return true;
  });
  const out: Edge[] = [];
  for (const g of collinearGroups(live, tol)) {
    const { dir, normal } = g.frame;
    // Split by stroke width: only identical strokes merge.
    const byStroke = new Map<string, number[]>();
    for (const i of g.members) {
      const k = live[i].stroke === null ? "none" : live[i].stroke!.toFixed(4);
      byStroke.set(k, [...(byStroke.get(k) ?? []), i]);
    }
    for (const members of byStroke.values()) {
      const spans = members
        .map((i) => {
          const t0 = dot(dir, live[i].a);
          const t1 = dot(dir, live[i].b);
          return { lo: Math.min(t0, t1), hi: Math.max(t0, t1), e: live[i] };
        })
        .sort((x, y) => x.lo - y.lo || x.hi - y.hi);
      let cur: { lo: number; hi: number; sources: string[]; stroke: number | null } | null = null;
      const emit = () => {
        if (!cur) return;
        const base = mul(normal, g.offset);
        out.push({ a: add(base, mul(dir, cur.lo)), b: add(base, mul(dir, cur.hi)), stroke: cur.stroke, sources: cur.sources });
      };
      for (const s of spans) {
        if (cur && s.lo <= cur.hi + tol) {
          if (Math.abs(s.lo - cur.lo) <= tol && Math.abs(s.hi - cur.hi) <= tol) counts.duplicates++;
          else counts.merged++;
          cur.hi = Math.max(cur.hi, s.hi);
          cur.sources = [...cur.sources, ...s.e.sources];
        } else {
          emit();
          cur = { lo: s.lo, hi: s.hi, sources: [...s.e.sources], stroke: s.e.stroke };
        }
      }
      emit();
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Rule A: face pairs
// ---------------------------------------------------------------------------

function pairFaces(faces: Edge[]): { paired: DetectedWall[]; unpaired: number } {
  const R = WALL_RULES;
  const lines = collinearGroups(faces, R.tol).map((g) => {
    const spans = g.members
      .map((i) => {
        const t0 = dot(g.frame.dir, faces[i].a);
        const t1 = dot(g.frame.dir, faces[i].b);
        return { i, lo: Math.min(t0, t1), hi: Math.max(t0, t1) };
      })
      .sort((a, b) => a.lo - b.lo);
    return { ...g, spans };
  });
  // Lines of each angle cluster, in ascending offset (collinearGroups emits
  // them in that order), so the lines within reach of one can be found by
  // binary search instead of scanning the whole cluster.
  const byCluster = new Map<number, typeof lines>();
  for (const L of lines) {
    const list = byCluster.get(L.cluster);
    if (list) list.push(L);
    else byCluster.set(L.cluster, [L]);
  }
  const reach = R.maxThickness + R.tol;
  const firstAtOrAbove = (list: typeof lines, v: number) => {
    let lo = 0;
    let hi = list.length;
    while (lo < hi) {
      const m = (lo + hi) >> 1;
      if (list[m].offset < v) lo = m + 1;
      else hi = m;
    }
    return lo;
  };
  const used = new Set<number>();
  const paired: DetectedWall[] = [];
  const order = faces.map((e, i) => ({ i, l: dist(e.a, e.b) })).sort((a, b) => b.l - a.l || a.i - b.i);
  const lineOf = new Map<number, (typeof lines)[number]>();
  const spanOf = new Map<number, (typeof lines)[number]["spans"][number]>();
  for (const L of lines) {
    for (const s of L.spans) {
      lineOf.set(s.i, L);
      spanOf.set(s.i, s);
    }
  }

  for (const { i } of order) {
    if (used.has(i)) continue;
    const L = lineOf.get(i)!;
    const me = spanOf.get(i)!;
    const cluster = byCluster.get(L.cluster) ?? [];
    // A small margin on the search window; the exact test is the filter below.
    const near = cluster.slice(firstAtOrAbove(cluster, L.offset - reach - 1e-9), firstAtOrAbove(cluster, L.offset + reach + 1e-9) + 1);
    const opposite = near
      .filter((O) => O !== L && Math.abs(O.offset - L.offset) <= reach)
      .map((O) => ({ O, sep: Math.abs(O.offset - L.offset) }))
      .filter(({ sep }) => sep >= R.minThickness - R.tol && sep <= R.maxThickness + R.tol)
      .sort((a, b) => a.sep - b.sep || a.O.offset - b.O.offset);
    for (const { O, sep } of opposite) {
      const pieces = O.spans.filter((s) => !used.has(s.i) && s.lo >= me.lo - sep - R.tol && s.hi <= me.hi + sep + R.tol);
      if (!pieces.length) continue;
      const covered = pieces.reduce((s, p) => s + Math.min(p.hi, me.hi) - Math.max(p.lo, me.lo), 0);
      const shorter = Math.min(me.hi - me.lo, pieces.reduce((s, p) => s + (p.hi - p.lo), 0));
      if (covered < R.minFaceOverlap * shorter) continue;
      const lo = (me.lo + Math.min(...pieces.map((p) => p.lo))) / 2;
      const hi = (me.hi + Math.max(...pieces.map((p) => p.hi))) / 2;
      const offset = (L.offset + O.offset) / 2;
      const base = mul(L.frame.normal, offset);
      paired.push({
        start: add(base, mul(L.frame.dir, lo)),
        end: add(base, mul(L.frame.dir, hi)),
        thickness: sep,
        rule: "face-pair",
        sources: [...faces[i].sources, ...pieces.flatMap((p) => faces[p.i].sources)],
      });
      used.add(i);
      for (const p of pieces) used.add(p.i);
      break;
    }
  }
  return { paired, unpaired: faces.length - used.size };
}

// ---------------------------------------------------------------------------
// Junctions
// ---------------------------------------------------------------------------

/**
 * Move a wall end onto the centre-line of another wall when the end lies
 * inside that wall: the two centre-lines' intersection X is within the other
 * wall's length (± half its thickness), and the end is at most half the other
 * wall's thickness (+ tol) from X along its own wall. Closes L corners and
 * T-junctions of face-pair and rectangle walls; exact (stroke) corners don't move.
 */
export function snapJunctions(walls: DetectedWall[]): DetectedWall[] {
  const R = WALL_RULES;
  const out = walls.map((w) => ({ ...w }));
  const angles = walls.map((w) => lineAngle(w.start, w.end));
  const boxes = walls.map((w) => {
    const r = w.thickness / 2 + R.tol;
    return { x0: Math.min(w.start[0], w.end[0]) - r, x1: Math.max(w.start[0], w.end[0]) + r, z0: Math.min(w.start[1], w.end[1]) - r, z1: Math.max(w.start[1], w.end[1]) + r };
  });
  // Uniform grid over the boxes so each end only tests walls near it. The
  // candidates are visited in index order, exactly as a full scan would.
  const grid = boxGrid(boxes);
  for (let i = 0; i < out.length; i++) {
    for (const endKey of ["start", "end"] as const) {
      const w = out[i];
      const e = w[endKey];
      let best: { x: Vec2; d: number } | null = null;
      for (const j of grid.near(e)) {
        if (j === i) continue;
        const bx = boxes[j];
        if (e[0] < bx.x0 || e[0] > bx.x1 || e[1] < bx.z0 || e[1] > bx.z1) continue;
        const o = walls[j]; // compare against the original geometry: order-independent
        if (angleDiff(angles[i], angles[j]) < R.minJunctionAngleDeg) continue;
        const x = lineIntersection(w.start, w.end, o.start, o.end);
        if (!x) continue;
        const reach = o.thickness / 2 + R.tol;
        const d = dist(e, x);
        if (d > reach) continue;
        const od = sub(o.end, o.start);
        const ol = len(od);
        const t = dot(sub(x, o.start), od) / ol;
        if (t < -reach || t > ol + reach) continue;
        // Moving the end must not flip the wall.
        const other = endKey === "start" ? w.end : w.start;
        if (dot(sub(e, other), sub(x, other)) <= 0) continue;
        if (!best || d < best.d - 1e-12) best = { x, d };
      }
      if (best && best.d > 1e-9) out[i] = { ...out[i], [endKey]: best.x };
    }
  }
  return out;
}

/**
 * Buckets boxes into a uniform grid; `near(p)` returns, in ascending order,
 * the indices of every box whose cell range covers p's cell (a superset of
 * the boxes containing p). Falls back to all boxes for tiny inputs.
 */
function boxGrid(boxes: { x0: number; x1: number; z0: number; z1: number }[]): { near: (p: Vec2) => number[] } {
  const all = boxes.map((_, i) => i);
  if (boxes.length < 64) return { near: () => all };
  const x0 = Math.min(...boxes.map((b) => b.x0));
  const z0 = Math.min(...boxes.map((b) => b.z0));
  const x1 = Math.max(...boxes.map((b) => b.x1));
  const z1 = Math.max(...boxes.map((b) => b.z1));
  const n = Math.max(1, Math.min(256, Math.round(Math.sqrt(boxes.length))));
  const cw = Math.max((x1 - x0) / n, 1e-9);
  const ch = Math.max((z1 - z0) / n, 1e-9);
  const cx = (x: number) => Math.min(n - 1, Math.max(0, Math.floor((x - x0) / cw)));
  const cz = (z: number) => Math.min(n - 1, Math.max(0, Math.floor((z - z0) / ch)));
  const cells: number[][] = Array.from({ length: n * n }, () => []);
  boxes.forEach((b, i) => {
    for (let gz = cz(b.z0); gz <= cz(b.z1); gz++) for (let gx = cx(b.x0); gx <= cx(b.x1); gx++) cells[gz * n + gx].push(i);
  });
  // Points outside the grid can't be inside any box.
  return {
    near: ([x, z]) => (x < x0 || x > x1 || z < z0 || z > z1 ? [] : cells[cz(z) * n + cx(x)]),
  };
}

/** Deterministic order: by start (x, then z), then end. */
export function wallOrder(a: DetectedWall, b: DetectedWall): number {
  const k = (v: number) => Math.round(v * 1e6);
  return k(a.start[0]) - k(b.start[0]) || k(a.start[1]) - k(b.start[1]) || k(a.end[0]) - k(b.end[0]) || k(a.end[1]) - k(b.end[1]);
}

export function normaliseWall(w: DetectedWall): DetectedWall {
  const swap = w.start[0] > w.end[0] + 1e-9 || (Math.abs(w.start[0] - w.end[0]) <= 1e-9 && w.start[1] > w.end[1]);
  return swap ? { ...w, start: w.end, end: w.start } : w;
}
