/**
 * GET /api/geocode?q=… — place search inside Guyana.
 *
 * A thin server-side proxy to a Nominatim instance (the public OSMF server
 * by default) that follows its usage policy
 * (https://operations.osmfoundation.org/policies/nominatim/):
 *  - an identifying User-Agent (GEOCODER_USER_AGENT),
 *  - at most one upstream request per second (requests queue),
 *  - results cached in memory for a day (at most 500 queries, least
 *    recently used dropped first), and at most 20 searches waiting upstream,
 *  - only explicit searches: the map never calls this while typing.
 * Set NOMINATIM_URL to use another instance (e.g. self-hosted or commercial).
 */
import { GEOCODE_ATTRIBUTION, type GeocodeResponse, normalizeQuery, parseNominatim } from "@/lib/geocode";
import { RequestQueue, TtlCache } from "@/lib/ttlCache";

const cache = new TtlCache<GeocodeResponse>(500, 24 * 60 * 60 * 1000);
/** One upstream request per 1.1 s; at most 20 waiting. */
const upstream = new RequestQueue(20, 1100);

export async function GET(request: Request) {
  const q = normalizeQuery(new URL(request.url).searchParams.get("q"));
  if (!q) {
    return Response.json({ results: [], attribution: GEOCODE_ATTRIBUTION, error: "Type 2–120 characters." } satisfies GeocodeResponse, { status: 400 });
  }
  const key = q.toLowerCase();
  const hit = cache.get(key);
  if (hit) return Response.json(hit);

  const base = (process.env.NOMINATIM_URL || "https://nominatim.openstreetmap.org").replace(/\/+$/, "");
  const userAgent = process.env.GEOCODER_USER_AGENT || "guyana-house-3d/0.1 (development; local install)";
  const url = `${base}/search?format=jsonv2&countrycodes=gy&limit=8&q=${encodeURIComponent(q)}`;
  try {
    const res = await upstream.run(() =>
      fetch(url, { headers: { "User-Agent": userAgent, "Accept-Language": "en" }, signal: AbortSignal.timeout(10000) }),
    );
    if (!res.ok) throw new Error(`search service answered ${res.status}`);
    const body: GeocodeResponse = { results: parseNominatim(await res.json()), attribution: GEOCODE_ATTRIBUTION };
    cache.set(key, body);
    return Response.json(body);
  } catch (e) {
    const message = e instanceof Error ? e.message : "search failed";
    return Response.json({ results: [], attribution: GEOCODE_ATTRIBUTION, error: `Search is unavailable (${message}).` } satisfies GeocodeResponse, { status: 502 });
  }
}
