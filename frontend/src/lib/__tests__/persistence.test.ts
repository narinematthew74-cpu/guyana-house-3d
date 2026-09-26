import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import type { ProjectModel, SiteModel } from "../projectModel";
import { createNewProject, cleanProjectName } from "../projectFactory";
import { LocalProjectRepository, MemoryStore, ViewStateStore, StorageFullError, newProjectId } from "../projectRepository";
import {
  MIGRATIONS,
  PROJECT_FILE_KIND,
  PROJECT_SCHEMA_VERSION,
  ProjectLoadError,
  createProjectDocument,
  effectiveMaterials,
  effectiveYard,
  exportFileName,
  parseProjectText,
  readProjectDocument,
  serializeProjectDocument,
} from "../projectDocument";
import { siteFromParcel } from "../siteSetup";
import { DEMO_001 } from "../parcels";
import { rotatePlacementAboutCenter, translatePlacement } from "../placement";
import { DEFAULT_YARD_OPTIONS, applyYardOptions } from "../yardPresets";

const template: ProjectModel = {
  schemaVersion: 1,
  id: projectFile.id,
  name: projectFile.name,
  site: projectFile.site as unknown as SiteModel,
  house: house as unknown as HouseModel,
};

/** A fresh repository over its own store; `reopen` simulates a page reload (new objects, same storage). */
function setup() {
  const store = new MemoryStore();
  let t = 0;
  const clock = () => new Date(Date.UTC(2026, 8, 24, 12, 0, t++)).toISOString();
  const repo = new LocalProjectRepository(store, "gh3d", clock);
  return { store, repo, reopen: () => new LocalProjectRepository(store, "gh3d", clock) };
}

/** A project edited the way a user would: DEMO-001, moved, turned, new materials and yard. */
function editedProject(): ProjectModel {
  const p = createNewProject(template, "My Georgetown House", "p-test-1");
  const site = siteFromParcel(DEMO_001, p.house, p.site);
  const moved = rotatePlacementAboutCenter(p.house, translatePlacement(site.housePlacement!, 0, 1.5), 90);
  return {
    ...p,
    site: { ...site, housePlacement: moved },
    finishes: { materials: { walls: "acrylic-pastel-blue", floor: "ceramic-grey-40", roof: "painted-red" } },
    yard: { ...DEFAULT_YARD_OPTIONS, frontFence: "zinc-sheet", boundaryFence: "wood-paling", gate: "grill-sliding", driveway: "pavers-brick-terracotta", paths: "pavers-slab-grey", drain: "earth" },
  };
}

describe("creating projects", () => {
  it("1. creates a clean, local project with a unique id", () => {
    const a = createNewProject(template);
    const b = createNewProject(template);
    expect(a.id).toMatch(/^p-/);
    expect(a.id === b.id).toBe(false);
    expect(a.name).toBe("Untitled project");
    expect(a.site.parcel ?? null).toBeNull();
    expect(a.site.location ?? null).toBeNull();
    expect(a.finishes?.materials.walls).toBe("acrylic-off-white");
    expect(a.yard?.frontFence).toBe("block-grill");
    // The template is not shared by reference.
    a.house.walls[0].start[0] = 99;
    expect(template.house.walls[0].start[0]).toBe(0);
    expect(newProjectId() === newProjectId()).toBe(false);
  });

  it("cleans project names", () => {
    expect(cleanProjectName("  My   house ")).toBe("My house");
    expect(cleanProjectName("   ")).toBe("Untitled project");
    expect(cleanProjectName("x".repeat(300)).length).toBe(120);
  });
});

describe("saving and loading", () => {
  it("2–3. saves a project and loads it back identical", async () => {
    const { repo } = setup();
    const p = editedProject();
    const summary = await repo.save(p);
    expect(summary.id).toBe(p.id);
    expect(summary.parcelId).toBe("DEMO-001");
    expect(summary.parcelStatus).toBe("demo");
    const loaded = await repo.load(p.id);
    expect(loaded.project).toEqual(p);
    expect(loaded.warnings).toEqual([]);
    expect(loaded.fromVersion).toBe(PROJECT_SCHEMA_VERSION);
  });

  it("4–9. everything survives a reload: position, rotation, materials, yard, demo location", async () => {
    const { repo, reopen } = setup();
    const p = editedProject();
    await repo.save(p);
    const after = (await reopen().load(p.id)).project; // new repository object = page reload
    expect(after.site.housePlacement).toEqual(p.site.housePlacement);
    expect(after.site.housePlacement?.rotation).toBe(90);
    expect(after.finishes).toEqual(p.finishes);
    expect(effectiveMaterials(after)).toEqual(p.finishes!.materials);
    expect(after.yard).toEqual(p.yard);
    // The derived yard (fences, gates, drain bridges, driveway, paths) is rebuilt identically.
    expect(applyYardOptions(after.site, after.house, effectiveYard(after))).toEqual(applyYardOptions(p.site, p.house, p.yard!));
    expect(after.site.location).toEqual(DEMO_001.location);
    expect(after.site.orientation).toEqual(DEMO_001.orientation);
    expect(after.site.parcel?.id).toBe("DEMO-001");
    expect(after.site.parcel?.status).toBe("demo");
    expect(after.site.lot.polygon).toEqual(DEMO_001.boundary);
  });

  it("keeps the saved timestamps and lists newest first", async () => {
    const { repo } = setup();
    const a = createNewProject(template, "A", "p-a");
    const b = createNewProject(template, "B", "p-b");
    await repo.save(a);
    await repo.save(b);
    const first = (await repo.list()).find((s) => s.id === "p-a")!;
    await repo.save({ ...a, name: "A renamed" });
    const list = await repo.list();
    expect(list.map((s) => s.id)).toEqual(["p-a", "p-b"]);
    expect(list[0].name).toBe("A renamed");
    expect(list[0].createdAt).toBe(first.createdAt);
    expect(list[0].updatedAt > first.updatedAt).toBe(true);
  });

  it("15. multiple projects don't overwrite each other", async () => {
    const { repo } = setup();
    const a = createNewProject(template, "House A", "p-a");
    const b = { ...createNewProject(template, "House B", "p-b"), finishes: { materials: { walls: "acrylic-peach", floor: "ceramic-grey-40", roof: "painted-green" } } };
    await repo.save(a);
    await repo.save(b);
    expect((await repo.load("p-a")).project).toEqual(a);
    expect((await repo.load("p-b")).project).toEqual(b);
    expect((await repo.list()).length).toBe(2);
  });

  it("14. deletes a project (and only that project)", async () => {
    const { repo, store } = setup();
    const views = new ViewStateStore(store);
    await repo.save(createNewProject(template, "A", "p-a"));
    await repo.save(createNewProject(template, "B", "p-b"));
    views.setCamera("p-a", { position: [1, 2, 3], target: [0, 0, 0] });
    await repo.delete("p-a");
    views.forget("p-a");
    expect((await repo.list()).map((s) => s.id)).toEqual(["p-b"]);
    expect(views.getCamera("p-a")).toBeNull();
    let err: unknown = null;
    try {
      await repo.load("p-a");
    } catch (e) {
      err = e;
    }
    expect(err instanceof ProjectLoadError && err.code === "not-found").toBe(true);
    expect((await repo.load("p-b")).project.name).toBe("B");
  });

  it("rebuilds a damaged index from the stored projects", async () => {
    const { repo, store } = setup();
    await repo.save(createNewProject(template, "A", "p-a"));
    store.setItem("gh3d:index", "{not json");
    expect((await repo.list()).map((s) => s.name)).toEqual(["A"]);
  });

  it("does not modify a damaged stored project when loading fails", async () => {
    const { repo, store } = setup();
    store.setItem("gh3d:project:p-bad", '{"kind":"guyana-house-3d/project","projectSchemaVersion":1,"project":{"schemaVersion":1}}');
    const before = store.getItem("gh3d:project:p-bad");
    let err: unknown = null;
    try {
      await repo.load("p-bad");
    } catch (e) {
      err = e;
    }
    expect(err instanceof ProjectLoadError && err.code === "invalid").toBe(true);
    expect(store.getItem("gh3d:project:p-bad")).toBe(before);
  });

  it("reports a full storage clearly", async () => {
    const full = new MemoryStore();
    full.setItem = () => {
      const e = new Error("full");
      e.name = "QuotaExceededError";
      throw e;
    };
    let err: unknown = null;
    try {
      await new LocalProjectRepository(full).save(createNewProject(template));
    } catch (e) {
      err = e;
    }
    expect(err instanceof StorageFullError).toBe(true);
  });

  it("keeps the camera as separate presentation state", async () => {
    const { repo, store } = setup();
    const views = new ViewStateStore(store);
    const p = editedProject();
    views.setCamera(p.id, { position: [10, 8, -12], target: [7, 1.2, 11] });
    await repo.save(p);
    expect(views.getCamera(p.id)).toEqual({ position: [10, 8, -12], target: [7, 1.2, 11] });
    // The saved project itself carries no camera.
    expect(store.getItem(`gh3d:project:${p.id}`)!.includes("camera")).toBe(false);
    views.setLastProjectId(p.id);
    expect(views.getLastProjectId()).toBe(p.id);
  });
});

describe("export and import", () => {
  it("10. exports a versioned JSON document with a safe file name", () => {
    const p = editedProject();
    const text = serializeProjectDocument(createProjectDocument(p, "2026-09-24T12:00:00.000Z"));
    const doc = JSON.parse(text);
    expect(doc.kind).toBe(PROJECT_FILE_KIND);
    expect(doc.projectSchemaVersion).toBe(PROJECT_SCHEMA_VERSION);
    expect(doc.project.id).toBe(p.id);
    // Structured data only: material ids, no image data.
    expect(text.includes("data:image")).toBe(false);
    expect(doc.project.finishes.materials.walls).toBe("acrylic-pastel-blue");
    expect(exportFileName("My Georgetown House")).toBe("My-Georgetown-House.project.json");
    expect(exportFileName("  ***  ")).toBe("project.project.json");
    expect(exportFileName("Café / Lot 12")).toBe("Cafe-Lot-12.project.json");
  });

  it("11. imports an export and restores the same project", () => {
    const p = editedProject();
    const text = serializeProjectDocument(createProjectDocument(p));
    const loaded = parseProjectText(text);
    expect(loaded.project).toEqual(p);
    expect(loaded.savedAt).toMatch(/^\d{4}-/);
  });

  it("keeps unknown fields instead of discarding them", () => {
    const p = editedProject();
    const doc = { ...createProjectDocument({ ...p, futureFeature: { x: 1 } } as ProjectModel), note: "from another tool" };
    const loaded = parseProjectText(JSON.stringify(doc));
    expect((loaded.project as unknown as { futureFeature: unknown }).futureFeature).toEqual({ x: 1 });
  });

  it("12. rejects invalid files with a useful error", () => {
    const code = (text: string) => {
      try {
        parseProjectText(text);
        return "accepted";
      } catch (e) {
        return e instanceof ProjectLoadError ? e.code : "crashed";
      }
    };
    expect(code("not json")).toBe("not-json");
    expect(code("[1,2,3]")).toBe("not-a-project");
    expect(code('{"hello":"world"}')).toBe("not-a-project");
    expect(code(JSON.stringify({ kind: PROJECT_FILE_KIND, projectSchemaVersion: "one", project: {} }))).toBe("not-a-project");
    // Right envelope, broken house: a wall with text coordinates.
    const p = editedProject();
    const broken = structuredClone(p) as unknown as { house: { walls: { start: unknown }[] } };
    broken.house.walls[0].start = ["a", "b"];
    expect(code(JSON.stringify(createProjectDocument(broken as unknown as ProjectModel)))).toBe("invalid");
    // Structurally fine but breaks model rules: the house outside the lot.
    const outside = { ...p, site: { ...p.site, housePlacement: { position: [500, 500], rotation: 0 } } } as ProjectModel;
    let details: string[] = [];
    try {
      parseProjectText(JSON.stringify(createProjectDocument(outside)));
    } catch (e) {
      details = e instanceof ProjectLoadError ? e.details : [];
    }
    expect(details).toContain("site: House footprint extends outside the lot");
    // Oversized files are refused before parsing.
    expect(code("x".repeat(6 * 1024 * 1024))).toBe("too-large");
    // A file can't smuggle code: it is only ever JSON.parsed.
    expect(code('{"kind":"guyana-house-3d/project","projectSchemaVersion":1,"project":"function(){}"}')).toBe("invalid");
  });

  it("shows fallbacks (with warnings) for unknown material ids and yard choices, without rewriting the data", () => {
    const p = { ...editedProject(), finishes: { materials: { walls: "gold-leaf", floor: "ceramic-grey-40", roof: "painted-red" } }, yard: { ...DEFAULT_YARD_OPTIONS, frontFence: "laser-fence" } } as unknown as ProjectModel;
    const loaded = parseProjectText(JSON.stringify(createProjectDocument(p)));
    expect(loaded.warnings.length).toBe(2);
    expect(effectiveMaterials(loaded.project).walls).toBe("acrylic-off-white");
    expect(effectiveYard(loaded.project).frontFence).toBe("block-grill");
    expect(loaded.project.finishes?.materials.walls).toBe("gold-leaf");
  });
});

describe("schema versions", () => {
  it("13. upgrades a bare (version 0) ProjectModel, e.g. the sample project file", () => {
    const loaded = readProjectDocument(structuredClone(template));
    expect(loaded.fromVersion).toBe(0);
    expect(loaded.project.id).toBe("sample-project");
    expect(Object.keys(MIGRATIONS).map(Number)).toEqual([0, 1]);
  });

  it("13. refuses a project from a newer version instead of guessing", () => {
    const doc = { ...createProjectDocument(editedProject()), projectSchemaVersion: PROJECT_SCHEMA_VERSION + 1 };
    let err: unknown = null;
    try {
      readProjectDocument(doc);
    } catch (e) {
      err = e;
    }
    expect(err instanceof ProjectLoadError && err.code === "too-new").toBe(true);
    expect((err as Error).message).toMatch(/newer version/);
  });

  it("13. runs migrations in order up to the target version", () => {
    // Simulate a future v3 with a temporary migration.
    MIGRATIONS[2] = (doc) => ({ ...doc, projectSchemaVersion: 3, project: { ...(doc.project as object), migratedTo3: true } });
    try {
      const loaded = readProjectDocument(structuredClone(template), 3);
      expect(loaded.fromVersion).toBe(0);
      expect((loaded.project as unknown as { migratedTo3: boolean }).migratedTo3).toBe(true);
    } finally {
      delete MIGRATIONS[2];
    }
  });

  it("13. upgrades a Milestone 6 (v1) project: DEMO-001 gains non-authoritative provenance", () => {
    const p = editedProject();
    const v1 = { kind: PROJECT_FILE_KIND, projectSchemaVersion: 1, savedAt: "2026-09-24T12:00:00.000Z", project: structuredClone(p) };
    delete (v1.project.site.parcel as { provenance?: unknown }).provenance;
    const loaded = readProjectDocument(v1);
    expect(loaded.fromVersion).toBe(1);
    expect(loaded.project.site.parcel?.provenance?.provider).toBe("demo");
    expect(loaded.project.site.parcel?.provenance?.authoritative).toBe(false);
    expect(loaded.project.site.housePlacement).toEqual(p.site.housePlacement);
  });

});
