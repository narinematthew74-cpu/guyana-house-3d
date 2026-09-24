/**
 * GET /api/osm-context?lat=…&lon=…&radius=… — buildings and roads around a
 * point in Guyana, from OpenStreetMap via the Overpass API.
 *
 * Follows the public Overpass instance's usage guidance
 * (https://wiki.openstreetmap.org/wiki/Overpass_API): an identifying
 * User-Agent, one request at a time, results cached for a day, and only on
 * an explicit user action ("Load surroundings"). Set OVERPASS_URL to use
 * another instance (commercial use should run its own or a paid one).
 * Data © OpenStreetMap contributors, ODbL 1.0.
 */
import { isInGuyanaBounds } from "@/lib/geo";
import { MAX_RADIUS, type OverpassWay } from "@/lib/surroundings";

const CACHE_MS = 24 * 60 * 60 * 1000;
const cache = new Map<string, { at: number; body: unknown }>();
let queue: Promise<unknown> = Promise.resolve();

function oneAtATime<T>(fn: () => Promise<T>): Promise<T> {
  const run = queue.then(fn);
  queue = run.catch(() => undefined);
  return run;
}

export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const lat = Number(params.get("lat"));
  const lon = Number(params.get("lon"));
  const radius = Math.round(Number(params.get("radius") ?? 150));
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || !isInGuyanaBounds({ lat, lon })) {
    return Response.json({ error: "A location inside Guyana is required." }, { status: 400 });
  }
  if (!(radius >= 20 && radius <= MAX_RADIUS)) {
    return Response.json({ error: `radius must be between 20 and ${MAX_RADIUS} m.` }, { status: 400 });
  }
  const key = `${lat.toFixed(6)},${lon.toFixed(6)},${radius}`;
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < CACHE_MS) return Response.json(hit.body);

  const query = `[out:json][timeout:25];(way["building"](around:${radius},${lat},${lon});way["highway"](around:${radius},${lat},${lon}););out tags geom;`;
  const url = (process.env.OVERPASS_URL || "https://overpass-api.de/api/interpreter").trim();
  const userAgent = process.env.GEOCODER_USER_AGENT || "guyana-house-3d/0.1 (development; local install)";
  try {
    const res = await oneAtATime(() =>
      fetch(url, {
        method: "POST",
        headers: { "User-Agent": userAgent, "Content-Type": "application/x-www-form-urlencoded" },
        body: `data=${encodeURIComponent(query)}`,
        signal: AbortSignal.timeout(30000),
      }),
    );
    if (res.status === 429 || res.status === 504) throw new Error("the OpenStreetMap server is busy — try again in a minute");
    if (!res.ok) throw new Error(`the OpenStreetMap server answered ${res.status}`);
    const json = (await res.json()) as { elements?: OverpassWay[] };
    // Keep only what the app uses.
    const elements = (json.elements ?? [])
      .filter((e) => e.type === "way" && Array.isArray(e.geometry))
      .map((e) => ({
        type: "way",
        id: e.id,
        tags: pick(e.tags ?? {}, ["building", "building:levels", "height", "highway", "name"]),
        geometry: e.geometry!.map((g) => ({ lat: g.lat, lon: g.lon })),
      }));
    const body = { elements, retrievedAt: new Date().toISOString(), radius, attribution: "© OpenStreetMap contributors (ODbL)" };
    cache.set(key, { at: Date.now(), body });
    return Response.json(body);
  } catch (e) {
    const message = e instanceof Error ? e.message : "request failed";
    return Response.json({ error: `Couldn't load surroundings: ${message}.` }, { status: 502 });
  }
}

function pick(tags: Record<string, string>, keys: string[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const k of keys) if (typeof tags[k] === "string") out[k] = tags[k];
  return out;
}
