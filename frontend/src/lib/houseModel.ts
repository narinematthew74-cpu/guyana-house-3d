/**
 * HouseModel — the single source of truth for a house.
 *
 * Coordinates are in meters on a 2D floor plan: `[x, z]`. In 3D, +y is up and
 * the floor sits at y = 0. Everything rendered in the viewer is derived from
 * this structure; nothing about the geometry lives anywhere else.
 *
 * Floors: `walls`, `openings` and `rooms` are the ground floor. A house with
 * more storeys lists them in `upperFloors` (each with its own elevation,
 * walls, openings and rooms, in the same plan frame), joined by `stairs`.
 * `columns` are free-standing posts — e.g. the columns of a raised house's
 * open "bottom house", which may then have no ground-floor walls at all.
 * A single-storey house simply leaves these out, so older files are unchanged.
 */

export type Vec2 = [number, number];

export interface HouseModel {
  schemaVersion: 1;
  id: string;
  name: string;
  units: "meters";
  defaults: {
    wallHeight: number;
    wallThickness: number;
  };
  walls: Wall[];
  openings: Opening[];
  rooms: Room[];
  roof: Roof;
  /** Where walk mode starts. Defaults to the centre of the first room. */
  spawn?: {
    position: Vec2;
    /** 0 looks toward -z, 90 toward -x, 180 toward +z, -90 toward +x. */
    yawDeg: number;
  };
  /** Provenance of an imported house (absent for houses written by hand). Milestone 8. */
  source?: HouseSource;
  /** Floors above the ground floor, lowest first. Absent or empty: a single-storey house. */
  upperFloors?: UpperFloor[];
  /** Straight flights of stairs between floors, inside or outside the walls. */
  stairs?: Stair[];
  /** Free-standing columns / posts (square section). */
  columns?: Column[];
}

/** The ground floor's id wherever a floor is referenced (stairs, columns). */
export const GROUND_FLOOR_ID = "ground";

export interface UpperFloor {
  id: string;
  name: string;
  /** Finished floor level above the ground floor's (m). */
  elevation: number;
  /** Wall height on this floor (floor to ceiling); `defaults.wallHeight` if absent. */
  wallHeight?: number;
  walls: Wall[];
  openings: Opening[];
  /** Floor areas on this level — rooms, and also landings, galleries and verandahs. */
  rooms: Room[];
}

export interface Stair {
  id: string;
  /** Floor at the foot of the flight: "ground" or an upper floor's id. */
  from: string;
  /** Floor the flight arrives at (higher than `from`). */
  to: string;
  /** Foot of the flight: centre of the first step's front edge, in plan (m). */
  start: Vec2;
  /** Head of the flight: centre of the edge where it meets the upper floor, in plan (m). */
  end: Vec2;
  /** Clear width of the flight (m). */
  width: number;
  /** Number of risers; from the rise (~0.18 m each) if absent. */
  risers?: number;
}

export interface Column {
  id: string;
  /** Floor the column stands on: "ground" (default) or an upper floor's id. */
  floor?: string;
  /** Centre of the column in plan (m). */
  position: Vec2;
  /** Side of the square section (m). */
  size: number;
  /** Height (m); up to the next floor (or the wall height on the top floor) if absent. */
  height?: number;
}

/** Where an imported house came from and what the importer assumed. */
export interface HouseSource {
  /** "svg-import": the deterministic SVG importer. "normalized-plan": the AI dataset
   *  pipeline (ai/ghai/to_house.py) converting a reviewed NormalizedPlan. */
  kind: "svg-import" | "normalized-plan";
  fileName: string | null;
  /** FNV-1a hash of the imported file's text, to recognise the same file again. */
  contentHash: string;
  importedAt: string;
  /** Real-world metres per drawing unit, and how that scale was established. */
  metresPerUnit: number;
  scaleBasis: "declared" | "dimensions" | "manual";
  /** Values not in the drawing that the importer had to assume (e.g. wall height). */
  assumptions: string[];
}

export interface Wall {
  id: string;
  /** Centreline start point. */
  start: Vec2;
  /** Centreline end point. */
  end: Vec2;
  exterior: boolean;
  thickness?: number;
  height?: number;
}

export type OpeningType = "door" | "window";

export interface Opening {
  id: string;
  wallId: string;
  type: OpeningType;
  /** Distance from the wall's start point to the centre of the opening. */
  offset: number;
  width: number;
  height: number;
  /** Height of the bottom edge above the floor. Doors always use 0. */
  sillHeight?: number;
  /**
   * Door leaf swing side. 1 (default) swings toward the wall's normal — the
   * wall direction rotated 90°, so +z for a wall running along +x. -1 swings
   * the other way; 0 is an open archway with no leaf.
   */
  swing?: -1 | 0 | 1;
}

export interface Room {
  id: string;
  name: string;
  /** Floor outline, following wall centrelines. */
  polygon: Vec2[];
}

export interface Roof {
  type: "gable";
  pitchDeg: number;
  overhang: number;
  /** Axis the ridge runs along; "auto" picks the longer side of the footprint. */
  ridgeAxis: "x" | "z" | "auto";
}

export const DEFAULT_WINDOW_SILL = 0.9;

export function wallHeight(model: HouseModel, wall: Wall): number {
  return wall.height ?? model.defaults.wallHeight;
}

export function wallThickness(model: HouseModel, wall: Wall): number {
  return wall.thickness ?? model.defaults.wallThickness;
}

export function wallLength(wall: Wall): number {
  return Math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1]);
}

export function openingSill(opening: Opening): number {
  return opening.type === "door" ? 0 : (opening.sillHeight ?? DEFAULT_WINDOW_SILL);
}

/**
 * Checks a HouseModel for structural problems. Returns a list of
 * human-readable errors; an empty list means the model is usable.
 */
export function validateHouseModel(model: HouseModel): string[] {
  const errors: string[] = [];

  if (model.schemaVersion !== 1) {
    errors.push(`Unsupported schemaVersion ${String(model.schemaVersion)}`);
  }
  if (!(model.defaults.wallHeight > 0)) errors.push("defaults.wallHeight must be > 0");
  if (!(model.defaults.wallThickness > 0)) errors.push("defaults.wallThickness must be > 0");

  const ids = new Set<string>();
  const checkId = (id: string) => {
    if (ids.has(id)) errors.push(`Duplicate id "${id}"`);
    ids.add(id);
  };

  const walls = new Map<string, Wall>();
  for (const wall of model.walls) {
    checkId(wall.id);
    walls.set(wall.id, wall);
    if (wallLength(wall) <= 0) errors.push(`Wall "${wall.id}" has zero length`);
  }
  const upper = model.upperFloors ?? [];
  if (!model.walls.some((w) => w.exterior) && !upper.some((f) => f.walls.some((w) => w.exterior))) {
    errors.push("Model has no exterior walls");
  }

  const byWall = new Map<string, Opening[]>();
  for (const opening of model.openings) {
    checkId(opening.id);
    const wall = walls.get(opening.wallId);
    if (!wall) {
      errors.push(`Opening "${opening.id}" references unknown wall "${opening.wallId}"`);
      continue;
    }
    if (!(opening.width > 0) || !(opening.height > 0)) {
      errors.push(`Opening "${opening.id}" must have positive width and height`);
    }
    const start = opening.offset - opening.width / 2;
    const end = opening.offset + opening.width / 2;
    if (start < 0 || end > wallLength(wall)) {
      errors.push(`Opening "${opening.id}" extends past the ends of wall "${wall.id}"`);
    }
    if (openingSill(opening) + opening.height > wallHeight(model, wall)) {
      errors.push(`Opening "${opening.id}" is taller than wall "${wall.id}"`);
    }
    byWall.set(wall.id, [...(byWall.get(wall.id) ?? []), opening]);
  }

  for (const [wallId, openings] of byWall) {
    const sorted = [...openings].sort((a, b) => a.offset - b.offset);
    for (let i = 1; i < sorted.length; i++) {
      const prev = sorted[i - 1];
      const cur = sorted[i];
      if (prev.offset + prev.width / 2 > cur.offset - cur.width / 2) {
        errors.push(`Openings "${prev.id}" and "${cur.id}" overlap on wall "${wallId}"`);
      }
    }
  }

  for (const room of model.rooms) {
    checkId(room.id);
    if (room.polygon.length < 3) errors.push(`Room "${room.id}" needs at least 3 points`);
  }

  if (model.source) {
    const s = model.source;
    if (s.kind !== "svg-import" && s.kind !== "normalized-plan") errors.push(`Unknown house source kind "${String(s.kind)}"`);
    if (!(s.metresPerUnit > 0)) errors.push("source.metresPerUnit must be > 0");
    if (!["declared", "dimensions", "manual"].includes(s.scaleBasis)) errors.push("source.scaleBasis must be declared, dimensions or manual");
  }

  errors.push(...validateFloorsAndStairs(model, checkId));

  if (!(model.roof.pitchDeg > 0 && model.roof.pitchDeg < 80)) {
    errors.push("roof.pitchDeg must be between 0 and 80");
  }
  if (model.roof.overhang < 0) errors.push("roof.overhang must be >= 0");

  return errors;
}

/** Lowest headroom and steepest stair accepted (m); anything worse is surely a data error. */
const MIN_STOREY = 2.0;
const MAX_STAIR_PITCH_DEG = 50;

function validateFloorsAndStairs(model: HouseModel, checkId: (id: string) => void): string[] {
  const errors: string[] = [];
  const upper = model.upperFloors ?? [];
  const elevation = new Map<string, number>([[GROUND_FLOOR_ID, 0]]);
  let below = 0;
  for (const f of upper) {
    checkId(f.id);
    if (f.id === GROUND_FLOOR_ID) errors.push(`Upper floor id "${GROUND_FLOOR_ID}" is reserved for the ground floor`);
    if (!(f.elevation >= below + MIN_STOREY)) {
      errors.push(`Upper floor "${f.id}" must be at least ${MIN_STOREY} m above the floor below (elevation ${f.elevation})`);
    }
    if (f.wallHeight !== undefined && !(f.wallHeight > 0)) errors.push(`Upper floor "${f.id}" wallHeight must be > 0`);
    below = Number.isFinite(f.elevation) ? f.elevation : below;
    elevation.set(f.id, f.elevation);
    // Walls, openings and rooms follow the same rules as the ground floor's.
    const floorView: HouseModel = {
      ...model,
      defaults: { ...model.defaults, wallHeight: f.wallHeight ?? model.defaults.wallHeight },
      walls: f.walls,
      openings: f.openings,
      rooms: f.rooms,
      upperFloors: undefined,
      stairs: undefined,
      columns: undefined,
      source: undefined,
    };
    const walls = new Map(f.walls.map((w) => [w.id, w]));
    for (const w of f.walls) {
      checkId(w.id);
      if (wallLength(w) <= 0) errors.push(`Wall "${w.id}" has zero length`);
    }
    for (const o of f.openings) {
      checkId(o.id);
      const w = walls.get(o.wallId);
      if (!w) {
        errors.push(`Opening "${o.id}" references unknown wall "${o.wallId}" on floor "${f.id}"`);
        continue;
      }
      if (o.offset - o.width / 2 < 0 || o.offset + o.width / 2 > wallLength(w)) errors.push(`Opening "${o.id}" extends past the ends of wall "${w.id}"`);
      if (openingSill(o) + o.height > wallHeight(floorView, w)) errors.push(`Opening "${o.id}" is taller than wall "${w.id}"`);
    }
    for (const r of f.rooms) {
      checkId(r.id);
      if (r.polygon.length < 3) errors.push(`Room "${r.id}" needs at least 3 points`);
    }
  }
  for (const s of model.stairs ?? []) {
    checkId(s.id);
    const a = elevation.get(s.from);
    const b = elevation.get(s.to);
    if (a === undefined) errors.push(`Stair "${s.id}" starts on unknown floor "${s.from}"`);
    if (b === undefined) errors.push(`Stair "${s.id}" goes to unknown floor "${s.to}"`);
    if (!(s.width > 0)) errors.push(`Stair "${s.id}" width must be > 0`);
    const run = Math.hypot(s.end[0] - s.start[0], s.end[1] - s.start[1]);
    if (a !== undefined && b !== undefined) {
      if (!(b > a)) errors.push(`Stair "${s.id}" must go up (from "${s.from}" to a higher floor)`);
      else if (!(run > 0) || (Math.atan2(b - a, run) * 180) / Math.PI > MAX_STAIR_PITCH_DEG) {
        errors.push(`Stair "${s.id}" is too steep: ${(b - a).toFixed(2)} m up over ${run.toFixed(2)} m`);
      }
    }
    if (s.risers !== undefined && !(Number.isInteger(s.risers) && s.risers >= 2)) errors.push(`Stair "${s.id}" risers must be a whole number >= 2`);
  }
  for (const c of model.columns ?? []) {
    checkId(c.id);
    if (!elevation.has(c.floor ?? GROUND_FLOOR_ID)) errors.push(`Column "${c.id}" stands on unknown floor "${c.floor}"`);
    if (!(c.size > 0)) errors.push(`Column "${c.id}" size must be > 0`);
    if (c.height !== undefined && !(c.height > 0)) errors.push(`Column "${c.id}" height must be > 0`);
  }
  return errors;
}
