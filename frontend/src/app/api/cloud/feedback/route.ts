import { createHash } from 'node:crypto';
import { authenticatedCloud } from '@/lib/cloudServer';
import { feedbackIdValid, validateFeedbackSubmission } from '@/lib/feedbackValidation';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';
const MAX_BYTES = 16 * 1024 * 1024;
const summary = 'id,project_id,status,created_at,example_count,sheet_count';
const answer = (data: unknown, status = 200) => Response.json(data, { status, headers: { 'Cache-Control': 'private, no-store' } });
const fail = (status: number, error: string) => answer({ error }, status);

async function body(request: Request): Promise<unknown> {
  if (Number(request.headers.get('content-length')) > MAX_BYTES) throw new RangeError('Corrections and drawings exceed 16 MB.');
  const reader = request.body?.getReader();
  if (!reader) throw new Error('Send correction data.');
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const next = await reader.read();
    if (next.done) break;
    total += next.value.byteLength;
    if (total > MAX_BYTES) { await reader.cancel(); throw new RangeError('Corrections and drawings exceed 16 MB.'); }
    chunks.push(next.value);
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try { return JSON.parse(new TextDecoder().decode(bytes)); } catch { throw new Error('Invalid JSON.'); }
}

export async function GET() {
  const auth = await authenticatedCloud();
  if (!auth) return fail(401, 'Sign in to view your training contributions.');
  const { data, error } = await auth.client.from('ai_feedback_submissions').select(summary).eq('owner_id', auth.user.id).order('created_at', { ascending: false }).limit(100);
  return error ? fail(503, 'The correction queue is unavailable.') : answer({ submissions: data ?? [] });
}

export async function POST(request: Request) {
  if (request.headers.get('origin') !== (process.env.APP_ORIGIN || new URL(request.url).origin)) return fail(403, 'Request origin is not allowed.');
  const auth = await authenticatedCloud();
  if (!auth) return fail(401, 'Sign in before contributing corrections.');
  let input;
  try { input = validateFeedbackSubmission(await body(request), auth.user.id); }
  catch (error) { return fail(error instanceof RangeError ? 413 : 400, error instanceof Error ? error.message : 'Invalid correction data.'); }
  const owned = await auth.client.from('projects').select('id').eq('owner_id', auth.user.id).eq('id', input.projectId).maybeSingle();
  if (owned.error) return fail(503, 'Project ownership could not be checked.');
  if (!owned.data) return fail(404, 'Save this project to your cloud account before contributing corrections.');
  const payloadHash = createHash('sha256').update(JSON.stringify(input)).digest('hex');
  const imageHashes = Object.fromEntries(Object.entries(input.assets).map(([key, image]) => [key, createHash('sha256').update(Buffer.from(image.slice('data:image/png;base64,'.length), 'base64')).digest('hex')]));
  const row = { id: input.submissionId, owner_id: auth.user.id, project_id: input.projectId, status: 'pending',
    review: input.review, assets: input.assets, consent: input.consent, payload_hash: payloadHash, prepared_image_hashes: imageHashes,
    created_at: new Date().toISOString(), example_count: input.review.examples.length, sheet_count: input.review.sheets.length };
  const inserted = await auth.client.from('ai_feedback_submissions').insert(row).select(summary).maybeSingle();
  if (inserted.error?.code === '23505') {
    const existing = await auth.client.from('ai_feedback_submissions').select(`${summary},payload_hash`).eq('owner_id', auth.user.id).eq('id', input.submissionId).maybeSingle();
    if (existing.error) return fail(503, 'The correction queue is unavailable.');
    if (!existing.data || existing.data.payload_hash !== payloadHash) return fail(409, 'This contribution ID was already used.');
    const { payload_hash: _hash, ...receipt } = existing.data;
    void _hash;
    return answer({ submission: receipt, duplicate: true });
  }
  if (inserted.error?.code === 'P0001' && inserted.error.message === 'GHX_FEEDBACK_QUOTA') return fail(429, 'Your contribution storage limit has been reached (50 submissions or 64 MB of active drawings). Your project corrections are still saved. Withdraw older contributions to free drawing storage.');
  if (inserted.error || !inserted.data) return fail(503, 'Corrections could not be saved. Your project corrections are still available.');
  return answer({ submission: inserted.data, duplicate: false });
}

export async function DELETE(request: Request) {
  if (request.headers.get('origin') !== (process.env.APP_ORIGIN || new URL(request.url).origin)) return fail(403, 'Request origin is not allowed.');
  const auth = await authenticatedCloud();
  if (!auth) return fail(401, 'Sign in before withdrawing a contribution.');
  let input;
  try { input = await body(request) as { submissionId?: unknown }; }
  catch (error) { return fail(error instanceof RangeError ? 413 : 400, error instanceof Error ? error.message : 'Invalid JSON.'); }
  if (!input || !feedbackIdValid(input.submissionId)) return fail(400, 'Invalid contribution ID.');
  const { data, error } = await auth.client.from('ai_feedback_submissions').update({ status: 'withdrawn' }).eq('owner_id', auth.user.id).eq('id', input.submissionId).select(summary).maybeSingle();
  if (error) return fail(503, 'The contribution could not be withdrawn.');
  if (!data) return fail(404, 'That contribution was not found.');
  return answer({ submission: data });
}
