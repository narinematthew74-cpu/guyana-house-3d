/**
 * PlanDrawing — the source-independent representation of a vector
 * floor-plan DRAWING (paths, arcs, circles, texts). Every vector importer
 * (SVG today; vector PDF or DXF later) produces this, and the deterministic
 * detectors (scale, walls, openings, rooms, HouseModel conversion) read only
 * this — never raw SVG.
 *
 * (Called "NormalizedPlan" before Phase 2. That name now belongs to the AI
 * pipeline's semantic intermediate representation — walls, rooms, doors…
 * with confidence and review state — see ai/README.md and
 * docs/AI_NORMALIZED_PLAN.md. This file is the drawing-primitives layer.)
 *
 * Coordinates: "drawing units", x to the right and y DOWN (screen/SVG
 * convention), after all source transforms. A source whose y axis points up
 * (e.g. PDF) must flip it in its own adapter. See docs/FLOOR_PLAN_IMPORT.md.
 */
import type { Vec2 } from "../houseModel";

/** What a primitive is marked as in the source (layer/group/id/class names). Null = unmarked. */
export type PlanRole = "wall" | "door" | "window" | "room" | "dimension";

interface PlanItemBase {
  /** Deterministic id within the plan ("p12"). */
  id: string;
  role: PlanRole | null;
  /**
   * Which symbol the primitive belongs to: the element itself when it carries
   * the role, otherwise its innermost enclosing group. Used to keep the parts
   * of one door, window or dimension together.
   */
  symbol: string;
  /** Human-readable origin, e.g. `<line id="w1">`. */
  source: string;
}

/** A polyline or polygon (straight edges; curves already flattened). */
export interface PlanPath extends PlanItemBase {
  kind: "path";
  points: Vec2[];
  closed: boolean;
  /** Stroke width in drawing units; null when not stroked. */
  stroke: number | null;
  filled: boolean;
  /** Set on every subpath of a multi-subpath source (e.g. a ring drawn with a hole). */
  compound?: string;
}

/** A circular arc (from an SVG arc command or a Bézier that is a circular arc). */
export interface PlanArc extends PlanItemBase {
  kind: "arc";
  center: Vec2;
  radius: number;
  start: Vec2;
  end: Vec2;
  /** Absolute sweep angle in degrees. */
  sweepDeg: number;
}

export interface PlanCircle extends PlanItemBase {
  kind: "circle";
  center: Vec2;
  radius: number;
}

export interface PlanText extends PlanItemBase {
  kind: "text";
  text: string;
  at: Vec2;
}

export interface UnsupportedItem {
  /** Element name, e.g. "image". */
  element: string;
  count: number;
  reason: string;
}

export interface PlanUnits {
  /**
   * Metres of PAPER per drawing unit, from width/height with physical units
   * and a viewBox. This is the printed size, not the building's size.
   */
  paperMetresPerUnit: number | null;
  /** Real-world metres per drawing unit that the file explicitly declares (docs: "Declared scale"). */
  declaredMetresPerUnit: number | null;
  /** How the declaration was made, for the review screen. */
  declaredBasis: string | null;
  /** A problem with the declaration (the declaration is then not used). */
  declarationError: string | null;
}

export interface PlanDrawing {
  source: { format: "svg"; fileName: string | null; bytes: number; elements: number };
  units: PlanUnits;
  paths: PlanPath[];
  arcs: PlanArc[];
  circles: PlanCircle[];
  texts: PlanText[];
  bounds: { minX: number; minY: number; maxX: number; maxY: number } | null;
  unsupported: UnsupportedItem[];
  warnings: string[];
}

/** All straight edges of a path. */
export function pathEdges(p: PlanPath): [Vec2, Vec2][] {
  const out: [Vec2, Vec2][] = [];
  for (let k = 0; k + 1 < p.points.length; k++) out.push([p.points[k], p.points[k + 1]]);
  if (p.closed && p.points.length > 2) out.push([p.points[p.points.length - 1], p.points[0]]);
  return out;
}

/**
 * The one conversion from drawing units to the house plan frame (metres):
 *   x_plan = x_drawing · metresPerUnit,   z_plan = y_drawing · metresPerUnit.
 * No axis flip: the plan frame's +z points "down" the drawing, like SVG's +y
 * (HouseModel / docs/COORDINATES.md: seen from above, −z is at the top). The
 * origin shift to the house's corner happens later, in toHouseModel.
 */
export function planToMetres(plan: PlanDrawing, metresPerUnit: number): PlanDrawing {
  const s = metresPerUnit;
  const v = ([x, y]: Vec2): Vec2 => [x * s, y * s];
  return {
    ...plan,
    paths: plan.paths.map((p) => ({ ...p, points: p.points.map(v), stroke: p.stroke === null ? null : p.stroke * s })),
    arcs: plan.arcs.map((a) => ({ ...a, center: v(a.center), start: v(a.start), end: v(a.end), radius: a.radius * s })),
    circles: plan.circles.map((c) => ({ ...c, center: v(c.center), radius: c.radius * s })),
    texts: plan.texts.map((t) => ({ ...t, at: v(t.at) })),
    bounds: plan.bounds && { minX: plan.bounds.minX * s, minY: plan.bounds.minY * s, maxX: plan.bounds.maxX * s, maxY: plan.bounds.maxY * s },
  };
}
