/** Server-only, private application storage. No client-supplied value is a file path. */
import { createHash, randomUUID } from 'node:crypto';
import { mkdir, readFile, readdir, rename, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createProjectDocument, parseProjectText, serializeProjectDocument } from './projectDocument';
import type { ProjectSummary } from './projectRepository';

const KEEP_BACKUPS = 5;
export class DesktopStorage {
  private tail: Promise<unknown> = Promise.resolve();
  private lastBackupAt = 0;
  constructor(readonly root: string) {}
  private serial<T>(operation: () => Promise<T>): Promise<T> {
    const result = this.tail.then(operation);
    this.tail = result.catch(() => {});
    return result;
  }
  private key(id: string): string {
    if (typeof id !== 'string' || !id || id.length > 2048) throw new Error('Invalid storage identity');
    return createHash('sha256').update(id).digest('hex');
  }
  private file(area: string, id: string): string { return path.join(this.root, area, `${this.key(id)}.json`); }
  private async atomic(file: string, text: string) {
    await mkdir(path.dirname(file), { recursive: true });
    const temp = `${file}.${randomUUID()}.tmp`;
    try { await writeFile(temp, text, { flag: 'wx', mode: 0o600 }); await rename(temp, file); }
    finally { await rm(temp, { force: true }); }
  }
  private async optional(file: string): Promise<string | null> {
    try { return await readFile(file, 'utf8'); }
    catch (e) { if ((e as NodeJS.ErrnoException).code === 'ENOENT') return null; throw e; }
  }
  private async backup(id: string, text: string) {
    const dir = path.join(this.root, 'backups', this.key(id));
    this.lastBackupAt = Math.max(Date.now(), this.lastBackupAt + 1);
    await this.atomic(path.join(dir, `${this.lastBackupAt}-${randomUUID()}.json`), text);
    const files = (await readdir(dir)).filter(f => /^\d+-[\da-f-]+\.json$/.test(f)).sort().reverse();
    for (const old of files.slice(KEEP_BACKUPS)) await rm(path.join(dir, old));
  }
  private summary(text: string): ProjectSummary {
    const { project, savedAt } = parseProjectText(text);
    const createdAt = JSON.parse(text).desktopCreatedAt;
    return { id: project.id, name: project.name, createdAt: typeof createdAt === 'string' ? createdAt : savedAt ?? '', updatedAt: savedAt ?? '', parcelId: project.site.parcel?.id ?? null, parcelStatus: project.site.parcel?.status ?? null };
  }
  async list(): Promise<ProjectSummary[]> {
    await this.tail;
    const dir = path.join(this.root, 'projects');
    await mkdir(dir, { recursive: true });
    const summaries: ProjectSummary[] = [];
    for (const f of (await readdir(dir)).filter(f => /^[\da-f]{64}\.json$/.test(f))) {
      // Surface corruption rather than silently hiding a user's project.
      summaries.push(this.summary(await readFile(path.join(dir, f), 'utf8')));
    }
    return summaries.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  }
  async load(id: string): Promise<string> {
    await this.tail;
    const text = await this.optional(this.file('projects', id));
    if (text === null) throw new Error('Project not found');
    const loaded = parseProjectText(text);
    if (loaded.project.id !== id) throw new Error('Project identity mismatch');
    return text;
  }
  save(text: string): Promise<ProjectSummary> {
    const { project } = parseProjectText(text);
    return this.serial(async () => {
      const file = this.file('projects', project.id);
      const previous = await this.optional(file);
      let createdAt: string | undefined;
      try { const old = JSON.parse(previous ?? '{}'); createdAt = old.desktopCreatedAt ?? old.savedAt; } catch {}
      const document = createProjectDocument(project);
      document.desktopCreatedAt = createdAt ?? document.savedAt;
      const stored = serializeProjectDocument(document);
      if (previous !== null) await this.backup(project.id, previous);
      await this.atomic(file, stored);
      return this.summary(stored);
    });
  }
  delete(id: string): Promise<void> {
    return this.serial(async () => {
      const file = this.file('projects', id), previous = await this.optional(file);
      if (previous !== null) { await this.backup(id, previous); await rm(file); }
    });
  }
  async backups(id: string): Promise<string[]> {
    await this.tail;
    const dir = path.join(this.root, 'backups', this.key(id));
    try {
      const valid: string[] = [];
      for (const name of (await readdir(dir)).filter(f => /^\d+-[\da-f-]+\.json$/.test(f)).sort().reverse()) {
        const text = await readFile(path.join(dir, name), 'utf8');
        try { if (parseProjectText(text).project.id === id) valid.push(name); } catch { /* Retain damaged copies, but never offer them as usable recovery versions. */ }
      }
      return valid;
    }
    catch (e) { if ((e as NodeJS.ErrnoException).code === 'ENOENT') return []; throw e; }
  }
  async recovery(): Promise<ProjectSummary[]> {
    await this.tail;
    const dir = path.join(this.root, 'backups');
    await mkdir(dir, { recursive: true });
    const result: ProjectSummary[] = [];
    for (const folder of (await readdir(dir)).filter(f => /^[\da-f]{64}$/.test(f))) {
      const files = (await readdir(path.join(dir, folder))).filter(f => /^\d+-[\da-f-]+\.json$/.test(f)).sort().reverse();
      for (const name of files) {
        const text = await readFile(path.join(dir, folder, name), 'utf8');
        try { const summary = this.summary(text); if (this.key(summary.id) !== folder) continue; result.push(summary); break; }
        catch { /* A damaged latest version must not hide older recoverable projects. */ }
      }
    }
    return result;
  }
  async backupText(id: string, name: string): Promise<string> {
    if (!/^\d+-[\da-f-]+\.json$/.test(name)) throw new Error('Invalid backup identity');
    const text = await readFile(path.join(this.root, 'backups', this.key(id), name), 'utf8');
    if (parseProjectText(text).project.id !== id) throw new Error('Backup identity mismatch');
    return text;
  }
  async settings(): Promise<Record<string, string>> {
    await this.tail;
    const settings = JSON.parse(await this.optional(path.join(this.root, 'settings.json')) ?? '{}');
    this.checkSettings(settings);
    return settings;
  }
  private checkSettings(settings: Record<string, string>) {
    if (!settings || typeof settings !== 'object' || Array.isArray(settings) || Object.entries(settings).some(([k, v]) => !k.startsWith('gh3d:') || typeof v !== 'string') || Buffer.byteLength(JSON.stringify(settings)) > 1024 * 1024) throw new Error('Invalid settings');
  }
  saveSettings(settings: Record<string, string>): Promise<void> {
    this.checkSettings(settings);
    return this.serial(() => this.atomic(path.join(this.root, 'settings.json'), JSON.stringify(settings)));
  }
  async image(id: string): Promise<string | null> { await this.tail; return this.optional(this.file('images', id)); }
  saveImage(id: string, image: string): Promise<void> {
    if (!/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=\r\n]+$/.test(image) || image.length > 32 * 1024 * 1024) throw new Error('Invalid drawing image');
    return this.serial(() => this.atomic(this.file('images', id), image));
  }
}

let singleton: DesktopStorage | undefined;
export function desktopStorage(): DesktopStorage {
  const root = process.env.GHAI_DESKTOP_DATA;
  if (process.env.GHAI_DESKTOP !== '1' || !root || !path.isAbsolute(root)) throw new Error('Desktop storage unavailable');
  return singleton ??= new DesktopStorage(root);
}
