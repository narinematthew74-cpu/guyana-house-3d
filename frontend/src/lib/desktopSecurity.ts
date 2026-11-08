import { timingSafeEqual } from 'node:crypto';
import type { NextRequest } from 'next/server';
import { NextResponse } from 'next/server';

export const DESKTOP_COOKIE = 'gh3d-desktop';
export function desktopEnabled(): boolean { return process.env.GHAI_DESKTOP === '1'; }
function equal(a: string, b: string): boolean {
  const left = Buffer.from(a), right = Buffer.from(b);
  return left.length === right.length && timingSafeEqual(left, right);
}
/** Each launch gets a new secret. Never trust a Host or Origin supplied by another site. */
export function desktopGate(request: NextRequest): NextResponse | null {
  if (!desktopEnabled()) return null;
  const expected = process.env.GHAI_DESKTOP_ORIGIN;
  const secret = process.env.GHAI_DESKTOP_TOKEN;
  if (!expected || !secret || request.headers.get('host') !== new URL(expected).host)
    return new NextResponse('Desktop service unavailable', { status: 403 });
  const origin = request.headers.get('origin');
  if (origin && origin !== expected) return new NextResponse('Origin refused', { status: 403 });
  if (request.headers.get('sec-fetch-site') === 'cross-site') return new NextResponse('Cross-site request refused', { status: 403 });
  if (request.nextUrl.pathname === '/api/desktop/session') {
    if (!equal(request.headers.get('authorization')?.replace(/^Bearer /, '') ?? '', secret)) return new NextResponse('Opening desktop application…', { status: 401 });
    const response = new NextResponse(null, { status: 204 });
    response.cookies.set(DESKTOP_COOKIE, secret, { httpOnly: true, sameSite: 'strict', path: '/' });
    response.headers.set('Cache-Control', 'no-store');
    response.headers.set('Referrer-Policy', 'no-referrer');
    return response;
  }
  const token = request.cookies.get(DESKTOP_COOKIE)?.value ?? request.headers.get('authorization')?.replace(/^Bearer /, '') ?? '';
  if (!equal(token, secret)) return new NextResponse('Unauthorized', { status: 401 });
  return null;
}
