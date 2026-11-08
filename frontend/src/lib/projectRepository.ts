/**
 * Project persistence behind one interface, so the UI never touches storage
 * directly and a cloud implementation can replace the local one later:
 *
 *   ProjectRepository            ← the app uses only this
 *    ├── LocalProjectRepository  (browser localStorage, today)
 *    └── (CloudProjectRepository — future: accounts + server)
 *
 * What is stored is the versioned ProjectDocument (projectDocument.ts):
 * structured data only — no three.js objects, no textures (materials are
 * catalogue ids). Presentation state such as the camera is kept apart, in
 * a ViewStateStore, so it never becomes part of the project.
 *
 * Why localStorage: a project is ~15–150 KB of JSON (house, site, yard
 * choices, optional OpenStreetMap surroundings), well inside the ~5 MB
 * per-origin quota, and it is synchronous, which lets the last edit be
 * written safely when the page is closed. The KeyValueStore seam means an
 * IndexedDB-backed store can be swapped in if projects grow.
 */
import type { ProjectModel } from "./projectModel";
import { desktopSettings } from './desktopTransport';
import type { ParcelStatus } from "./gis/parcel";
import {
  type LoadedProject,
  ProjectLoadError,
  createProjectDocument,
  parseProjectText,
  serializeProjectDocument,
} from "./projectDocument";

export interface ProjectSummary {
  id: string;
  name: string;
  createdAt: string;
  updatedAt: string;
  /** Parcel id when the project sits on a parcel (demo or official). */
  parcelId: string | null;
  parcelStatus: ParcelStatus | null;
}

export interface ProjectRepository {
  list(): Promise<ProjectSummary[]>;
  /** Throws ProjectLoadError ("not-found", "invalid", "too-new", …). Never modifies what it reads. */
  load(id: string): Promise<LoadedProject>;
  save(project: ProjectModel): Promise<ProjectSummary>;
  delete(id: string): Promise<void>;
}

/** The subset of the Web Storage API the repository needs (localStorage fits). */
export interface KeyValueStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
  readonly length?: number;
  key?(index: number): string | null;
}

/** In-memory store: for tests, and as a fallback when localStorage is unavailable. */
export class MemoryStore implements KeyValueStore {
  private data = new Map<string, string>();
  getItem(k: string) {
    return this.data.has(k) ? this.data.get(k)! : null;
  }
  setItem(k: string, v: string) {
    this.data.set(k, String(v));
  }
  removeItem(k: string) {
    this.data.delete(k);
  }
  get length() {
    return this.data.size;
  }
  key(i: number) {
    return [...this.data.keys()][i] ?? null;
  }
}

export class StorageFullError extends Error {
  constructor() {
    super("Browser storage is full — export your project to keep a copy, or delete old projects.");
    this.name = "StorageFullError";
  }
}

export class LocalProjectRepository implements ProjectRepository {
  constructor(
    private readonly store: KeyValueStore,
    private readonly prefix = "gh3d",
    private readonly now: () => string = () => new Date().toISOString(),
  ) {}

  private projectKey(id: string) {
    return `${this.prefix}:project:${id}`;
  }
  private get indexKey() {
    return `${this.prefix}:index`;
  }

  // All methods do their storage work synchronously (before any await), so a
  // save started from a "pagehide" handler completes before the page goes.

  async list(): Promise<ProjectSummary[]> {
    return [...this.readIndex()].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  }

  async load(id: string): Promise<LoadedProject> {
    const text = this.store.getItem(this.projectKey(id));
    if (text == null) throw new ProjectLoadError("not-found", `There is no saved project "${id}".`);
    return parseProjectText(text);
  }

  async save(project: ProjectModel): Promise<ProjectSummary> {
    const savedAt = this.now();
    const text = serializeProjectDocument(createProjectDocument(project, savedAt));
    const index = this.readIndex();
    const prev = index.find((s) => s.id === project.id);
    const summary: ProjectSummary = {
      id: project.id,
      name: project.name,
      createdAt: prev?.createdAt ?? savedAt,
      updatedAt: savedAt,
      parcelId: project.site.parcel?.id ?? null,
      parcelStatus: project.site.parcel?.status ?? null,
    };
    try {
      this.store.setItem(this.projectKey(project.id), text);
      this.writeIndex([summary, ...index.filter((s) => s.id !== project.id)]);
    } catch (e) {
      if (isQuotaError(e)) throw new StorageFullError();
      throw e;
    }
    return summary;
  }

  async delete(id: string): Promise<void> {
    this.store.removeItem(this.projectKey(id));
    this.writeIndex(this.readIndex().filter((s) => s.id !== id));
  }

  /** The index of saved projects; rebuilt from the stored documents if it is missing or damaged. */
  private readIndex(): ProjectSummary[] {
    const text = this.store.getItem(this.indexKey);
    if (text != null) {
      try {
        const parsed: unknown = JSON.parse(text);
        if (Array.isArray(parsed) && parsed.every(isSummary)) return parsed;
      } catch {
        // fall through to a rebuild
      }
    }
    return this.rebuildIndex();
  }

  private rebuildIndex(): ProjectSummary[] {
    const out: ProjectSummary[] = [];
    const n = this.store.length ?? 0;
    const prefix = `${this.prefix}:project:`;
    for (let i = 0; i < n; i++) {
      const key = this.store.key?.(i);
      if (!key?.startsWith(prefix)) continue;
      const id = key.slice(prefix.length);
      let name = id;
      let updatedAt = "";
      let parcelId: string | null = null;
      let parcelStatus: ProjectSummary["parcelStatus"] = null;
      try {
        const doc = JSON.parse(this.store.getItem(key) ?? "{}");
        name = typeof doc?.project?.name === "string" ? doc.project.name : id;
        updatedAt = typeof doc?.savedAt === "string" ? doc.savedAt : "";
        parcelId = doc?.project?.site?.parcel?.id ?? null;
        parcelStatus = doc?.project?.site?.parcel?.status ?? null;
      } catch {
        name = `${id} (damaged)`;
      }
      out.push({ id, name, createdAt: updatedAt, updatedAt, parcelId, parcelStatus });
    }
    return out;
  }

  private writeIndex(index: ProjectSummary[]) {
    this.store.setItem(this.indexKey, JSON.stringify(index));
  }
}

/** Camera pose: presentation state, stored per project but outside the ProjectModel. */
export interface CameraPose {
  position: [number, number, number];
  target: [number, number, number];
}

export class ViewStateStore {
  constructor(
    private readonly store: KeyValueStore,
    private readonly prefix = "gh3d",
  ) {}

  getCamera(projectId: string): CameraPose | null {
    try {
      const v = JSON.parse(this.store.getItem(`${this.prefix}:view:${projectId}`) ?? "null");
      const ok = (a: unknown) => Array.isArray(a) && a.length === 3 && a.every((n) => typeof n === "number" && Number.isFinite(n));
      return v && ok(v.position) && ok(v.target) ? { position: v.position, target: v.target } : null;
    } catch {
      return null;
    }
  }

  setCamera(projectId: string, pose: CameraPose) {
    try {
      this.store.setItem(`${this.prefix}:view:${projectId}`, JSON.stringify(pose));
    } catch {
      // Presentation state is optional: ignore storage errors.
    }
  }

  forget(projectId: string) {
    this.store.removeItem(`${this.prefix}:view:${projectId}`);
  }

  getLastProjectId(): string | null {
    return this.store.getItem(`${this.prefix}:last`);
  }

  setLastProjectId(id: string) {
    try {
      this.store.setItem(`${this.prefix}:last`, id);
    } catch {
      // optional
    }
  }
}

/** localStorage when the browser allows it, else memory (with `persistent: false`). */
export function browserStore(): { store: KeyValueStore; persistent: boolean } {
  const desktop = desktopSettings();
  if (desktop) return { store: desktop, persistent: true };
  try {
    const ls = window.localStorage;
    const probe = "gh3d:probe";
    ls.setItem(probe, "1");
    ls.removeItem(probe);
    return { store: ls, persistent: true };
  } catch {
    return { store: new MemoryStore(), persistent: false };
  }
}

/** A new, unique project id. */
export function newProjectId(): string {
  const c = globalThis.crypto;
  const uuid = c?.randomUUID
    ? c.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}${Math.random().toString(36).slice(2, 10)}`;
  return `p-${uuid}`;
}

function isSummary(v: unknown): v is ProjectSummary {
  const s = v as ProjectSummary;
  return !!s && typeof s.id === "string" && typeof s.name === "string" && typeof s.updatedAt === "string";
}

function isQuotaError(e: unknown): boolean {
  return (
    typeof e === "object" &&
    e !== null &&
    ((e as { name?: string }).name === "QuotaExceededError" || (e as { code?: number }).code === 22 || (e as { code?: number }).code === 1014)
  );
}
