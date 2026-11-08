import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { NextRequest } from 'next/server';
import { DESKTOP_COOKIE, desktopGate } from '../desktopSecurity';

const secret = 'a'.repeat(64), origin = 'http://127.0.0.1:43127';
function request(path = '/', headers: Record<string, string> = {}) { return new NextRequest(origin + path, { headers: { host: '127.0.0.1:43127', ...headers } }); }
beforeEach(() => { vi.stubEnv('GHAI_DESKTOP', '1'); vi.stubEnv('GHAI_DESKTOP_ORIGIN', origin); vi.stubEnv('GHAI_DESKTOP_TOKEN', secret); });
afterEach(() => vi.unstubAllEnvs());
describe('private desktop service boundary', () => {
  it('does not affect the web edition', () => { vi.stubEnv('GHAI_DESKTOP', ''); expect(desktopGate(request())).toBeNull(); });
  it('denies local clients without the per-launch secret', () => { expect(desktopGate(request())?.status).toBe(401); });
  it('accepts native readiness probes and authenticated same-origin requests', () => {
    expect(desktopGate(request('/api/desktop?kind=status', { authorization: `Bearer ${secret}` }))).toBeNull();
    expect(desktopGate(request('/', { cookie: `${DESKTOP_COOKIE}=${secret}`, origin }))).toBeNull();
  });
  it('rejects hostile origins, fetch sites and Host headers even with a valid cookie', () => {
    const hostile: Record<string,string>[] = [{ origin: 'https://evil.invalid' }, { host: 'evil.invalid:43127' }, { 'sec-fetch-site': 'cross-site' }];
    for (const headers of hostile) expect(desktopGate(request('/', { cookie: `${DESKTOP_COOKIE}=${secret}`, ...headers }))?.status).toBe(403);
  });
  it('exchanges an authorization header for a private cookie without putting secrets in URLs', () => {
    expect(desktopGate(request('/api/desktop/session?token=wrong'))?.status).toBe(401);
    const response = desktopGate(request('/api/desktop/session', { authorization: `Bearer ${secret}` }))!;
    expect(response.status).toBe(204); expect(response.headers.get('location')).toBeNull();
    expect(response.headers.get('set-cookie')).toContain('HttpOnly'); expect(response.headers.get('set-cookie')).toContain('SameSite=strict');
  });
});
