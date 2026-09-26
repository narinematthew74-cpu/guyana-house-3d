/**
 * Deterministic door and window detection (plan metres). Only symbols
 * marked as doors / windows are considered, and only these patterns:
 *
 *  Door   a circular swing arc of 90° (±5°), radius 0.5–1.5 m, whose centre
 *         (the hinge) and one end (the closed leaf position) lie on a wall,
 *         along it, while the other end (the open leaf) is off the wall.
 *         Width = the radius; the swing side comes from the open end.
 *  Window the parts of a window symbol that touch each other (one cluster)
 *         all lie inside one wall's thickness band and run along it.
 *         Width = their extent along the wall.
 *
 * "Opening in a wall": when a door or window sits in a gap between two
 * collinear wall pieces of the same thickness, the pieces are joined into one
 * wall and the gap becomes the opening. Gaps with no door/window symbol are
 * left as they are (they may be passages).
 */
import type { Vec2 } from "../houseModel";
import { type NormalizedPlan, type PlanPath, pathEdges } from "./normalizedPlan";
import { type DetectedWall, WALL_RULES, normaliseWall } from "./walls";
import { add, angleDiff, dist, dot, lineAngle, mul, sub, unit } from "./planMath";

export const OPENING_RULES = {
  doorSweepDeg: 90,
  doorSweepTolDeg: 5,
  minDoorWidth: 0.5,
  maxDoorWidth: 1.5,
  minWindowWidth: 0.3,
  /** A symbol must run along its wall to within this angle (degrees). */
  alongWallTolDeg: 2,
  /** Shortest wall gap treated as an opening (m). */
  minGap: 0.2,
  /** A bridged door's arc radius may differ from the gap by this much before it's flagged (m). */
  doorGapTol: 0.05,
} as const;

export interface DetectedOpening {
  type: "door" | "window";
  /** Index into the returned walls. */
  wall: number;
  /** Opening ends on the wall centre-line; for a door `a` is the hinge side. */
  a: Vec2;
  b: Vec2;
  /** Door only: a point on the side the door swings to. */
  swingToward?: Vec2;
  rule: "door-arc" | "window-in-wall";
  /** True when the opening joined two wall pieces across a gap. */
  bridged: boolean;
  sources: string[];
}

export interface OpeningDetection {
  walls: DetectedWall[];
  openings: DetectedOpening[];
  warnings: string[];
  /** Door/window symbols in the file that matched no rule. */
  unrecognised: { door: number; window: number };
}

type Host = { kind: "wall"; i: number } | { kind: "bridge"; left: number; right: number; gapLo: number; gapHi: number; dir: Vec2 };

export function detectOpenings(metric: NormalizedPlan, detectedWalls: DetectedWall[]): OpeningDetection {
  const R = OPENING_RULES;
  const tol = WALL_RULES.tol;
  const walls: (DetectedWall | null)[] = detectedWalls.map((w) => ({ ...w }));
  const openings: DetectedOpening[] = [];
  const warnings: string[] = [];
  const unrecognised = { door: 0, window: 0 };

  const frame = (w: DetectedWall) => {
    const d = unit(sub(w.end, w.start));
    const n: Vec2 = [-d[1], d[0]];
    return { d, n, c: dot(n, w.start), lo: dot(d, w.start), hi: dot(d, w.end), band: w.thickness / 2 + tol };
  };

  /** Where a span a→b (with all `pts`) sits: inside one wall, or across the gap between two. */
  const hostFor = (a: Vec2, b: Vec2, pts: Vec2[], partial = false): Host | null => {
    const ang = lineAngle(a, b);
    // Walls this span runs along, with every symbol point inside their thickness band.
    const cands = walls
      .map((w, i) => ({ w, i }))
      .filter((x): x is { w: DetectedWall; i: number } => {
        if (!x.w || angleDiff(ang, lineAngle(x.w.start, x.w.end)) > R.alongWallTolDeg) return false;
        const f = frame(x.w);
        return pts.every((p) => Math.abs(dot(f.n, p) - f.c) <= f.band);
      });
    if (!cands.length) return null;
    const dir = frame(cands[0].w).d;
    const onLine = cands.map(({ w, i }) => {
      const u0 = dot(dir, w.start);
      const u1 = dot(dir, w.end);
      return { i, lo: Math.min(u0, u1), hi: Math.max(u0, u1), t: w.thickness };
    });
    const us = [a, b, ...pts].map((p) => dot(dir, p));
    const sLo = Math.min(...us);
    const sHi = Math.max(...us);
    const inside = onLine.find((w) => sLo >= w.lo - tol && sHi <= w.hi + tol);
    if (inside) return { kind: "wall", i: inside.i };
    const midU = (dot(dir, a) + dot(dir, b)) / 2;
    const left = onLine.filter((w) => w.hi <= midU + tol).sort((x, y) => y.hi - x.hi || x.i - y.i)[0];
    const right = onLine.filter((w) => w.lo >= midU - tol).sort((x, y) => x.lo - y.lo || x.i - y.i)[0];
    if (!left || !right || left === right || Math.abs(left.t - right.t) > tol) return null;
    const gapLo = left.hi;
    const gapHi = right.lo;
    if (gapHi - gapLo < R.minGap) return null;
    if (sLo < left.lo - tol || sHi > right.hi + tol) return null;
    // A window must cover the whole gap; a door leaf may be hinged at one jamb and cover part of it (double doors).
    const covers = sLo <= gapLo + tol && sHi >= gapHi - tol;
    const fromJamb = partial && ((Math.abs(sLo - gapLo) <= tol && sHi <= gapHi + tol) || (Math.abs(sHi - gapHi) <= tol && sLo >= gapLo - tol));
    if (!covers && !fromJamb) return null;
    return { kind: "bridge", left: left.i, right: right.i, gapLo, gapHi, dir };
  };

  const pointOn = (w: DetectedWall, p: Vec2): Vec2 => {
    const f = frame(w);
    return add(w.start, mul(f.d, dot(f.d, p) - f.lo));
  };

  /** Join two collinear pieces into one wall; returns the kept index and the gap ends on it. */
  const bridge = (h: Extract<Host, { kind: "bridge" }>): { i: number; g0: Vec2; g1: Vec2 } => {
    const L = walls[h.left]!;
    const Rw = walls[h.right]!;
    const pts = [L.start, L.end, Rw.start, Rw.end].sort((p, q) => dot(h.dir, p) - dot(h.dir, q));
    walls[h.left] = normaliseWall({ start: pts[0], end: pts[3], thickness: L.thickness, rule: L.rule, sources: [...L.sources, ...Rw.sources] });
    walls[h.right] = null;
    for (const o of openings) if (o.wall === h.right) o.wall = h.left;
    const base = sub(pts[0], mul(h.dir, dot(h.dir, pts[0])));
    const at = (u: number) => add(base, mul(h.dir, u));
    return { i: h.left, g0: at(h.gapLo), g1: at(h.gapHi) };
  };

  // --- Doors -----------------------------------------------------------------
  const doorSymbols = new Set<string>();
  for (const p of metric.paths) if (p.role === "door") doorSymbols.add(p.symbol);
  const matchedDoorSymbols = new Set<string>();
  const doorArcs = metric.arcs.filter((a) => a.role === "door").sort((x, y) => x.center[0] - y.center[0] || x.center[1] - y.center[1] || x.id.localeCompare(y.id));
  for (const arc of doorArcs) {
    doorSymbols.add(arc.symbol);
    if (Math.abs(arc.sweepDeg - R.doorSweepDeg) > R.doorSweepTolDeg) {
      warnings.push(`Door arc ${arc.source} sweeps ${arc.sweepDeg.toFixed(0)}°, not 90°; not recognised.`);
      continue;
    }
    if (arc.radius < R.minDoorWidth - tol || arc.radius > R.maxDoorWidth + tol) {
      warnings.push(`Door arc ${arc.source} has a ${arc.radius.toFixed(2)} m radius (outside ${R.minDoorWidth}–${R.maxDoorWidth} m); not recognised.`);
      continue;
    }
    const H = arc.center;
    const tries = [
      { C: arc.start, O: arc.end },
      { C: arc.end, O: arc.start },
    ]
      .map(({ C, O }) => ({ C, O, host: hostFor(H, C, [H, C], true) }))
      .filter((t) => t.host && !onBand(walls, t.host, t.O));
    if (tries.length !== 1) {
      warnings.push(`Door arc ${arc.source} is not hinged on a wall (or it's ambiguous which end is closed); not recognised.`);
      continue;
    }
    const { C, O, host } = tries[0];
    let wallIndex: number;
    let a: Vec2;
    let b: Vec2;
    let bridged = false;
    if (host!.kind === "bridge" && Math.abs(host!.gapHi - host!.gapLo - arc.radius) <= R.doorGapTol) {
      const g = bridge(host!);
      wallIndex = g.i;
      bridged = true;
      // Hinge side first.
      [a, b] = dist(g.g0, H) <= dist(g.g1, H) ? [g.g0, g.g1] : [g.g1, g.g0];
    } else {
      if (host!.kind === "bridge") {
        // Leaf narrower than the gap (e.g. one leaf of a double door): place it by its hinge.
        wallIndex = bridge(host!).i;
        bridged = true;
      } else wallIndex = host!.i;
      a = pointOn(walls[wallIndex]!, H);
      b = pointOn(walls[wallIndex]!, C);
    }
    openings.push({ type: "door", wall: wallIndex, a, b, swingToward: O, rule: "door-arc", bridged, sources: [arc.id] });
    matchedDoorSymbols.add(arc.symbol);
  }
  unrecognised.door = [...doorSymbols].filter((s) => !matchedDoorSymbols.has(s)).length;

  // --- Windows ---------------------------------------------------------------
  const windowPaths = metric.paths.filter((p) => p.role === "window");
  const bySymbol = new Map<string, PlanPath[]>();
  for (const p of windowPaths) bySymbol.set(p.symbol, [...(bySymbol.get(p.symbol) ?? []), p]);
  for (const [, parts] of [...bySymbol.entries()].sort(([x], [y]) => x.localeCompare(y))) {
    for (const cluster of touchingClusters(parts)) {
      const pts = cluster.flatMap((p) => p.points);
      const edges = cluster.flatMap(pathEdges);
      const longest = edges.reduce((m, e) => (dist(e[0], e[1]) > dist(m[0], m[1]) ? e : m), edges[0]);
      if (!longest || dist(longest[0], longest[1]) < R.minWindowWidth) {
        unrecognised.window++;
        continue;
      }
      const d = unit(sub(longest[1], longest[0]));
      const us = pts.map((p) => dot(d, sub(p, longest[0])));
      const a0 = add(longest[0], mul(d, Math.min(...us)));
      const b0 = add(longest[0], mul(d, Math.max(...us)));
      const host = hostFor(a0, b0, pts);
      if (!host) {
        unrecognised.window++;
        warnings.push(`A window symbol near (${a0.map((v) => v.toFixed(2)).join(", ")}) does not lie within one wall; not recognised.`);
        continue;
      }
      let wallIndex: number;
      let a: Vec2;
      let b: Vec2;
      if (host.kind === "bridge") {
        const g = bridge(host);
        wallIndex = g.i;
        [a, b] = [g.g0, g.g1];
      } else {
        wallIndex = host.i;
        a = pointOn(walls[wallIndex]!, a0);
        b = pointOn(walls[wallIndex]!, b0);
      }
      openings.push({ type: "window", wall: wallIndex, a, b, rule: "window-in-wall", bridged: host.kind === "bridge", sources: cluster.map((p) => p.id) });
    }
  }
  if (unrecognised.door) warnings.push(`${unrecognised.door} door symbol(s) matched no door rule and were not imported.`);
  if (unrecognised.window) warnings.push(`${unrecognised.window} window symbol(s) matched no window rule and were not imported.`);

  // Compact the wall list (bridged pieces removed).
  const index = new Map<number, number>();
  const kept: DetectedWall[] = [];
  walls.forEach((w, i) => {
    if (w) {
      index.set(i, kept.length);
      kept.push(w);
    }
  });
  return { walls: kept, openings: openings.map((o) => ({ ...o, wall: index.get(o.wall)! })), warnings, unrecognised };
}

function onBand(walls: (DetectedWall | null)[], host: Host, p: Vec2): boolean {
  const w = walls[host.kind === "wall" ? host.i : host.left]!;
  const d = unit(sub(w.end, w.start));
  const n: Vec2 = [-d[1], d[0]];
  return Math.abs(dot(n, sub(p, w.start))) <= w.thickness / 2 + WALL_RULES.tol;
}

/** Group parts whose bounding boxes touch or overlap (1 cm), deterministically. */
function touchingClusters(parts: PlanPath[]): PlanPath[][] {
  const box = parts.map((p) => {
    const xs = p.points.map((q) => q[0]);
    const zs = p.points.map((q) => q[1]);
    return { x0: Math.min(...xs) - 0.01, x1: Math.max(...xs) + 0.01, z0: Math.min(...zs) - 0.01, z1: Math.max(...zs) + 0.01 };
  });
  const parent = parts.map((_, i) => i);
  const find = (i: number): number => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  for (let i = 0; i < parts.length; i++) {
    for (let j = i + 1; j < parts.length; j++) {
      const a = box[i];
      const b = box[j];
      if (a.x0 <= b.x1 && b.x0 <= a.x1 && a.z0 <= b.z1 && b.z0 <= a.z1) parent[find(j)] = find(i);
    }
  }
  const groups = new Map<number, PlanPath[]>();
  parts.forEach((p, i) => groups.set(find(i), [...(groups.get(find(i)) ?? []), p]));
  return [...groups.values()];
}
