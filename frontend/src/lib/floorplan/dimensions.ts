/**
 * Architectural dimensions: parse dimension strings, and pair each
 * dimension symbol's text with its dimension line. Dimensions are kept
 * separate from walls; they are used to calibrate scale and shown for review.
 */
import type { Vec2 } from "../houseModel";
import { type NormalizedPlan, pathEdges } from "./normalizedPlan";

export interface ParsedLength {
  metres: number;
  unit: "ft-in" | "mm" | "cm" | "m";
}

const FT = "(?:'|′|’|ft\\.?|feet|foot)";
const IN = '(?:"|″|”|in\\.?|inch|inches)';
const NUM = "(\\d+(?:\\.\\d+)?)";
const FRAC = "(\\d+)\\s*/\\s*(\\d+)";

const FEET_INCHES = new RegExp(`^${NUM}\\s*${FT}(?:\\s*-?\\s*(?:${NUM}(?:\\s+${FRAC})?|${FRAC})\\s*${IN})?$`, "i");
const INCHES_ONLY = new RegExp(`^(?:${NUM}(?:\\s+${FRAC})?|${FRAC})\\s*${IN}$`, "i");
const METRIC = /^(\d+(?:\.\d+)?)\s*(mm|cm|m)$/i;

/**
 * Parse a dimension string. Supported (the formats in docs/FLOOR_PLAN_IMPORT.md):
 *  - feet and inches: 10'-0"  12'-6"  12' 6"  12'6"  10'  6"  12'-6 1/2"  3 ft 6 in
 *  - metric with a unit: 3000 mm  300 cm  3.5 m
 * Anything else — including numbers without a unit and comma separators
 * ("3,500" is ambiguous) — returns null. Never guesses a unit.
 */
export function parseDimensionText(text: string): ParsedLength | null {
  const s = text.replace(/\s+/g, " ").trim();
  if (!s || s.includes(",")) return null;
  let m = METRIC.exec(s);
  if (m) {
    const v = Number(m[1]);
    const unit = m[2].toLowerCase() as "mm" | "cm" | "m";
    const metres = v * { mm: 0.001, cm: 0.01, m: 1 }[unit];
    return metres > 0 ? { metres, unit } : null;
  }
  m = FEET_INCHES.exec(s);
  if (m) {
    const feet = Number(m[1]);
    const inches = m[2] !== undefined ? Number(m[2]) + frac(m[3], m[4]) : frac(m[5], m[6]);
    return feetInches(feet, inches);
  }
  m = INCHES_ONLY.exec(s);
  if (m) {
    const inches = m[1] !== undefined ? Number(m[1]) + frac(m[2], m[3]) : frac(m[4], m[5]);
    return feetInches(0, inches);
  }
  return null;
}

function frac(a?: string, b?: string): number {
  if (a === undefined || b === undefined) return 0;
  const d = Number(b);
  return d > 0 ? Number(a) / d : Number.NaN;
}

function feetInches(feet: number, inches: number): ParsedLength | null {
  const metres = feet * 0.3048 + inches * 0.0254;
  return Number.isFinite(metres) && metres > 0 ? { metres, unit: "ft-in" } : null;
}

/** Text that reads as a measurement or area (e.g. "12'-6\"", "3.5 m", "12 m²", "10' x 12'"), not a name. */
export function looksLikeMeasurement(text: string): boolean {
  const s = text.trim();
  if (parseDimensionText(s)) return true;
  return /^[\d\s.,'"′″’”\-x×/]+(?:m²|m2|sq\.?\s*(?:ft|m)|ft²|ft|m|mm|cm)?$/i.test(s) && /\d/.test(s);
}

export interface PlanDimension {
  id: string;
  /** The dimension line's ends, in drawing units. */
  start: Vec2;
  end: Vec2;
  /** Length of the dimension line in drawing units. */
  drawingLength: number;
  text: string;
  /** The stated real length, or null when the text isn't in a supported format. */
  measured: ParsedLength | null;
  /** "deterministic": one text and one line in one dimension symbol. */
  source: "deterministic" | "unresolved";
  note?: string;
}

/**
 * Dimensions: every symbol (group) marked as a dimension that contains
 * exactly one text. Its dimension line is the longest straight edge in the
 * symbol (extension lines and ticks are shorter). A symbol with several
 * texts (e.g. a whole dimension layer that isn't grouped per dimension) is
 * reported as unresolved, not guessed.
 */
export function extractDimensions(plan: NormalizedPlan): PlanDimension[] {
  const symbols = new Map<string, { texts: string[]; edges: [Vec2, Vec2][] }>();
  const get = (k: string) => {
    let s = symbols.get(k);
    if (!s) symbols.set(k, (s = { texts: [], edges: [] }));
    return s;
  };
  for (const t of plan.texts) if (t.role === "dimension") get(t.symbol).texts.push(t.text);
  for (const p of plan.paths) if (p.role === "dimension") get(p.symbol).edges.push(...pathEdges(p));

  const out: PlanDimension[] = [];
  for (const [key, s] of [...symbols.entries()].sort(([a], [b]) => symbolOrder(a) - symbolOrder(b))) {
    if (!s.texts.length) continue;
    const id = `dim${out.length + 1}`;
    let best: [Vec2, Vec2] | null = null;
    let bestLen = 0;
    for (const e of s.edges) {
      const l = Math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]);
      if (l > bestLen) {
        bestLen = l;
        best = e;
      }
    }
    if (s.texts.length !== 1 || !best) {
      out.push({
        id,
        start: best?.[0] ?? [0, 0],
        end: best?.[1] ?? [0, 0],
        drawingLength: bestLen,
        text: s.texts.join(" | "),
        measured: null,
        source: "unresolved",
        note: !best ? "no dimension line in this dimension group" : `${s.texts.length} texts in one dimension group (${key}); group each dimension separately`,
      });
      continue;
    }
    const measured = parseDimensionText(s.texts[0]);
    out.push({
      id,
      start: best[0],
      end: best[1],
      drawingLength: bestLen,
      text: s.texts[0],
      measured,
      source: measured ? "deterministic" : "unresolved",
      ...(measured ? {} : { note: `"${s.texts[0]}" is not a supported dimension format` }),
    });
  }
  return out;
}

function symbolOrder(key: string): number {
  const n = Number(key.slice(key.indexOf("#") + 1));
  return Number.isFinite(n) ? n : -1;
}
