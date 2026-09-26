/**
 * The SVG floor-plan import pipeline:
 *
 *   SVG text ─ parseSvg ─► SvgDocument ─ normalizeSvgGeometry ─► NormalizedPlan
 *     ─ extractDimensions + determineScale ─► scale (never guessed)
 *     ─ planToMetres ─► detectWalls ─► detectOpenings ─► detectRooms
 *     ─ toHouseModel ─► HouseModel (validated) + everything needed for review.
 *
 * It never throws for bad input: every failure is a result with errors.
 * It never touches a project: applying the house is a separate, explicit
 * step (lib/projectEdits.ts `projectWithImportedHouse`).
 */
import type { HouseModel, Vec2 } from "../houseModel";
import { type PlanDimension, extractDimensions } from "./dimensions";
import { type NormalizedPlan, type UnsupportedItem, pathEdges, planToMetres } from "./normalizedPlan";
import { detectOpenings } from "./openings";
import { detectRooms } from "./rooms";
import { type ScaleResult, determineScale } from "./scale";
import { SvgImportError, parseSvg } from "./svgDocument";
import { normalizeSvgGeometry } from "./svgNormalize";
import { DEFAULT_IMPORT_ASSUMPTIONS, type FeatureSummary, type ImportAssumptions, toHouseModel } from "./toHouseModel";
import { WallDetectionError, type WallCleanup, detectWalls } from "./walls";

export interface FloorPlanImportOptions {
  fileName?: string | null;
  /** Manual calibration (metres per drawing unit); overrides the file's own scale. */
  metresPerUnit?: number | null;
  assumptions?: Partial<ImportAssumptions>;
  /** Clock for `house.source.importedAt` (tests pass a fixed one). */
  now?: () => string;
}

export interface CalibrationCandidate {
  /** Length on the drawing, in drawing units. */
  drawingLength: number;
  label: string;
}

export interface FloorPlanImportResult {
  /**
   * failed      — the file could not be read, or no valid house could be built (see errors);
   * needs-scale — read fine, but the real-world scale is unknown or contradictory: calibrate;
   * ready       — a validated HouseModel is available for review. Still requires review.
   */
  status: "failed" | "needs-scale" | "ready";
  house: HouseModel | null;
  source: { fileName: string | null; bytes: number; elements: number; contentHash: string };
  plan: NormalizedPlan | null;
  scale: ScaleResult | null;
  dimensions: PlanDimension[];
  /** Drawing units → house coordinates: `(p · metresPerUnit) − origin`. */
  frame: { metresPerUnit: number; origin: Vec2 } | null;
  features: FeatureSummary | null;
  cleanup: WallCleanup | null;
  calibration: CalibrationCandidate[];
  unsupported: UnsupportedItem[];
  warnings: string[];
  errors: string[];
  /** Always true when a house was built: imported architecture must be checked before it is used. */
  requiresReview: boolean;
}

/** FNV-1a (32-bit) of the text, as 8 hex digits. */
export function contentHash(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

export function importSvgFloorPlan(text: string, options: FloorPlanImportOptions = {}): FloorPlanImportResult {
  const fileName = options.fileName ?? null;
  const hash = contentHash(text);
  const base: FloorPlanImportResult = {
    status: "failed",
    house: null,
    source: { fileName, bytes: text.length, elements: 0, contentHash: hash },
    plan: null,
    scale: null,
    dimensions: [],
    frame: null,
    features: null,
    cleanup: null,
    calibration: [],
    unsupported: [],
    warnings: [],
    errors: [],
    requiresReview: false,
  };

  let plan: NormalizedPlan;
  try {
    plan = normalizeSvgGeometry(parseSvg(text, fileName));
  } catch (e) {
    if (e instanceof SvgImportError) return { ...base, errors: [e.message, ...e.details] };
    return { ...base, errors: [`The SVG could not be read: ${e instanceof Error ? e.message : String(e)}`] };
  }
  const warnings = [...plan.warnings];
  const result: FloorPlanImportResult = {
    ...base,
    source: { fileName, bytes: plan.source.bytes, elements: plan.source.elements, contentHash: hash },
    plan,
    unsupported: plan.unsupported,
    warnings,
  };

  const hasWallLayer = plan.paths.some((p) => p.role === "wall");
  if (!hasWallLayer) {
    return {
      ...result,
      errors: [
        "No walls are marked in this drawing. The importer only reads walls from elements whose layer, group, id or class names them as walls (e.g. a group with id=\"walls\" or a layer \"A-WALL\"). See docs/FLOOR_PLAN_IMPORT.md.",
      ],
    };
  }

  const dimensions = extractDimensions(plan);
  for (const d of dimensions) if (d.note) warnings.push(`Dimension ${d.id}: ${d.note}.`);
  const scale = determineScale(plan, dimensions, options.metresPerUnit);
  warnings.push(...scale.warnings);
  result.dimensions = dimensions;
  result.scale = scale;
  result.calibration = calibrationCandidates(plan, dimensions);
  if (scale.metresPerUnit === null) return { ...result, status: "needs-scale" };

  const mpu = scale.metresPerUnit;
  const metric = planToMetres(plan, mpu);
  try {
    const w = detectWalls(metric);
    warnings.push(...w.warnings);
    const o = detectOpenings(metric, w.walls);
    warnings.push(...o.warnings);
    const r = detectRooms(metric, o.walls);
    warnings.push(...r.warnings);
    const assumptions: ImportAssumptions = { ...DEFAULT_IMPORT_ASSUMPTIONS, ...(options.assumptions ?? {}) };
    const conv = toHouseModel(
      { walls: o.walls, openings: o.openings, rooms: r.rooms, exterior: r.exterior },
      {
        id: `svg-${hash}`,
        name: houseName(fileName),
        source: {
          kind: "svg-import",
          fileName,
          contentHash: hash,
          importedAt: (options.now ?? (() => new Date().toISOString()))(),
          metresPerUnit: mpu,
          scaleBasis: scale.status as "declared" | "dimensions" | "manual",
        },
      },
      assumptions,
    );
    warnings.push(...conv.warnings);
    const ok = conv.errors.length === 0;
    return {
      ...result,
      status: ok ? "ready" : "failed",
      house: ok ? conv.house : null,
      frame: { metresPerUnit: mpu, origin: conv.origin },
      features: conv.features,
      cleanup: w.cleanup,
      errors: conv.errors,
      requiresReview: ok,
    };
  } catch (e) {
    if (e instanceof WallDetectionError) return { ...result, errors: [e.message] };
    throw e;
  }
}

function houseName(fileName: string | null): string {
  const stem = (fileName ?? "").replace(/^.*[\\/]/, "").replace(/\.svg$/i, "").trim();
  return stem ? `${stem.slice(0, 80)} (imported)` : "Imported floor plan";
}

/** Lengths the user can calibrate against: dimension lines and the longest wall-layer lines. */
function calibrationCandidates(plan: NormalizedPlan, dimensions: PlanDimension[]): CalibrationCandidate[] {
  const out: CalibrationCandidate[] = [];
  const seen = new Set<string>();
  const add = (l: number, label: string) => {
    const k = l.toFixed(3);
    if (l <= 0 || seen.has(k)) return;
    seen.add(k);
    out.push({ drawingLength: l, label });
  };
  for (const d of dimensions) if (d.drawingLength > 0) add(d.drawingLength, `Dimension line "${d.text}"`);
  const edges = plan.paths
    .filter((p) => p.role === "wall")
    .flatMap(pathEdges)
    .map(([a, b]) => ({ a, b, l: Math.hypot(b[0] - a[0], b[1] - a[1]) }))
    .sort((x, y) => y.l - x.l);
  for (const e of edges.slice(0, 200)) {
    add(e.l, `Wall line (${fmt(e.a)}) → (${fmt(e.b)})`);
    if (out.length >= 25) break;
  }
  return out;
}

const fmt = (p: Vec2) => `${Math.round(p[0] * 10) / 10}, ${Math.round(p[1] * 10) / 10}`;
