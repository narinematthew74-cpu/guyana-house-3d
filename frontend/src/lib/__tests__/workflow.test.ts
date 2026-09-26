/**
 * Integration test of the main editing flow, through the same pure
 * functions the UI calls (lib/projectEdits.ts, the repository and the
 * project-document loader) — no browser. There is no browser E2E framework
 * in this project (see docs/ARCHITECTURE.md, "Testing").
 *
 *   new project → pick a GIS parcel → move → rotate → save → reload
 *   → an invalid move is refused → a tampered save is refused on load.
 */
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { type ProjectModel, type SiteModel, sitePlacement, validateProjectModel } from "../projectModel";
import { createNewProject } from "../projectFactory";
import { projectOnParcel, projectWithPlacement } from "../projectEdits";
import { testParcelProvider } from "../gis/providers";
import { LocalProjectRepository, MemoryStore } from "../projectRepository";
import { ProjectLoadError } from "../projectDocument";
import { houseFitsLot, rotatePlacementAboutCenter, translatePlacement } from "../placement";

const template: ProjectModel = {
  schemaVersion: 1,
  id: "template",
  name: "Template",
  site: projectFile.site as unknown as SiteModel,
  house: house as unknown as HouseModel,
};

async function firstTestParcel() {
  const provider = testParcelProvider();
  const parcels = await provider.listInBounds({ south: 1, west: -62, north: 9, east: -56 });
  expect(parcels.length).toBeGreaterThan(0);
  return parcels;
}

describe("editing workflow (integration)", () => {
  it("parcel → move → rotate → save → reload keeps every edit", async () => {
    const store = new MemoryStore();
    const repo = new LocalProjectRepository(store, "gh3d", () => "2026-09-25T10:00:00.000Z");
    let project = createNewProject(template, "Workflow", "wf-1");
    expect(validateProjectModel(project)).toEqual([]);

    // 1. Pick a parcel the house fits on.
    const parcels = await firstTestParcel();
    let placed: ProjectModel | null = null;
    for (const p of parcels) {
      const r = projectOnParcel(project, p, template.site);
      if (r.ok) {
        placed = r.project;
        break;
      }
    }
    expect(placed).not.toBeNull();
    project = placed!;
    expect(validateProjectModel(project)).toEqual([]);
    expect(project.site.parcel?.status).toBe("test");
    expect(houseFitsLot(project.house, sitePlacement(project.site), project.site.lot)).toBe(true);

    // 2. Move 0.5 m toward the back, 3. rotate 5° — both small enough to stay on the lot.
    const moved = projectWithPlacement(project, translatePlacement(sitePlacement(project.site), 0, 0.5));
    expect(moved.ok).toBe(true);
    project = (moved as { project: ProjectModel }).project;
    const rotated = projectWithPlacement(project, rotatePlacementAboutCenter(project.house, sitePlacement(project.site), 5));
    expect(rotated.ok).toBe(true);
    project = (rotated as { project: ProjectModel }).project;
    expect(validateProjectModel(project)).toEqual([]);

    // 4. Save and 5. reload.
    await repo.save(project);
    const loaded = await repo.load("wf-1");
    expect(loaded.project).toEqual(project);
    expect(loaded.project.site.housePlacement).toEqual(project.site.housePlacement);
    expect(loaded.project.site.parcel?.geometry).toEqual(project.site.parcel?.geometry);

    // 6. An invalid move (far off the lot) is refused and changes nothing.
    const off = projectWithPlacement(project, translatePlacement(sitePlacement(project.site), 500, 0));
    expect(off.ok).toBe(false);
    expect((off as { error: string }).error).toMatch(/cross the lot boundary/);

    // 7. A saved file edited by hand so the house is off the lot is refused on load.
    const key = "gh3d:project:wf-1";
    const doc = JSON.parse(store.getItem(key)!);
    doc.project.site.housePlacement.position[0] += 500;
    store.setItem(key, JSON.stringify(doc));
    let err: unknown = null;
    try {
      await repo.load("wf-1");
    } catch (e) {
      err = e;
    }
    expect(err).toBeInstanceOf(ProjectLoadError);
    expect((err as ProjectLoadError).details.join(" ")).toMatch(/House footprint extends outside the lot/);
  });

  it("a parcel the house cannot fit on is refused with the outer wall size", async () => {
    const project = createNewProject(template, "Tiny", "wf-2");
    const big: HouseModel = {
      ...project.house,
      walls: project.house.walls.map((w) => ({ ...w, start: [w.start[0] * 10, w.start[1] * 10], end: [w.end[0] * 10, w.end[1] * 10] })),
      openings: [],
      rooms: [],
    };
    const parcels = await firstTestParcel();
    const geo = parcels.find((p) => p.status === "test")!;
    const r = projectOnParcel({ ...project, house: big }, geo, template.site);
    expect(r.ok).toBe(false);
    expect((r as { error: string }).error).toMatch(/doesn't fit inside/);
  });
});
