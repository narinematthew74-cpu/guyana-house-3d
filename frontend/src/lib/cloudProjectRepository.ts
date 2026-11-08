import type { ProjectModel } from "./projectModel";
import { createProjectDocument, parseProjectText, type LoadedProject } from "./projectDocument";
import { LocalProjectRepository, type KeyValueStore, type ProjectRepository, type ProjectSummary } from "./projectRepository";
import { reviewAssetId, reviewImage } from "./reviewAssets";

interface CloudRow {
  id: string; name: string; created_at: string; updated_at: string; revision: number;
  parcel_id: string | null; parcel_status: ProjectSummary["parcelStatus"];
  document?: unknown; assets?: Record<string, string>;
}
const summary = (row: CloudRow): ProjectSummary => ({ id: row.id, name: row.name, createdAt: row.created_at, updatedAt: row.updated_at, parcelId: row.parcel_id, parcelStatus: row.parcel_status });

export class CloudProjectRepository implements ProjectRepository {
  private revisions = new Map<string, number>();
  private queues = new Map<string, Promise<unknown>>();
  readonly backup: LocalProjectRepository;

  constructor(private readonly store: KeyValueStore, readonly userId: string, private readonly request: typeof fetch = (input, init) => globalThis.fetch(input, init)) {
    this.backup = new LocalProjectRepository(store, `gh3d:cloud:${userId}`);
  }

  private async api(method: string, body?: unknown, id?: string): Promise<unknown> {
    const response = await this.request(`/api/cloud/projects${id ? `?id=${encodeURIComponent(id)}` : ""}`, {
      method, credentials: "same-origin", cache: "no-store", keepalive: method === "DELETE",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Cloud storage is unavailable. Your browser backup is safe.");
    return data;
  }

  async list(): Promise<ProjectSummary[]> {
    const rows = await this.api("GET") as CloudRow[];
    for (const row of rows) if (!this.revisions.has(row.id)) this.revisions.set(row.id, row.revision);
    return rows.map(summary);
  }

  async load(id: string): Promise<LoadedProject> {
    await this.queues.get(id)?.catch(() => undefined);
    const pending = this.store.getItem(`gh3d:cloud:${this.userId}:pending:${id}`);
    if (pending !== null) {
      const revision = Number(pending);
      if (!Number.isSafeInteger(revision) || revision < 0) throw new Error("The browser backup revision is damaged. Export the backup from Settings.");
      const loaded = await this.backup.load(id);
      this.revisions.set(id, revision);
      return { ...loaded, warnings: [...loaded.warnings, "Unsynced browser edits were restored. Save again to retry; if another device changed the cloud copy, export these edits before resolving the conflict."] };
    }
    const row = await this.api("GET", undefined, id) as CloudRow;
    const loaded = parseProjectText(JSON.stringify(row.document));
    if (loaded.project.id !== id) throw new Error("Cloud project ID does not match its document.");
    for (const sheet of loaded.project.aiReview?.sheets ?? []) {
      const image = row.assets?.[reviewAssetId(sheet)];
      if (image) await reviewImage({ ...sheet, image });
    }
    this.revisions.set(id, row.revision);
    await this.backup.save(loaded.project);
    return loaded;
  }

  save(project: ProjectModel): Promise<ProjectSummary> {
    // Write immediately, before awaiting network or another pending save, including on pagehide.
    const backup = this.backup.save(project);
    // The network queue may wait a while; attach a rejection handler immediately.
    void backup.catch(() => undefined);
    const pendingKey = `gh3d:cloud:${this.userId}:pending:${project.id}`;
    try { this.store.setItem(pendingKey, String(this.revisions.get(project.id) ?? 0)); }
    catch (error) { return Promise.reject(error); }
    const previous = this.queues.get(project.id) ?? Promise.resolve();
    const operation = previous.catch(() => undefined).then(async () => {
      await backup;
      const assets: Record<string, string> = {};
      for (const sheet of project.aiReview?.sheets ?? []) {
        const image = await reviewImage(sheet);
        if (image) assets[reviewAssetId(sheet)] = image;
      }
      const row = await this.api("PUT", { id: project.id, revision: this.revisions.get(project.id) ?? 0, document: createProjectDocument(project), assets }) as CloudRow;
      this.revisions.set(project.id, row.revision);
      if (this.queues.get(project.id) === operation) this.store.removeItem(pendingKey);
      else this.store.setItem(pendingKey, String(row.revision));
      return summary(row);
    });
    this.queues.set(project.id, operation);
    void operation.finally(() => { if (this.queues.get(project.id) === operation) this.queues.delete(project.id); }).catch(() => undefined);
    return operation;
  }

  async delete(id: string): Promise<void> {
    await this.queues.get(id);
    await this.api("DELETE", { id, revision: this.revisions.get(id) ?? 0 });
    this.revisions.delete(id);
    this.store.removeItem(`gh3d:cloud:${this.userId}:pending:${id}`);
    await this.backup.delete(id);
  }

  async discardUnsyncedEdits(id: string): Promise<void> {
    await this.queues.get(id)?.catch(() => undefined);
    this.store.removeItem(`gh3d:cloud:${this.userId}:pending:${id}`);
    this.revisions.delete(id);
  }
}
