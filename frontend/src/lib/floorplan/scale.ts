/**
 * Scale: how many real-world metres one drawing unit is. Never guessed.
 *
 * Sources, strongest first:
 *  1. manual   — the user calibrated it (a known length on the drawing).
 *  2. declared — the file declares it (data-plan-units / data-plan-scale).
 *  3. dimensions — dimension annotations: stated length ÷ drawn length. All
 *     parsed dimensions must agree to within 1 %.
 * If declared and dimension scales disagree by more than 2 %, the status is
 * "conflict" and no house is built until the user calibrates. With no source
 * the status is "unknown" (calibration required). Paper size is never used.
 */
import type { PlanDimension } from "./dimensions";
import type { NormalizedPlan } from "./normalizedPlan";

export type ScaleStatus = "manual" | "declared" | "dimensions" | "unknown" | "conflict";

export interface ScaleCandidate {
  source: "declared" | "dimensions";
  metresPerUnit: number;
  detail: string;
}

export interface ScaleResult {
  status: ScaleStatus;
  /** Set for manual / declared / dimensions; null when calibration is required. */
  metresPerUnit: number | null;
  /** Plain-language explanation for the review screen. */
  basis: string;
  candidates: ScaleCandidate[];
  warnings: string[];
}

export const DIMENSION_AGREEMENT = 0.01;
export const SOURCE_AGREEMENT = 0.02;

export function determineScale(plan: NormalizedPlan, dimensions: PlanDimension[], manualMetresPerUnit?: number | null): ScaleResult {
  const warnings: string[] = [];
  const candidates: ScaleCandidate[] = [];
  if (plan.units.declarationError) warnings.push(`Declared scale not used: ${plan.units.declarationError}`);
  if (plan.units.declaredMetresPerUnit) {
    candidates.push({ source: "declared", metresPerUnit: plan.units.declaredMetresPerUnit, detail: plan.units.declaredBasis ?? "declared in the file" });
  }

  const usable = dimensions.filter((d) => d.measured && d.drawingLength > 0);
  let dimensionConflict = false;
  if (usable.length) {
    const ratios = usable.map((d) => d.measured!.metres / d.drawingLength);
    const mean = ratios.reduce((s, r) => s + r, 0) / ratios.length;
    const worst = Math.max(...ratios.map((r) => Math.abs(r - mean) / mean));
    if (worst > DIMENSION_AGREEMENT) {
      dimensionConflict = true;
      warnings.push(
        `The dimensions disagree about the scale by up to ${(worst * 100).toFixed(1)} % (${usable.map((d) => `"${d.text}"`).join(", ")}); they were not used.`,
      );
    } else {
      candidates.push({
        source: "dimensions",
        metresPerUnit: mean,
        detail: `${usable.length} dimension(s) agree: ${usable.map((d) => `"${d.text}" over ${round(d.drawingLength)} units`).join(", ")}`,
      });
    }
  }

  if (manualMetresPerUnit !== undefined && manualMetresPerUnit !== null) {
    if (!(manualMetresPerUnit > 0) || !Number.isFinite(manualMetresPerUnit)) {
      return { status: "unknown", metresPerUnit: null, basis: "The calibration must be a positive length.", candidates, warnings };
    }
    for (const c of candidates) {
      if (Math.abs(c.metresPerUnit - manualMetresPerUnit) / manualMetresPerUnit > SOURCE_AGREEMENT) {
        warnings.push(`Your calibration differs from the ${c.source} scale by ${pct(c.metresPerUnit, manualMetresPerUnit)} %.`);
      }
    }
    return { status: "manual", metresPerUnit: manualMetresPerUnit, basis: "Calibrated by you from a known length.", candidates, warnings };
  }

  const declared = candidates.find((c) => c.source === "declared");
  const dims = candidates.find((c) => c.source === "dimensions");
  if (declared && dims && Math.abs(declared.metresPerUnit - dims.metresPerUnit) / declared.metresPerUnit > SOURCE_AGREEMENT) {
    return {
      status: "conflict",
      metresPerUnit: null,
      basis: `The declared scale and the dimensions disagree by ${pct(declared.metresPerUnit, dims.metresPerUnit)} %. Calibrate the scale to continue.`,
      candidates,
      warnings,
    };
  }
  if (declared) return { status: "declared", metresPerUnit: declared.metresPerUnit, basis: declared.detail, candidates, warnings };
  if (dims) return { status: "dimensions", metresPerUnit: dims.metresPerUnit, basis: dims.detail, candidates, warnings };
  return {
    status: dimensionConflict ? "conflict" : "unknown",
    metresPerUnit: null,
    basis: dimensionConflict
      ? "The dimensions disagree with each other. Calibrate the scale to continue."
      : "The file doesn't state its scale and has no usable dimensions. Calibrate the scale to continue.",
    candidates,
    warnings,
  };
}

/** Manual calibration: a drawn length (drawing units) is `realMetres` long. */
export function calibrate(drawingLength: number, realMetres: number): number | null {
  return drawingLength > 0 && realMetres > 0 && Number.isFinite(drawingLength) && Number.isFinite(realMetres) ? realMetres / drawingLength : null;
}

function pct(a: number, b: number): string {
  return ((Math.abs(a - b) / Math.min(a, b)) * 100).toFixed(1);
}

function round(v: number): string {
  return String(Math.round(v * 100) / 100);
}
