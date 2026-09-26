/**
 * 2D affine transforms in SVG's convention: matrix(a b c d e f) maps
 *   x' = a·x + c·y + e,   y' = b·x + d·y + f.
 * Nested transforms compose parent · child (the child's transform is applied
 * first), exactly as SVG specifies.
 */
import type { Vec2 } from "../houseModel";

export type Matrix = [number, number, number, number, number, number];

export const IDENTITY: Matrix = [1, 0, 0, 1, 0, 0];

/** m · n (apply n first, then m). */
export function multiply(m: Matrix, n: Matrix): Matrix {
  return [
    m[0] * n[0] + m[2] * n[1],
    m[1] * n[0] + m[3] * n[1],
    m[0] * n[2] + m[2] * n[3],
    m[1] * n[2] + m[3] * n[3],
    m[0] * n[4] + m[2] * n[5] + m[4],
    m[1] * n[4] + m[3] * n[5] + m[5],
  ];
}

export function apply(m: Matrix, [x, y]: Vec2): Vec2 {
  return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
}

/** Uniform scale factor of a transform (√|det|), used for stroke widths and radii. */
export function scaleFactor(m: Matrix): number {
  return Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2]));
}

/** Is the transform a similarity (rotation/uniform scale/translation, optionally mirrored)? */
export function isSimilarity(m: Matrix, tol = 1e-6): boolean {
  const sx = Math.hypot(m[0], m[1]);
  const sy = Math.hypot(m[2], m[3]);
  const dot = m[0] * m[2] + m[1] * m[3];
  const s = Math.max(sx, sy, 1e-12);
  return Math.abs(sx - sy) <= tol * s && Math.abs(dot) <= tol * s * s;
}

export function isMirroring(m: Matrix): boolean {
  return m[0] * m[3] - m[1] * m[2] < 0;
}

const DEG = Math.PI / 180;

export class TransformError extends Error {}

/**
 * Parse an SVG transform list: matrix, translate, scale, rotate (with an
 * optional centre), skewX, skewY — separated by spaces and/or commas.
 */
export function parseTransform(src: string | undefined): Matrix {
  if (!src || !src.trim()) return IDENTITY;
  const re = /\s*(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)\s*,?/gy;
  let m: Matrix = IDENTITY;
  let pos = 0;
  const s = src.trim();
  while (pos < s.length) {
    re.lastIndex = pos;
    const hit = re.exec(s);
    if (!hit) throw new TransformError(`Unsupported transform "${s.slice(pos, pos + 30)}"`);
    pos = re.lastIndex;
    const args = hit[2].trim() ? hit[2].trim().split(/[\s,]+/).map(Number) : [];
    if (!args.every(Number.isFinite)) throw new TransformError(`Invalid numbers in ${hit[1]}(${hit[2]})`);
    const need = (ok: boolean) => {
      if (!ok) throw new TransformError(`Wrong number of arguments in ${hit[1]}(${hit[2]})`);
    };
    let t: Matrix;
    switch (hit[1]) {
      case "matrix":
        need(args.length === 6);
        t = args as Matrix;
        break;
      case "translate":
        need(args.length === 1 || args.length === 2);
        t = [1, 0, 0, 1, args[0], args[1] ?? 0];
        break;
      case "scale":
        need(args.length === 1 || args.length === 2);
        t = [args[0], 0, 0, args[1] ?? args[0], 0, 0];
        break;
      case "rotate": {
        need(args.length === 1 || args.length === 3);
        const c = Math.cos(args[0] * DEG);
        const sn = Math.sin(args[0] * DEG);
        const r: Matrix = [c, sn, -sn, c, 0, 0];
        if (args.length === 3) {
          const [, cx, cy] = args;
          t = multiply(multiply([1, 0, 0, 1, cx, cy], r), [1, 0, 0, 1, -cx, -cy]);
        } else t = r;
        break;
      }
      case "skewX":
        need(args.length === 1);
        t = [1, 0, Math.tan(args[0] * DEG), 1, 0, 0];
        break;
      default:
        need(args.length === 1);
        t = [1, Math.tan(args[0] * DEG), 0, 1, 0, 0];
    }
    m = multiply(m, t);
  }
  return m;
}
