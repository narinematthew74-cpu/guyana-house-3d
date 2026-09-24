/**
 * Place search (geocoding) helpers shared by the /api/geocode route and the
 * map. Searches go through our own server route, never straight from the
 * browser, so the provider's usage policy can be honoured in one place
 * (identifying User-Agent, ≤ 1 request/second, caching, no autocomplete).
 * See docs/MAP_DATA.md.
 */
import type { LatLon } from "./geo";

export interface PlaceResult {
  name: string;
  lat: number;
  lon: number;
  /** OSM class/type, e.g. "place/town". */
  kind: string;
  /** [south, north, west, east] when the provider gives one. */
  bbox?: [number, number, number, number];
}

export interface GeocodeResponse {
  results: PlaceResult[];
  attribution: string;
  error?: string;
}

export const GEOCODE_ATTRIBUTION = "Search © OpenStreetMap contributors, via Nominatim (ODbL)";

/** Trim and validate a search query; null when it shouldn't be sent. */
export function normalizeQuery(q: string | null | undefined): string | null {
  const t = (q ?? "").replace(/\s+/g, " ").trim();
  if (t.length < 2 || t.length > 120) return null;
  return t;
}

/** Map Nominatim `format=jsonv2` results to PlaceResults, dropping malformed rows. */
export function parseNominatim(rows: unknown): PlaceResult[] {
  if (!Array.isArray(rows)) return [];
  const out: PlaceResult[] = [];
  for (const r of rows as Record<string, unknown>[]) {
    const lat = Number(r.lat);
    const lon = Number(r.lon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || typeof r.display_name !== "string") continue;
    const bb = Array.isArray(r.boundingbox) ? r.boundingbox.map(Number) : null;
    out.push({
      name: r.display_name,
      lat,
      lon,
      kind: [r.category ?? r.class, r.type].filter(Boolean).join("/"),
      bbox: bb && bb.length === 4 && bb.every(Number.isFinite) ? (bb as [number, number, number, number]) : undefined,
    });
  }
  return out;
}

/**
 * Town centres for quick navigation, from their published coordinates
 * (degrees-minutes precision, ~1 km). Only used to move the map view — never
 * as property locations.
 */
export const QUICK_PLACES: { name: string; at: LatLon }[] = [
  { name: "Georgetown", at: { lat: 6.8, lon: -58.1667 } },
  { name: "New Amsterdam", at: { lat: 6.25, lon: -57.5167 } },
  { name: "Linden", at: { lat: 6.0, lon: -58.3 } },
  { name: "Bartica", at: { lat: 6.4, lon: -58.6167 } },
  { name: "Anna Regina", at: { lat: 7.2667, lon: -58.5 } },
  { name: "Lethem", at: { lat: 3.3833, lon: -59.8 } },
];
