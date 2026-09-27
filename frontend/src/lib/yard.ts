/**
 * Yard geometry derived from the SiteModel: fences, gates, the street drain
 * and its culvert bridges. Pure functions, no three.js.
 *
 * Fences follow what is built in Guyana:
 *  - chain-link: 48 mm galvanized pipe posts ~2.5 m apart, top rail, mesh
 *  - chain-link-concrete: precast concrete posts (~125 mm, heavier straining
 *    posts with raking struts at ends and corners) ~2.7 m apart on a low
 *    concrete kerb, mesh tied to three galvanized line wires
 *  - block-wall: 6" block wall, plastered (~170 mm), pillars every ~3 m, caps
 *  - block-grill: ~0.75 m block wall with steel bar "grill" panels above
 *  - steel-grill: square posts with vertical bars and rails
 *  - zinc-sheet: corrugated zinc on timber posts and rails
 *  - wood-paling: timber palings on posts and two rails
 */
import type { Vec2 } from "./houseModel";
import type { Vec3 } from "./geometry";
import type { FenceRun, FrontDrain, Gate, SiteModel } from "./projectModel";

export type YardMaterial =
  | "galv" // galvanized steel pipe / rails
  | "steel" // painted steel (colour from the run or gate)
  | "plaster" // plastered, painted block (colour)
  | "cap" // concrete pillar caps / coping
  | "timber" // weathered timber posts, rails, palings
  | "concrete" // drain walls, bridges
  | "sheet"; // solid painted steel sheet (colour)

export interface YardBox {
  material: YardMaterial;
  /** Paint colour for coloured materials. */
  color?: string;
  center: Vec3;
  /** [along, height, across] */
  size: Vec3;
  rotationY: number;
  /** Tilt about the box's own across axis (raking struts); 0 when absent. */
  tilt?: number;
  /** Small repeated parts (bars, posts, palings) are drawn instanced. */
  instanced: boolean;
}

/** A vertical sheet along a fence line: chain-link mesh or zinc sheets. */
export interface YardPanel {
  material: "chain-mesh" | "zinc";
  start: Vec2;
  end: Vec2;
  bottom: number;
  top: number;
  /** Offset from the fence line along its normal (m). */
  offset: number;
}

export interface YardGeometry {
  boxes: YardBox[];
  panels: YardPanel[];
}

// Dimensions (m).
const CHAIN = { post: 0.048, spacing: 2.5, rail: 0.032 };
/** Chain-link on precast concrete posts (m). */
export const CONCRETE_CHAIN = {
  post: 0.125,
  /** Straining posts at ends, corners and gates. */
  endPost: 0.15,
  spacing: 2.7,
  /** Post tops stand this far above the mesh. */
  postAbove: 0.12,
  kerbWidth: 0.15,
  kerbHeight: 0.15,
  wire: 0.005,
  strut: 0.1,
  /** Struts meet the post at this fraction of the height and land this far along the fence. */
  strutAt: 0.62,
  strutReach: 1.1,
};
/** Concrete boundary marks ("paals") at the lot corners (m). */
export const LOT_MARKER = { size: 0.1, above: 0.12 };
const BLOCK = { thickness: 0.17, pillar: 0.3, spacing: 3.0, capOver: 0.03, capH: 0.05, lowWall: 0.75 };
const GRILL = { bar: 0.016, barSpacing: 0.12, rail: 0.04, post: 0.06, spacing: 2.4 };
const TIMBER = { post: 0.1, spacing: 2.4, railH: 0.1, railT: 0.05, pale: 0.1, paleT: 0.02, paleGap: 0.03 };
const GATE = { frame: 0.05, pillar: 0.4, steelPost: 0.1, bottomGap: 0.08 };

function yaw(dx: number, dz: number): number {
  return Math.atan2(-dz, dx);
}

interface Segment {
  a: Vec2;
  dir: Vec2;
  normal: Vec2;
  length: number;
  /** Distance along the whole polyline at the segment start. */
  startOffset: number;
  rotationY: number;
}

export function segments(points: Vec2[]): Segment[] {
  const out: Segment[] = [];
  let acc = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    const [x0, z0] = points[i];
    const [x1, z1] = points[i + 1];
    const length = Math.hypot(x1 - x0, z1 - z0);
    if (length < 1e-6) continue;
    const dir: Vec2 = [(x1 - x0) / length, (z1 - z0) / length];
    out.push({ a: [x0, z0], dir, normal: [-dir[1], dir[0]], length, startOffset: acc, rotationY: yaw(dir[0], dir[1]) });
    acc += length;
  }
  return out;
}

function at(s: Segment, u: number, n = 0): Vec2 {
  return [s.a[0] + s.dir[0] * u + s.normal[0] * n, s.a[1] + s.dir[1] * u + s.normal[1] * n];
}

/** Solid intervals of a segment once gate openings are cut out. */
export function solidIntervals(s: Segment, gates: Gate[]): [number, number][] {
  const cuts = gates
    .map((g) => [g.offset - g.width / 2 - s.startOffset, g.offset + g.width / 2 - s.startOffset] as [number, number])
    .filter(([a, b]) => b > 0 && a < s.length)
    .sort((p, q) => p[0] - q[0]);
  const out: [number, number][] = [];
  let cursor = 0;
  for (const [a, b] of cuts) {
    if (a > cursor + 1e-3) out.push([cursor, Math.min(a, s.length)]);
    cursor = Math.max(cursor, b);
  }
  if (cursor < s.length - 1e-3) out.push([cursor, s.length]);
  return out;
}

/** Evenly spaced positions from u0 to u1 with at most `spacing` between. */
export function spacedPositions(u0: number, u1: number, spacing: number): number[] {
  const n = Math.max(1, Math.ceil((u1 - u0) / spacing - 1e-9));
  return Array.from({ length: n + 1 }, (_, i) => u0 + ((u1 - u0) * i) / n);
}

export function buildFence(run: FenceRun, gates: Gate[], groundY: number): YardGeometry {
  const boxes: YardBox[] = [];
  const panels: YardPanel[] = [];
  const h = run.height;
  const g0 = groundY;
  const myGates = gates.filter((g) => g.fenceId === run.id);

  const box = (
    s: Segment,
    material: YardMaterial,
    u: number,
    y: number,
    size: Vec3,
    instanced: boolean,
    color = run.color,
    n = 0,
  ) => {
    const [x, z] = at(s, u, n);
    boxes.push({ material, color, center: [x, g0 + y, z], size, rotationY: s.rotationY, instanced });
  };

  for (const s of segments(run.points)) {
    for (const [u0, u1] of solidIntervals(s, myGates)) {
      const len = u1 - u0;
      const mid = (u0 + u1) / 2;
      switch (run.style) {
        case "chain-link": {
          for (const u of spacedPositions(u0, u1, CHAIN.spacing)) {
            box(s, "galv", u, (h + 0.05) / 2, [CHAIN.post, h + 0.05, CHAIN.post], true);
          }
          box(s, "galv", mid, h - CHAIN.rail / 2, [len, CHAIN.rail, CHAIN.rail], true);
          panels.push({ material: "chain-mesh", start: at(s, u0), end: at(s, u1), bottom: g0 + 0.05, top: g0 + h - 0.02, offset: 0.03 });
          break;
        }
        case "chain-link-concrete": {
          const C = CONCRETE_CHAIN;
          // Gate edges get their straining post just beside the opening;
          // corners and the ends of the run have it centred on the point.
          const atGate0 = u0 > 1e-6;
          const atGate1 = u1 < s.length - 1e-6;
          // Kerb, slightly sunk into the ground; closes the corner at joints.
          const k0 = u0 - (atGate0 ? 0 : C.kerbWidth / 2);
          const k1 = u1 + (atGate1 ? 0 : C.kerbWidth / 2);
          box(s, "concrete", (k0 + k1) / 2, (C.kerbHeight - 0.03) / 2, [k1 - k0, C.kerbHeight + 0.03, C.kerbWidth], false);
          const posts = spacedPositions(u0, u1, C.spacing);
          const postH = h + C.postAbove;
          posts.forEach((u, i) => {
            const end = i === 0 || i === posts.length - 1;
            const w = end ? C.endPost : C.post;
            const uu = i === 0 && atGate0 ? u + w / 2 : i === posts.length - 1 && atGate1 ? u - w / 2 : u;
            box(s, "concrete", uu, postH / 2, [w, postH, w], true);
            if (end && len > C.strutReach + 0.5) {
              // Raking strut from the straining post down to the kerb.
              const dir = i === 0 ? 1 : -1;
              const rise = h * C.strutAt - C.kerbHeight;
              const run = C.strutReach;
              const L = Math.hypot(rise, run);
              const tilt = Math.atan2(rise, run) * -dir;
              const cu = uu + dir * (w / 2 + run / 2);
              const [x, z] = at(s, cu);
              boxes.push({
                material: "concrete",
                center: [x, g0 + C.kerbHeight + rise / 2, z],
                size: [L, C.strut, C.strut * 0.8],
                rotationY: s.rotationY,
                tilt,
                instanced: true,
              });
            }
          });
          const meshBottom = C.kerbHeight + 0.02;
          // Line wires: bottom, middle and top.
          for (const y of [meshBottom + 0.03, (meshBottom + h) / 2, h - 0.02]) {
            box(s, "galv", mid, y, [len, C.wire, C.wire], true, undefined, C.post / 2 + 0.012);
          }
          panels.push({ material: "chain-mesh", start: at(s, u0), end: at(s, u1), bottom: g0 + meshBottom, top: g0 + h, offset: C.post / 2 + 0.01 });
          break;
        }
        case "block-wall":
        case "block-grill": {
          const wallH = run.style === "block-wall" ? h : BLOCK.lowWall;
          box(s, "plaster", mid, wallH / 2, [len, wallH, BLOCK.thickness], false);
          box(s, "cap", mid, wallH + 0.02, [len, 0.04, BLOCK.thickness + 0.04], false, "#d9d5cc");
          const pillars = spacedPositions(u0, u1, BLOCK.spacing);
          for (const u of pillars) {
            box(s, "plaster", u, (h + 0.1) / 2, [BLOCK.pillar, h + 0.1, BLOCK.pillar], false);
            box(s, "cap", u, h + 0.1 + BLOCK.capH / 2, [BLOCK.pillar + 2 * BLOCK.capOver, BLOCK.capH, BLOCK.pillar + 2 * BLOCK.capOver], false, "#d9d5cc");
          }
          if (run.style === "block-grill") {
            const steel = run.accentColor ?? "#1f2326";
            for (let i = 0; i + 1 < pillars.length; i++) {
              grillPanel(s, pillars[i] + BLOCK.pillar / 2, pillars[i + 1] - BLOCK.pillar / 2, wallH + 0.04, h - 0.02, box, steel);
            }
          }
          break;
        }
        case "steel-grill": {
          const posts = spacedPositions(u0, u1, GRILL.spacing);
          for (const u of posts) box(s, "steel", u, (h + 0.05) / 2, [GRILL.post, h + 0.05, GRILL.post], true);
          for (let i = 0; i + 1 < posts.length; i++) {
            grillPanel(s, posts[i] + GRILL.post / 2, posts[i + 1] - GRILL.post / 2, 0.05, h - 0.02, box, run.color);
          }
          break;
        }
        case "zinc-sheet": {
          for (const u of spacedPositions(u0, u1, TIMBER.spacing)) {
            box(s, "timber", u, (h + 0.05) / 2, [TIMBER.post, h + 0.05, TIMBER.post], true, "#6e5a44");
          }
          for (const y of [0.3, h - 0.25]) box(s, "timber", mid, y, [len, TIMBER.railH, TIMBER.railT], true, "#6e5a44", 0.075);
          panels.push({ material: "zinc", start: at(s, u0), end: at(s, u1), bottom: g0 + 0.02, top: g0 + h, offset: 0.11 });
          break;
        }
        case "wood-paling": {
          for (const u of spacedPositions(u0, u1, TIMBER.spacing)) {
            box(s, "timber", u, (h + 0.05) / 2, [TIMBER.post, h + 0.05, TIMBER.post], true, "#6e5a44");
          }
          for (const y of [0.3, h - 0.3]) box(s, "timber", mid, y, [len, TIMBER.railH, TIMBER.railT], true, "#6e5a44", 0.075);
          const pitch = TIMBER.pale + TIMBER.paleGap;
          for (let u = u0 + TIMBER.pale / 2; u < u1 - TIMBER.pale / 2 + 1e-6; u += pitch) {
            box(s, "timber", u, (h - 0.05) / 2 + 0.05, [TIMBER.pale, h - 0.05, TIMBER.paleT], true, "#8a7760", 0.11);
          }
          break;
        }
      }
    }
  }

  for (const gate of myGates) boxes.push(...buildGate(gate, run, groundY));
  return { boxes, panels };
}

type BoxFn = (
  s: Segment,
  material: YardMaterial,
  u: number,
  y: number,
  size: Vec3,
  instanced: boolean,
  color?: string,
  n?: number,
) => void;

/** Vertical bars between two rails, from `bottom` to `top` (heights above ground). */
function grillPanel(s: Segment, u0: number, u1: number, bottom: number, top: number, box: BoxFn, color: string) {
  if (u1 - u0 < 0.1) return;
  const mid = (u0 + u1) / 2;
  box(s, "steel", mid, bottom + GRILL.rail / 2, [u1 - u0, GRILL.rail, 0.02], true, color);
  box(s, "steel", mid, top - GRILL.rail / 2, [u1 - u0, GRILL.rail, 0.02], true, color);
  const barH = top - bottom - 2 * GRILL.rail;
  for (const u of spacedPositions(u0 + GRILL.barSpacing / 2, u1 - GRILL.barSpacing / 2, GRILL.barSpacing)) {
    box(s, "steel", u, bottom + GRILL.rail + barH / 2, [GRILL.bar, barH, GRILL.bar], true, color);
  }
}

/** Pillars either side of the opening plus the gate leaves (closed). */
export function buildGate(gate: Gate, run: FenceRun, groundY: number): YardBox[] {
  const segs = segments(run.points);
  const s = segs.find((x) => gate.offset >= x.startOffset && gate.offset <= x.startOffset + x.length) ?? segs[0];
  const u = gate.offset - s.startOffset;
  const a = u - gate.width / 2;
  const b = u + gate.width / 2;
  const out: YardBox[] = [];
  const h = Math.max(run.height, gate.style === "grill-single" ? run.height : 1.8);
  const masonry = run.style === "block-wall" || run.style === "block-grill";
  const push = (material: YardMaterial, uu: number, y: number, size: Vec3, instanced: boolean, color?: string, n = 0) => {
    const [x, z] = at(s, uu, n);
    out.push({ material, color, center: [x, groundY + y, z], size, rotationY: s.rotationY, instanced });
  };

  // Gate pillars / posts (a concrete-post fence already has straining posts there).
  for (const [uu, side] of run.style === "chain-link-concrete" ? [] : [
    [a, -1],
    [b, 1],
  ] as const) {
    if (masonry) {
      const p = gate.style === "grill-single" ? BLOCK.pillar : GATE.pillar;
      push("plaster", uu + (side * p) / 2, (h + 0.2) / 2, [p, h + 0.2, p], false, run.color);
      push("cap", uu + (side * p) / 2, h + 0.2 + BLOCK.capH / 2, [p + 0.06, BLOCK.capH, p + 0.06], false, "#d9d5cc");
    } else {
      push(run.style === "chain-link" ? "galv" : run.style === "steel-grill" ? "steel" : "timber", uu + (side * GATE.steelPost) / 2, (h + 0.1) / 2, [GATE.steelPost, h + 0.1, GATE.steelPost], true, run.style === "steel-grill" ? run.color : run.style === "chain-link" ? undefined : "#6e5a44");
    }
  }
  if (gate.style === "opening") return out;

  const leaves: [number, number][] =
    gate.style === "grill-double" || gate.style === "solid-double"
      ? [
          [a + 0.01, u - 0.01],
          [u + 0.01, b - 0.01],
        ]
      : [[a + 0.01, b - 0.01]];
  const bottom = GATE.bottomGap;
  const top = h - 0.02;
  const f = GATE.frame;
  for (const [l0, l1] of leaves) {
    const w = l1 - l0;
    const mid = (l0 + l1) / 2;
    push("steel", mid, bottom + f / 2, [w, f, f], true, gate.color);
    push("steel", mid, top - f / 2, [w, f, f], true, gate.color);
    push("steel", l0 + f / 2, (bottom + top) / 2, [f, top - bottom, f], true, gate.color);
    push("steel", l1 - f / 2, (bottom + top) / 2, [f, top - bottom, f], true, gate.color);
    if (gate.style === "solid-double") {
      push("sheet", mid, (bottom + top) / 2, [w - 2 * f, top - bottom - 2 * f, 0.015], false, gate.color);
    } else {
      // Mid rail and bars.
      push("steel", mid, (bottom + top) / 2, [w - 2 * f, 0.03, 0.03], true, gate.color);
      const barH = top - bottom - 2 * f;
      for (const x of spacedPositions(l0 + f + GRILL.barSpacing / 2, l1 - f - GRILL.barSpacing / 2, GRILL.barSpacing)) {
        push("steel", x, bottom + f + barH / 2, [GRILL.bar, barH, GRILL.bar], true, gate.color);
      }
    }
  }
  if (gate.style === "grill-sliding") {
    // Ground track for the sliding leaf.
    push("steel", u, 0.015, [gate.width + 1.2, 0.03, 0.05], true, "#6d7175");
  }
  return out;
}

export interface DrainGeometry {
  boxes: YardBox[];
  /** Water surface: centre, size [along, across], yaw. */
  water: { center: Vec3; size: [number, number]; rotationY: number };
  /** Opening to cut out of the ground plane (plan polygon). */
  hole: Vec2[];
  /** Earth trench surfaces (sloped sides + bed) as triangles, UVs = (x, −z). */
  trench: { positions: number[]; uvs: number[] } | null;
}

export function buildDrain(drain: FrontDrain, groundY: number): DrainGeometry {
  const [s] = segments(drain.line);
  const L = s.length;
  const mid = L / 2;
  const boxes: YardBox[] = [];
  const push = (u: number, y: number, n: number, size: Vec3) => {
    const [x, z] = at(s, u, n);
    boxes.push({ material: "concrete", center: [x, y, z], size, rotationY: s.rotationY, instanced: false });
  };
  const wall = 0.1;
  let outer: number;
  let waterWidth: number;
  let waterY: number;
  let trench: DrainGeometry["trench"] = null;

  if (drain.kind === "concrete") {
    // Square drain: two walls standing 50 mm proud of the ground and a bed slab.
    outer = drain.width / 2 + wall;
    for (const side of [-1, 1]) {
      push(mid, groundY - drain.depth / 2 + 0.025, side * (drain.width / 2 + wall / 2), [L, drain.depth + 0.05, wall]);
    }
    push(mid, groundY - drain.depth - 0.05, 0, [L, 0.1, drain.width + 2 * wall]);
    waterWidth = drain.width;
    waterY = groundY - drain.depth + 0.25;
  } else {
    // Earth trench: sloped grassy sides down to a narrow muddy bed.
    const top = drain.width / 2;
    const bed = Math.max(0.2, drain.width / 2 - drain.depth * 0.8);
    outer = top;
    const positions: number[] = [];
    const uvs: number[] = [];
    const quad = (p: Vec3[]) => {
      for (const i of [0, 1, 2, 0, 2, 3]) {
        positions.push(...p[i]);
        uvs.push(p[i][0], -p[i][2]);
      }
    };
    const P = (u: number, n: number, y: number): Vec3 => {
      const [x, z] = at(s, u, n);
      return [x, y, z];
    };
    const yb = groundY - drain.depth;
    // Winding chosen so the faces point up / into the trench.
    quad([P(0, -top, groundY), P(0, -bed, yb), P(L, -bed, yb), P(L, -top, groundY)]);
    quad([P(0, bed, yb), P(0, top, groundY), P(L, top, groundY), P(L, bed, yb)]);
    quad([P(0, -bed, yb), P(0, bed, yb), P(L, bed, yb), P(L, -bed, yb)]);
    trench = { positions, uvs };
    waterWidth = bed * 2 + 0.2;
    waterY = yb + 0.12;
  }

  // Culvert bridges: slabs spanning the drain, landing 0.3 m each side.
  for (const b of drain.bridges) {
    const [x, z] = at(s, b.offset, 0);
    boxes.push({
      material: "concrete",
      center: [x, groundY + 0.06 - 0.075, z],
      size: [b.width, 0.15, 2 * outer + 0.6],
      rotationY: s.rotationY,
      instanced: false,
    });
  }

  const [wx, wz] = at(s, mid, 0);
  const hole = [at(s, 0, -outer), at(s, L, -outer), at(s, L, outer), at(s, 0, outer)];
  return {
    boxes,
    water: { center: [wx, waterY, wz], size: [L, waterWidth], rotationY: s.rotationY },
    hole,
    trench,
  };
}

/**
 * Concrete boundary marks at the lot corners, standing a little proud of the
 * ground (drawn when no fence marks the lot line).
 */
export function lotMarkers(lot: Vec2[], groundY: number): YardBox[] {
  const { size, above } = LOT_MARKER;
  const buried = 0.1;
  return lot.map(([x, z], i) => {
    const prev = lot[(i + lot.length - 1) % lot.length];
    const next = lot[(i + 1) % lot.length];
    // Square to the lot edge leaving this corner.
    const dir = Math.hypot(next[0] - x, next[1] - z) > 1e-6 ? next : prev;
    return {
      material: "concrete" as const,
      center: [x, groundY + (above - buried) / 2, z] as Vec3,
      size: [size, above + buried, size] as Vec3,
      rotationY: yaw(dir[0] - x, dir[1] - z),
      instanced: true,
    };
  });
}

/**
 * Everything yard-related for a site, ready to render. With `showFences`
 * off, fences and gates are left out (a view setting; the SiteModel keeps
 * them) and the lot corners get boundary marks instead.
 */
export function buildYard(site: SiteModel, { showFences = true }: { showFences?: boolean } = {}): YardGeometry & { drain: DrainGeometry | null } {
  const boxes: YardBox[] = [];
  const panels: YardPanel[] = [];
  const fences = showFences ? (site.fences ?? []) : [];
  for (const run of fences) {
    const g = buildFence(run, site.gates ?? [], site.groundLevel);
    boxes.push(...g.boxes);
    panels.push(...g.panels);
  }
  if (!fences.length) boxes.push(...lotMarkers(site.lot.polygon, site.groundLevel));
  return { boxes, panels, drain: site.drain ? buildDrain(site.drain, site.groundLevel) : null };
}
