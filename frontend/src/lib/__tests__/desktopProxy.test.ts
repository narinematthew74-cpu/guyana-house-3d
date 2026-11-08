import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { NextRequest } from 'next/server';
const mocks = vi.hoisted(() => ({ create: vi.fn(), getUser: vi.fn() }));
vi.mock('@supabase/ssr', () => ({ createServerClient: mocks.create }));
vi.mock('../cloudClient', () => ({ cloudConfigured: () => true }));
import { proxy } from '../../proxy';
beforeEach(() => {
  vi.clearAllMocks(); vi.stubEnv('GHAI_DESKTOP', '0');
  mocks.create.mockReturnValue({ auth: { getUser: mocks.getUser.mockResolvedValue({}) } });
});
afterEach(() => vi.unstubAllEnvs());
describe('web and desktop proxy separation', () => {
  it('keeps browser static assets and non-account routes free of account refresh calls', async () => {
    for (const url of ['/_next/static/app.js', '/textures/lawn.jpg', '/api/geocode']) expect((await proxy(new NextRequest(`http://localhost:3000${url}`))).status).toBe(200);
    expect(mocks.create).not.toHaveBeenCalled();
  });
  it('retains browser account refresh on the original account-sensitive routes', async () => {
    for (const url of ['/', '/api/ai-plan', '/api/cloud/projects']) await proxy(new NextRequest(`http://localhost:3000${url}`));
    expect(mocks.getUser).toHaveBeenCalledTimes(3);
  });
  it('still protects desktop static assets before touching account services', async () => {
    vi.stubEnv('GHAI_DESKTOP', '1'); vi.stubEnv('GHAI_DESKTOP_ORIGIN', 'http://127.0.0.1:43127'); vi.stubEnv('GHAI_DESKTOP_TOKEN', 'a'.repeat(64));
    expect((await proxy(new NextRequest('http://127.0.0.1:43127/_next/static/app.js', { headers: { host: '127.0.0.1:43127' } }))).status).toBe(401);
    expect(mocks.create).not.toHaveBeenCalled();
  });
});
