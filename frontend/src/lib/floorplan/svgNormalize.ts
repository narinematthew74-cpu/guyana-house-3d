/**
 * SvgDocument → NormalizedPlan: walk the SVG tree, apply every (nested)
 * transform, resolve stroke/fill, flatten curves, and emit source-independent
 * primitives in drawing units (the root user space, y down). Nothing after
 * this step looks at SVG syntax.
 */
import type { Vec2 } from "../houseModel";
import { FLOOR_PLAN_LIMITS } from "./limits";
import type { NormalizedPlan, PlanArc, PlanCircle, PlanPath, PlanRole, PlanText, PlanUnits, UnsupportedItem } from "./normalizedPlan";
import { type Matrix, IDENTITY, TransformError, apply, isSimilarity, multiply, parseTransform, scaleFactor } from "./svgTransform";
import { type PathPiece, PathError, arcCenter, cubicAt, flattenPiece, parsePathData } from "./svgPath";
import { LENGTH_UNIT_METRES, type SvgDocument, SvgImportError, localName, parseDeclarations } from "./svgDocument";
import { type XmlElement, textContent } from "./xml";

// ---------------------------------------------------------------------------
// Roles from names (documented vocabulary; whole words only)
// ---------------------------------------------------------------------------

const ROLE_WORDS: Record<string, PlanRole> = {
  wall: "wall",
  walls: "wall",
  door: "door",
  doors: "door",
  window: "window",
  windows: "window",
  glaz: "window",
  glazing: "window",
  room: "room",
  rooms: "room",
  dimension: "dimension",
  dimensions: "dimension",
  dim: "dimension",
  dims: "dimension",
};

/** Attributes whose words mark a role: id, class, Inkscape layer label, data-layer, data-role. */
const ROLE_ATTRS = ["data-role", "data-layer", "inkscape:label", "id", "class"];

/**
 * The role an element's own names give it: null (none), a role, or
 * "ambiguous" when its names mention two different roles.
 */
export function roleFromNames(attrs: Record<string, string>): PlanRole | null | "ambiguous" {
  const found = new Set<PlanRole>();
  for (const a of ROLE_ATTRS) {
    const v = attrs[a];
    if (!v) continue;
    for (const raw of v.toLowerCase().split(/[^a-z0-9]+/)) {
      const word = raw.replace(/\d+$/, "");
      const role = ROLE_WORDS[word];
      if (role) found.add(role);
    }
  }
  if (found.size > 1) return "ambiguous";
  return found.size ? [...found][0] : null;
}

// ---------------------------------------------------------------------------

const SKIP_SILENTLY = new Set(["metadata", "title", "desc", "style", "namedview", "defs", "symbol", "clipPath", "mask", "pattern", "marker", "linearGradient", "radialGradient", "filter"]);
const UNSUPPORTED: Record<string, string> = {
  script: "scripts are never run",
  foreignObject: "embedded HTML is not read",
  image: "raster images are not read (and never loaded)",
  use: "references to other elements (<use>) are not expanded",
  svg: "nested <svg> viewports are not supported",
  textPath: "text on a path is not supported",
  switch: "conditional content is not supported",
};
const CONTAINERS = new Set(["g", "a"]);
const INHERITED = ["stroke", "stroke-width", "fill", "vector-effect"] as const;

interface Ctx {
  m: Matrix;
  style: Record<string, string>;
  role: PlanRole | null;
  symbol: string;
}

export function normalizeSvgGeometry(doc: SvgDocument): NormalizedPlan {
  const paths: PlanPath[] = [];
  const arcs: PlanArc[] = [];
  const circles: PlanCircle[] = [];
  const texts: PlanText[] = [];
  const warnings = [...doc.warnings];
  const unsupported = new Map<string, UnsupportedItem>();
  let nextId = 0;
  let elIndex = 0;
  let points = 0;
  let hidden = 0;
  let clipped = 0;
  let ambiguous = 0;
  let nonScaling = 0;
  let degenerate = 0;

  const report = (element: string, reason: string) => {
    const u = unsupported.get(element) ?? { element, count: 0, reason };
    u.count++;
    unsupported.set(element, u);
  };
  const addPoints = (k: number) => {
    points += k;
    if (points > FLOOR_PLAN_LIMITS.maxPoints) {
      throw new SvgImportError(`The drawing has more than ${FLOOR_PLAN_LIMITS.maxPoints} points after flattening curves.`);
    }
  };

  // The root viewBox maps drawing units to the viewport; drawing units ARE the
  // viewBox user space, so the root starts from the identity.
  const rootStyle = resolveStyle(doc, doc.root, {});

  const visit = (el: XmlElement, parent: Ctx) => {
    const index = elIndex++;
    const name = localName(el.name);
    if (SKIP_SILENTLY.has(name)) return;
    if (UNSUPPORTED[name] && el !== doc.root) {
      report(name, UNSUPPORTED[name]);
      return;
    }
    const style = resolveStyle(doc, el, parent.style);
    if (style.display === "none" || style.visibility === "hidden") {
      hidden++;
      return;
    }
    let m = parent.m;
    if (el !== doc.root) {
      try {
        m = multiply(parent.m, parseTransform(el.attrs.transform));
      } catch (e) {
        if (e instanceof TransformError) {
          report(name, `unsupported transform: ${e.message}`);
          return;
        }
        throw e;
      }
    }
    if (el.attrs["clip-path"]) clipped++;
    const own = roleFromNames(el.attrs);
    if (own === "ambiguous") ambiguous++;
    const role = own && own !== "ambiguous" ? own : own === "ambiguous" ? null : parent.role;
    const isContainer = el === doc.root || CONTAINERS.has(name);
    const symbol = own && own !== "ambiguous" ? `${name}#${index}` : isContainer && el !== doc.root ? `${name}#${index}` : parent.symbol;
    const ctx: Ctx = { m, style, role: own === "ambiguous" ? null : role, symbol };
    const src = `<${name}${el.attrs.id ? ` id="${el.attrs.id}"` : ""}>`;

    const stroke = (): number | null => {
      if (!style.stroke || style.stroke === "none") return null;
      const w = style["stroke-width"] === undefined ? 1 : Number.parseFloat(style["stroke-width"]);
      if (!Number.isFinite(w) || w <= 0) return null;
      if (style["vector-effect"] === "non-scaling-stroke") {
        nonScaling++;
        return null;
      }
      return w * scaleFactor(m);
    };
    const filled = () => style.fill !== "none";
    const base = () => ({ id: `p${++nextId}`, role: ctx.role, symbol: ctx.symbol, source: src });
    const pushPath = (pts: Vec2[], closed: boolean, compound?: string) => {
      const clean = dedupeConsecutive(pts.map((p) => apply(m, p)));
      if (closed && clean.length > 1 && samePoint(clean[0], clean[clean.length - 1])) clean.pop();
      if (clean.length < 2) {
        degenerate++;
        return;
      }
      addPoints(clean.length);
      paths.push({ ...base(), kind: "path", points: clean, closed: closed && clean.length > 2, stroke: stroke(), filled: closed && filled(), ...(compound ? { compound } : {}) });
    };
    const num = (k: string, d = 0) => {
      const v = el.attrs[k];
      if (v === undefined) return d;
      const x = Number.parseFloat(v);
      return Number.isFinite(x) ? x : Number.NaN;
    };
    const bad = (why: string) => report(name, `malformed element skipped: ${why}`);

    switch (name) {
      case "line": {
        const v = [num("x1"), num("y1"), num("x2"), num("y2")];
        if (!v.every(Number.isFinite)) return bad("non-numeric coordinates");
        pushPath([[v[0], v[1]], [v[2], v[3]]], false);
        return;
      }
      case "polyline":
      case "polygon": {
        const nums = (el.attrs.points ?? "").trim().split(/[\s,]+/).filter(Boolean).map(Number);
        if (nums.length < 4 || nums.length % 2 || !nums.every(Number.isFinite)) return bad("invalid points list");
        const pts: Vec2[] = [];
        for (let k = 0; k < nums.length; k += 2) pts.push([nums[k], nums[k + 1]]);
        pushPath(pts, name === "polygon");
        return;
      }
      case "rect": {
        const x = num("x");
        const y = num("y");
        const w = num("width", Number.NaN);
        const h = num("height", Number.NaN);
        if (![x, y, w, h].every(Number.isFinite) || w <= 0 || h <= 0) return bad("invalid position or size");
        if (num("rx") > 0 || num("ry") > 0) warnings.push(`Rounded corners on ${src} were ignored (treated as a sharp rectangle).`);
        pushPath([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], true);
        return;
      }
      case "circle":
      case "ellipse": {
        const cx = num("cx");
        const cy = num("cy");
        const rx = name === "circle" ? num("r", Number.NaN) : num("rx", Number.NaN);
        const ry = name === "circle" ? rx : num("ry", Number.NaN);
        if (![cx, cy, rx, ry].every(Number.isFinite) || rx <= 0 || ry <= 0) return bad("invalid centre or radius");
        if (Math.abs(rx - ry) <= 1e-9 * rx && isSimilarity(m)) {
          addPoints(1);
          circles.push({ ...base(), kind: "circle", center: apply(m, [cx, cy]), radius: rx * scaleFactor(m) });
        } else {
          const n = FLOOR_PLAN_LIMITS.curveSegments * 2;
          const pts: Vec2[] = [];
          for (let k = 0; k < n; k++) pts.push([cx + rx * Math.cos((2 * Math.PI * k) / n), cy + ry * Math.sin((2 * Math.PI * k) / n)]);
          pushPath(pts, true);
        }
        return;
      }
      case "path": {
        let subpaths;
        try {
          subpaths = parsePathData(el.attrs.d ?? "", FLOOR_PLAN_LIMITS.maxPathCommands);
        } catch (e) {
          if (e instanceof PathError) return bad(e.message);
          throw e;
        }
        const compound = subpaths.length > 1 ? `c${index}` : undefined;
        for (const sp of subpaths) {
          const pts: Vec2[] = [sp.start];
          for (const piece of sp.pieces) {
            const arc = circularArc(piece, m);
            if (arc) {
              addPoints(1);
              arcs.push({ ...base(), kind: "arc", ...arc });
            }
            const segs = piece.type === "arc" ? Math.max(4, Math.ceil((Math.abs(arcCenter(piece).dtheta) / Math.PI) * FLOOR_PLAN_LIMITS.curveSegments)) : FLOOR_PLAN_LIMITS.curveSegments;
            pts.push(...flattenPiece(piece, segs));
          }
          pushPath(pts, sp.closed, compound);
        }
        return;
      }
      case "text": {
        for (const c of el.children) if (typeof c !== "string" && localName(c.name) === "textPath") report("textPath", UNSUPPORTED.textPath);
        const x = Number.parseFloat((el.attrs.x ?? "0").trim().split(/[\s,]+/)[0]);
        const y = Number.parseFloat((el.attrs.y ?? "0").trim().split(/[\s,]+/)[0]);
        const content = collectText(el).replace(/\s+/g, " ").trim().slice(0, FLOOR_PLAN_LIMITS.maxTextLength);
        if (!content) return;
        if (!Number.isFinite(x) || !Number.isFinite(y)) return bad("invalid text position");
        texts.push({ ...base(), kind: "text", text: content, at: apply(m, [x, y]) });
        return;
      }
      default:
        if (!isContainer) {
          report(name, UNSUPPORTED[name] ?? "not a supported SVG drawing element");
          return;
        }
        for (const c of el.children) if (typeof c !== "string") visit(c, ctx);
    }
  };

  visit(doc.root, { m: IDENTITY, style: rootStyle, role: null, symbol: "root" });

  if (degenerate) warnings.push(`${degenerate} zero-length shape(s) were skipped.`);
  if (hidden) warnings.push(`${hidden} hidden element(s) (display:none / visibility:hidden) were skipped.`);
  if (clipped) warnings.push(`${clipped} element(s) use a clip-path; clipping is ignored, so their full geometry was read.`);
  if (ambiguous) warnings.push(`${ambiguous} element(s) have names that mention more than one role (e.g. "wall" and "door"); those names were ignored.`);
  if (nonScaling) warnings.push(`${nonScaling} element(s) use non-scaling strokes; their stroke width can't be measured and was ignored.`);

  return {
    source: { format: "svg", fileName: doc.fileName, bytes: doc.bytes, elements: doc.elements },
    units: planUnits(doc),
    paths,
    arcs,
    circles,
    texts,
    bounds: boundsOf(paths, arcs, circles, texts),
    unsupported: [...unsupported.values()].sort((a, b) => a.element.localeCompare(b.element)),
    warnings,
  };
}

function collectText(el: XmlElement): string {
  // tspans become separate words; textPath is reported elsewhere.
  return el.children.map((c) => (typeof c === "string" ? c : localName(c.name) === "textPath" ? "" : ` ${textContent(c)} `)).join("");
}

/** Presentation attribute < class rule < inline style; the four stroke/fill properties inherit. */
function resolveStyle(doc: SvgDocument, el: XmlElement, parent: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const k of INHERITED) if (parent[k] !== undefined) out[k] = parent[k];
  for (const k of [...INHERITED, "display", "visibility"]) if (el.attrs[k] !== undefined) out[k] = el.attrs[k];
  for (const cls of (el.attrs.class ?? "").split(/\s+/)) Object.assign(out, doc.classStyles[cls] ?? {});
  if (el.attrs.style) Object.assign(out, parseDeclarations(el.attrs.style));
  return out;
}

/**
 * A piece that is a circular arc under this transform → arc primitive:
 * SVG arcs with rx = ry under a similarity transform, and Bézier curves
 * whose points all lie on one circle (to 0.5 % of the radius).
 */
function circularArc(piece: PathPiece, m: Matrix): Omit<PlanArc, "id" | "role" | "symbol" | "source" | "kind"> | null {
  if (piece.type === "line") return null;
  if (piece.type === "arc") {
    const c = arcCenter(piece);
    if (Math.abs(c.rx - c.ry) > 1e-6 * c.rx || !isSimilarity(m)) return null;
    return {
      center: apply(m, c.center),
      radius: c.rx * scaleFactor(m),
      start: apply(m, piece.from),
      end: apply(m, piece.to),
      sweepDeg: Math.abs((c.dtheta * 180) / Math.PI),
    };
  }
  const samples = [0, 0.25, 0.5, 0.75, 1].map((t) => apply(m, cubicAt(piece, t)));
  const center = circumcenter(samples[0], samples[2], samples[4]);
  if (!center) return null;
  const r = Math.hypot(samples[0][0] - center[0], samples[0][1] - center[1]);
  if (!(r > 0) || samples.some((p) => Math.abs(Math.hypot(p[0] - center[0], p[1] - center[1]) - r) > 0.005 * r)) return null;
  let sweep = 0;
  for (let k = 1; k < samples.length; k++) {
    const a0 = Math.atan2(samples[k - 1][1] - center[1], samples[k - 1][0] - center[0]);
    const a1 = Math.atan2(samples[k][1] - center[1], samples[k][0] - center[0]);
    let d = a1 - a0;
    while (d > Math.PI) d -= 2 * Math.PI;
    while (d < -Math.PI) d += 2 * Math.PI;
    sweep += d;
  }
  return { center, radius: r, start: apply(m, piece.from), end: apply(m, piece.to), sweepDeg: Math.abs((sweep * 180) / Math.PI) };
}

function circumcenter(a: Vec2, b: Vec2, c: Vec2): Vec2 | null {
  const d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]));
  const scale = Math.max(Math.hypot(b[0] - a[0], b[1] - a[1]), Math.hypot(c[0] - a[0], c[1] - a[1]));
  if (Math.abs(d) < 1e-9 * scale * scale) return null;
  const a2 = a[0] ** 2 + a[1] ** 2;
  const b2 = b[0] ** 2 + b[1] ** 2;
  const c2 = c[0] ** 2 + c[1] ** 2;
  return [(a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d, (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d];
}

function samePoint(a: Vec2, b: Vec2): boolean {
  return Math.abs(a[0] - b[0]) <= 1e-9 * (1 + Math.abs(a[0])) && Math.abs(a[1] - b[1]) <= 1e-9 * (1 + Math.abs(a[1]));
}

function dedupeConsecutive(pts: Vec2[]): Vec2[] {
  const out: Vec2[] = [];
  for (const p of pts) if (!out.length || !samePoint(out[out.length - 1], p)) out.push(p);
  return out;
}

function boundsOf(paths: PlanPath[], arcs: PlanArc[], circles: PlanCircle[], texts: PlanText[]): NormalizedPlan["bounds"] {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const add = ([x, y]: Vec2, r = 0) => {
    minX = Math.min(minX, x - r);
    minY = Math.min(minY, y - r);
    maxX = Math.max(maxX, x + r);
    maxY = Math.max(maxY, y + r);
  };
  for (const p of paths) p.points.forEach((q) => add(q));
  for (const a of arcs) {
    add(a.start);
    add(a.end);
  }
  for (const c of circles) add(c.center, c.radius);
  for (const t of texts) add(t.at);
  return Number.isFinite(minX) ? { minX, minY, maxX, maxY } : null;
}

// ---------------------------------------------------------------------------
// Units and declared scale
// ---------------------------------------------------------------------------

const PLAN_UNIT_METRES: Record<string, number> = { mm: 0.001, cm: 0.01, m: 1, in: 0.0254, ft: 0.3048 };

/**
 * Paper size and the (optional) declared real-world scale.
 *
 * Declared scale — the file must say it explicitly, on the root <svg>:
 *  - data-plan-units="mm|cm|m|in|ft": one drawing unit is one such unit in
 *    reality (a 1:1 "model space" export), or
 *  - data-plan-scale="1:N" together with a physical width/height (mm, cm, in,
 *    pt, pc) and a viewBox: real size = paper size × N.
 * Physical width/height alone only give the PAPER size and are never used as
 * the building's size.
 */
export function planUnits(doc: SvgDocument): PlanUnits {
  let paper: number | null = null;
  const w = doc.width;
  if (w && w.unit && w.unit !== "px" && doc.viewBox && w.value > 0) paper = (w.value * LENGTH_UNIT_METRES[w.unit]) / doc.viewBox.width;

  const unitsAttr = doc.root.attrs["data-plan-units"]?.trim().toLowerCase();
  const scaleAttr = doc.root.attrs["data-plan-scale"]?.trim();
  const candidates: { value: number; basis: string }[] = [];
  let error: string | null = null;
  if (unitsAttr !== undefined) {
    const v = PLAN_UNIT_METRES[unitsAttr];
    if (v) candidates.push({ value: v, basis: `data-plan-units="${unitsAttr}": one drawing unit = 1 ${unitsAttr}` });
    else error = `data-plan-units="${unitsAttr}" is not one of mm, cm, m, in, ft.`;
  }
  if (scaleAttr !== undefined) {
    const m = /^1\s*:\s*(\d+(?:\.\d+)?)$/.exec(scaleAttr);
    if (!m || !(Number(m[1]) > 0)) error = `data-plan-scale="${scaleAttr}" must look like "1:100".`;
    else if (paper === null) error = `data-plan-scale="${scaleAttr}" needs the drawing's width in mm/cm/in (and a viewBox) to know the paper size.`;
    else candidates.push({ value: paper * Number(m[1]), basis: `data-plan-scale="${scaleAttr}" × paper width ${w!.value}${w!.unit}` });
  }
  if (!error && candidates.length === 2 && Math.abs(candidates[0].value - candidates[1].value) > 0.005 * candidates[0].value) {
    error = "data-plan-units and data-plan-scale disagree.";
  }
  const chosen = error ? null : (candidates[0] ?? null);
  return {
    paperMetresPerUnit: paper,
    declaredMetresPerUnit: chosen?.value ?? null,
    declaredBasis: chosen?.basis ?? null,
    declarationError: error,
  };
}
