import { describe, expect, it, vi } from "vitest";
import house from "../../data/sample-house.json";
import file from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import type { ProjectModel, SiteModel } from "../projectModel";
import { CloudProjectRepository } from "../cloudProjectRepository";
import { MemoryStore } from "../projectRepository";
import { createProjectDocument } from "../projectDocument";

const project: ProjectModel = { schemaVersion: 1, id: "p-cloud", name: "My home", site: file.site as unknown as SiteModel, house: house as unknown as HouseModel };
const row = (revision = 1) => ({ id: project.id, name: project.name, created_at: "2026-10-09T00:00:00Z", updated_at: "2026-10-09T00:00:00Z", revision, parcel_id: null, parcel_status: null, document: createProjectDocument(project) });
const reply = (data: unknown, status = 200) => Response.json(data, { status });

describe("cloud project persistence", () => {
  it("backs up edits synchronously before the cloud request completes", async () => {
    const store = new MemoryStore();
    const fetcher = vi.fn().mockRejectedValue(new Error("Offline"));
    const repo = new CloudProjectRepository(store, "user-a", fetcher);
    const saved = repo.save(project);
    expect(store.getItem("gh3d:cloud:user-a:project:p-cloud")).toContain("My home");
    await expect(saved).rejects.toThrow("Offline");
    expect((await repo.backup.load(project.id)).project.name).toBe(project.name);
  });

  it("serializes concurrent saves and sends the last server revision", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(reply(row(1))).mockResolvedValueOnce(reply(row(2)));
    const repo = new CloudProjectRepository(new MemoryStore(), "user-a", fetcher);
    await Promise.all([repo.save(project), repo.save({ ...project, name: "Edited home" })]);
    expect(JSON.parse(fetcher.mock.calls[0][1].body).revision).toBe(0);
    expect(JSON.parse(fetcher.mock.calls[1][1].body).revision).toBe(1);
    expect(JSON.parse(fetcher.mock.calls[1][1].body).document.project.name).toBe("Edited home");
  });

  it("keeps a conflicting edit and does not advance its revision on a list refresh", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(reply(row(1))).mockResolvedValueOnce(reply([row(2)]))
      .mockResolvedValueOnce(reply({ error: "Changed on another device" }, 409));
    const repo = new CloudProjectRepository(new MemoryStore(), "user-a", fetcher);
    await repo.load(project.id);
    await repo.list();
    await expect(repo.save({ ...project, name: "Unsynced edit" })).rejects.toThrow("Changed on another device");
    expect(JSON.parse(fetcher.mock.calls[2][1].body).revision).toBe(1);
    expect((await repo.backup.load(project.id)).project.name).toBe("Unsynced edit");
  });

  it("rejects damaged and mismatched cloud documents", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(reply({ ...row(), document: {} }))
      .mockResolvedValueOnce(reply({ ...row(), document: createProjectDocument({ ...project, id: "p-other" }) }));
    const repo = new CloudProjectRepository(new MemoryStore(), "user-a", fetcher);
    await expect(repo.load(project.id)).rejects.toThrow();
    await expect(repo.load(project.id)).rejects.toThrow("ID does not match");
    expect(await repo.backup.list()).toEqual([]);
  });

  it("isolates local backups between accounts", async () => {
    const store = new MemoryStore();
    const fetcher = vi.fn().mockResolvedValue(reply(row()));
    const first = new CloudProjectRepository(store, "user-a", fetcher);
    const second = new CloudProjectRepository(store, "user-b", fetcher);
    await first.save(project);
    expect(await second.backup.list()).toEqual([]);
  });

  it("leaves the browser backup intact when cloud deletion fails", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(reply(row())).mockResolvedValueOnce(reply({ error: "Conflict" }, 409));
    const repo = new CloudProjectRepository(new MemoryStore(), "user-a", fetcher);
    await repo.save(project);
    await expect(repo.delete(project.id)).rejects.toThrow("Conflict");
    expect((await repo.backup.load(project.id)).project.id).toBe(project.id);
  });

  it("restores unsynced edits after reload rather than replacing them with an older cloud copy", async () => {
    const store = new MemoryStore();
    const fetcher = vi.fn().mockResolvedValueOnce(reply(row(1))).mockRejectedValueOnce(new Error("Offline"));
    const repo = new CloudProjectRepository(store, "user-a", fetcher);
    await repo.load(project.id);
    await expect(repo.save({ ...project, name: "My unsynced design" })).rejects.toThrow("Offline");
    const reloadedFetcher = vi.fn().mockResolvedValue(reply(row(2)));
    const reloaded = new CloudProjectRepository(store, "user-a", reloadedFetcher);
    const loaded = await reloaded.load(project.id);
    expect(loaded.project.name).toBe("My unsynced design");
    expect(loaded.warnings.join(" ")).toContain("Unsynced browser edits");
    expect(reloadedFetcher).not.toHaveBeenCalled();
    await reloaded.save(loaded.project);
    expect(JSON.parse(reloadedFetcher.mock.calls[0][1].body).revision).toBe(1);
  });

  it("replaces a pending backup only after an explicit request to use the cloud version", async () => {
    const store = new MemoryStore();
    const fetcher = vi.fn().mockRejectedValueOnce(new Error("Offline")).mockResolvedValueOnce(reply(row(2)));
    const repo = new CloudProjectRepository(store, "user-a", fetcher);
    await expect(repo.save({ ...project, name: "Unsynced" })).rejects.toThrow("Offline");
    expect((await repo.load(project.id)).project.name).toBe("Unsynced");
    await repo.discardUnsyncedEdits(project.id);
    expect((await repo.load(project.id)).project.name).toBe("My home");
  });
});
