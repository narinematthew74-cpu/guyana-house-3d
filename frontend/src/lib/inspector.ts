/**
 * The object inspector, as data: for a selected DesignObject, the list of
 * fields to show and — for the fields the app can really change today —
 * how a new value turns into a new ProjectModel. The UI just renders these
 * fields, so new object kinds (stairs, columns…) only need a new entry here.
 *
 * Rules:
 *  - Only properties the model can express are editable; everything else is
 *    shown read-only, never faked.
 *  - Finishes are still per surface (all walls / all floors / the roof), so
 *    their fields say so.
 *  - `apply` returns the new project or a readable error; the workspace
 *    still validates every change before accepting it.
 */
import type { HouseModel, Opening } from "./houseModel";
import { openingSill, validateHouseModel, wallHeight, wallLength, wallThickness } from "./houseModel";
import { MATERIAL_PRESETS, type Surface } from "./materials";
import { effectiveMaterials, effectiveYard } from "./projectDocument";
import { GROUND_FINISHES, type GroundFinish, type ProjectModel, type SiteModel, polygonArea } from "./projectModel";
import { type YardOptions, YARD_CHOICES, isChainLink } from "./yardPresets";
import { type DesignObjectRef, DESIGN_OBJECT_LABELS, objectLength } from "./designObjects";
import { LEVEL_NAMES } from "./levels";
import { parcelBadge } from "./parcels";

export type FieldValue = string | number;

export interface InspectorField {
  key: string;
  label: string;
  /** "readonly" fields show `display`. */
  input: "readonly" | "select" | "number" | "text";
  value: FieldValue;
  /** Text for read-only fields (or a formatted value). */
  display?: string;
  options?: { id: string; label: string }[];
  unit?: string;
  min?: number;
  max?: number;
  step?: number;
  /** Shown under the field, e.g. "Applies to all walls". */
  note?: string;
  apply?: (project: ProjectModel, value: FieldValue) => ProjectModel | { error: string };
}

export interface InspectorModel {
  title: string;
  kind: string;
  id: string;
  fields: InspectorField[];
  /** Shown at the bottom, e.g. what can't be edited yet. */
  note?: string;
}

const m = (v: number) => `${v.toFixed(2)} m`;
const ro = (key: string, label: string, display: string): InspectorField => ({ key, label, input: "readonly", value: display, display });

const finishField = (project: ProjectModel, surface: Surface, label: string, note: string): InspectorField => ({
  key: `finish-${surface}`,
  label,
  input: "select",
  value: effectiveMaterials(project)[surface],
  options: MATERIAL_PRESETS[surface].map((p) => ({ id: p.id, label: `${p.label}` })),
  note,
  apply: (p, v) => ({ ...p, finishes: { materials: { ...effectiveMaterials(p), [surface]: String(v) } } }),
});

const yardField = <K extends keyof YardOptions>(project: ProjectModel, key: K, label: string, options: { id: string; label: string }[], note?: string): InspectorField => ({
  key: `yard-${key}`,
  label,
  input: "select",
  value: effectiveYard(project)[key],
  options,
  note,
  apply: (p, v) => ({ ...p, yard: { ...effectiveYard(p), [key]: String(v) } }),
});

/** Change one opening of the house, checked against the house rules. */
function withOpening(project: ProjectModel, id: string, patch: Partial<Opening>): ProjectModel | { error: string } {
  const house: HouseModel = { ...project.house, openings: project.house.openings.map((o) => (o.id === id ? { ...o, ...patch } : o)) };
  const errors = validateHouseModel(house);
  if (errors.length) return { error: friendlyOpeningError(errors[0], house, id) };
  return { ...project, house };
}

/** The house rule that failed, in plain words for the inspector. */
function friendlyOpeningError(error: string, house: HouseModel, id: string): string {
  const o = house.openings.find((x) => x.id === id);
  const w = o && house.walls.find((x) => x.id === o.wallId);
  const what = o?.type === "door" ? "door" : "window";
  if (/taller than wall/.test(error) && w) return `Too tall: the ${what} would reach above the wall (${wallHeight(house, w).toFixed(2)} m high).`;
  if (/past the ends/.test(error)) return `Too wide: the ${what} would run past the end of its wall.`;
  if (/overlap/.test(error)) return `It would overlap another door or window in the same wall.`;
  if (/positive/.test(error)) return "Width and height must be more than zero.";
  return error;
}

const num = (v: FieldValue) => (typeof v === "number" ? v : Number(v));

/** The inspector for a selected object, or null if it no longer exists. */
export function inspectorFor(ref: DesignObjectRef, project: ProjectModel, site: SiteModel): InspectorModel | null {
  const house = project.house;
  const level = LEVEL_NAMES.ground;
  const base = { kind: DESIGN_OBJECT_LABELS[ref.kind], id: ref.id };

  switch (ref.kind) {
    case "wall": {
      const w = house.walls.find((x) => x.id === ref.id);
      if (!w) return null;
      return {
        ...base,
        title: w.exterior ? "Exterior wall" : "Interior wall",
        fields: [
          finishField(project, "walls", "Finish", "Applies to all walls for now; per-wall finishes come later."),
          ro("type", "Type", w.exterior ? "Exterior" : "Interior"),
          ro("length", "Length", m(wallLength(w))),
          ro("thickness", "Thickness", `${Math.round(wallThickness(house, w) * 1000)} mm`),
          ro("height", "Height", m(wallHeight(house, w))),
          ro("level", "Level", level),
          ro("openings", "Openings", String(house.openings.filter((o) => o.wallId === w.id).length)),
        ],
        note: "Moving walls and changing their size will come with the full editor.",
      };
    }
    case "window":
    case "door": {
      const o = house.openings.find((x) => x.id === ref.id);
      if (!o) return null;
      const w = house.walls.find((x) => x.id === o.wallId);
      const fields: InspectorField[] = [
        { key: "width", label: "Width", input: "number", value: o.width, unit: "m", min: 0.3, max: 6, step: 0.05, apply: (p, v) => withOpening(p, o.id, { width: num(v) }) },
        { key: "height", label: "Height", input: "number", value: o.height, unit: "m", min: 0.3, max: 3.5, step: 0.05, apply: (p, v) => withOpening(p, o.id, { height: num(v) }) },
      ];
      if (o.type === "window") {
        fields.push({ key: "sill", label: "Sill height", input: "number", value: openingSill(o), unit: "m", min: 0, max: 2.5, step: 0.05, apply: (p, v) => withOpening(p, o.id, { sillHeight: num(v) }) });
      } else {
        fields.push({
          key: "swing",
          label: "Leaf",
          input: "select",
          value: String(o.swing ?? 1),
          options: [
            { id: "1", label: "Swings to side A" },
            { id: "-1", label: "Swings to side B" },
            { id: "0", label: "No leaf (archway)" },
          ],
          apply: (p, v) => withOpening(p, o.id, { swing: Number(v) as -1 | 0 | 1 }),
        });
      }
      fields.push(ro("wall", "In wall", w ? `${w.id}${w.exterior ? " (exterior)" : " (interior)"}` : o.wallId), ro("level", "Level", level));
      return {
        ...base,
        title: o.type === "door" ? "Door" : "Window",
        fields,
        note: o.type === "door" ? "Door types, materials and frames come with the material library." : "Window types, frames and glass come with the material library.",
      };
    }
    case "roof":
      return {
        ...base,
        title: "Roof",
        fields: [
          finishField(project, "roof", "Roof sheets", "The whole roof."),
          ro("type", "Type", "Gable"),
          ro("pitch", "Pitch", `${house.roof.pitchDeg}°`),
          ro("overhang", "Overhang", m(house.roof.overhang)),
        ],
      };
    case "room": {
      const r = house.rooms.find((x) => x.id === ref.id);
      if (!r) return null;
      return {
        ...base,
        title: r.name || "Room",
        fields: [
          {
            key: "name",
            label: "Name",
            input: "text",
            value: r.name,
            apply: (p, v) => {
              const name = String(v).trim().slice(0, 60);
              if (!name) return { error: "A room needs a name." };
              return { ...p, house: { ...p.house, rooms: p.house.rooms.map((x) => (x.id === r.id ? { ...x, name } : x)) } };
            },
          },
          finishField(project, "floor", "Floor finish", "Applies to all floors for now."),
          ro("area", "Area", `${Math.abs(polygonArea(r.polygon)).toFixed(1)} m² (to wall centre-lines)`),
          ro("level", "Level", level),
        ],
      };
    }
    case "fence": {
      const f = (site.fences ?? []).find((x) => x.id === ref.id);
      if (!f) return null;
      const key = ref.id === "fence-front" ? "frontFence" : "boundaryFence";
      const fields: InspectorField[] = [yardField(project, key, "Style", YARD_CHOICES.fence)];
      if (isChainLink(f.style)) fields.push(yardField(project, "fenceHeight", "Chain-link height", YARD_CHOICES.fenceHeight, "All chain-link fences."));
      else fields.push(ro("height", "Height", m(f.height)));
      fields.push(ro("length", "Length", m(objectLength(site, ref) ?? 0)));
      return { ...base, title: ref.id === "fence-front" ? "Front fence" : "Side & back fence", fields };
    }
    case "gate": {
      const g = (site.gates ?? []).find((x) => x.id === ref.id);
      if (!g) return null;
      if (g.style === "grill-single") {
        return { ...base, title: "Pedestrian gate", fields: [ro("width", "Width", m(g.width)), ro("position", "Position", "In line with the front path")], note: "Pedestrian gates follow the paths." };
      }
      return {
        ...base,
        title: g.style === "opening" ? "Driveway opening" : "Driveway gate",
        fields: [yardField(project, "gate", "Gate", YARD_CHOICES.gate), yardField(project, "steelColor", "Steel paint", YARD_CHOICES.steelColor), ro("width", "Width", m(g.width))],
      };
    }
    case "drain":
      if (!site.drain) return null;
      return {
        ...base,
        title: "Street drain",
        fields: [yardField(project, "drain", "Type", YARD_CHOICES.drain), ro("width", "Width", m(site.drain.width)), ro("depth", "Depth", m(site.drain.depth))],
      };
    case "bridge": {
      const b = site.drain?.bridges.find((x) => x.id === ref.id);
      if (!b) return null;
      return { ...base, title: "Drain bridge", fields: [ro("width", "Width", m(b.width))], note: "Bridges are placed at the driveway and the front paths." };
    }
    case "driveway":
      return {
        ...base,
        title: "Driveway",
        fields: [yardField(project, "driveway", "Surface", [{ id: "none", label: "No driveway" }, ...YARD_CHOICES.surface])],
      };
    case "slab": {
      const p = (site.pavements ?? []).find((x) => x.id === ref.id);
      if (!p) return null;
      return {
        ...base,
        title: ref.id === "slab-front" ? "Front yard slab" : "Back slab",
        fields: [yardField(project, "yardSlab", "Yard slab", YARD_CHOICES.yardSlab), ro("area", "Area", `${Math.abs(polygonArea(p.polygon)).toFixed(1)} m²`)],
      };
    }
    case "path": {
      const w = site.walkways.find((x) => x.id === ref.id);
      if (!w) return null;
      return {
        ...base,
        title: ref.id.startsWith("walk-side") ? "Side path" : "Path",
        fields: [
          yardField(project, "paths", "Surface", YARD_CHOICES.surface, "All paths."),
          yardField(project, "pathWidth", "Width", YARD_CHOICES.pathWidth, "All paths."),
          ro("length", "Length", m(objectLength(site, ref) ?? 0)),
        ],
      };
    }
    case "apron":
      return {
        ...base,
        title: "Apron",
        fields: [
          {
            key: "apron",
            label: "Width",
            input: "select",
            value: String(project.site.apron.width),
            options: YARD_CHOICES.apron.some((c) => c.id === String(project.site.apron.width))
              ? YARD_CHOICES.apron
              : [...YARD_CHOICES.apron, { id: String(project.site.apron.width), label: `${project.site.apron.width} m (from file)` }],
            apply: (p, v) => ({ ...p, site: { ...p.site, apron: { ...p.site.apron, width: Number(v) } } }),
          },
        ],
      };
    case "lot": {
      const finish = project.site.ground?.finish;
      return {
        ...base,
        title: "Lot",
        fields: [
          {
            key: "ground",
            label: "Ground",
            input: "select",
            value: finish && GROUND_FINISHES.includes(finish) ? finish : "grass",
            options: YARD_CHOICES.ground,
            apply: (p, v) => ({ ...p, site: { ...p.site, ground: { ...p.site.ground, finish: String(v) as GroundFinish } } }),
          },
          ro("area", "Area", `${Math.abs(polygonArea(site.lot.polygon)).toFixed(1)} m² (calculated)`),
          ro("source", "Boundary", project.site.parcel ? `${project.site.parcel.id} · ${parcelBadge(project.site.parcel.status)}` : "Local sample lot (no map location)"),
        ],
        note: "Change the lot on the Map tab.",
      };
    }
  }
}

/** Apply one field change; returns the new project or an error message. */
export function applyField(field: InspectorField, project: ProjectModel, value: FieldValue): ProjectModel | { error: string } {
  if (!field.apply) return { error: `${field.label} can't be changed here yet.` };
  if (field.input === "number") {
    const v = num(value);
    if (!Number.isFinite(v)) return { error: `${field.label} must be a number.` };
    if (field.min !== undefined && v < field.min) return { error: `${field.label} must be at least ${field.min} ${field.unit ?? ""}`.trim() + "." };
    if (field.max !== undefined && v > field.max) return { error: `${field.label} must be at most ${field.max} ${field.unit ?? ""}`.trim() + "." };
  }
  if (field.input === "select" && field.options && !field.options.some((o) => o.id === String(value))) return { error: `That isn't one of the choices for ${field.label}.` };
  return field.apply(project, value);
}
