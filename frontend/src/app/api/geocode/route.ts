/**
 * GET /api/geocode?q=… — place search inside Guyana.
 *
 * A thin server-side proxy to a Nominatim instance (the public OSMF server
 * by default) that follows its usage policy
 * (https://operations.osmfoundation.org/policies/nominatim/):
 *  - an identifying User-Agent (GEOCODER_USER_AGENT),
 *  - at most one upstream request per second (requests queue),
 *  - results cached in memory for a day,
 *  - only explicit searches: the map never calls this while typing.
 * Set NOMINATIM_URL to use another instance (e.g. self-hosted or commercial).
 */
import { GEOCODE_ATTRIBUTION, type GeocodeResponse, normalizeQuery, parseNominatim } from "@/lib/geocode";

const CACHE_MS = 24 * 60 * 60 * 1000;
const MIN_INTERVAL_MS = 1100;
const cache = new Map<string, { at: number; body: GeocodeResponse }>();
let queue: Promise<unknown> = Promise.resolve();
let lastRequest = 0;

function throttled<T>(fn: () => Promise<T>): Promise<T> {
  const run = queue.then(async () => {
    const wait = lastRequest + MIN_INTERVAL_MS - Date.now();
    if (wait > 0) await new Promise((r) => setTimeout(r, wait));
    lastRequest = Date.now();
    return fn();
  });
  queue = run.catch(() => undefined);
  return run;
}

export async function GET(request: Request) {
  const q = normalizeQuery(new URL(request.url).searchParams.get("q"));
  if (!q) {
    return Response.json({ results: [], attribution: GEOCODE_ATTRIBUTION, error: "Type 2–120 characters." } satisfies GeocodeResponse, { status: 400 });
  }
  const key = q.toLowerCase();
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < CACHE_MS) return Response.json(hit.body);

  const base = (process.env.NOMINATIM_URL || "https://nominatim.openstreetmap.org").replace(/\/+$/, "");
  const userAgent = process.env.GEOCODER_USER_AGENT || "guyana-house-3d/0.1 (development; local install)";
  const url = `${base}/search?format=jsonv2&countrycodes=gy&limit=8&q=${encodeURIComponent(q)}`;
  try {
    const res = await throttled(() =>
      fetch(url, { headers: { "User-Agent": userAgent, "Accept-Language": "en" }, signal: AbortSignal.timeout(10000) }),
    );
    if (!res.ok) throw new Error(`search service answered ${res.status}`);
    const body: GeocodeResponse = { results: parseNominatim(await res.json()), attribution: GEOCODE_ATTRIBUTION };
    cache.set(key, { at: Date.now(), body });
    return Response.json(body);
  } catch (e) {
    const message = e instanceof Error ? e.message : "search failed";
    return Response.json({ results: [], attribution: GEOCODE_ATTRIBUTION, error: `Search is unavailable (${message}).` } satisfies GeocodeResponse, { status: 502 });
  }
}
