/**
 * GET /api/terrain-tile?z=&x=&y= — a Terrarium elevation tile (PNG) for an
 * area in Guyana, proxied from Terrain Tiles on AWS Open Data (public, no key)
 * with an in-memory cache. Set TERRAIN_TILES_URL to use another host with the
 * same {z}/{x}/{y} layout. See docs/GIS_DATA_SOURCES.md for licence/accuracy.
 */
import { GUYANA_BOUNDS } from "@/lib/geo";
import { DEM_ZOOM, lonLatToTile } from "@/lib/gis/dem";

const MAX_CACHED = 200;
const cache = new Map<string, ArrayBuffer>();

export async function GET(request: Request) {
  const q = new URL(request.url).searchParams;
  const z = Number(q.get("z"));
  const x = Number(q.get("x"));
  const y = Number(q.get("y"));
  if (![z, x, y].every(Number.isInteger) || z < 10 || z > DEM_ZOOM) {
    return Response.json({ error: `z must be an integer 10–${DEM_ZOOM}; x and y integers.` }, { status: 400 });
  }
  // Only tiles over Guyana (keeps this from being an open proxy).
  const b = GUYANA_BOUNDS;
  const nw = lonLatToTile({ lat: b.north, lon: b.west }, z);
  const se = lonLatToTile({ lat: b.south, lon: b.east }, z);
  if (x < Math.floor(nw.x) || x > Math.floor(se.x) || y < Math.floor(nw.y) || y > Math.floor(se.y)) {
    return Response.json({ error: "Only tiles covering Guyana are served." }, { status: 400 });
  }
  const key = `${z}/${x}/${y}`;
  let png = cache.get(key);
  if (!png) {
    const template = (process.env.TERRAIN_TILES_URL || "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png").trim();
    const url = template.replace("{z}", String(z)).replace("{x}", String(x)).replace("{y}", String(y));
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(20000) });
      if (!res.ok) throw new Error(`the elevation server answered ${res.status}`);
      png = await res.arrayBuffer();
    } catch (e) {
      return Response.json({ error: `Couldn't load elevation data: ${e instanceof Error ? e.message : "request failed"}.` }, { status: 502 });
    }
    if (cache.size >= MAX_CACHED) cache.delete(cache.keys().next().value!);
    cache.set(key, png);
  }
  return new Response(png, { headers: { "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } });
}
