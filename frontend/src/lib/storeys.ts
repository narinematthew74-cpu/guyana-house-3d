/**
 * Multi-storey houses: everything the viewer and walk mode need to stack floors,
 * cut stairwells and climb stairs — pure functions, no three.js.
 *
 * Each floor is presented as a single-storey HouseModel ("floor view") in its
 * own frame (floor level at y = 0), so the existing wall / opening / roof
 * builders work on it unchanged; the scene lifts each view to its elevation.
 *
 *  - Walls of a floor with another floor above run up to that floor's level
 *    (their tops are hidden in its slab); the top floor uses its wall height.
 *  - Upper floors are slabs (FLOOR_THICKNESS) under their rooms, with a hole
 *    wherever a stair arrives from below (the stairwell).
 *  - Open edges of upper floors (verandahs, landings, stairwells) get a guard
 *    rail, except where a stair arrives; walk mode treats rails as walls.
 *  - Stairs are straight flights of solid steps between two floors.
 */
import {
  type Column,
  GROUND_FLOOR_ID,
  type HouseModel,
  type Room,
  type Stair,
  type Vec2,
  type Wall,
  wallThickness,
} from "./houseModel";
import { type Blocker, type RoofGeometry, buildBlockers, buildRoof, buildWallPieces, pointInPolygon } from "./geometry";

/** Upper floor slab thickness (m): finished floor to the ceiling below. */
export const FLOOR_THICKNESS = 0.25;
/** Guard rail / handrail height above the floor or the stair's pitch line (m). */
export const RAIL_HEIGHT = 0.9;
/** Target riser height when a stair doesn't state its number of risers (m). */
export const RISER = 0.18;

export interface FloorView {
  id: string;
  name: string;
  index: number;
  /** Finished floor level above the ground floor (m). */
  elevation: number;
  /** Height the walls are built to, from this floor's level. */
  wallHeight: number;
  /** Ceiling height above this floor's level. */
  ceilingHeight: number;
  /** This floor as a single-storey house (its walls, openings and rooms; floor level at y = 0). */
  model: HouseModel;
  isTop: boolean;
}

/** The house's floors, ground first. A single-storey house has one. */
export function houseFloors(house: HouseModel): FloorView[] {
  const raw = [
    { id: GROUND_FLOOR_ID, name: "Ground floor", elevation: 0, ownHeight: house.defaults.wallHeight, walls: house.walls, openings: house.openings, rooms: house.rooms },
    ...(house.upperFloors ?? []).map((f) => ({
      id: f.id,
      name: f.name,
      elevation: f.elevation,
      ownHeight: f.wallHeight ?? house.defaults.wallHeight,
      walls: f.walls,
      openings: f.openings,
      rooms: f.rooms,
    })),
  ];
  return raw.map((f, i) => {
    const next = raw[i + 1];
    const isTop = !next;
    const wallHeight = isTop ? f.ownHeight : next.elevation - f.elevation;
    return {
      id: f.id,
      name: f.name,
      index: i,
      elevation: f.elevation,
      wallHeight,
      ceilingHeight: isTop ? f.ownHeight : next.elevation - f.elevation - FLOOR_THICKNESS,
      isTop,
      model: {
        ...house,
        defaults: { ...house.defaults, wallHeight },
        walls: f.walls,
        openings: f.openings,
        rooms: f.rooms,
        upperFloors: undefined,
        stairs: undefined,
        columns: undefined,
        spawn: i === 0 ? house.spawn : undefined,
      },
    };
  });
}

export function floorById(house: HouseModel, id: string): FloorView | undefined {
  return houseFloors(house).find((f) => f.id === id);
}

export function isMultiStorey(house: HouseModel): boolean {
  return (house.upperFloors?.length ?? 0) > 0;
}

/** Every wall of the house, all floors. */
export function allWalls(house: HouseModel): Wall[] {
  return [...house.walls, ...(house.upperFloors ?? []).flatMap((f) => f.walls)];
}

/** The roof on the top floor, in house coordinates (heights include the floor's elevation). */
export function houseRoof(house: HouseModel): RoofGeometry {
  const floors = houseFloors(house);
  const top = floors[floors.length - 1];
  const roof = buildRoof(top.model);
  if (top.elevation === 0) return roof;
  const lift = (a: number[]) => a.map((v, i) => (i % 3 === 1 ? v + top.elevation : v));
  return {
    ...roof,
    slopes: lift(roof.slopes),
    gables: lift(roof.gables),
    ridgeHeight: roof.ridgeHeight + top.elevation,
    eaveHeight: roof.eaveHeight + top.elevation,
  };
}

// ── Stairs ───────────────────────────────────────────────────────────────

export interface StairStep {
  /** Centre of the solid step block (house coordinates, y up). */
  center: [number, number, number];
  /** [length along the flight, height, width] */
  size: [number, number, number];
  rotationY: number;
}

export interface Segment3 {
  a: [number, number, number];
  b: [number, number, number];
}

export interface StairShape {
  stair: Stair;
  fromElevation: number;
  toElevation: number;
  rise: number;
  run: number;
  risers: number;
  /** Unit vector up the flight (plan). */
  dir: Vec2;
  /** Unit vector to the flight's left. */
  normal: Vec2;
  rotationY: number;
  steps: StairStep[];
  /** Handrails along the open sides (a side against a wall has none). */
  rails: Segment3[];
  /** Which sides are open (no wall alongside): [left, right]. */
  openSides: [boolean, boolean];
}

function sub(a: Vec2, b: Vec2): Vec2 {
  return [a[0] - b[0], a[1] - b[1]];
}

function at(p: Vec2, d: Vec2, u: number): Vec2 {
  return [p[0] + d[0] * u, p[1] + d[1] * u];
}

function floorElevation(house: HouseModel, id: string): number | undefined {
  if (id === GROUND_FLOOR_ID) return 0;
  return house.upperFloors?.find((f) => f.id === id)?.elevation;
}

export function stairShape(house: HouseModel, stair: Stair): StairShape | null {
  const a = floorElevation(house, stair.from);
  const b = floorElevation(house, stair.to);
  const v = sub(stair.end, stair.start);
  const run = Math.hypot(v[0], v[1]);
  if (a === undefined || b === undefined || !(b > a) || !(run > 0)) return null;
  const rise = b - a;
  const risers = stair.risers ?? Math.max(2, Math.round(rise / RISER));
  const dir: Vec2 = [v[0] / run, v[1] / run];
  const normal: Vec2 = [-dir[1], dir[0]];
  const rotationY = Math.atan2(-dir[1], dir[0]);
  const h = rise / risers;
  const treads = risers - 1;
  const going = run / treads;
  const steps: StairStep[] = [];
  for (let i = 1; i <= treads; i++) {
    const [cx, cz] = at(stair.start, dir, (i - 0.5) * going);
    steps.push({ center: [cx, a + (i * h) / 2, cz], size: [going, i * h, stair.width], rotationY });
  }
  const openSides: [boolean, boolean] = [
    !sideAgainstWall(house, stair, dir, normal, run, 1),
    !sideAgainstWall(house, stair, dir, normal, run, -1),
  ];
  const rails: Segment3[] = [];
  ([1, -1] as const).forEach((side, k) => {
    if (!openSides[k]) return;
    const off = (side * stair.width) / 2;
    const p0 = at(at(stair.start, normal, off), dir, 0);
    const p1 = at(at(stair.start, normal, off), dir, run);
    rails.push({ a: [p0[0], a + h + RAIL_HEIGHT, p0[1]], b: [p1[0], b + RAIL_HEIGHT, p1[1]] });
  });
  return { stair, fromElevation: a, toElevation: b, rise, run, risers, dir, normal, rotationY, steps, rails, openSides };
}

/** True when a wall of either connected floor runs alongside most of this side of the flight. */
function sideAgainstWall(house: HouseModel, stair: Stair, dir: Vec2, normal: Vec2, run: number, side: 1 | -1): boolean {
  const walls = [...floorWalls(house, stair.from), ...floorWalls(house, stair.to)];
  const off = (side * stair.width) / 2;
  let near = 0;
  const n = 8;
  for (let i = 0; i < n; i++) {
    const p = at(at(stair.start, normal, off), dir, ((i + 0.5) / n) * run);
    if (walls.some((w) => distToSegment(p, w.start, w.end) <= wallThickness(house, w) / 2 + 0.15)) near++;
  }
  return near >= n * 0.6;
}

function floorWalls(house: HouseModel, id: string): Wall[] {
  if (id === GROUND_FLOOR_ID) return house.walls;
  return house.upperFloors?.find((f) => f.id === id)?.walls ?? [];
}

function floorRooms(house: HouseModel, id: string): Room[] {
  if (id === GROUND_FLOOR_ID) return house.rooms;
  return house.upperFloors?.find((f) => f.id === id)?.rooms ?? [];
}

/** The flight's plan outline (rectangle), counter-clockwise from the foot's left corner. */
export function stairOutline(stair: Stair): Vec2[] {
  const v = sub(stair.end, stair.start);
  const run = Math.hypot(v[0], v[1]) || 1;
  const n: Vec2 = [(-v[1] / run) * (stair.width / 2), (v[0] / run) * (stair.width / 2)];
  return [
    [stair.start[0] + n[0], stair.start[1] + n[1]],
    [stair.start[0] - n[0], stair.start[1] - n[1]],
    [stair.end[0] - n[0], stair.end[1] - n[1]],
    [stair.end[0] + n[0], stair.end[1] + n[1]],
  ];
}

// ── Floor slabs and stairwells ───────────────────────────────────────────

export function distToSegment(p: Vec2, a: Vec2, b: Vec2): number {
  const d = sub(b, a);
  const L2 = d[0] * d[0] + d[1] * d[1];
  const t = L2 > 0 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / L2)) : 0;
  return Math.hypot(p[0] - (a[0] + d[0] * t), p[1] - (a[1] + d[1] * t));
}

function signedArea(poly: Vec2[]): number {
  let s = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x0, z0] = poly[i];
    const [x1, z1] = poly[(i + 1) % poly.length];
    s += x0 * z1 - x1 * z0;
  }
  return s / 2;
}

/**
 * Sutherland–Hodgman: `subject` clipped to the convex polygon `clip`.
 * Stairwells are rectangles, so this gives the exact part of a stairwell
 * inside a room whenever the stairwell (the clip) is convex.
 */
export function clipToConvex(subject: Vec2[], clip: Vec2[]): Vec2[] {
  const ccw = signedArea(clip) > 0;
  const inside = (p: Vec2, a: Vec2, b: Vec2) => {
    const c = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
    return ccw ? c >= -1e-9 : c <= 1e-9;
  };
  const cross = (p: Vec2, q: Vec2, a: Vec2, b: Vec2): Vec2 => {
    const r = sub(q, p);
    const s = sub(b, a);
    const den = r[0] * s[1] - r[1] * s[0];
    const t = den === 0 ? 0 : ((a[0] - p[0]) * s[1] - (a[1] - p[1]) * s[0]) / den;
    return [p[0] + r[0] * t, p[1] + r[1] * t];
  };
  let out = subject;
  for (let i = 0; i < clip.length && out.length; i++) {
    const a = clip[i];
    const b = clip[(i + 1) % clip.length];
    const input = out;
    out = [];
    for (let j = 0; j < input.length; j++) {
      const p = input[j];
      const q = input[(j + 1) % input.length];
      const pin = inside(p, a, b);
      const qin = inside(q, a, b);
      if (pin && qin) out.push(q);
      else if (pin && !qin) out.push(cross(p, q, a, b));
      else if (!pin && qin) out.push(cross(p, q, a, b), q);
    }
  }
  return Math.abs(signedArea(out)) > 1e-6 ? out : [];
}

/** Stairwells cut into a floor: the outline of every stair arriving at it from below. */
export function stairwells(house: HouseModel, floorId: string): Vec2[][] {
  if (floorId === GROUND_FLOOR_ID) return [];
  return (house.stairs ?? []).filter((s) => s.to === floorId).map(stairOutline);
}

export interface FloorPlate {
  room: Room;
  /** Holes in this room's floor (stairwells), clipped to the room. */
  holes: Vec2[][];
  /** The whole room is stairwell: no floor at all. */
  noFloor: boolean;
}

/**
 * A floor's rooms with their stairwell holes. A stairwell lying inside a room
 * is cut as it is; one crossing the room's outline is clipped to the room
 * (a triangulator can't cut a hole that crosses the outline).
 */
export function floorPlates(house: HouseModel, floorId: string): FloorPlate[] {
  const wells = stairwells(house, floorId);
  return floorRooms(house, floorId).map((room) => {
    const holes: Vec2[][] = [];
    const roomArea = Math.abs(signedArea(room.polygon));
    for (const w of wells) {
      const part = clipToConvex(room.polygon, w);
      if (!part.length) continue;
      if (Math.abs(Math.abs(signedArea(part)) - roomArea) < 1e-6) return { room, holes: [], noFloor: true };
      const fullyInside = w.every((p) => pointInPolygon(p, room.polygon) && !onOutline(p, room.polygon));
      holes.push(fullyInside ? w : part);
    }
    return { room, holes, noFloor: false };
  });
}

/**
 * Holes in a floor's ceilings: the stairwells of the floor above, clipped to
 * each of this floor's rooms (so you can see up the stairwell).
 */
export function ceilingHoles(house: HouseModel, floorId: string): Map<string, Vec2[][]> {
  const floors = houseFloors(house);
  const i = floors.findIndex((f) => f.id === floorId);
  const out = new Map<string, Vec2[][]>();
  const next = floors[i + 1];
  if (i < 0 || !next) return out;
  const wells = stairwells(house, next.id);
  for (const room of floorRooms(house, floorId)) {
    const holes: Vec2[][] = [];
    for (const w of wells) {
      const part = clipToConvex(room.polygon, w);
      if (part.length) holes.push(w.every((p) => pointInPolygon(p, room.polygon) && !onOutline(p, room.polygon)) ? w : part);
    }
    out.set(room.id, holes);
  }
  return out;
}

/** Columns standing on a floor, with their heights resolved. */
export function floorColumns(house: HouseModel, floor: FloorView): { column: Column; height: number }[] {
  return (house.columns ?? [])
    .filter((c) => (c.floor ?? GROUND_FLOOR_ID) === floor.id)
    .map((c) => ({ column: c, height: c.height ?? floor.wallHeight }));
}

function onOutline(p: Vec2, poly: Vec2[]): boolean {
  return poly.some((a, i) => distToSegment(p, a, poly[(i + 1) % poly.length]) < 1e-6);
}

// ── Guard rails on open edges ────────────────────────────────────────────

export interface Rail {
  floor: string;
  a: Vec2;
  b: Vec2;
}

const SAMPLE = 0.1;

/**
 * Guard rails on an upper floor: along room edges with no wall and no other
 * room beyond them (verandahs, landings, galleries), and round stairwells —
 * except where a stair arrives. The ground floor has none.
 */
export function guardRails(house: HouseModel, floorId: string): Rail[] {
  if (floorId === GROUND_FLOOR_ID) return [];
  const walls = floorWalls(house, floorId);
  const rooms = floorRooms(house, floorId);
  const arriving = (house.stairs ?? []).filter((s) => s.to === floorId);
  const arrivalEdges = arriving.map((s) => {
    const o = stairOutline(s);
    return [o[2], o[3]] as [Vec2, Vec2];
  });
  const covered = (p: Vec2) => walls.some((w) => distToSegment(p, w.start, w.end) <= wallThickness(house, w) / 2 + 0.06);
  const atArrival = (p: Vec2) => arrivalEdges.some(([a, b]) => distToSegment(p, a, b) < 0.12);
  const inRoom = (p: Vec2) => rooms.some((r) => pointInPolygon(p, r.polygon));
  const rails: Rail[] = [];

  const edgeRuns = (a: Vec2, b: Vec2, open: (m: Vec2) => boolean) => {
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const n = Math.max(1, Math.ceil(len / SAMPLE));
    let runStart = -1;
    const flush = (end: number) => {
      if (runStart < 0) return;
      const t0 = runStart / n;
      const t1 = end / n;
      if ((t1 - t0) * len >= 0.2) {
        rails.push({ floor: floorId, a: [a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0], b: [a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1] });
      }
      runStart = -1;
    };
    for (let i = 0; i < n; i++) {
      const t = (i + 0.5) / n;
      const m: Vec2 = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
      if (open(m)) {
        if (runStart < 0) runStart = i;
      } else flush(i);
    }
    flush(n);
  };

  for (const room of rooms) {
    const poly = room.polygon;
    for (let i = 0; i < poly.length; i++) {
      const a = poly[i];
      const b = poly[(i + 1) % poly.length];
      const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (len < 1e-6) continue;
      let nrm: Vec2 = [(b[1] - a[1]) / len, -(b[0] - a[0]) / len];
      const mid: Vec2 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      if (pointInPolygon(at(mid, nrm, 0.05), poly)) nrm = [-nrm[0], -nrm[1]]; // point it outward
      const other = rooms.filter((r) => r !== room);
      edgeRuns(a, b, (m) => !covered(m) && !atArrival(m) && !other.some((r) => pointInPolygon(at(m, nrm, 0.15), r.polygon)));
    }
  }
  for (const s of arriving) {
    const o = stairOutline(s);
    // the two long sides and the foot edge; the head (o[2]→o[3]) is where you arrive
    for (const [a, b] of [[o[3], o[0]], [o[0], o[1]], [o[1], o[2]]] as [Vec2, Vec2][]) {
      edgeRuns(a, b, (m) => !covered(m) && inRoomNear(m));
    }
  }
  return rails;

  function inRoomNear(m: Vec2): boolean {
    // the stairwell edge is inside a room (otherwise the stair is outside the house: no well)
    return inRoom(m);
  }
}

// ── Walk mode ────────────────────────────────────────────────────────────

const LINE_HALF = 0.05; // half thickness of a rail / stair-side blocker (m)

function lineBlocker(a: Vec2, b: Vec2): Blocker {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1e-6;
  return { center: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], dir: [(b[0] - a[0]) / len, (b[1] - a[1]) / len], halfLength: len / 2, halfThickness: LINE_HALF };
}

function columnBlocker(c: Column): Blocker {
  return { center: c.position, dir: [1, 0], halfLength: c.size / 2, halfThickness: c.size / 2 };
}

export interface WalkFloor {
  id: string;
  elevation: number;
  blockers: Blocker[];
  /** Where there is floor to stand on (upper floors only; the ground floor goes on into the yard). */
  areas: Vec2[][] | null;
}

export interface WalkStair {
  id: string;
  from: string;
  to: string;
  fromElevation: number;
  toElevation: number;
  start: Vec2;
  dir: Vec2;
  normal: Vec2;
  run: number;
  halfWidth: number;
  /** The flight's two sides (you can't step off a stair sideways). */
  sides: Blocker[];
}

export interface WalkWorld {
  floors: WalkFloor[];
  stairs: WalkStair[];
}

/** Walls, rails, columns and stairs as walk mode sees them, in the house plan frame. */
export function walkWorld(house: HouseModel): WalkWorld {
  const floors = houseFloors(house);
  const shapes = (house.stairs ?? []).map((s) => stairShape(house, s)).filter((s): s is StairShape => s !== null);
  const stairs: WalkStair[] = shapes.map((sh) => {
    const o = stairOutline(sh.stair);
    return {
      id: sh.stair.id,
      from: sh.stair.from,
      to: sh.stair.to,
      fromElevation: sh.fromElevation,
      toElevation: sh.toElevation,
      start: sh.stair.start,
      dir: sh.dir,
      normal: sh.normal,
      run: sh.run,
      halfWidth: sh.stair.width / 2,
      sides: [lineBlocker(o[0], o[3]), lineBlocker(o[1], o[2])],
    };
  });
  return {
    stairs,
    floors: floors.map((f) => {
      const blockers = buildBlockers(buildWallPieces(f.model));
      for (const c of house.columns ?? []) if ((c.floor ?? GROUND_FLOOR_ID) === f.id) blockers.push(columnBlocker(c));
      for (const r of guardRails(house, f.id)) blockers.push(lineBlocker(r.a, r.b));
      // On the floor at a stair's foot, the flight is solid: its sides and head block you;
      // you step onto it at the foot.
      for (const s of stairs) {
        if (s.from !== f.id) continue;
        const o = stairOutline(shapes.find((x) => x.stair.id === s.id)!.stair);
        blockers.push(...s.sides, lineBlocker(o[2], o[3]));
      }
      return { id: f.id, elevation: f.elevation, blockers, areas: f.index === 0 ? null : f.model.rooms.map((r) => r.polygon) };
    }),
  };
}

export interface WalkState {
  pos: Vec2;
  floor: string;
  /** The stair being climbed, if any. */
  stair: string | null;
}

/** Position along a flight (s, from the foot) and across it (t, from the centre line). */
export function stairCoords(s: WalkStair, p: Vec2): { s: number; t: number } {
  const r = sub(p, s.start);
  return { s: r[0] * s.dir[0] + r[1] * s.dir[1], t: r[0] * s.normal[0] + r[1] * s.normal[1] };
}

/** Floor height under a position on a flight: a straight ramp along the pitch line. */
export function stairHeight(s: WalkStair, p: Vec2): number {
  const { s: u } = stairCoords(s, p);
  return s.fromElevation + (s.toElevation - s.fromElevation) * Math.max(0, Math.min(1, u / s.run));
}

const STEP_ON = 0.6; // m: how far onto a flight's end you must be to be on the stair

/**
 * One walk-mode move: from `state` towards `want` (already including this
 * frame's motion), with collisions for the floor or flight you are on, and
 * stepping onto / off flights at their ends. Returns the new state and the
 * height of the floor (or stair) under you.
 */
export function walkMove(
  world: WalkWorld,
  state: WalkState,
  want: Vec2,
  radius: number,
  resolve: (p: Vec2, r: number, b: Blocker[]) => Vec2,
): { state: WalkState; y: number } {
  const elevation = (id: string) => world.floors.find((f) => f.id === id)?.elevation ?? 0;
  if (state.stair) {
    const st = world.stairs.find((s) => s.id === state.stair);
    if (st) {
      const pos = resolve(want, Math.min(radius, st.halfWidth - 0.05), st.sides);
      const { s } = stairCoords(st, pos);
      if (s < 0) return { state: { pos, floor: st.from, stair: null }, y: st.fromElevation };
      if (s > st.run) return { state: { pos, floor: st.to, stair: null }, y: st.toElevation };
      return { state: { pos, floor: s < st.run / 2 ? st.from : st.to, stair: st.id }, y: stairHeight(st, pos) };
    }
  }
  const floor = world.floors.find((f) => f.id === state.floor) ?? world.floors[0];
  let pos = resolve(want, radius, floor.blockers);
  if (floor.areas && !floor.areas.some((a) => pointInPolygon(pos, a)) && !world.stairs.some((s) => s.to === floor.id && onFlight(s, pos))) {
    pos = state.pos; // no floor there (outside an upper storey): stay put
  }
  for (const st of world.stairs) {
    if (!onFlight(st, pos)) continue;
    const { s } = stairCoords(st, pos);
    if ((st.from === floor.id && s <= STEP_ON) || (st.to === floor.id && s >= st.run - STEP_ON)) {
      return { state: { pos, floor: floor.id, stair: st.id }, y: stairHeight(st, pos) };
    }
  }
  return { state: { pos, floor: floor.id, stair: null }, y: elevation(floor.id) };
}

function onFlight(s: WalkStair, p: Vec2): boolean {
  const c = stairCoords(s, p);
  return Math.abs(c.t) <= s.halfWidth && c.s >= -0.05 && c.s <= s.run + 0.05;
}
