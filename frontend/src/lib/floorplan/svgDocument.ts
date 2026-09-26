/**
 * SVG ingestion: text → SvgDocument (safe XML tree + document-level facts:
 * viewBox, physical size, declared scale, simple CSS class rules).
 * No DOM, no network, no script. See lib/floorplan/xml.ts.
 */
import { type XmlElement, XmlError, parseXml, textContent } from "./xml";
import { FLOOR_PLAN_LIMITS } from "./limits";

export interface SvgLength {
  value: number;
  /** "" = user units (px). */
  unit: "" | "px" | "pt" | "pc" | "mm" | "cm" | "in";
}

export interface SvgDocument {
  root: XmlElement;
  fileName: string | null;
  bytes: number;
  elements: number;
  viewBox: { x: number; y: number; width: number; height: number } | null;
  width: SvgLength | null;
  height: SvgLength | null;
  /** `.class { prop: value }` rules from <style> elements (only simple class selectors). */
  classStyles: Record<string, Record<string, string>>;
  warnings: string[];
}

export class SvgImportError extends Error {
  constructor(
    message: string,
    readonly details: string[] = [],
  ) {
    super(message);
    this.name = "SvgImportError";
  }
}

/** Metres per unit for CSS/SVG absolute length units. */
export const LENGTH_UNIT_METRES: Record<Exclude<SvgLength["unit"], "">, number> = {
  px: 0.0254 / 96,
  pt: 0.0254 / 72,
  pc: 0.0254 / 6,
  mm: 0.001,
  cm: 0.01,
  in: 0.0254,
};

export function parseLength(v: string | undefined): SvgLength | null | "unsupported" {
  if (v === undefined || v.trim() === "") return null;
  const m = /^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(px|pt|pc|mm|cm|in)?\s*$/.exec(v);
  if (!m) return "unsupported";
  return { value: Number(m[1]), unit: (m[2] ?? "") as SvgLength["unit"] };
}

export function parseSvg(text: string, fileName: string | null = null): SvgDocument {
  const bytes = new TextEncoder().encode(text).length;
  if (bytes > FLOOR_PLAN_LIMITS.maxBytes) {
    throw new SvgImportError(`The file is ${(bytes / 1024 / 1024).toFixed(1)} MB; the limit is ${FLOOR_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.`);
  }
  let root: XmlElement;
  try {
    root = parseXml(text, { maxBytes: FLOOR_PLAN_LIMITS.maxBytes, maxElements: FLOOR_PLAN_LIMITS.maxElements, maxDepth: FLOOR_PLAN_LIMITS.maxDepth });
  } catch (e) {
    if (e instanceof XmlError) throw new SvgImportError(`This is not a readable SVG file: ${e.message}.`);
    throw e;
  }
  if (localName(root.name) !== "svg") throw new SvgImportError(`This is not an SVG file (the root element is <${root.name}>, not <svg>).`);

  const warnings: string[] = [];
  let elements = 0;
  const count = (el: XmlElement) => {
    elements++;
    for (const c of el.children) if (typeof c !== "string") count(c);
  };
  count(root);

  let viewBox: SvgDocument["viewBox"] = null;
  if (root.attrs.viewBox !== undefined) {
    const v = root.attrs.viewBox.trim().split(/[\s,]+/).map(Number);
    if (v.length === 4 && v.every(Number.isFinite) && v[2] > 0 && v[3] > 0) viewBox = { x: v[0], y: v[1], width: v[2], height: v[3] };
    else warnings.push(`The viewBox "${root.attrs.viewBox}" is invalid and was ignored.`);
  }
  const width = parseLength(root.attrs.width);
  const height = parseLength(root.attrs.height);
  if (width === "unsupported" || height === "unsupported") {
    warnings.push("The drawing's width/height use units the importer doesn't support (e.g. %); its paper size is unknown.");
  }

  return {
    root,
    fileName,
    bytes,
    elements,
    viewBox,
    width: width === "unsupported" ? null : width,
    height: height === "unsupported" ? null : height,
    classStyles: collectClassStyles(root, warnings),
    warnings,
  };
}

export function localName(name: string): string {
  const i = name.indexOf(":");
  return i === -1 ? name : name.slice(i + 1);
}

/** Minimal CSS: `.a { k: v }` and `.a, .b { … }` only. Anything else is reported and ignored. */
function collectClassStyles(root: XmlElement, warnings: string[]): Record<string, Record<string, string>> {
  const out: Record<string, Record<string, string>> = {};
  let unsupported = 0;
  const visit = (el: XmlElement) => {
    if (localName(el.name) === "style") {
      const css = textContent(el).replace(/\/\*[\s\S]*?\*\//g, "");
      const rule = /([^{}]+)\{([^{}]*)\}/g;
      let m: RegExpExecArray | null;
      while ((m = rule.exec(css))) {
        const selectors = m[1].split(",").map((s) => s.trim());
        const decls = parseDeclarations(m[2]);
        for (const sel of selectors) {
          if (/^\.[\w-]+$/.test(sel)) out[sel.slice(1)] = { ...(out[sel.slice(1)] ?? {}), ...decls };
          else unsupported++;
        }
      }
      return;
    }
    for (const c of el.children) if (typeof c !== "string") visit(c);
  };
  visit(root);
  if (unsupported) warnings.push(`${unsupported} CSS rule(s) with selectors other than a single class were ignored.`);
  return out;
}

export function parseDeclarations(s: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const part of s.split(";")) {
    const k = part.indexOf(":");
    if (k === -1) continue;
    const key = part.slice(0, k).trim().toLowerCase();
    const val = part.slice(k + 1).trim();
    if (key) out[key] = val;
  }
  return out;
}
