import { afterEach, describe, expect, it, vi } from 'vitest';
import { DesktopSettingsStore, flushDesktop, registerDesktopFlush, trackDesktopWrite } from '../desktopTransport';

afterEach(() => vi.unstubAllGlobals());
describe('desktop close durability', () => {
  it('serializes preferences and waits for the latest acknowledged disk write', async () => {
    const writes: Record<string, string>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url, options) => { writes.push(JSON.parse(options.body)); return Response.json({ ok: true }); }));
    const settings = new DesktopSettingsStore({ 'gh3d:last': 'old' });
    settings.setItem('gh3d:last', 'first'); settings.setItem('gh3d:last', 'latest');
    await settings.flush();
    expect(writes.map(w => w['gh3d:last'])).toEqual(['first', 'latest']);
  });
  it('retries preference failures on close and propagates persistent failures', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(new Response('full', { status: 500 })).mockResolvedValueOnce(Response.json({ ok: true }));
    vi.stubGlobal('fetch', fetcher);
    const settings = new DesktopSettingsStore({}); settings.setItem('gh3d:last', 'project');
    await settings.flush(); expect(fetcher).toHaveBeenCalledTimes(2);
    fetcher.mockResolvedValue(new Response('full', { status: 500 }));
    settings.setItem('gh3d:last', 'unsaved'); await expect(settings.flush()).rejects.toThrow('Local storage failed');
  });
  it('waits for project writes after the originating page has unmounted', async () => {
    let release!: () => void; let closed = false;
    const write = trackDesktopWrite('test-project', () => new Promise<void>(resolve => { release = resolve; }));
    const flush = flushDesktop().then(() => { closed = true; });
    await Promise.resolve(); expect(closed).toBe(false); release();
    await write; await flush; expect(closed).toBe(true);
  });
  it('runs the current editor save callback before allowing close', async () => {
    const save = vi.fn(async () => {}); const unregister = registerDesktopFlush(save);
    await flushDesktop(); expect(save).toHaveBeenCalledOnce(); unregister();
    await flushDesktop(); expect(save).toHaveBeenCalledOnce();
  });
});
