/**
 * M8 floor-plan import — the ten SVG fixtures end to end, scale handling,
 * HouseModel conversion, and the integration path
 *   SVG → NormalizedPlan → HouseModel → project validation → renderer inputs,
 * including that a failed or refused import never changes the project.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { validateHouseModel } from "../houseModel";
import { type ProjectModel, type SiteModel, sitePlacement, validateProjectModel } from "../projectModel";
import { importSvgFloorPlan } from "../floorplan/importSvg";
import { localSiteFor, projectOnParcel, projectWithImportedHouse } from "../projectEdits";
import { buildBlockers, buildOpeningFills, buildRoof, buildWallPieces, exteriorBounds } from "../geometry";
import { houseFitsLot } from "../placement";
import { testParcelProvider } from "../gis/providers";
import { createProjectDocument, readProjectDocument } from "../projectDocument";

const fixture = (name: string) => readFileSync(fileURLToPath(new URL(`./fixtures/floorplans/${name}`, import.meta.url)), "utf8");
const NOW = () => "2026-09-25T12:00:00.000Z";
const load = (name: string, opts = {}) => importSvgFloorPlan(fixture(name), { fileName: name, now: NOW, ...opts });
const template: ProjectModel = {
  schemaVersion: 1,
  id: "p1",
  name: "Test",
  site: projectFile.site as unknown as SiteModel,
  house: house as unknown as HouseModel,
};

describe("fixture 1 — simple rectangle (thick-stroke walls, declared mm)", () => {
  const r = load("01-simple-rectangle.svg");
  it("imports 4 exterior walls of the right size and thickness", () => {
    expect(r.status).toBe("ready");
    expect(r.scale?.status).toBe("declared");
    expect(r.scale?.metresPerUnit).toBe(0.001);
    const h = r.house!;
    expect(h.walls).toHaveLength(4);
    expect(h.walls.every((w) => w.exterior)).toBe(true);
    expect(h.defaults.wallThickness).toBe(0.2);
    const b = exteriorBounds(h);
    expect([b.minX, b.minZ, b.maxX, b.maxZ]).toEqual([0, 0, 10, 8]);
  });
  it("finds the room and its label", () => {
    expect(r.house!.rooms).toEqual([{ id: "r1", name: "LIVING", polygon: [[0.1, 0.1], [9.9, 0.1], [9.9, 7.9], [0.1, 7.9]] }]);
  });
  it("records provenance and every assumption on the house", () => {
    const s = r.house!.source!;
    expect(s).toMatchObject({ kind: "svg-import", fileName: "01-simple-rectangle.svg", metresPerUnit: 0.001, scaleBasis: "declared", importedAt: NOW() });
    expect(s.contentHash).toMatch(/^[0-9a-f]{8}$/);
    expect(s.assumptions.join(" ")).toMatch(/Wall height 2.7 m.*Door height 2.1 m.*Window height 1.2 m.*Roof/);
    expect(r.requiresReview).toBe(true);
  });
});

describe("fixture 2 — two rooms (face-line walls, scale from dimensions)", () => {
  const r = load("02-two-rooms.svg");
  it("gets the scale from two agreeing dimensions", () => {
    expect(r.scale?.status).toBe("dimensions");
    expect(r.scale?.metresPerUnit).toBeCloseTo(0.01, 9);
    expect(r.dimensions.map((d) => [d.text, d.measured?.metres])).toEqual([["10 m", 10], ["8000 mm", 8]]);
  });
  it("finds 4 outer walls and 1 interior wall joined at the centre-line", () => {
    const h = r.house!;
    expect(h.walls.filter((w) => w.exterior)).toHaveLength(4);
    const inner = h.walls.filter((w) => !w.exterior);
    expect(inner).toEqual([{ id: "w4", start: [5, 0.1], end: [5, 7.9], exterior: false, thickness: 0.1 }]);
  });
  it("finds two named rooms", () => {
    expect(r.house!.rooms.map((x) => [x.name, x.polygon])).toEqual([
      ["BEDROOM", [[0.1, 0.1], [5, 0.1], [5, 7.9], [0.1, 7.9]]],
      ["KITCHEN", [[5, 0.1], [9.9, 0.1], [9.9, 7.9], [5, 7.9]]],
    ]);
  });
});

describe("fixture 3 — door (swing arc in a wall gap)", () => {
  const r = load("03-door.svg");
  it("joins the wall across the gap and places a 0.9 m door there", () => {
    expect(r.status).toBe("ready");
    const h = r.house!;
    expect(h.walls).toHaveLength(4);
    expect(h.openings).toEqual([{ id: "d1", wallId: "w2", type: "door", offset: 2.35, width: 0.9, height: 2.1, swing: -1 }]);
    expect(r.features!.openings[0]).toMatchObject({ rule: "door-arc", bridged: true });
  });
  it("hinges the door at the drawn hinge (HouseModel hinges at offset − width/2 from the wall start)", () => {
    const w = r.house!.walls.find((x) => x.id === "w2")!;
    expect(w.start).toEqual([0.1, 0.1]);
    const d = r.house!.openings[0];
    expect(w.start[0] + d.offset - d.width / 2).toBeCloseTo(2.0, 9); // hinge x in the drawing
  });
  it("renders a door leaf swinging to the outside (−z, toward the top of the drawing)", () => {
    const leaf = buildOpeningFills(r.house!).find((f) => f.kind === "door-leaf")!;
    expect(leaf.center[2]).toBeLessThan(0.1);
  });
});

describe("fixture 4 — window (symbol on a continuous wall, declared 1:100 on paper)", () => {
  const r = load("04-window.svg");
  it("uses paper size × drawing scale, and finds a 1.5 m window", () => {
    expect(r.scale?.status).toBe("declared");
    expect(r.scale?.metresPerUnit).toBeCloseTo(0.1, 9);
    expect(r.house!.openings).toEqual([{ id: "win1", wallId: "w3", type: "window", offset: 4.65, width: 1.5, height: 1.2 }]);
    expect(r.features!.openings[0]).toMatchObject({ rule: "window-in-wall", bridged: false });
  });
});

describe("fixture 5 — nested translate/rotate/scale groups", () => {
  const r = load("05-transformed.svg");
  it("produces the transformed geometry in normalized drawing units", () => {
    const wallPath = r.plan!.paths.find((p) => p.role === "wall")!;
    const pts = wallPath.points.map((p) => p.map((v) => Math.round(v * 1e6) / 1e6));
    expect(pts).toEqual([[500, 100], [500, 700], [100, 700], [100, 100]]);
    expect(wallPath.stroke).toBeCloseTo(20, 9);
    expect(r.plan!.texts[0].at.map((v) => Math.round(v * 1e6) / 1e6)).toEqual([300, 400]);
  });
  it("imports a 4 m × 6 m house with the label in the room", () => {
    const b = exteriorBounds(r.house!);
    expect([b.maxX - b.minX, b.maxZ - b.minZ].map((v) => Math.round(v * 1000) / 1000)).toEqual([4.2, 6.2]);
    expect(r.house!.rooms.map((x) => x.name)).toEqual(["STUDIO"]);
  });
});

describe("fixture 6 — irregular (L-shaped) room", () => {
  const r = load("06-irregular-room.svg");
  it("preserves the non-rectangular outline exactly", () => {
    expect(r.house!.walls).toHaveLength(6);
    expect(r.house!.rooms).toEqual([
      { id: "r1", name: "Open Plan Living", polygon: [[0.1, 0.1], [8.1, 0.1], [8.1, 4.1], [4.1, 4.1], [4.1, 7.1], [0.1, 7.1]] },
    ]);
  });
});

describe("fixture 7 — imperial dimensions", () => {
  const r = load("07-dimensions.svg");
  it("parses the feet-and-inches dimensions and calibrates 1 unit = 1 inch", () => {
    expect(r.dimensions.map((d) => [d.text, d.source, d.drawingLength])).toEqual([
      [`30'-0"`, "deterministic", 360],
      [`20'-0"`, "deterministic", 240],
      [`12'-6"`, "deterministic", 150],
    ]);
    expect(r.scale?.status).toBe("dimensions");
    expect(r.scale?.metresPerUnit).toBeCloseTo(0.0254, 9);
    const b = exteriorBounds(r.house!);
    expect(b.maxX - b.minX).toBeCloseTo(9.144 + 0.1524, 3); // 30 ft centre-lines + one wall thickness
  });
});

describe("fixture 8 — unsupported and unsafe content", () => {
  const r = load("08-unsupported.svg");
  it("does not crash, reports what it skipped, and still imports the plan", () => {
    expect(r.status).toBe("ready");
    expect(r.unsupported.map((u) => u.element)).toEqual(["foreignObject", "image", "script", "textPath", "use"]);
    expect(r.unsupported.find((u) => u.element === "script")!.reason).toMatch(/never run/);
    expect(r.house!.walls).toHaveLength(4);
    expect(r.house!.rooms[0].name).toBe("OFFICE");
  });
  it("keeps no trace of the script or remote URLs in the imported data", () => {
    const out = JSON.stringify({ house: r.house, plan: r.plan });
    expect(out).not.toMatch(/evil\.example|pwned|alert|fetch/);
  });
});

describe("fixture 9 — duplicated geometry", () => {
  const r = load("09-duplicates.svg");
  it("deduplicates deterministically to the same 4 walls", () => {
    expect(r.house!.walls.map((w) => [w.start, w.end])).toEqual([
      [[0.1, 0.1], [0.1, 4.1]],
      [[0.1, 0.1], [6.1, 0.1]],
      [[0.1, 4.1], [6.1, 4.1]],
      [[6.1, 0.1], [6.1, 4.1]],
    ]);
    expect(r.cleanup).toEqual({ zeroLength: 0, duplicates: 5, merged: 3 });
    expect(JSON.stringify(load("09-duplicates.svg").house)).toBe(JSON.stringify(r.house));
  });
});

describe("fixture 10 — invalid SVG", () => {
  it("fails gracefully with a useful error and no house", () => {
    const r = load("10-invalid.svg");
    expect(r.status).toBe("failed");
    expect(r.house).toBeNull();
    expect(r.errors[0]).toMatch(/not a readable SVG file: Mismatched closing tag <\/svg>/);
  });
});

describe("scale is never guessed", () => {
  const noScale = `<svg viewBox="0 0 1000 800"><g id="walls" fill="none" stroke="#000" stroke-width="20"><rect x="10" y="10" width="980" height="780"/></g></svg>`;
  it("without a declared scale or dimensions the result asks for calibration and has no house", () => {
    const r = importSvgFloorPlan(noScale);
    expect(r.status).toBe("needs-scale");
    expect(r.house).toBeNull();
    expect(r.scale?.status).toBe("unknown");
    expect(r.calibration[0]).toMatchObject({ drawingLength: 980 });
  });
  it("paper size alone is not a scale", () => {
    const r = importSvgFloorPlan(noScale.replace("<svg ", `<svg width="297mm" height="210mm" `));
    expect(r.status).toBe("needs-scale");
  });
  it("manual calibration completes the import (980 units = 9.8 m)", () => {
    const r = importSvgFloorPlan(noScale, { metresPerUnit: 9.8 / 980, now: NOW });
    expect(r.status).toBe("ready");
    expect(r.scale?.status).toBe("manual");
    expect(r.house!.source!.scaleBasis).toBe("manual");
    expect(exteriorBounds(r.house!).maxX).toBeCloseTo(10, 6);
  });
  it("conflicting declared scale and dimensions stop the import until calibrated", () => {
    const svg = fixture("02-two-rooms.svg").replace("<svg ", `<svg data-plan-units="mm" `);
    const r = importSvgFloorPlan(svg);
    expect(r.status).toBe("needs-scale");
    expect(r.scale?.status).toBe("conflict");
    expect(r.scale?.candidates.map((c) => c.source)).toEqual(["declared", "dimensions"]);
  });
  it("dimensions that disagree with each other are not used", () => {
    const svg = fixture("07-dimensions.svg").replace(`12'-6"`, `14'-0"`);
    const r = importSvgFloorPlan(svg);
    expect(r.status).toBe("needs-scale");
    expect(r.scale?.status).toBe("conflict");
    expect(r.warnings.join(" ")).toMatch(/dimensions disagree/);
  });
});

describe("other conservative behaviour", () => {
  it("a drawing with no marked walls is refused with an explanation (no guessing from unmarked lines)", () => {
    const r = importSvgFloorPlan(`<svg data-plan-units="m"><rect x="0" y="0" width="10" height="8" fill="none" stroke="#000" stroke-width="0.2"/></svg>`);
    expect(r.status).toBe("failed");
    expect(r.errors[0]).toMatch(/No walls are marked/);
  });
  it("a door arc that isn't on a wall is reported and not imported", () => {
    const svg = fixture("03-door.svg").replace("M 2.0 0.1 L 2.0 -0.8 A 0.9 0.9 0 0 1 2.9 0.1", "M 2.0 1.5 L 2.0 0.6 A 0.9 0.9 0 0 1 2.9 1.5");
    const r = importSvgFloorPlan(svg);
    expect(r.house!.openings).toEqual([]);
    expect(r.warnings.join(" ")).toMatch(/not hinged on a wall/);
    expect(r.warnings.join(" ")).toMatch(/1 door symbol\(s\) matched no door rule/);
  });
  it("a door hinged at the far jamb reorients its wall so the hinge side is kept", () => {
    const svg = fixture("03-door.svg").replace("M 2.0 0.1 L 2.0 -0.8 A 0.9 0.9 0 0 1 2.9 0.1", "M 2.9 0.1 L 2.9 -0.8 A 0.9 0.9 0 0 0 2.0 0.1");
    const r = importSvgFloorPlan(svg, { now: NOW });
    const d = r.house!.openings[0];
    const w = r.house!.walls.find((x) => x.id === d.wallId)!;
    expect(w.start).toEqual([5.9, 0.1]); // reversed
    const hingeX = w.start[0] + (d.offset - d.width / 2) * Math.sign(w.end[0] - w.start[0]);
    expect(hingeX).toBeCloseTo(2.9, 9);
  });
  it("uses the given assumptions and lists them", () => {
    const r = load("01-simple-rectangle.svg", { assumptions: { wallHeight: 3.0 } });
    expect(r.house!.defaults.wallHeight).toBe(3.0);
    expect(r.house!.source!.assumptions[0]).toMatch(/Wall height 3 m/);
  });
});

describe("integration: SVG → NormalizedPlan → HouseModel → project → renderer", () => {
  for (const name of ["01-simple-rectangle.svg", "02-two-rooms.svg", "03-door.svg", "04-window.svg", "05-transformed.svg", "06-irregular-room.svg", "07-dimensions.svg", "08-unsupported.svg", "09-duplicates.svg"]) {
    it(`${name}: valid HouseModel, valid project, renderer geometry builds`, () => {
      const r = load(name);
      expect(r.status).toBe("ready");
      const h = r.house!;
      expect(validateHouseModel(h)).toEqual([]);
      const applied = projectWithImportedHouse(template, h);
      expect(applied.ok).toBe(true);
      const project = (applied as { project: ProjectModel }).project;
      expect(validateProjectModel(project)).toEqual([]);
      // What HouseScene / WalkControls build from the model:
      const pieces = buildWallPieces(h);
      expect(pieces.length).toBeGreaterThanOrEqual(h.walls.length);
      expect(pieces.every((p) => p.size.every((s) => s > 0 && Number.isFinite(s)))).toBe(true);
      expect(buildRoof(h).slopes.length).toBeGreaterThan(0);
      expect(buildBlockers(pieces).length).toBeGreaterThan(0);
      expect(buildOpeningFills(h).length).toBe(h.openings.filter((o) => o.type === "window" || o.swing !== 0).length);
      // The project round-trips through the saved-file format.
      const reloaded = readProjectDocument(JSON.parse(JSON.stringify(createProjectDocument(project, NOW()))));
      expect(reloaded.project).toEqual(project);
    });
  }

  it("on a GIS parcel the imported house is placed where it fits", async () => {
    const parcels = await testParcelProvider().listInBounds({ south: 1, west: -62, north: 9, east: -56 });
    const onParcel = projectOnParcel(template, parcels[0], template.site);
    expect(onParcel.ok).toBe(true);
    const base = (onParcel as { project: ProjectModel }).project;
    const r = load("03-door.svg");
    const applied = projectWithImportedHouse(base, r.house!);
    expect(applied.ok).toBe(true);
    const p = (applied as { project: ProjectModel }).project;
    expect(p.site.parcel).toEqual(base.site.parcel);
    expect(houseFitsLot(p.house, sitePlacement(p.site), p.site.lot)).toBe(true);
  });
});

describe("an imported house keeps working with the rest of the app", () => {
  it("switching to a parcel and back to the local site keeps the lot and walkways sized for the imported house", async () => {
    const imported = (projectWithImportedHouse(template, load("03-door.svg").house!) as { project: ProjectModel }).project;
    const parcels = await testParcelProvider().listInBounds({ south: 1, west: -62, north: 9, east: -56 });
    const onParcel = projectOnParcel(imported, parcels[0], localSiteFor(imported, template.site, template.house.id));
    expect(onParcel.ok).toBe(true);
    const p1 = (onParcel as { project: ProjectModel }).project;
    expect(validateProjectModel(p1)).toEqual([]);
    const back: ProjectModel = { ...p1, site: localSiteFor(p1, template.site, template.house.id) };
    expect(validateProjectModel(back)).toEqual([]);
    // One walkway from the imported house's single front door, starting at that door.
    expect(back.site.walkways).toHaveLength(1);
    expect(back.site.walkways[0].points[0]).toEqual([2.45, 0.1]); // door centre on the wall centre-line
    // The sample house still gets the template site.
    expect(localSiteFor(template, template.site, template.house.id)).toEqual(template.site);
  });
});

describe("failed or refused imports never change the project", () => {
  it("an invalid SVG produces no house; the project is untouched", () => {
    const before = JSON.stringify(template);
    const r = load("10-invalid.svg");
    expect(r.house).toBeNull();
    expect(JSON.stringify(template)).toBe(before);
  });
  it("a house that fits nowhere on the parcel is refused and the project is returned unchanged", async () => {
    const parcels = await testParcelProvider().listInBounds({ south: 1, west: -62, north: 9, east: -56 });
    const base = (projectOnParcel(template, parcels[0], template.site) as { project: ProjectModel }).project;
    const before = JSON.stringify(base);
    // Fixture 2 calibrated 3× larger: a 30 m × 24 m house.
    const huge = importSvgFloorPlan(fixture("02-two-rooms.svg"), { metresPerUnit: 0.03, now: NOW });
    expect(huge.status).toBe("ready");
    const applied = projectWithImportedHouse(base, huge.house!);
    expect(applied.ok).toBe(false);
    expect((applied as { error: string }).error).toMatch(/doesn't fit inside/);
    expect(JSON.stringify(base)).toBe(before);
  });
  it("a malformed house object is refused before it reaches the project", () => {
    const r = load("01-simple-rectangle.svg");
    const broken = { ...r.house!, walls: [] };
    const applied = projectWithImportedHouse(template, broken);
    expect(applied.ok).toBe(false);
    expect((applied as { error: string }).error).toMatch(/not valid/);
  });
});
