import { afterEach, describe, expect, it } from 'vitest';
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { DesktopStorage } from '../desktopStorage';
import { createProjectDocument, serializeProjectDocument, parseProjectText } from '../projectDocument';
import { sampleProject } from '../../data/sampleProject';

const roots: string[] = [];
async function storage() { const root = await mkdtemp(path.join(os.tmpdir(), 'gh3d-storage-test-')); roots.push(root); return new DesktopStorage(root); }
const projectText = (name = 'Local house', id = 'p-desktop') => serializeProjectDocument(createProjectDocument({ ...structuredClone(sampleProject), id, name }));
afterEach(async () => { for (const root of roots.splice(0)) await rm(root, { recursive: true, force: true }); });

describe('desktop disk persistence', () => {
  it('saves, reloads through a new instance and isolates arbitrary identities from file paths', async () => {
    const store = await storage(); await store.save(projectText('My house', '../../outside'));
    expect((await new DesktopStorage(store.root).list())[0].name).toBe('My house');
    expect(parseProjectText(await store.load('../../outside')).project.id).toBe('../../outside');
    expect((await readdir(path.join(store.root, 'projects')))[0]).toMatch(/^[a-f\d]{64}\.json$/);
    expect((await readdir(store.root)).sort()).toEqual(['projects']);
  });
  it('rejects malformed imports without changing the saved house', async () => {
    const store = await storage(); await store.save(projectText());
    await expect(async () => store.save('{"not":"a house"}')).rejects.toThrow();
    expect(parseProjectText(await store.load('p-desktop')).project.name).toBe('Local house');
  });
  it('serializes overlapping saves, preserves creation time, and retains five previous versions', async () => {
    const store = await storage(); const initial = await store.save(projectText('Initial'));
    await Promise.all(Array.from({ length: 8 }, (_, i) => store.save(projectText(`Edit ${i}`))));
    const summary = (await store.list())[0];
    expect(summary.name).toBe('Edit 7'); expect(summary.createdAt).toBe(initial.createdAt);
    const backups = await store.backups('p-desktop'); expect(backups).toHaveLength(5);
    expect(parseProjectText(await store.backupText('p-desktop', backups[0])).project.name).toBe('Edit 6');
    expect((await readdir(path.join(store.root, 'projects'))).some(f => f.endsWith('.tmp'))).toBe(false);
  });
  it('retains a recoverable version before deletion and can restore it', async () => {
    const store = await storage(); await store.save(projectText()); await store.delete('p-desktop');
    expect(await store.list()).toEqual([]); expect((await store.recovery())[0].id).toBe('p-desktop');
    const [backup] = await store.backups('p-desktop'); await store.save(await store.backupText('p-desktop', backup));
    expect((await store.list())[0].name).toBe('Local house');
    await expect(store.backupText('p-desktop', '../../settings.json')).rejects.toThrow();
  });
  it('persists settings and source images separately across restarts', async () => {
    const store = await storage(); const image = 'data:image/png;base64,aGVsbG8=';
    await store.saveSettings({ 'gh3d:last': 'p-desktop' }); await store.saveImage('hash:model:1920x1080', image);
    const restarted = new DesktopStorage(store.root);
    expect(await restarted.settings()).toEqual({ 'gh3d:last': 'p-desktop' });
    expect(await restarted.image('hash:model:1920x1080')).toBe(image); expect(await restarted.image('missing')).toBeNull();
    await expect(async () => store.saveSettings({ secret: 'unexpected namespace' })).rejects.toThrow();
    await expect(async () => store.saveImage('invalid', 'data:text/html;base64,aA==')).rejects.toThrow();
    for(const mime of ['jpeg','webp']){const original=`data:image/${mime};base64,b3JpZ2luYWw=`;await store.saveImage(`source:${mime}:original`,original);expect(await new DesktopStorage(store.root).image(`source:${mime}:original`)).toBe(original);}
  });
  it('surfaces disk corruption instead of dropping unreadable projects', async () => {
    const store = await storage(); await store.save(projectText());
    const [file] = await readdir(path.join(store.root, 'projects')); await writeFile(path.join(store.root, 'projects', file), 'broken');
    await expect(store.list()).rejects.toThrow();
  });
  it('can recover a corrupt current file without making future backup recovery unusable', async () => {
    const store = await storage(); await store.save(projectText('First')); await store.save(projectText('Second'));
    const [file] = await readdir(path.join(store.root, 'projects')); await writeFile(path.join(store.root, 'projects', file), 'broken');
    const [backup] = await store.backups('p-desktop'); await store.save(await store.backupText('p-desktop', backup));
    expect((await store.list())[0].name).toBe('First');
    expect((await store.recovery())[0].name).toBe('First');
    for (const version of await store.backups('p-desktop')) expect(parseProjectText(await store.backupText('p-desktop', version)).project.id).toBe('p-desktop');
  });
});
