/**
 * The drawing package: a project's plans are a set of related sheets
 * (floor plans per level, elevations, sections, roof, site, fence, drainage),
 * not one isolated floor plan. A future AI step will read the package as a
 * whole; today only an SVG ground-floor plan can be read (by the
 * deterministic importer in lib/floorplan), so the package records which
 * sheets were used and nothing else.
 *
 * Only metadata is stored in the ProjectModel (file name, format, hash,
 * what the sheet was used for) — never the file contents.
 */
import type { LevelId } from "./levels";

export type DrawingCategory = "floor-plan" | "elevation" | "section" | "roof-plan" | "site-plan" | "fence-plan" | "drainage-plan" | "other";
export type DrawingFormat = "svg" | "pdf" | "png" | "jpg";

export interface DrawingSheet {
  id: string;
  category: DrawingCategory;
  /** Floor plans only: which level the sheet shows. */
  level: LevelId | null;
  fileName: string | null;
  format: DrawingFormat;
  /** When the sheet was added (ISO). */
  addedAt: string;
  /** FNV-1a hash of the file text, when known (same as HouseModel.source.contentHash). */
  contentHash: string | null;
  /** What the app built from the sheet ("house" = the HouseModel), or null if it was not read. */
  usedFor: "house" | null;
}

export interface DrawingPackage {
  sheets: DrawingSheet[];
}

/** A slot in the package UI. `supported` = the app can read this sheet today. */
export interface DrawingSlot {
  id: string;
  category: DrawingCategory;
  level: LevelId | null;
  label: string;
  group: "Floor plans" | "Elevations & sections" | "Roof & site";
  supported: boolean;
  /** Shown when unsupported. */
  note?: string;
}

const LATER = "Not supported yet — planned for the AI Plan Assistant.";

export const DRAWING_SLOTS: DrawingSlot[] = [
  { id: "floor-ground", category: "floor-plan", level: "ground", label: "Ground floor plan", group: "Floor plans", supported: true },
  { id: "floor-first", category: "floor-plan", level: "first", label: "First floor plan", group: "Floor plans", supported: false, note: "Upper floors are not supported yet." },
  { id: "floor-second", category: "floor-plan", level: "second", label: "Second floor plan", group: "Floor plans", supported: false, note: "Upper floors are not supported yet." },
  { id: "elevations", category: "elevation", level: null, label: "Elevations", group: "Elevations & sections", supported: false, note: LATER },
  { id: "sections", category: "section", level: null, label: "Sections", group: "Elevations & sections", supported: false, note: LATER },
  { id: "roof", category: "roof-plan", level: null, label: "Roof plan", group: "Roof & site", supported: false, note: LATER },
  { id: "site", category: "site-plan", level: null, label: "Site / yard plan", group: "Roof & site", supported: false, note: "Use the Map to draw your lot for now." },
  { id: "fence", category: "fence-plan", level: null, label: "Fence plan", group: "Roof & site", supported: false, note: "Use the Yard tools for now." },
  { id: "drainage", category: "drainage-plan", level: null, label: "Drainage plan", group: "Roof & site", supported: false, note: LATER },
  { id: "other", category: "other", level: null, label: "Other drawings", group: "Roof & site", supported: false, note: LATER },
];

/** File formats and whether the app can read them today. */
export const DRAWING_FORMATS: { format: DrawingFormat; label: string; supported: boolean; note: string }[] = [
  { format: "svg", label: "SVG", supported: true, note: "Floor plans with named wall / door / window layers." },
  { format: "pdf", label: "PDF", supported: false, note: "Not supported yet." },
  { format: "png", label: "PNG", supported: false, note: "Not supported yet (needs plan recognition)." },
  { format: "jpg", label: "JPG", supported: false, note: "Not supported yet (needs plan recognition)." },
];

export const DRAWING_CATEGORIES: readonly DrawingCategory[] = ["floor-plan", "elevation", "section", "roof-plan", "site-plan", "fence-plan", "drainage-plan", "other"];

/** The file format from a file name, or null when it isn't one of the four. */
export function drawingFormatOf(fileName: string): DrawingFormat | null {
  const ext = fileName.toLowerCase().split(".").pop() ?? "";
  if (ext === "svg") return "svg";
  if (ext === "pdf") return "pdf";
  if (ext === "png") return "png";
  if (ext === "jpg" || ext === "jpeg") return "jpg";
  return null;
}

/**
 * The package with an imported floor plan recorded for `level` (replacing
 * any earlier sheet for that level). Nothing else in the package changes.
 */
export function withFloorPlanSheet(
  pkg: DrawingPackage | null | undefined,
  sheet: { level: LevelId; fileName: string | null; contentHash: string | null; addedAt: string },
): DrawingPackage {
  const others = (pkg?.sheets ?? []).filter((s) => !(s.category === "floor-plan" && s.level === sheet.level));
  return {
    sheets: [
      ...others,
      {
        id: `sheet-floor-${sheet.level}`,
        category: "floor-plan",
        level: sheet.level,
        fileName: sheet.fileName,
        format: "svg",
        addedAt: sheet.addedAt,
        contentHash: sheet.contentHash,
        usedFor: "house",
      },
    ],
  };
}

export function validateDrawingPackage(pkg: unknown): string[] {
  const e: string[] = [];
  if (!pkg || typeof pkg !== "object" || !Array.isArray((pkg as DrawingPackage).sheets)) return ["drawings.sheets must be a list"];
  const ids = new Set<string>();
  (pkg as DrawingPackage).sheets.forEach((s, i) => {
    const at = `drawings.sheets[${i}]`;
    if (!s || typeof s !== "object") return e.push(`${at} must be an object`);
    if (typeof s.id !== "string" || !s.id) e.push(`${at}.id is required`);
    else if (ids.has(s.id)) e.push(`${at}.id "${s.id}" is repeated`);
    else ids.add(s.id);
    if (!DRAWING_CATEGORIES.includes(s.category)) e.push(`${at}.category is not a known drawing category`);
    if (!DRAWING_FORMATS.some((f) => f.format === s.format)) e.push(`${at}.format must be svg, pdf, png or jpg`);
  });
  return e;
}
