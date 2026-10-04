/**
 * Pure functions that turn a HouseModel into renderable primitives.
 *
 * Nothing here imports three.js, so all of it is unit-testable and can later
 * move to the backend (e.g. for export) unchanged.
 */
import {
  type HouseModel,
  type Opening,
  type Vec2,
  type Wall,
  openingSill,
  wallHeight,
  wallLength,
  wallThickness,
} from "./houseModel";

export type Vec3 = [number, number, number];

const EPS = 1e-6;

/** An axis-aligned box rotated about +y, positioned in world space. */
export interface BoxPiece {
  id: string;
  wallId: string;
  kind: "solid" | "lintel" | "sill";
  center: Vec3;
  /** [length along wall, height, thickness] */
  size: Vec3;
  rotationY: number;
}

export interface WallFrame {
  start: Vec2;
  dir: Vec2;
  /** Unit normal: `dir` rotated 90°, so a wall running +x has normal +z. */
  normal: Vec2;
  length: number;
  thickness: number;
  height: number;
  rotationY: number;
}

export function wallFrame(model: HouseModel, wall: Wall): WallFrame {
  const length = wallLength(wall);
  const dir: Vec2 = [
    (wall.end[0] - wall.start[0]) / length,
    (wall.end[1] - wall.start[1]) / length,
  ];
  return {
    start: wall.start,
    dir,
    normal: [-dir[1], dir[0]],
    length,
    thickness: wallThickness(model, wall),
    height: wallHeight(model, wall),
    rotationY: yawOf(dir),
  };
}

/** Rotation about +y that maps the local +x axis onto `dir` (x, z). */
function yawOf(dir: Vec2): number {
  return Math.atan2(-dir[1], dir[0]);
}

function alongWall(frame: WallFrame, u: number): Vec2 {
  return [frame.start[0] + frame.dir[0] * u, frame.start[1] + frame.dir[1] * u];
}

/**
 * Splits a wall into boxes around its openings: full-height solid pieces
 * between openings, a lintel above each opening and a sill below each window.
 * Walls are extended by half their thickness at both ends so corners close.
 */
export function splitWall(model: HouseModel, wall: Wall): BoxPiece[] {
  const frame = wallFrame(model, wall);
  const ext = frame.thickness / 2;
  const openings = model.openings
    .filter((o) => o.wallId === wall.id)
    .sort((a, b) => a.offset - b.offset);

  const pieces: BoxPiece[] = [];
  const push = (kind: BoxPiece["kind"], u0: number, u1: number, y0: number, y1: number) => {
    if (u1 - u0 <= EPS || y1 - y0 <= EPS) return;
    const [cx, cz] = alongWall(frame, (u0 + u1) / 2);
    pieces.push({
      id: `${wall.id}:${kind}:${pieces.length}`,
      wallId: wall.id,
      kind,
      center: [cx, (y0 + y1) / 2, cz],
      size: [u1 - u0, y1 - y0, frame.thickness],
      rotationY: frame.rotationY,
    });
  };

  let cursor = -ext;
  for (const o of openings) {
    const a = o.offset - o.width / 2;
    const b = o.offset + o.width / 2;
    const bottom = openingSill(o);
    push("solid", cursor, a, 0, frame.height);
    push("sill", a, b, 0, bottom);
    push("lintel", a, b, bottom + o.height, frame.height);
    cursor = b;
  }
  push("solid", cursor, frame.length + ext, 0, frame.height);
  return pieces;
}

export function buildWallPieces(model: HouseModel): BoxPiece[] {
  return model.walls.flatMap((wall) => splitWall(model, wall));
}

/** Glass pane for a window, or a door leaf swung open ~80°. */
export interface OpeningFill {
  id: string;
  openingId: string;
  kind: "glass" | "door-leaf";
  center: Vec3;
  size: Vec3;
  rotationY: number;
}

const DOOR_OPEN_ANGLE = (80 * Math.PI) / 180;
const DOOR_LEAF_THICKNESS = 0.04;

export function buildOpeningFills(model: HouseModel): OpeningFill[] {
  const walls = new Map(model.walls.map((w) => [w.id, w]));
  const fills: OpeningFill[] = [];
  for (const o of model.openings) {
    const wall = walls.get(o.wallId);
    if (!wall) continue;
    const frame = wallFrame(model, wall);
    if (o.type === "window") {
      const [cx, cz] = alongWall(frame, o.offset);
      fills.push({
        id: `${o.id}:glass`,
        openingId: o.id,
        kind: "glass",
        center: [cx, openingSill(o) + o.height / 2, cz],
        size: [o.width, o.height, 0.02],
        rotationY: frame.rotationY,
      });
      continue;
    }
    const swing = o.swing ?? 1;
    if (swing === 0) continue;
    fills.push(doorLeaf(frame, o, swing));
  }
  return fills;
}

function doorLeaf(frame: WallFrame, o: Opening, swing: 1 | -1): OpeningFill {
  const hinge = alongWall(frame, o.offset - o.width / 2);
  const cos = Math.cos(DOOR_OPEN_ANGLE);
  const sin = Math.sin(DOOR_OPEN_ANGLE) * swing;
  const leafDir: Vec2 = [
    frame.dir[0] * cos + frame.normal[0] * sin,
    frame.dir[1] * cos + frame.normal[1] * sin,
  ];
  const leafWidth = o.width - 0.04;
  // Offset slightly away from the hinge so the leaf doesn't clip the jamb.
  const reach = leafWidth / 2 + 0.02;
  return {
    id: `${o.id}:leaf`,
    openingId: o.id,
    kind: "door-leaf",
    center: [hinge[0] + leafDir[0] * reach, (o.height - 0.02) / 2, hinge[1] + leafDir[1] * reach],
    size: [leafWidth, o.height - 0.02, DOOR_LEAF_THICKNESS],
    rotationY: yawOf(leafDir),
  };
}

export interface Bounds {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

/**
 * Outer footprint of the building (outer faces, not centrelines): the exterior
 * walls of every floor, plus columns and stair flights (an outside stair takes
 * up lot space too). A floor with no exterior walls (e.g. a raised house's open
 * bottom house, seen on its own) falls back to its rooms.
 */
export function exteriorBounds(model: HouseModel): Bounds {
  const b: Bounds = { minX: Infinity, maxX: -Infinity, minZ: Infinity, maxZ: -Infinity };
  const add = (x: number, z: number, half = 0) => {
    b.minX = Math.min(b.minX, x - half);
    b.maxX = Math.max(b.maxX, x + half);
    b.minZ = Math.min(b.minZ, z - half);
    b.maxZ = Math.max(b.maxZ, z + half);
  };
  for (const wall of [...model.walls, ...(model.upperFloors ?? []).flatMap((f) => f.walls)]) {
    if (!wall.exterior) continue;
    const half = wallThickness(model, wall) / 2;
    for (const [x, z] of [wall.start, wall.end]) add(x, z, half);
  }
  for (const c of model.columns ?? []) add(c.position[0], c.position[1], c.size / 2);
  for (const st of model.stairs ?? []) {
    const len = Math.hypot(st.end[0] - st.start[0], st.end[1] - st.start[1]) || 1;
    const nx = (-(st.end[1] - st.start[1]) / len) * (st.width / 2);
    const nz = ((st.end[0] - st.start[0]) / len) * (st.width / 2);
    for (const [x, z] of [st.start, st.end]) {
      add(x + nx, z + nz);
      add(x - nx, z - nz);
    }
  }
  if (!Number.isFinite(b.minX)) for (const r of model.rooms) for (const [x, z] of r.polygon) add(x, z);
  if (!Number.isFinite(b.minX)) return { minX: 0, maxX: 0, minZ: 0, maxZ: 0 };
  return b;
}

export function boundsCenter(b: Bounds): Vec2 {
  return [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
}

export interface RoofGeometry {
  /** Flat list of triangle vertices (x, y, z, x, y, z, ...) for the roof slopes. */
  slopes: number[];
  /**
   * Texture coordinates for `slopes` in meters: u runs along the ridge
   * (across the sheet ribs), v runs down the slope from the ridge.
   */
  slopeUVs: number[];
  /** Triangle vertices for the two gable-end infill triangles (wall material). */
  gables: number[];
  /** Texture coordinates for `gables` in meters (horizontal, vertical). */
  gableUVs: number[];
  ridgeHeight: number;
  eaveHeight: number;
  ridgeAxis: "x" | "z";
}

/** Simple gable roof over the exterior footprint's bounding box. */
export function buildRoof(model: HouseModel): RoofGeometry {
  const bounds = exteriorBounds(model);
  const { roof } = model;
  const spanX = bounds.maxX - bounds.minX;
  const spanZ = bounds.maxZ - bounds.minZ;
  const ridgeAxis = roof.ridgeAxis === "auto" ? (spanX >= spanZ ? "x" : "z") : roof.ridgeAxis;

  // Work in (a, b) coordinates: a runs along the ridge, b across it.
  const [a0, a1, b0, b1] =
    ridgeAxis === "x"
      ? [bounds.minX, bounds.maxX, bounds.minZ, bounds.maxZ]
      : [bounds.minZ, bounds.maxZ, bounds.minX, bounds.maxX];
  const toWorld = (a: number, y: number, b: number): Vec3 =>
    ridgeAxis === "x" ? [a, y, b] : [b, y, a];

  const slope = Math.tan((roof.pitchDeg * Math.PI) / 180);
  const top = model.defaults.wallHeight;
  const bm = (b0 + b1) / 2;
  const ridgeHeight = top + ((b1 - b0) / 2) * slope;
  const oh = roof.overhang;
  const eaveHeight = top - oh * slope;

  const quad = (p: Vec3[]): number[] => [p[0], p[1], p[2], p[0], p[2], p[3]].flat();

  const slopes = [
    ...quad([
      toWorld(a0 - oh, eaveHeight, b0 - oh),
      toWorld(a1 + oh, eaveHeight, b0 - oh),
      toWorld(a1 + oh, ridgeHeight, bm),
      toWorld(a0 - oh, ridgeHeight, bm),
    ]),
    ...quad([
      toWorld(a0 - oh, eaveHeight, b1 + oh),
      toWorld(a0 - oh, ridgeHeight, bm),
      toWorld(a1 + oh, ridgeHeight, bm),
      toWorld(a1 + oh, eaveHeight, b1 + oh),
    ]),
  ];

  const gables = [a0, a1].flatMap((a) =>
    [toWorld(a, top, b0), toWorld(a, top, b1), toWorld(a, ridgeHeight, bm)].flat(),
  );

  // UVs in meters so textures tile at real-world scale.
  const slopeUVs: number[] = [];
  for (let i = 0; i < slopes.length; i += 3) {
    const [a, y, b] =
      ridgeAxis === "x" ? [slopes[i], slopes[i + 1], slopes[i + 2]] : [slopes[i + 2], slopes[i + 1], slopes[i]];
    slopeUVs.push(a, Math.hypot(b - bm, ridgeHeight - y));
  }
  const gableUVs: number[] = [];
  for (let i = 0; i < gables.length; i += 3) {
    const b = ridgeAxis === "x" ? gables[i + 2] : gables[i];
    gableUVs.push(b, gables[i + 1]);
  }

  return { slopes, slopeUVs, gables, gableUVs, ridgeHeight, eaveHeight, ridgeAxis };
}

/** A wall piece's footprint used for walk-mode collision. */
export interface Blocker {
  center: Vec2;
  dir: Vec2;
  halfLength: number;
  halfThickness: number;
}

/**
 * Pieces that reach the floor block movement; lintels (above doors) do not,
 * which is what lets you walk through doorways.
 */
export function buildBlockers(pieces: BoxPiece[]): Blocker[] {
  return pieces
    .filter((p) => p.kind !== "lintel")
    .map((p) => ({
      center: [p.center[0], p.center[2]],
      dir: [Math.cos(p.rotationY), -Math.sin(p.rotationY)],
      halfLength: p.size[0] / 2,
      halfThickness: p.size[2] / 2,
    }));
}

/**
 * Pushes a circle of `radius` at `pos` out of every blocker it overlaps.
 * A few iterations handle corners where two blockers push against each other.
 */
export function resolveCollisions(
  pos: Vec2,
  radius: number,
  blockers: Blocker[],
  iterations = 3,
): Vec2 {
  let [x, z] = pos;
  for (let iter = 0; iter < iterations; iter++) {
    let moved = false;
    for (const b of blockers) {
      const nx = -b.dir[1];
      const nz = b.dir[0];
      const rx = x - b.center[0];
      const rz = z - b.center[1];
      const u = rx * b.dir[0] + rz * b.dir[1];
      const v = rx * nx + rz * nz;
      const cu = clamp(u, -b.halfLength, b.halfLength);
      const cv = clamp(v, -b.halfThickness, b.halfThickness);
      const du = u - cu;
      const dv = v - cv;
      const dist = Math.hypot(du, dv);
      if (dist >= radius) continue;

      let pu: number;
      let pv: number;
      if (dist > EPS) {
        pu = cu + (du / dist) * radius;
        pv = cv + (dv / dist) * radius;
      } else {
        // Centre is inside the box: exit through the nearest face.
        const penU = b.halfLength - Math.abs(u);
        const penV = b.halfThickness - Math.abs(v);
        if (penV <= penU) {
          pu = u;
          pv = (v >= 0 ? 1 : -1) * (b.halfThickness + radius);
        } else {
          pu = (u >= 0 ? 1 : -1) * (b.halfLength + radius);
          pv = v;
        }
      }
      x = b.center[0] + b.dir[0] * pu + nx * pv;
      z = b.center[1] + b.dir[1] * pu + nz * pv;
      moved = true;
    }
    if (!moved) break;
  }
  return [x, z];
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

/** Walk-mode start: the model's spawn, or the centre of the first room. */
export function spawnPoint(model: HouseModel): { position: Vec2; yaw: number } {
  if (model.spawn) {
    return { position: model.spawn.position, yaw: (model.spawn.yawDeg * Math.PI) / 180 };
  }
  return { position: polygonCentroid(model.rooms[0]?.polygon ?? [[0, 0]]), yaw: 0 };
}

export function polygonCentroid(poly: Vec2[]): Vec2 {
  const cx = poly.reduce((s, p) => s + p[0], 0) / poly.length;
  const cz = poly.reduce((s, p) => s + p[1], 0) / poly.length;
  return [cx, cz];
}

/** Signed-area centroid of a simple polygon (falls back to the vertex mean). */
export function polygonAreaCentroid(poly: Vec2[]): Vec2 {
  let area = 0;
  let cx = 0;
  let cz = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x0, z0] = poly[i];
    const [x1, z1] = poly[(i + 1) % poly.length];
    const cross = x0 * z1 - x1 * z0;
    area += cross;
    cx += (x0 + x1) * cross;
    cz += (z0 + z1) * cross;
  }
  if (Math.abs(area) < EPS) return polygonCentroid(poly);
  return [cx / (3 * area), cz / (3 * area)];
}

export function pointInPolygon([x, z]: Vec2, poly: Vec2[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, zi] = poly[i];
    const [xj, zj] = poly[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

/**
 * Where to put a room's name label: the area centroid when it lies inside the
 * room (true for convex and most L-shaped rooms), otherwise the midpoint of
 * the widest horizontal span through the room's middle.
 */
export function labelPoint(poly: Vec2[]): Vec2 {
  const c = polygonAreaCentroid(poly);
  if (pointInPolygon(c, poly)) return c;
  const z = c[1];
  const xs: number[] = [];
  for (let i = 0; i < poly.length; i++) {
    const [x0, z0] = poly[i];
    const [x1, z1] = poly[(i + 1) % poly.length];
    if (z0 > z !== z1 > z) xs.push(x0 + ((z - z0) * (x1 - x0)) / (z1 - z0));
  }
  xs.sort((a, b) => a - b);
  let best: Vec2 = c;
  let bestLen = -1;
  for (let i = 0; i + 1 < xs.length; i += 2) {
    if (xs[i + 1] - xs[i] > bestLen) {
      bestLen = xs[i + 1] - xs[i];
      best = [(xs[i] + xs[i + 1]) / 2, z];
    }
  }
  return best;
}
