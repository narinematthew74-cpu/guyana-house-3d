/** Phase 1 foundation: DesignObjects (hover/select), the inspector, the drawing package, levels. */
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { type ProjectModel, type SiteModel, validateProjectModel, sitePlacement } from "../projectModel";
import { DEFAULT_YARD_OPTIONS, applyYardOptions } from "../yardPresets";
import { collectDesignObjects, pickDesignObject, sameRef, type DesignObject } from "../designObjects";
import { applyField, inspectorFor } from "../inspector";
import { DRAWING_FORMATS, DRAWING_SLOTS, drawingFormatOf, validateDrawingPackage, withFloorPlanSheet, withImportedFloorPlans } from "../drawingPackage";
import twoStoreyJson from "../../data/sample-two-storey.json";
import { PROJECT_TYPES, houseLevels, storeyNote } from "../levels";
import { effectiveYard, readProjectDocument, createProjectDocument } from "../projectDocument";
import { houseToSite } from "../placement";
import type { Vec3 } from "../geometry";

const model = house as unknown as HouseModel;
const baseSite = projectFile.site as unknown as SiteModel;
const project: ProjectModel = { schemaVersion: 1, id: "p", name: "p", site: structuredClone(baseSite), house: model, yard: { ...DEFAULT_YARD_OPTIONS, yardSlab: "back" } };
const resolved = () => applyYardOptions(project.site, model, effectiveYard(project));
const objects = (opts: Partial<{ showRoof: boolean; showFences: boolean }> = {}) =>
  collectDesignObjects({ house: model, placement: sitePlacement(project.site), site: resolved(), showRoof: opts.showRoof ?? true, showFences: opts.showFences ?? true });
const down: Vec3 = [0, -1, 0];
const pickAt = (list: DesignObject[], x: number, z: number) => pickDesignObject(list, [x, 50, z], down);

describe("DesignObjects", () => {
  it("lists every wall, opening and room, the roof, and the yard objects", () => {
    const list = objects();
    const count = (k: string) => list.filter((o) => o.ref.kind === k).length;
    expect(count("wall")).toBe(model.walls.length);
    expect(count("window") + count("door")).toBe(model.openings.length);
    expect(count("room")).toBe(model.rooms.length);
    expect(count("roof")).toBe(1);
    expect(count("fence")).toBe(2);
    expect(count("gate")).toBeGreaterThan(0);
    expect(count("drain")).toBe(1);
    expect(count("bridge")).toBeGreaterThan(0);
    expect(count("driveway")).toBe(1);
    expect(count("slab")).toBe(1);
    expect(count("lot")).toBe(1);
    expect(count("apron")).toBe(1);
    expect(new Set(list.map((o) => `${o.ref.kind}:${o.ref.id}`)).size).toBe(list.length); // unique refs
  });

  it("hides the roof and fences when they are hidden in the view", () => {
    const list = objects({ showRoof: false, showFences: false });
    expect(list.some((o) => o.ref.kind === "roof")).toBe(false);
    expect(list.some((o) => o.ref.kind === "fence" || o.ref.kind === "gate")).toBe(false);
  });

  it("picks the roof from above, a room floor with the roof off, and the lot outside", () => {
    const room = model.rooms[0];
    const c = room.polygon.reduce((s, p) => [s[0] + p[0] / room.polygon.length, s[1] + p[1] / room.polygon.length], [0, 0]);
    const [x, z] = houseToSite(c as [number, number], sitePlacement(project.site));
    expect(pickAt(objects(), x, z)?.object.ref.kind).toBe("roof");
    expect(pickAt(objects({ showRoof: false }), x, z)?.object.ref).toEqual({ kind: "room", id: room.id });
    const lot = resolved().lot.polygon;
    const inside = pickAt(objects(), lot[0][0] + 1, lot[0][1] + 2.5);
    expect(inside?.object.ref.kind).toBe("lot");
  });

  it("picks a window rather than the wall around it, from the side", () => {
    const list = objects({ showRoof: false, showFences: false });
    const win = list.find((o) => o.ref.kind === "window")!;
    const s = win.shapes[0] as Extract<(typeof win.shapes)[number], { type: "box" }>;
    // Ray towards the window centre along the wall normal.
    const n: Vec3 = [Math.sin(s.rotationY), 0, Math.cos(s.rotationY)];
    const origin: Vec3 = [s.center[0] + n[0] * 0.6, s.center[1], s.center[2] + n[2] * 0.6];
    const hit = pickDesignObject(list, origin, [-n[0], 0, -n[2]]);
    expect(hit?.object.ref).toEqual(win.ref);
  });

  it("a gate wins over the fence it sits in", () => {
    const list = objects();
    const gate = list.find((o) => o.ref.id === "gate-drive")!;
    const s = gate.shapes[0] as Extract<(typeof gate.shapes)[number], { type: "box" }>;
    const n: Vec3 = [Math.sin(s.rotationY), 0, Math.cos(s.rotationY)];
    const hit = pickDesignObject(list, [s.center[0] - n[0] * 20, 1, s.center[2] - n[2] * 20], n);
    expect(hit?.object.ref.kind).toBe("gate");
  });

  it("compares references", () => {
    expect(sameRef({ kind: "wall", id: "a" }, { kind: "wall", id: "a" })).toBe(true);
    expect(sameRef({ kind: "wall", id: "a" }, { kind: "door", id: "a" })).toBe(false);
    expect(sameRef(null, { kind: "wall", id: "a" })).toBe(false);
  });
});

describe("inspector", () => {
  const site = resolved();

  it("has an inspector for every object in the scene", () => {
    for (const o of objects()) {
      const ins = inspectorFor(o.ref, project, site);
      expect(ins, `${o.ref.kind}:${o.ref.id}`).not.toBeNull();
      expect(ins!.fields.length).toBeGreaterThan(0);
    }
    expect(inspectorFor({ kind: "wall", id: "nope" }, project, site)).toBeNull();
  });

  it("edits a window's size, refusing sizes the wall can't take", () => {
    const win = model.openings.find((o) => o.type === "window")!;
    const ins = inspectorFor({ kind: "window", id: win.id }, project, site)!;
    const width = ins.fields.find((f) => f.key === "width")!;
    const r = applyField(width, project, win.width + 0.1);
    if ("error" in r) throw new Error(r.error);
    expect(r.house.openings.find((o) => o.id === win.id)!.width).toBeCloseTo(win.width + 0.1);
    expect(validateProjectModel(r)).toEqual([]);
    const height = ins.fields.find((f) => f.key === "height")!;
    const tall = applyField(height, project, 3.4); // taller than the wall
    expect("error" in tall && tall.error).toMatch(/^Too tall: the window would reach above the wall/);
    expect("error" in applyField(width, project, 0.1)).toBe(true); // below the minimum
    expect("error" in applyField(width, project, Number.NaN)).toBe(true);
  });

  it("changes finishes, yard choices, apron and ground through the same fields", () => {
    const wall = inspectorFor({ kind: "wall", id: model.walls[0].id }, project, site)!;
    const finish = wall.fields.find((f) => f.key === "finish-walls")!;
    expect(finish.note).toMatch(/all walls/);
    const p1 = applyField(finish, project, finish.options![1].id) as ProjectModel;
    expect(p1.finishes?.materials.walls).toBe(finish.options![1].id);

    const fence = inspectorFor({ kind: "fence", id: "fence-boundary" }, project, site)!;
    const style = fence.fields.find((f) => f.key === "yard-boundaryFence")!;
    const p2 = applyField(style, project, "wood-paling") as ProjectModel;
    expect(p2.yard?.boundaryFence).toBe("wood-paling");
    expect("error" in applyField(style, project, "laser-fence")).toBe(true);

    const lot = inspectorFor({ kind: "lot", id: "lot" }, project, site)!;
    const p3 = applyField(lot.fields.find((f) => f.key === "ground")!, project, "white-sand") as ProjectModel;
    expect(p3.site.ground.finish).toBe("white-sand");

    const apron = inspectorFor({ kind: "apron", id: "apron" }, project, site)!;
    const p4 = applyField(apron.fields[0], project, "1.2") as ProjectModel;
    expect(p4.site.apron.width).toBe(1.2);
    for (const p of [p1, p2, p3, p4]) expect(validateProjectModel(p)).toEqual([]);
  });

  it("renames a room and never allows an empty name", () => {
    const room = model.rooms[0];
    const ins = inspectorFor({ kind: "room", id: room.id }, project, site)!;
    const name = ins.fields.find((f) => f.key === "name")!;
    expect((applyField(name, project, "  Gallery  ") as ProjectModel).house.rooms[0].name).toBe("Gallery");
    expect("error" in applyField(name, project, "   ")).toBe(true);
  });

  it("read-only fields can't be applied", () => {
    const ins = inspectorFor({ kind: "wall", id: model.walls[0].id }, project, site)!;
    const len = ins.fields.find((f) => f.key === "length")!;
    expect(len.input).toBe("readonly");
    expect("error" in applyField(len, project, 5)).toBe(true);
  });
});

describe("drawing package and levels", () => {
  it("floor plans are readable today (upper floors from pictures, by the AI); the other sheets not yet", () => {
    expect(DRAWING_SLOTS.filter((s) => s.supported).map((s) => s.id)).toEqual(["floor-ground", "floor-first", "floor-second"]);
    expect(DRAWING_SLOTS.filter((s) => s.aiOnly).map((s) => s.id)).toEqual(["floor-first", "floor-second"]);
    expect(DRAWING_FORMATS.filter((f) => f.supported).map((f) => f.format)).toEqual(["svg", "png", "jpg"]);
    expect(DRAWING_SLOTS.filter((s) => !s.supported).every((s) => s.note)).toBe(true);
    expect(drawingFormatOf("Plan.SVG")).toBe("svg");
    expect(drawingFormatOf("a.jpeg")).toBe("jpg");
    expect(drawingFormatOf("a.dwg")).toBeNull();
  });

  it("records an imported floor plan (replacing an earlier one for that level)", () => {
    const a = withFloorPlanSheet(null, { level: "ground", fileName: "a.svg", contentHash: "1", addedAt: "t1" });
    const b = withFloorPlanSheet(a, { level: "ground", fileName: "b.svg", contentHash: "2", addedAt: "t2" });
    expect(b.sheets).toHaveLength(1);
    expect(b.sheets[0]).toMatchObject({ fileName: "b.svg", category: "floor-plan", level: "ground", usedFor: "house", format: "svg" });
    expect(validateDrawingPackage(b)).toEqual([]);
    expect(validateDrawingPackage({ sheets: [{ ...b.sheets[0], category: "blueprint" }] }).length).toBe(1);
    expect(validateDrawingPackage(null).length).toBe(1);
  });

  it("an imported house records one floor-plan sheet per floor, replacing the earlier ones", () => {
    const old = withFloorPlanSheet({ sheets: [] }, { level: "first", fileName: "old-first.png", contentHash: null, addedAt: "t0" });
    const two = structuredClone(twoStoreyJson) as unknown as HouseModel;
    const pkg = withImportedFloorPlans(old, two, ["ground.jpg", "first.png"]);
    expect(pkg.sheets.map((s) => [s.level, s.fileName, s.format])).toEqual([
      ["ground", "ground.jpg", "jpg"],
      ["first", "first.png", "png"],
    ]);
    expect(validateDrawingPackage(pkg)).toEqual([]);
    // replaced by a single-storey house: the first-floor sheet goes too
    const one = withImportedFloorPlans(pkg, model, ["plan.svg"]);
    expect(one.sheets.map((s) => s.level)).toEqual(["ground"]);
  });

  it("brief and drawings survive a save/load round trip and are validated", () => {
    const p: ProjectModel = { ...project, brief: { projectType: "two-storey" }, drawings: withFloorPlanSheet(null, { level: "ground", fileName: "a.svg", contentHash: "1", addedAt: "t" }) };
    expect(validateProjectModel(p)).toEqual([]);
    const loaded = readProjectDocument(JSON.parse(JSON.stringify(createProjectDocument(p))));
    expect(loaded.project.brief).toEqual(p.brief);
    expect(loaded.project.drawings).toEqual(p.drawings);
    expect(validateProjectModel({ ...p, brief: { projectType: "castle" as never } }).join()).toMatch(/projectType/);
  });

  it("every house has a ground floor; multi-storey project types explain how to import every floor", () => {
    expect(houseLevels(model).map((l) => l.id)).toEqual(["ground"]);
    expect(PROJECT_TYPES.map((t) => t.id)).toContain("two-storey");
    expect(storeyNote("single-storey")).toBeNull();
    expect(storeyNote("two-storey")).toMatch(/ground floor/);
  });
});
