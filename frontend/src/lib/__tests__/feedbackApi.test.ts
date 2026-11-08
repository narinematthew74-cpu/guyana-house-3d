import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Buffer } from 'node:buffer';
import { reviewObject, type ReviewSheet } from '../aiReview';
import { reviewAssetId } from '../reviewAssets';
import { validateFeedbackSubmission } from '../feedbackValidation';
const mocks = vi.hoisted(() => ({ auth: vi.fn() }));
vi.mock('../cloudServer', () => ({ authenticatedCloud: mocks.auth }));
import { GET, POST, DELETE } from '../../app/api/cloud/feedback/route';

const sheet: ReviewSheet = { documentId: 'L0', sourceDocument: 'plan.png', sourceHash: 'a'.repeat(64), sourcePage: 1, sourceView: 'L0', coordinateFrame: 'prepared-sheet-pixels', width: 1, height: 1, modelVersion: 'model-hash', pipelineVersion: 'pipeline-v1', objects: [{ id: 'door-1', label: 'door', confidence: .5, geometry: { type: 'box', points: [[0, 0], [1, 1]] }, attributes: {} }] };
const png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a5S0AAAAASUVORK5CYII=';
function payload() {
  const review = reviewObject({ schemaVersion: 1, sheets: [structuredClone(sheet)], examples: [] }, sheet, 'door-1', 'correct', { label: 'window', reviewer: 'browser-reviewer', requestId: 'example-1' });
  return { submissionId: 'sub-1', projectId: 'p-1', review, assets: { [reviewAssetId(sheet)]: png }, consent: { version: 'ghx.training-consent/1', training: true, rightsConfirmed: true, redacted: true } };
}
function query(result: unknown, error: unknown = null) {
  const value = { select: vi.fn(), eq: vi.fn(), insert: vi.fn(), update: vi.fn(), order: vi.fn(), limit: vi.fn().mockResolvedValue({ data: result, error }), maybeSingle: vi.fn().mockResolvedValue({ data: result, error }) };
  for (const key of ['select', 'eq', 'insert', 'update', 'order'] as const) value[key].mockReturnValue(value);
  return value;
}
function signedIn(existing: unknown = null, insertionError: unknown = null) {
  const project = query({ id: 'p-1' });
  const receipt = { id: 'sub-1', project_id: 'p-1', status: 'pending', created_at: '2026-10-09T12:00:00Z', example_count: 1, sheet_count: 1 };
  const feedback = query(receipt, insertionError);
  const retry = query(existing);
  let feedbackCalls = 0;
  const from = vi.fn((table: string) => table === 'projects' ? project : ++feedbackCalls === 1 ? feedback : retry);
  mocks.auth.mockResolvedValue({ user: { id: 'owner-a' }, client: { from } });
  return { project, feedback, retry, from };
}
const request = (value: unknown, method = 'POST', origin = 'http://localhost:3000') => new Request('http://localhost:3000/api/cloud/feedback', { method, headers: { Origin: origin, 'Content-Type': 'application/json' }, body: JSON.stringify(value) });
beforeEach(() => { vi.clearAllMocks(); vi.stubEnv('APP_ORIGIN', 'http://localhost:3000'); });

describe('correction candidate validation', () => {
  it('uses authenticated identity and pending status rather than browser approval claims', () => {
    const input = payload(); input.review.examples[0].validationStatus = 'validated';
    const result = validateFeedbackSubmission(input, 'owner-a');
    expect(result.review.examples[0]).toMatchObject({ reviewer: 'owner-a', validationStatus: 'pending' });
    expect(input.review.examples[0].reviewer).toBe('browser-reviewer');
  });
  it.each(['training', 'rightsConfirmed', 'redacted'] as const)('requires explicit %s consent', key => {
    const input = payload(); input.consent[key] = false;
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('Confirm training');
  });
  it('rejects a source image whose prepared dimensions do not match', () => {
    const input = payload(); const bytes = Buffer.from(png.split(',')[1], 'base64'); bytes.writeUInt32BE(2, 16); input.assets[reviewAssetId(sheet)] = `data:image/png;base64,${bytes.toString('base64')}`;
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('matching PNG');
  });
  it('requires actual source evidence and rejects injected assets', () => {
    const input = payload(); input.assets = {};
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('matching PNG');
    input.assets = { ...payload().assets, unrelated: png };
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('matching PNG');
  });
  it('rejects altered original predictions and deeply nested attributes', () => {
    const input = payload(); input.review.examples[0].aiPrediction = 'wall';
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('Original prediction');
    const deep = payload(); let attributes: Record<string, unknown> = {};
    for (let i = 0; i < 10; i++) attributes = { nested: attributes };
    deep.review.examples[0].humanAttributes = attributes;
    expect(() => validateFeedbackSubmission(deep, 'owner-a')).toThrow('attributes');
  });
  it('retains unsupported labels as pending candidates without remapping them', () => {
    const input = payload(); input.review.examples[0].humanLabel = 'stair';
    expect(validateFeedbackSubmission(input, 'owner-a').review.examples[0].humanLabel).toBe('stair');
  });
  it('rejects empty or over-cap contribution batches', () => {
    const input = payload(); input.review.examples = [];
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('1–512');
    input.review.examples = Array(513).fill(payload().review.examples[0]);
    expect(() => validateFeedbackSubmission(input, 'owner-a')).toThrow('1–512');
  });
});

describe('private correction intake API', () => {
  it('requires authentication and rejects cross-origin mutations', async () => {
    mocks.auth.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect((await POST(request(payload()))).status).toBe(401);
    expect((await DELETE(request({ submissionId: 'sub-1' }, 'DELETE'))).status).toBe(401);
    vi.clearAllMocks();
    expect((await POST(request(payload(), 'POST', 'https://elsewhere.invalid'))).status).toBe(403);
    expect(mocks.auth).not.toHaveBeenCalled();
  });
  it('checks project ownership and stores server provenance with the contribution', async () => {
    const { project, feedback } = signedIn();
    const response = await POST(request(payload()));
    expect(response.status).toBe(200);
    expect(project.eq).toHaveBeenCalledWith('owner_id', 'owner-a');
    expect(project.eq).toHaveBeenCalledWith('id', 'p-1');
    const row = feedback.insert.mock.calls[0][0];
    expect(row).toMatchObject({ owner_id: 'owner-a', project_id: 'p-1', status: 'pending' });
    expect(row.review.examples[0].reviewer).toBe('owner-a');
    expect(row.prepared_image_hashes[reviewAssetId(sheet)]).toMatch(/^[a-f0-9]{64}$/);
    expect(response.headers.get('Cache-Control')).toBe('private, no-store');
  });
  it('does not insert corrections for another owner or an unsaved project', async () => {
    const { project, feedback } = signedIn(); project.maybeSingle.mockResolvedValue({ data: null, error: null });
    expect((await POST(request(payload()))).status).toBe(404);
    expect(feedback.insert).not.toHaveBeenCalled();
  });
  it('does not overwrite an existing submission ID with different corrections', async () => {
    const { retry } = signedIn({ id: 'sub-1', payload_hash: 'different' }, { code: '23505' });
    expect((await POST(request(payload()))).status).toBe(409);
    expect(retry.eq).toHaveBeenCalledWith('owner_id', 'owner-a');
  });
  it('returns a private idempotent receipt for an unchanged submission', async () => {
    const { feedback, retry } = signedIn({}, { code: '23505' });
    retry.maybeSingle.mockImplementation(async () => ({ data: { id: 'sub-1', payload_hash: feedback.insert.mock.calls[0][0].payload_hash, status: 'pending' }, error: null }));
    const response = await POST(request(payload()));
    expect(await response.json()).toEqual({ submission: { id: 'sub-1', status: 'pending' }, duplicate: true });
  });
  it('limits streamed input even when content-length is absent', async () => {
    signedIn();
    const oversized = new Request('http://localhost:3000/api/cloud/feedback', { method: 'POST', headers: { Origin: 'http://localhost:3000' }, body: 'x'.repeat(16 * 1024 * 1024 + 1) });
    expect((await POST(oversized)).status).toBe(413);
  });
  it('reports the database retention quota without discarding project corrections', async () => {
    const { feedback, retry } = signedIn(null, { code: 'P0001', message: 'GHX_FEEDBACK_QUOTA' });
    const response = await POST(request(payload()));
    expect(response.status).toBe(429);
    expect((await response.json()).error).toContain('project corrections are still saved');
    expect(feedback.update).not.toHaveBeenCalled();
    expect(retry.maybeSingle).not.toHaveBeenCalled();
  });
  it('does not misreport unrelated database validation errors as quota exhaustion', async () => {
    signedIn(null, { code: 'P0001', message: 'Invalid correction review' });
    expect((await POST(request(payload()))).status).toBe(503);
  });
  it('scopes summary reads and withdrawal updates to the account', async () => {
    const { feedback } = signedIn();
    expect((await GET()).status).toBe(200);
    expect(feedback.eq).toHaveBeenCalledWith('owner_id', 'owner-a');
    const next = signedIn();
    expect((await DELETE(request({ submissionId: 'sub-1' }, 'DELETE'))).status).toBe(200);
    expect(next.feedback.update).toHaveBeenCalledWith({ status: 'withdrawn' });
    expect(next.feedback.eq).toHaveBeenCalledWith('owner_id', 'owner-a');
    expect(next.feedback.eq).toHaveBeenCalledWith('id', 'sub-1');
  });
  it('handles malformed JSON and unknown withdrawal IDs without exposing data', async () => {
    const { feedback } = signedIn(); feedback.maybeSingle.mockResolvedValue({ data: null, error: null });
    expect((await DELETE(request({ submissionId: 'unknown' }, 'DELETE'))).status).toBe(404);
    expect((await DELETE(request(null, 'DELETE'))).status).toBe(400);
    expect((await POST(new Request('http://localhost:3000/api/cloud/feedback', { method: 'POST', headers: { Origin: 'http://localhost:3000' }, body: '{' }))).status).toBe(400);
  });
});
