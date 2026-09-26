/**
 * SVG path data (`d`) → subpaths made of straight lines, elliptical arcs and
 * Bézier curves, in the path's own (untransformed) coordinates.
 * Supports every path command (M L H V C S Q T A Z, absolute and relative).
 */
import type { Vec2 } from "../houseModel";

export type PathPiece =
  | { type: "line"; from: Vec2; to: Vec2 }
  | { type: "arc"; from: Vec2; to: Vec2; rx: number; ry: number; rotation: number; largeArc: boolean; sweep: boolean }
  | { type: "cubic"; from: Vec2; c1: Vec2; c2: Vec2; to: Vec2 };

export interface Subpath {
  start: Vec2;
  pieces: PathPiece[];
  closed: boolean;
}

export class PathError extends Error {}

const NUMBER = /[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/y;

export function parsePathData(d: string, maxCommands: number): Subpath[] {
  let i = 0;
  const n = d.length;
  const skip = () => {
    while (i < n && (d[i] === "," || /\s/.test(d[i]))) i++;
  };
  const num = (): number => {
    skip();
    NUMBER.lastIndex = i;
    const m = NUMBER.exec(d);
    if (!m) throw new PathError(`Expected a number at position ${i} of path data`);
    i += m[0].length;
    return Number(m[0]);
  };
  const flag = (): boolean => {
    skip();
    const c = d[i];
    if (c !== "0" && c !== "1") throw new PathError(`Expected an arc flag at position ${i}`);
    i++;
    return c === "1";
  };
  const hasNumber = () => {
    skip();
    return i < n && /[\d.+-]/.test(d[i]);
  };

  const subpaths: Subpath[] = [];
  let cur: Subpath | null = null;
  let p: Vec2 = [0, 0];
  let lastCtrl: Vec2 | null = null; // for S / T reflection
  let lastCmd = "";
  let commands = 0;

  const addPiece = (piece: PathPiece) => {
    if (!cur) cur = { start: p, pieces: [], closed: false };
    cur.pieces.push(piece);
  };

  skip();
  while (i < n) {
    skip();
    if (i >= n) break;
    let cmd = d[i];
    if (/[A-Za-z]/.test(cmd)) i++;
    else if (lastCmd && hasNumber()) cmd = lastCmd === "M" ? "L" : lastCmd === "m" ? "l" : lastCmd;
    else throw new PathError(`Unexpected "${d[i]}" at position ${i} of path data`);
    if (++commands > maxCommands) throw new PathError(`Path has more than ${maxCommands} commands`);
    const rel = cmd === cmd.toLowerCase();
    const at = (x: number, y: number): Vec2 => (rel ? [p[0] + x, p[1] + y] : [x, y]);
    const C = cmd.toUpperCase();
    switch (C) {
      case "M": {
        const to = at(num(), num());
        if (cur && (cur as Subpath).pieces.length) subpaths.push(cur);
        cur = { start: to, pieces: [], closed: false };
        p = to;
        lastCtrl = null;
        break;
      }
      case "L": {
        const to = at(num(), num());
        addPiece({ type: "line", from: p, to });
        p = to;
        lastCtrl = null;
        break;
      }
      case "H": {
        const x = num();
        const to: Vec2 = [rel ? p[0] + x : x, p[1]];
        addPiece({ type: "line", from: p, to });
        p = to;
        lastCtrl = null;
        break;
      }
      case "V": {
        const y = num();
        const to: Vec2 = [p[0], rel ? p[1] + y : y];
        addPiece({ type: "line", from: p, to });
        p = to;
        lastCtrl = null;
        break;
      }
      case "C": {
        const c1 = at(num(), num());
        const c2 = at(num(), num());
        const to = at(num(), num());
        addPiece({ type: "cubic", from: p, c1, c2, to });
        lastCtrl = c2;
        p = to;
        break;
      }
      case "S": {
        const c1: Vec2 = lastCtrl && /[CS]/i.test(lastCmd) ? [2 * p[0] - lastCtrl[0], 2 * p[1] - lastCtrl[1]] : p;
        const c2 = at(num(), num());
        const to = at(num(), num());
        addPiece({ type: "cubic", from: p, c1, c2, to });
        lastCtrl = c2;
        p = to;
        break;
      }
      case "Q":
      case "T": {
        const q: Vec2 =
          C === "Q" ? at(num(), num()) : lastCtrl && /[QT]/i.test(lastCmd) ? [2 * p[0] - lastCtrl[0], 2 * p[1] - lastCtrl[1]] : p;
        const to = at(num(), num());
        // Exact quadratic → cubic elevation.
        const c1: Vec2 = [p[0] + (2 / 3) * (q[0] - p[0]), p[1] + (2 / 3) * (q[1] - p[1])];
        const c2: Vec2 = [to[0] + (2 / 3) * (q[0] - to[0]), to[1] + (2 / 3) * (q[1] - to[1])];
        addPiece({ type: "cubic", from: p, c1, c2, to });
        lastCtrl = q;
        p = to;
        break;
      }
      case "A": {
        const rx = Math.abs(num());
        const ry = Math.abs(num());
        const rotation = num();
        const largeArc = flag();
        const sweep = flag();
        const to = at(num(), num());
        if (rx === 0 || ry === 0) addPiece({ type: "line", from: p, to });
        else addPiece({ type: "arc", from: p, to, rx, ry, rotation, largeArc, sweep });
        p = to;
        lastCtrl = null;
        break;
      }
      case "Z": {
        if (cur) {
          const c = cur as Subpath;
          if (p[0] !== c.start[0] || p[1] !== c.start[1]) c.pieces.push({ type: "line", from: p, to: c.start });
          c.closed = true;
          subpaths.push(c);
          p = c.start;
          cur = { start: p, pieces: [], closed: false };
        }
        lastCtrl = null;
        break;
      }
      default:
        throw new PathError(`Unknown path command "${cmd}"`);
    }
    lastCmd = cmd;
  }
  if (cur && (cur as Subpath).pieces.length) subpaths.push(cur);
  return subpaths;
}

/** Centre parameterisation of an SVG elliptical arc (SVG spec F.6.5), untransformed. */
export function arcCenter(a: Extract<PathPiece, { type: "arc" }>): {
  center: Vec2;
  rx: number;
  ry: number;
  theta1: number;
  dtheta: number;
} {
  const phi = (a.rotation * Math.PI) / 180;
  const cos = Math.cos(phi);
  const sin = Math.sin(phi);
  const dx = (a.from[0] - a.to[0]) / 2;
  const dy = (a.from[1] - a.to[1]) / 2;
  const x1 = cos * dx + sin * dy;
  const y1 = -sin * dx + cos * dy;
  let rx = a.rx;
  let ry = a.ry;
  const lambda = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry);
  if (lambda > 1) {
    rx *= Math.sqrt(lambda);
    ry *= Math.sqrt(lambda);
  }
  const num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1;
  const den = rx * rx * y1 * y1 + ry * ry * x1 * x1;
  let k = den === 0 ? 0 : Math.sqrt(Math.max(0, num / den));
  if (a.largeArc === a.sweep) k = -k;
  const cx1 = (k * rx * y1) / ry;
  const cy1 = (-k * ry * x1) / rx;
  const center: Vec2 = [cos * cx1 - sin * cy1 + (a.from[0] + a.to[0]) / 2, sin * cx1 + cos * cy1 + (a.from[1] + a.to[1]) / 2];
  const ang = (ux: number, uy: number, vx: number, vy: number) => {
    const s = Math.sign(ux * vy - uy * vx) || 1;
    const c = (ux * vx + uy * vy) / (Math.hypot(ux, uy) * Math.hypot(vx, vy) || 1);
    return s * Math.acos(Math.max(-1, Math.min(1, c)));
  };
  const theta1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry);
  let dtheta = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry);
  if (!a.sweep && dtheta > 0) dtheta -= 2 * Math.PI;
  if (a.sweep && dtheta < 0) dtheta += 2 * Math.PI;
  return { center, rx, ry, theta1, dtheta };
}

/** Points along a piece (excluding its start), untransformed. `segments` for curves. */
export function flattenPiece(piece: PathPiece, segments: number): Vec2[] {
  if (piece.type === "line") return [piece.to];
  if (piece.type === "cubic") {
    const out: Vec2[] = [];
    for (let k = 1; k <= segments; k++) out.push(cubicAt(piece, k / segments));
    return out;
  }
  const { center, rx, ry, theta1, dtheta } = arcCenter(piece);
  const phi = (piece.rotation * Math.PI) / 180;
  const out: Vec2[] = [];
  for (let k = 1; k < segments; k++) {
    const t = theta1 + (dtheta * k) / segments;
    const x = rx * Math.cos(t);
    const y = ry * Math.sin(t);
    out.push([center[0] + Math.cos(phi) * x - Math.sin(phi) * y, center[1] + Math.sin(phi) * x + Math.cos(phi) * y]);
  }
  out.push(piece.to);
  return out;
}

export function cubicAt(c: Extract<PathPiece, { type: "cubic" }>, t: number): Vec2 {
  const u = 1 - t;
  const a = u * u * u;
  const b = 3 * u * u * t;
  const d = 3 * u * t * t;
  const e = t * t * t;
  return [
    a * c.from[0] + b * c.c1[0] + d * c.c2[0] + e * c.to[0],
    a * c.from[1] + b * c.c1[1] + d * c.c2[1] + e * c.to[1],
  ];
}
