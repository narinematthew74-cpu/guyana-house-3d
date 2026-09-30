/**
 * HouseModel — the single source of truth for a house.
 *
 * Coordinates are in meters on a 2D floor plan: `[x, z]`. In 3D, +y is up and
 * the floor sits at y = 0. Everything rendered in the viewer is derived from
 * this structure; nothing about the geometry lives anywhere else.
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
  if (!model.walls.some((w) => w.exterior)) errors.push("Model has no exterior walls");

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

  if (!(model.roof.pitchDeg > 0 && model.roof.pitchDeg < 80)) {
    errors.push("roof.pitchDeg must be between 0 and 80");
  }
  if (model.roof.overhang < 0) errors.push("roof.overhang must be >= 0");

  return errors;
}
