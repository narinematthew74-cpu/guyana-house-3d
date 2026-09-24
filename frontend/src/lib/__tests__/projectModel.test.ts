import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import {
  type ProjectModel,
  type SiteModel,
  defaultSite,
  footprintCorners,
  polygonArea,
  validateProjectModel,
  validateSiteModel,
  walkwayQuads,
} from "../projectModel";

const model = house as unknown as HouseModel;
const project: ProjectModel = {
  schemaVersion: 1,
  id: projectFile.id,
  name: projectFile.name,
  site: projectFile.site as unknown as SiteModel,
  house: model,
};

describe("ProjectModel", () => {
  it("accepts the sample project (site + house)", () => {
    expect(validateProjectModel(project)).toEqual([]);
  });

  it("references the existing house file by id", () => {
    expect(projectFile.houseId).toBe("sample");
  });

  it("flags a lot that doesn't contain the house", () => {
    const site: SiteModel = { ...project.site, lot: { polygon: [[0, 0], [5, 0], [5, 5], [0, 5]] } };
    expect(validateSiteModel(site, model).join()).toMatch(/outside the lot/);
  });

  it("flags bad walkways and aprons", () => {
    const site: SiteModel = {
      ...project.site,
      apron: { width: -1 },
      walkways: [{ id: "a", points: [[0, 0]], width: 0, finish: "concrete" }],
    };
    const errors = validateSiteModel(site).join("\n");
    expect(errors).toMatch(/apron/);
    expect(errors).toMatch(/at least 2 points/);
    expect(errors).toMatch(/positive width/);
  });

  it("prefixes house errors so the source is clear", () => {
    const broken = structuredClone(project);
    broken.house.openings[0].wallId = "missing";
    expect(validateProjectModel(broken).join()).toMatch(/^house: /);
  });
});

describe("defaultSite", () => {
  it("builds a valid lot around the house with a walkway to the front door", () => {
    const site = defaultSite(model);
    expect(validateSiteModel(site, model)).toEqual([]);
    expect(site.walkways.length).toBe(1);
    expect(site.walkways[0].points[0][0]).toBeCloseTo(3.5);
    expect(polygonArea(site.lot.polygon)).toBeGreaterThan(100);
  });

  it("uses the outer faces of the walls for the footprint", () => {
    const xs = footprintCorners(model).map((p) => p[0]);
    expect(Math.min(...xs)).toBeCloseTo(-0.1);
    expect(Math.max(...xs)).toBeCloseTo(12.1);
  });
});

describe("walkwayQuads", () => {
  it("builds one quad per segment at the requested width", () => {
    const quads = walkwayQuads([[0, 0], [0, -4], [3, -4]], 1.2);
    expect(quads).toHaveLength(2);
    const xs = quads[0].map((p) => p[0]);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(1.2);
    expect(Math.abs(polygonArea(quads[0]))).toBeCloseTo(4 * 1.2);
    expect(Math.abs(polygonArea(quads[1]))).toBeCloseTo(3 * 1.2);
  });

  it("skips zero-length segments", () => {
    expect(walkwayQuads([[1, 1], [1, 1]], 1)).toHaveLength(0);
  });
});
