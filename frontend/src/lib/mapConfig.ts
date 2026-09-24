/**
 * Base-map configuration, from public environment variables so the tile
 * provider can be swapped without code changes (see docs/MAP_DATA.md and
 * frontend/.env.example).
 *
 * These values are PUBLIC: anything in NEXT_PUBLIC_* is shipped to the
 * browser. Never put a secret key here. Providers that need a key must use a
 * browser key restricted to your domain, or be proxied by the server.
 */
export interface MapConfig {
  tileUrl: string;
  attribution: string;
  /** Highest zoom the provider serves tiles for. */
  maxNativeZoom: number;
}

export const OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
export const OSM_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

export function mapConfig(env: Record<string, string | undefined> = defaultEnv()): MapConfig {
  const tileUrl = env.NEXT_PUBLIC_MAP_TILE_URL?.trim() || OSM_TILE_URL;
  const custom = tileUrl !== OSM_TILE_URL;
  const attribution = env.NEXT_PUBLIC_MAP_ATTRIBUTION?.trim() || (custom ? "" : OSM_ATTRIBUTION);
  const zoom = Number(env.NEXT_PUBLIC_MAP_MAX_ZOOM);
  return {
    tileUrl,
    // A custom provider must declare its own attribution; OSM's is the default.
    attribution: attribution || "Map tiles: attribution not configured (set NEXT_PUBLIC_MAP_ATTRIBUTION)",
    maxNativeZoom: Number.isInteger(zoom) && zoom > 0 && zoom <= 22 ? zoom : 19,
  };
}

/** Next.js inlines NEXT_PUBLIC_* only for literal `process.env.X` reads. */
function defaultEnv(): Record<string, string | undefined> {
  return {
    NEXT_PUBLIC_MAP_TILE_URL: process.env.NEXT_PUBLIC_MAP_TILE_URL,
    NEXT_PUBLIC_MAP_ATTRIBUTION: process.env.NEXT_PUBLIC_MAP_ATTRIBUTION,
    NEXT_PUBLIC_MAP_MAX_ZOOM: process.env.NEXT_PUBLIC_MAP_MAX_ZOOM,
  };
}
