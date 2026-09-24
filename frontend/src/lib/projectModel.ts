/**
 * ProjectModel — the top-level source of truth.
 *
 *   ProjectModel
 *    ├── SiteModel   (the lot / yard around the house)
 *    └── HouseModel  (the building itself — unchanged, see houseModel.ts)
 *
 * The site uses the same plan coordinate frame as the house: meters, points
 * are `[x, z]`, +y is up, the house's finished floor is at y = 0. That keeps
 * walk mode, collision and the house geometry exactly as they were. (A
 * placement transform for positioning the house on a surveyed lot can be
 * added later without touching HouseModel.)
 */
import {
  type HouseModel,
  type Vec2,
  type Wall,
  validateHouseModel,
  wallLength,
  wallThickness,
} from "./houseModel";

export interface ProjectModel {
  schemaVersion: 1;
  id: string;
  name: string;
  site: SiteModel;
  house: HouseModel;
}

export interface SiteModel {
  /** Lot boundary (property line), counter-clockwise or clockwise. */
  lot: { polygon: Vec2[] };
  /** Finish of the open ground inside the lot. */
  ground: { finish: "grass" };
  /** Concrete apron (drip strip) poured around the house footprint. 0 = none. */
  apron: { width: number };
  walkways: Walkway[];
  /** Elevation of the natural ground relative to the house floor (y = 0). */
  groundLevel: number;
}

export interface Walkway {
  id: string;
  /** Centreline, at least two points. */
  points: Vec2[];
  width: number;
  finish: "concrete";
}

/** Where the site plane sits if a project doesn't say (floor is 0.15 m up). */
export const DEFAULT_GROUND_LEVEL = -0.15;

export function validateSiteModel(site: SiteModel, house?: HouseModel): string[] {
  const errors: string[] = [];
  const lot = site.lot.polygon;
  if (lot.length < 3) errors.push("site.lot.polygon needs at least 3 points");
  if (Math.abs(polygonArea(lot)) < 1) errors.push("site.lot.polygon has no area");
  if (!(site.apron.width >= 0)) errors.push("site.apron.width must be >= 0");
  if (!(site.groundLevel <= 0)) errors.push("site.groundLevel must be at or below the floor (<= 0)");

  const ids = new Set<string>();
  for (const w of site.walkways) {
    if (ids.has(w.id)) errors.push(`Duplicate walkway id "${w.id}"`);
    ids.add(w.id);
    if (w.points.length < 2) errors.push(`Walkway "${w.id}" needs at least 2 points`);
    if (!(w.width > 0)) errors.push(`Walkway "${w.id}" must have a positive width`);
  }

  if (house && lot.length >= 3) {
    for (const [x, z] of footprintCorners(house)) {
      if (!pointInPolygon([x, z], lot)) {
        errors.push("House footprint extends outside the lot");
        break;
      }
    }
  }
  return errors;
}

export function validateProjectModel(project: ProjectModel): string[] {
  const errors: string[] = [];
  if (project.schemaVersion !== 1) errors.push(`Unsupported project schemaVersion ${String(project.schemaVersion)}`);
  errors.push(...validateHouseModel(project.house).map((e) => `house: ${e}`));
  errors.push(...validateSiteModel(project.site, project.house).map((e) => `site: ${e}`));
  return errors;
}

/** Outer corners of the exterior walls (footprint including wall thickness). */
export function footprintCorners(house: HouseModel): Vec2[] {
  const pts: Vec2[] = [];
  for (const wall of house.walls) {
    if (!wall.exterior) continue;
    const half = wallThickness(house, wall) / 2;
    for (const [x, z] of [wall.start, wall.end]) {
      pts.push([x - half, z - half], [x + half, z + half], [x - half, z + half], [x + half, z - half]);
    }
  }
  return pts;
}

/**
 * A reasonable site for a house that doesn't have one yet: a rectangular lot
 * with setbacks, a 0.6 m apron and a walkway from each exterior door on the
 * front (lowest z) wall out to the lot edge.
 */
export function defaultSite(house: HouseModel, setback = { front: 8, back: 6, sides: 5 }): SiteModel {
  const pts = footprintCorners(house);
  const minX = Math.min(...pts.map((p) => p[0])) - setback.sides;
  const maxX = Math.max(...pts.map((p) => p[0])) + setback.sides;
  const minZ = Math.min(...pts.map((p) => p[1])) - setback.front;
  const maxZ = Math.max(...pts.map((p) => p[1])) + setback.back;
  const walls = new Map(house.walls.map((w) => [w.id, w]));
  const frontZ = Math.min(...house.walls.filter((w) => w.exterior).flatMap((w) => [w.start[1], w.end[1]]));
  const walkways: Walkway[] = [];
  for (const o of house.openings) {
    const wall = walls.get(o.wallId);
    if (!wall || !wall.exterior || o.type !== "door") continue;
    if (!(Math.abs(wall.start[1] - frontZ) < 1e-6 && Math.abs(wall.end[1] - frontZ) < 1e-6)) continue;
    const [x] = pointAlong(wall, o.offset);
    walkways.push({ id: `walk-${o.id}`, points: [[x, frontZ], [x, minZ]], width: 1.2, finish: "concrete" });
  }
  return {
    lot: { polygon: [[minX, minZ], [maxX, minZ], [maxX, maxZ], [minX, maxZ]] },
    ground: { finish: "grass" },
    apron: { width: 0.6 },
    walkways,
    groundLevel: DEFAULT_GROUND_LEVEL,
  };
}

function pointAlong(wall: Wall, u: number): Vec2 {
  const len = wallLength(wall);
  const t = u / len;
  return [wall.start[0] + (wall.end[0] - wall.start[0]) * t, wall.start[1] + (wall.end[1] - wall.start[1]) * t];
}

export function polygonArea(poly: Vec2[]): number {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const [x0, z0] = poly[i];
    const [x1, z1] = poly[(i + 1) % poly.length];
    a += x0 * z1 - x1 * z0;
  }
  return a / 2;
}

function pointInPolygon([x, z]: Vec2, poly: Vec2[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, zi] = poly[i];
    const [xj, zj] = poly[j];
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}

/** One quad per centreline segment, `width` wide. */
export function walkwayQuads(points: Vec2[], width: number): Vec2[][] {
  const quads: Vec2[][] = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const [x0, z0] = points[i];
    const [x1, z1] = points[i + 1];
    const len = Math.hypot(x1 - x0, z1 - z0);
    if (len < 1e-6) continue;
    const nx = (-(z1 - z0) / len) * (width / 2);
    const nz = ((x1 - x0) / len) * (width / 2);
    quads.push([
      [x0 + nx, z0 + nz],
      [x1 + nx, z1 + nz],
      [x1 - nx, z1 - nz],
      [x0 - nx, z0 - nz],
    ]);
  }
  return quads;
}
