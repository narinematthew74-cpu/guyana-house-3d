import { NextRequest } from 'next/server';
import { desktopEnabled, desktopGate } from '@/lib/desktopSecurity';
import { desktopStorage } from '@/lib/desktopStorage';
import { MAX_PROJECT_BYTES } from '@/lib/projectDocument';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';
async function handle(request: NextRequest) {
  if (!desktopEnabled()) return new Response('Not found', { status: 404 });
  const refused = desktopGate(request);
  if (refused) return refused;
  const q = request.nextUrl.searchParams, kind = q.get('kind'), id = q.get('id') ?? '';
  try {
    const store = desktopStorage();
    if (request.method === 'GET') {
      if (kind === 'status') return Response.json({ ok: true, dataDirectory: store.root });
      if (kind === 'projects') return Response.json(await store.list());
      if (kind === 'project') return new Response(await store.load(id), { headers: { 'Content-Type': 'application/json' } });
      if (kind === 'settings') return Response.json(await store.settings());
      if (kind === 'image') return Response.json(await store.image(id));
      if (kind === 'backups') return Response.json(await store.backups(id));
      if (kind === 'recovery') return Response.json(await store.recovery());
      if (kind === 'backup') return new Response(await store.backupText(id, q.get('name') ?? ''), { headers: { 'Content-Type': 'application/json' } });
    }
    if (request.method === 'DELETE' && kind === 'project') { await store.delete(id); return Response.json({ ok: true }); }
    if (request.method === 'PUT') {
      const max = kind === 'image' ? 33 * 1024 * 1024 : MAX_PROJECT_BYTES;
      if (Number(request.headers.get('content-length')) > max) return new Response('Too large', { status: 413 });
      const reader = request.body?.getReader();
      if (!reader) return new Response('Missing body', { status: 400 });
      const chunks: Uint8Array[] = []; let total = 0;
      while (true) {
        const { value, done } = await reader.read(); if (done) break;
        total += value.byteLength;
        if (total > max) { await reader.cancel(); return new Response('Too large', { status: 413 }); }
        chunks.push(value);
      }
      const text = Buffer.concat(chunks).toString('utf8');
      if (kind === 'project') return Response.json(await store.save(text));
      if (kind === 'settings') { await store.saveSettings(JSON.parse(text)); return Response.json({ ok: true }); }
      if (kind === 'image') { await store.saveImage(id, JSON.parse(text)); return Response.json({ ok: true }); }
    }
    return new Response('Unsupported operation', { status: 400 });
  } catch (e) { return Response.json({ error: e instanceof Error ? e.message : 'Local storage failed' }, { status: 400 }); }
}
export const GET = handle;
export const PUT = handle;
export const DELETE = handle;
