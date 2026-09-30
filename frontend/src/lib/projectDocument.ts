/**
 * The saved form of a project: a versioned envelope around ProjectModel.
 *
 *   {
 *     "kind": "guyana-house-3d/project",
 *     "projectSchemaVersion": 1,
 *     "savedAt": "2026-09-24T…Z",
 *     "project": { …ProjectModel… }
 *   }
 *
 * Reading a document (from storage or an imported file):
 *   1. JSON.parse only — nothing in a file is ever executed.
 *   2. Detect the version. A bare ProjectModel (e.g. data/sample-project
 *      style, pre-Milestone-6 exports) is version 0.
 *   3. Refuse versions newer than this app understands (never downgrade).
 *   4. Run migrations one version at a time (MIGRATIONS[v] upgrades v → v+1).
 *   5. Check the structure (types, finite numbers), then the model rules
 *      (validateProjectModel). Any failure → ProjectLoadError; the stored
 *      data is left untouched.
 * Unknown fields are kept as they are, so data written by a newer minor
 * version or another tool is not silently discarded.
 */
import type { ProjectModel } from "./projectModel";
import { GROUND_FINISHES, validateProjectModel } from "./projectModel";
import { DEFAULT_SELECTION, MATERIAL_PRESETS, type MaterialSelection, type Surface } from "./materials";
import { DEFAULT_YARD_OPTIONS, YARD_CHOICES, type YardOptions } from "./yardPresets";

export const PROJECT_FILE_KIND = "guyana-house-3d/project";
/**
 * History:
 *  1 — Milestone 6: first versioned format.
 *  2 — Milestone 7: parcels carry provenance (and may carry WGS84 geometry,
 *      calculated/supplied measures); terrain may be a stored DEM grid.
 */
export const PROJECT_SCHEMA_VERSION = 2;
/** Imported files larger than this are refused before parsing. */
export const MAX_PROJECT_BYTES = 5 * 1024 * 1024;

export interface ProjectDocument {
  kind: typeof PROJECT_FILE_KIND;
  projectSchemaVersion: number;
  savedAt: string;
  project: ProjectModel;
  [extra: string]: unknown;
}

export type ProjectLoadErrorCode = "not-json" | "too-large" | "not-a-project" | "too-new" | "invalid" | "not-found";

export class ProjectLoadError extends Error {
  constructor(
    readonly code: ProjectLoadErrorCode,
    message: string,
    readonly details: string[] = [],
  ) {
    super(message);
    this.name = "ProjectLoadError";
  }
}

export interface LoadedProject {
  project: ProjectModel;
  /** Version the data was stored in (0 = bare ProjectModel). */
  fromVersion: number;
  /** Non-fatal issues, e.g. a material id this version doesn't know. */
  warnings: string[];
  savedAt: string | null;
}

type Json = Record<string, unknown>;

/**
 * Migrations: MIGRATIONS[v] turns a version-v document into version v+1.
 * Add one entry per schema change; never edit an existing migration.
 */
export const MIGRATIONS: Record<number, (doc: Json) => Json> = {
  // v0 → v1: a bare ProjectModel becomes the project inside an envelope.
  0: (bare) => ({ kind: PROJECT_FILE_KIND, projectSchemaVersion: 1, savedAt: null, project: bare }),
  // v1 → v2: give existing parcels explicit provenance. Only DEMO-001 existed
  // in v1 (non-authoritative); anything else is kept but marked unverified.
  1: (doc) => {
    const project = isObject(doc.project) ? { ...doc.project } : doc.project;
    if (isObject(project) && isObject(project.site) && isObject(project.site.parcel) && !isObject(project.site.parcel.provenance)) {
      const parcel = project.site.parcel;
      const demo = parcel.status === "demo";
      project.site = {
        ...project.site,
        parcel: {
          ...parcel,
          provenance: {
            provider: demo ? "demo" : "unknown",
            dataset: demo ? "DEMO-001 development lot" : String((isObject(parcel.source) && parcel.source.name) || "unknown"),
            sourceId: typeof parcel.id === "string" ? parcel.id : null,
            retrievedAt: null,
            version: null,
            licence: null,
            attribution: null,
            authoritative: false,
          },
        },
      };
    }
    return { ...doc, projectSchemaVersion: 2, project };
  },
};

export function createProjectDocument(project: ProjectModel, savedAt = new Date().toISOString()): ProjectDocument {
  return { kind: PROJECT_FILE_KIND, projectSchemaVersion: PROJECT_SCHEMA_VERSION, savedAt, project };
}

export function serializeProjectDocument(doc: ProjectDocument): string {
  return JSON.stringify(doc, null, 2);
}

/** Parse the text of a stored or imported project. */
export function parseProjectText(text: string, maxBytes = MAX_PROJECT_BYTES): LoadedProject {
  if (text.length > maxBytes) throw new ProjectLoadError("too-large", `The file is larger than ${Math.round(maxBytes / 1024 / 1024)} MB.`);
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new ProjectLoadError("not-json", "The file is not valid JSON.");
  }
  return readProjectDocument(raw);
}

/** Migrate and validate already-parsed JSON. */
export function readProjectDocument(raw: unknown, targetVersion = PROJECT_SCHEMA_VERSION): LoadedProject {
  if (!isObject(raw)) throw new ProjectLoadError("not-a-project", "This is not a Guyana House 3D project file.");
  let doc: Json;
  let version: number;
  if (raw.kind === PROJECT_FILE_KIND) {
    version = raw.projectSchemaVersion as number;
    if (!Number.isInteger(version) || version < 1) {
      throw new ProjectLoadError("not-a-project", "The project file has no valid projectSchemaVersion.");
    }
    doc = raw;
  } else if (isObject(raw.house) && isObject(raw.site)) {
    version = 0;
    doc = raw;
  } else {
    throw new ProjectLoadError("not-a-project", "This is not a Guyana House 3D project file.");
  }
  const fromVersion = version;
  if (version > targetVersion) {
    throw new ProjectLoadError(
      "too-new",
      `This project was saved by a newer version of the app (project schema ${version}; this app understands up to ${targetVersion}). Update the app to open it.`,
    );
  }
  while (version < targetVersion) {
    const migrate = MIGRATIONS[version];
    if (!migrate) throw new ProjectLoadError("invalid", `No upgrade path from project schema ${version}.`);
    doc = migrate(doc);
    version++;
  }

  const project = doc.project;
  const shape = checkProjectShape(project);
  if (shape.length) throw new ProjectLoadError("invalid", "The project data is damaged or incomplete.", shape);
  const p = project as unknown as ProjectModel;
  let rules: string[];
  try {
    rules = validateProjectModel(p);
  } catch (e) {
    rules = [`validation failed: ${e instanceof Error ? e.message : String(e)}`];
  }
  if (rules.length) throw new ProjectLoadError("invalid", "The project data breaks the model rules.", rules);

  return { project: p, fromVersion, warnings: projectWarnings(p), savedAt: typeof doc.savedAt === "string" ? doc.savedAt : null };
}

// ---------------------------------------------------------------------------
// Finishes and yard: data is kept as saved; rendering uses effective values.
// ---------------------------------------------------------------------------

const SURFACES: Surface[] = ["walls", "floor", "roof"];

/** The materials to render: saved ids, with unknown ids replaced by the default for display only. */
export function effectiveMaterials(project: ProjectModel): MaterialSelection {
  const saved = project.finishes?.materials;
  const out = { ...DEFAULT_SELECTION };
  for (const s of SURFACES) {
    const id = saved?.[s];
    if (typeof id === "string" && MATERIAL_PRESETS[s].some((p) => p.id === id)) out[s] = id;
  }
  return out;
}

const YARD_ALLOWED: { [K in keyof YardOptions]: readonly string[] } = {
  lot: YARD_CHOICES.lot.map((c) => c.id),
  frontFence: YARD_CHOICES.fence.map((c) => c.id),
  boundaryFence: YARD_CHOICES.fence.map((c) => c.id),
  wallColor: YARD_CHOICES.wallColor.map((c) => c.id),
  gate: YARD_CHOICES.gate.map((c) => c.id),
  steelColor: YARD_CHOICES.steelColor.map((c) => c.id),
  drain: YARD_CHOICES.drain.map((c) => c.id),
  driveway: ["none", ...YARD_CHOICES.surface.map((c) => c.id)],
  paths: YARD_CHOICES.surface.map((c) => c.id),
  fenceHeight: YARD_CHOICES.fenceHeight.map((c) => c.id),
  yardSlab: YARD_CHOICES.yardSlab.map((c) => c.id),
  pathWidth: YARD_CHOICES.pathWidth.map((c) => c.id),
  sidePath: YARD_CHOICES.sidePath.map((c) => c.id),
};

/**
 * The yard options to render: saved choices, unknown values replaced by
 * defaults for display only. Options added later (fence height, slabs, path
 * width, side path) are simply missing from older files and take their
 * defaults, which match how those files looked before.
 */
export function effectiveYard(project: ProjectModel): YardOptions {
  const saved = (project.yard ?? {}) as Partial<Record<keyof YardOptions, unknown>>;
  const out = { ...DEFAULT_YARD_OPTIONS } as Record<keyof YardOptions, string>;
  for (const k of Object.keys(YARD_ALLOWED) as (keyof YardOptions)[]) {
    const v = saved[k];
    if (typeof v === "string" && YARD_ALLOWED[k].includes(v)) out[k] = v;
  }
  return out as unknown as YardOptions;
}

export function projectWarnings(p: ProjectModel): string[] {
  const w: string[] = [];
  const mats = effectiveMaterials(p);
  for (const s of SURFACES) {
    const id = p.finishes?.materials?.[s];
    if (id !== undefined && id !== mats[s]) w.push(`Unknown ${s} material "${String(id)}" — showing the default instead.`);
  }
  const yard = effectiveYard(p);
  for (const k of Object.keys(YARD_ALLOWED) as (keyof YardOptions)[]) {
    const v = (p.yard as Partial<YardOptions> | null | undefined)?.[k];
    if (v !== undefined && v !== yard[k]) w.push(`Unknown yard choice ${k} = "${String(v)}" — showing the default instead.`);
  }
  const ground = (p.site as { ground?: { finish?: unknown } } | undefined)?.ground?.finish;
  if (ground !== undefined && !(GROUND_FINISHES as readonly unknown[]).includes(ground)) {
    w.push(`Unknown ground finish "${String(ground)}" — showing lawn instead.`);
  }
  return w;
}

// ---------------------------------------------------------------------------
// Structural check: types and finite numbers, before any model logic runs.
// ---------------------------------------------------------------------------

export function checkProjectShape(p: unknown): string[] {
  const e: string[] = [];
  if (!isObject(p)) return ["project must be an object"];
  if (p.schemaVersion !== 1) e.push("project.schemaVersion must be 1");
  str(p.id, "project.id", e, 200);
  str(p.name, "project.name", e, 200);

  const h = p.house;
  if (!isObject(h)) e.push("project.house must be an object");
  else {
    if (!isObject(h.defaults) || !num(h.defaults.wallHeight) || !num(h.defaults.wallThickness)) e.push("house.defaults must have numeric wallHeight and wallThickness");
    arr(h.walls, "house.walls", e, (w, at) => {
      str(w.id, `${at}.id`, e);
      vec2(w.start, `${at}.start`, e);
      vec2(w.end, `${at}.end`, e);
      if (typeof w.exterior !== "boolean") e.push(`${at}.exterior must be true or false`);
      optNum(w.thickness, `${at}.thickness`, e);
      optNum(w.height, `${at}.height`, e);
    });
    arr(h.openings, "house.openings", e, (o, at) => {
      str(o.id, `${at}.id`, e);
      str(o.wallId, `${at}.wallId`, e);
      if (o.type !== "door" && o.type !== "window") e.push(`${at}.type must be "door" or "window"`);
      for (const k of ["offset", "width", "height"]) if (!num(o[k])) e.push(`${at}.${k} must be a number`);
      optNum(o.sillHeight, `${at}.sillHeight`, e);
    });
    arr(h.rooms, "house.rooms", e, (r, at) => {
      str(r.id, `${at}.id`, e);
      str(r.name, `${at}.name`, e);
      poly(r.polygon, `${at}.polygon`, e, 3);
    });
    if (!isObject(h.roof) || !num(h.roof.pitchDeg) || !num(h.roof.overhang)) e.push("house.roof must have numeric pitchDeg and overhang");
  }

  const s = p.site;
  if (!isObject(s)) e.push("project.site must be an object");
  else {
    if (!isObject(s.lot)) e.push("site.lot must be an object");
    else poly(s.lot.polygon, "site.lot.polygon", e, 3);
    if (!isObject(s.apron) || !num(s.apron.width)) e.push("site.apron.width must be a number");
    if (!num(s.groundLevel)) e.push("site.groundLevel must be a number");
    arr(s.walkways, "site.walkways", e, (w, at) => {
      str(w.id, `${at}.id`, e);
      poly(w.points, `${at}.points`, e, 2);
      if (!num(w.width)) e.push(`${at}.width must be a number`);
    });
    if (s.housePlacement != null) {
      if (!isObject(s.housePlacement)) e.push("site.housePlacement must be an object");
      else {
        vec2(s.housePlacement.position, "site.housePlacement.position", e);
        if (!num(s.housePlacement.rotation)) e.push("site.housePlacement.rotation must be a number");
      }
    }
    if (s.location != null && (!isObject(s.location) || !isObject(s.location.origin))) e.push("site.location.origin must be an object");
    if (s.orientation != null && (!isObject(s.orientation) || !num(s.orientation.frontBearing))) e.push("site.orientation.frontBearing must be a number");
  }

  if (p.finishes != null) {
    if (!isObject(p.finishes) || !isObject(p.finishes.materials)) e.push("project.finishes.materials must be an object");
  }
  if (p.yard != null && !isObject(p.yard)) e.push("project.yard must be an object");
  if (p.brief != null && !isObject(p.brief)) e.push("project.brief must be an object");
  if (p.drawings != null && (!isObject(p.drawings) || !Array.isArray(p.drawings.sheets))) e.push("project.drawings.sheets must be a list");
  return e;
}

function isObject(v: unknown): v is Json {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function num(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}
function str(v: unknown, at: string, e: string[], max = 500) {
  if (typeof v !== "string" || v.length === 0 || v.length > max) e.push(`${at} must be a non-empty string (≤ ${max} characters)`);
}
function optNum(v: unknown, at: string, e: string[]) {
  if (v !== undefined && v !== null && !num(v)) e.push(`${at} must be a number`);
}
function vec2(v: unknown, at: string, e: string[]) {
  if (!Array.isArray(v) || v.length !== 2 || !v.every(num)) e.push(`${at} must be [x, z] numbers`);
}
function poly(v: unknown, at: string, e: string[], min: number) {
  if (!Array.isArray(v) || v.length < min) {
    e.push(`${at} must have at least ${min} points`);
    return;
  }
  v.forEach((q, i) => vec2(q, `${at}[${i}]`, e));
}
function arr(v: unknown, at: string, e: string[], each: (item: Json, at: string) => void) {
  if (!Array.isArray(v)) {
    e.push(`${at} must be a list`);
    return;
  }
  v.forEach((item, i) => (isObject(item) ? each(item, `${at}[${i}]`) : e.push(`${at}[${i}] must be an object`)));
}

/** A safe file name for exporting a project, e.g. "My-Georgetown-House.project.json". */
export function exportFileName(name: string): string {
  const slug = name
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
  return `${slug || "project"}.project.json`;
}
