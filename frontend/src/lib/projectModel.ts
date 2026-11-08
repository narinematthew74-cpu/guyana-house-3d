/**
 * ProjectModel — the top-level source of truth.
 *
 *   ProjectModel
 *    ├── SiteModel   (the lot / yard around the house)
 *    └── HouseModel  (the building itself — unchanged, see houseModel.ts)
 *
 * Coordinates (see docs/COORDINATES.md):
 *  - The site frame: metres, points are `[x, z]`, +y up, the lot's street
 *    frontage faces −z. The Three.js world IS the site frame.
 *  - The house keeps its own plan frame; `housePlacement` maps it into the
 *    site frame (identity when absent, i.e. the plan and site frames match,
 *    which is how every project before Milestone 5 works).
 *  - `apron` and `walkways` are attached to the house: walkway points are in
 *    the house plan frame (they lead from its doors); front paths are
 *    extended to the lot's front line by the yard layout.
 *  - Everything else (lot, pavements, fences, gates, drain) is in the site
 *    frame.
 *  - Geography is optional and separate: `location` + `orientation` tie the
 *    site frame to WGS84 (geo.ts). Raw latitude/longitude never reach the
 *    3D scene.
 */
import {
  type HouseModel,
  type Vec2,
  type Wall,
  validateHouseModel,
  wallLength,
  wallThickness,
} from "./houseModel";
import { type SiteLocation, type SiteOrientation, validateSiteLocation } from "./geo";
import { exteriorBounds } from "./geometry";
import { type HousePlacement, IDENTITY_PLACEMENT, placementIssue, placementIssueMessage } from "./placement";
import { pointInRing, ringBoundaryDistance, ringIssues } from "./polygon";
import { type ParcelInfo, validateParcelInfo } from "./parcels";
import { type TerrainSpec, validateTerrainSpec } from "./terrain";
import type { MaterialSelection } from "./materials";
import type { YardOptions } from "./yardPresets";
import { type DrawingPackage, validateDrawingPackage } from "./drawingPackage";
import { type ReviewStore, validateReviewStore } from "./aiReview";
import {lookupSymbol, type SymbolLibrary, validateSymbolLibrary} from "./symbolLibrary";
import { PROJECT_TYPES, type ProjectType } from "./levels";
import { type Surroundings, validateSurroundings } from "./surroundings";

export interface ProjectModel {
  aiReview?: ReviewStore;
  /** Recognition/correction draft; separate from the house currently applied to the project. */
  aiDraft?: {house:HouseModel|null;review:ReviewStore;files:(string|null)[]};
  symbolLibrary?: SymbolLibrary;
  schemaVersion: 1;
  id: string;
  name: string;
  site: SiteModel;
  house: HouseModel;
  /**
   * Surface finishes, as ids from the material catalogue (materials.ts) —
   * never texture data. Absent = the catalogue defaults.
   */
  finishes?: { materials: MaterialSelection } | null;
  /**
   * The yard preset choices. The fences, gates, drain, driveway and paths
   * are derived from these + the site (yardPresets.ts). Absent = defaults.
   */
  yard?: YardOptions | null;
  /** What kind of building the project is (Phase 1 product foundation). Absent = not stated. */
  brief?: { projectType: ProjectType } | null;
  /**
   * The drawing package the project was built from: metadata of each sheet
   * (never the file itself) and what it was used for. See drawingPackage.ts.
   */
  drawings?: DrawingPackage | null;
}

export interface SiteModel {
  /** Lot boundary (property line), counter-clockwise or clockwise. */
  lot: {
    polygon: Vec2[];
    /** Other parts of a multi-part parcel (outlines only). */
    otherParts?: Vec2[][];
    /** Holes (excluded areas) in the lot; the house may not overlap or touch them. */
    holes?: Vec2[][];
  };
  /** Finish of the open ground inside the lot (outside it is always rough verge grass). */
  ground: { finish: GroundFinish };
  /** Concrete apron (drip strip) poured around the house footprint. 0 = none. */
  apron: { width: number };
  walkways: Walkway[];
  /** Elevation of the natural ground relative to the house floor (y = 0). */
  groundLevel: number;
  /** Paved areas: driveway, yard slabs, parking. */
  pavements?: Pavement[];
  /** Fences / boundary walls, as polylines (usually along the lot line). */
  fences?: FenceRun[];
  /** Gates set into a fence run. */
  gates?: Gate[];
  /** The street-side drain in front of the lot, with its culvert "bridges". */
  drain?: FrontDrain | null;
  /** The road beyond the drain (context only). */
  street?: { width: number } | null;

  // ── Geography & placement (Milestone 5, all optional) ──────────────────
  /** Where the site frame's origin is on Earth. Absent = not located. */
  location?: SiteLocation | null;
  /** How the site frame is turned relative to true north. */
  orientation?: SiteOrientation | null;
  /** House plan frame → site frame. Absent = identity. */
  housePlacement?: HousePlacement | null;
  /** Which terrain provider supplies the ground. Absent = flat placeholder. */
  terrain?: TerrainSpec | null;
  /** The parcel this lot came from (demo or official), if any. */
  parcel?: ParcelInfo | null;
  /**
   * Derived only (set by applyYardOptions, never saved as input): notes about
   * yard items that could not be laid out, e.g. no room for a driveway.
   */
  yardNotes?: string[];
  /** Neighbouring buildings and roads (context only), e.g. from OpenStreetMap. */
  surroundings?: Surroundings | null;
}

/**
 * Ground treatment inside the lot:
 *  - grass: a kept lawn
 *  - worn-grass: lawn with bare, trodden earth patches
 *  - white-sand: white sand fill (common in yards on the white-sand belt)
 */
export type GroundFinish = "grass" | "worn-grass" | "white-sand";

export const GROUND_FINISHES: readonly GroundFinish[] = ["grass", "worn-grass", "white-sand"];

/** The site's house placement, or identity. */
export function sitePlacement(site: SiteModel): HousePlacement {
  return site.housePlacement ?? IDENTITY_PLACEMENT;
}

/** Front bearing (deg from north) of the site; 0 (front faces north) when unknown. */
export function siteFrontBearing(site: SiteModel): number {
  return site.orientation?.frontBearing ?? 0;
}

/**
 * Site surface finishes. `concrete` is broom-finished concrete; `pavers-*`
 * are interlocking concrete pavers in the shapes and colours sold locally
 * (e.g. Bestcrete "Brick" 198×100 mm and "Pathway" 398×398 mm).
 */
export type SiteSurface =
  | "concrete"
  | "pavers-brick-charcoal"
  | "pavers-brick-terracotta"
  | "pavers-brick-sandstone"
  | "pavers-brick-grey"
  | "pavers-brick-mauve"
  | "pavers-slab-grey"
  | "pavers-slab-sandstone";

export interface Walkway {
  id: string;
  /** Centreline, at least two points. */
  points: Vec2[];
  width: number;
  finish: SiteSurface;
}

export interface Pavement {
  id: string;
  polygon: Vec2[];
  finish: SiteSurface;
}

/**
 * Fence styles common in Guyana:
 *  - chain-link: galvanized chain-link mesh (5 ft, 12.5 gauge) on pipe posts
 *  - chain-link-concrete: the same mesh on precast concrete posts with a low
 *    concrete kerb (the most common boundary fence locally)
 *  - block-wall: plastered and painted concrete block wall with pillars
 *  - block-grill: low block wall with steel "grill" panels above
 *  - steel-grill: steel bar fence on square posts
 *  - zinc-sheet: corrugated zinc sheets on wooden posts and rails
 *  - wood-paling: vertical wooden palings on posts and rails
 */
export type FenceStyle = "chain-link" | "chain-link-concrete" | "block-wall" | "block-grill" | "steel-grill" | "zinc-sheet" | "wood-paling";

export interface FenceRun {
  id: string;
  style: FenceStyle;
  /** Polyline along the fence line, at least two points. */
  points: Vec2[];
  /** Overall height in meters. */
  height: number;
  /** Paint colour for walls / steelwork (sRGB hex). */
  color: string;
  /** Colour of the steel grill on a block-grill fence. */
  accentColor?: string;
}

/**
 * Gate styles: steel grill double swing, sliding, single (pedestrian), solid
 * sheet double swing, or just an opening in the fence (pillars, no leaves).
 */
export type GateStyle = "grill-double" | "grill-sliding" | "grill-single" | "solid-double" | "opening";

export interface Gate {
  id: string;
  style: GateStyle;
  /** Fence run the gate sits in. */
  fenceId: string;
  /** Distance along the fence polyline to the centre of the gate opening. */
  offset: number;
  /** Clear opening width. */
  width: number;
  color: string;
}

export interface FrontDrain {
  /** Square concrete drain, or an unlined earth trench. */
  kind: "concrete" | "earth";
  /** Drain centreline (runs along the street, outside the lot). */
  line: [Vec2, Vec2];
  /** Width of the opening at the top (m). */
  width: number;
  depth: number;
  /** Culvert "bridges" across the drain into the yard. */
  bridges: Bridge[];
}

export interface Bridge {
  id: string;
  /** Distance along the drain line to the bridge centre. */
  offset: number;
  width: number;
}

/** Where the site plane sits if a project doesn't say (floor is 0.15 m up). */
export const DEFAULT_GROUND_LEVEL = -0.15;

export function validateSiteModel(site: SiteModel, house?: HouseModel): string[] {
  const errors: string[] = [];
  const lotErrors = lotGeometryIssues(site.lot);
  errors.push(...lotErrors);
  if (!(site.apron.width >= 0 && site.apron.width <= 3)) errors.push("site.apron.width must be between 0 and 3 m");
  if (!(site.groundLevel <= 0)) errors.push("site.groundLevel must be at or below the floor (<= 0)");

  const ids = new Set<string>();
  for (const w of site.walkways) {
    if (ids.has(w.id)) errors.push(`Duplicate walkway id "${w.id}"`);
    ids.add(w.id);
    if (w.points.length < 2) errors.push(`Walkway "${w.id}" needs at least 2 points`);
    if (!(w.width > 0)) errors.push(`Walkway "${w.id}" must have a positive width`);
  }

  for (const p of site.pavements ?? []) {
    if (ids.has(p.id)) errors.push(`Duplicate site id "${p.id}"`);
    ids.add(p.id);
    if (p.polygon.length < 3) errors.push(`Pavement "${p.id}" needs at least 3 points`);
  }
  const fences = new Map<string, FenceRun>();
  for (const f of site.fences ?? []) {
    if (ids.has(f.id)) errors.push(`Duplicate site id "${f.id}"`);
    ids.add(f.id);
    fences.set(f.id, f);
    if (f.points.length < 2) errors.push(`Fence "${f.id}" needs at least 2 points`);
    if (!(f.height > 0 && f.height <= 4)) errors.push(`Fence "${f.id}" height must be between 0 and 4 m`);
  }
  for (const g of site.gates ?? []) {
    if (ids.has(g.id)) errors.push(`Duplicate site id "${g.id}"`);
    ids.add(g.id);
    const f = fences.get(g.fenceId);
    if (!f) {
      errors.push(`Gate "${g.id}" references unknown fence "${g.fenceId}"`);
      continue;
    }
    const len = polylineLength(f.points);
    if (!(g.width > 0) || g.offset - g.width / 2 < 0 || g.offset + g.width / 2 > len) {
      errors.push(`Gate "${g.id}" does not fit on fence "${f.id}"`);
    }
  }
  if (site.drain) {
    const d = site.drain;
    if (!(d.width > 0 && d.depth > 0)) errors.push("site.drain width and depth must be positive");
    const len = Math.hypot(d.line[1][0] - d.line[0][0], d.line[1][1] - d.line[0][1]);
    for (const b of d.bridges) {
      if (!(b.width > 0) || b.offset < 0 || b.offset > len) errors.push(`Bridge "${b.id}" is not on the drain`);
    }
  }

  if (site.location) errors.push(...validateSiteLocation(site.location).map((e) => `site.${e}`));
  if (site.orientation) {
    const b = site.orientation.frontBearing;
    if (!(Number.isFinite(b) && b >= 0 && b < 360)) errors.push("site.orientation.frontBearing must be in [0, 360)");
  }
  if (site.housePlacement) {
    const p = site.housePlacement;
    if (!p.position.every(Number.isFinite) || !Number.isFinite(p.rotation)) {
      errors.push("site.housePlacement must have a finite position and rotation");
    }
  }
  if (site.terrain) errors.push(...validateTerrainSpec(site.terrain));
  if (site.parcel) errors.push(...validateParcelInfo(site.parcel).map((e) => `site.${e}`));
  if (site.surroundings) errors.push(...validateSurroundings(site.surroundings).map((e) => `site.${e}`));

  // Placement: the same canonical check the editor uses (placement.placementIssue).
  // Geometric validity only — no setbacks or building regulations.
  if (house && !lotErrors.length && [...house.walls, ...(house.upperFloors ?? []).flatMap((f) => f.walls)].some((w) => w.exterior)) {
    const p = sitePlacement(site);
    if (p.position.every(Number.isFinite) && Number.isFinite(p.rotation)) {
      const issue = placementIssue(house, p, site.lot);
      if (issue) errors.push(placementIssueMessage(issue));
    }
  }
  return errors;
}

/**
 * Is the lot a usable polygon? Malformed geometry (too few points,
 * non-numbers, zero area, self-crossing rings, holes outside the lot or
 * crossing its boundary) is rejected here, before any placement check.
 */
export function lotGeometryIssues(lot: SiteModel["lot"]): string[] {
  const errors: string[] = [];
  if (!lot || typeof lot !== "object") return ["site.lot is missing"];
  const outer = ringIssues(lot.polygon, "site.lot.polygon");
  if (outer.length) return outer;
  if (Math.abs(polygonArea(lot.polygon)) < 1) return ["site.lot.polygon has no area"];
  if (lot.holes !== undefined && !Array.isArray(lot.holes)) errors.push("site.lot.holes must be a list of rings");
  if (lot.otherParts !== undefined && !Array.isArray(lot.otherParts)) errors.push("site.lot.otherParts must be a list of rings");
  if (errors.length) return errors;
  (lot.holes ?? []).forEach((h, i) => {
    const e = ringIssues(h, `site.lot.holes[${i}]`);
    if (e.length) return errors.push(...e);
    if (!h.every((q) => pointInRing(q, lot.polygon)) || ringBoundaryDistance(h, lot.polygon) === 0) {
      errors.push(`site.lot.holes[${i}] must lie inside the lot polygon`);
    }
  });
  (lot.otherParts ?? []).forEach((r, i) => errors.push(...ringIssues(r, `site.lot.otherParts[${i}]`)));
  return errors;
}

export function validateProjectModel(project: ProjectModel): string[] {
  const errors: string[] = [];
  if (project.schemaVersion !== 1) errors.push(`Unsupported project schemaVersion ${String(project.schemaVersion)}`);
  errors.push(...validateHouseModel(project.house).map((e) => `house: ${e}`));
  errors.push(...validateSiteModel(project.site, project.house).map((e) => `site: ${e}`));
  if (project.brief && !PROJECT_TYPES.some((t) => t.id === project.brief!.projectType)) errors.push("brief.projectType is not a known project type");
  if (project.drawings) errors.push(...validateDrawingPackage(project.drawings));
  if (project.aiReview) errors.push(...validateReviewStore(project.aiReview));
  if(project.aiDraft){
    if(!Array.isArray(project.aiDraft.files)||project.aiDraft.files.some(f=>f!==null&&typeof f!=='string'))errors.push('Invalid recognition draft files');
    errors.push(...validateReviewStore(project.aiDraft.review));
    if(project.aiDraft.house)errors.push(...validateHouseModel(project.aiDraft.house));
  }
  if (project.symbolLibrary) errors.push(...validateSymbolLibrary(project.symbolLibrary));
  if (project.aiReview?.examples.some(e=>e.symbolId!==null && (!project.symbolLibrary || !lookupSymbol(project.symbolLibrary,e.symbolId,e.symbolVersion??undefined)))) errors.push('Review references an unknown symbol version');
  return errors;
}

/**
 * Outer corners of every exterior wall end (± half the wall thickness): a
 * point cloud whose bounding box is `exteriorBounds`. Used only to size a
 * default lot around a house. Lot/placement checks do NOT use it — they use
 * `placement.placementIssue`.
 */
export function footprintCorners(house: HouseModel): Vec2[] {
  const pts: Vec2[] = [];
  for (const wall of [...house.walls, ...(house.upperFloors ?? []).flatMap((f) => f.walls)]) {
    if (!wall.exterior) continue;
    const half = wallThickness(house, wall) / 2;
    for (const [x, z] of [wall.start, wall.end]) {
      pts.push([x - half, z - half], [x + half, z + half], [x - half, z + half], [x + half, z - half]);
    }
  }
  // Columns and stair flights (e.g. a raised house's outside stair) take up lot space too.
  const b = exteriorBounds(house);
  if (Number.isFinite(b.minX)) pts.push([b.minX, b.minZ], [b.maxX, b.maxZ]);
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

export function polylineLength(points: Vec2[]): number {
  let len = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    len += Math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]);
  }
  return len;
}
