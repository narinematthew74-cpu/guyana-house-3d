/**
 * Surroundings: the neighbouring buildings and roads around a located site,
 * shown in 3D as simple massing blocks and flat road strips — context, not
 * a survey.
 *
 * Source: OpenStreetMap (© OpenStreetMap contributors, ODbL 1.0), fetched on
 * request through our /api/osm-context route (Overpass API). The data is
 * converted here from WGS84 to the site frame (metres) — raw lat/lon never
 * reach the 3D scene — and stored with the project so it reloads offline.
 *
 * Honesty rules:
 *  - Building heights come from OSM `height` or `building:levels` tags when
 *    present; otherwise they are an explicit estimate, and counted as such.
 *  - Road widths are typical values per road class, not measurements.
 *  - Buildings that overlap the project's lot are left out (and counted), so
 *    they don't sit inside the house being designed.
 */
import type { Vec2 } from "./houseModel";
import { type LatLon, type SiteLocation, type SiteOrientation, geoToSite } from "./geo";
import { pointInPolygon } from "./geometry";

export const OSM_ATTRIBUTION_TEXT = "Surroundings © OpenStreetMap contributors (ODbL)";
/** Height used when OSM has no height information: a typical two-storey Georgetown house. */
export const ESTIMATED_BUILDING_HEIGHT = 6;
export const METRES_PER_LEVEL = 3;
export const MAX_RADIUS = 250;

export type HeightSource = "height-tag" | "levels-tag" | "estimate";

export interface SurroundingBuilding {
  /** OSM element id, e.g. "way/123". */
  id: string;
  /** Footprint in the site frame (metres), open ring. */
  footprint: Vec2[];
  height: number;
  heightSource: HeightSource;
}

export interface SurroundingRoad {
  id: string;
  /** OSM highway class, e.g. "residential". */
  kind: string;
  name?: string;
  /** Typical width for the class (m) — not measured. */
  width: number;
  points: Vec2[];
}

export interface Surroundings {
  source: "openstreetmap";
  licence: "ODbL-1.0";
  attribution: string;
  /** ISO timestamp of the download. */
  retrievedAt: string;
  /** Search radius around the site origin (m). */
  radius: number;
  /** The site location/orientation the data was converted for. */
  basis: { origin: LatLon; frontBearing: number };
  buildings: SurroundingBuilding[];
  roads: SurroundingRoad[];
  /** Buildings dropped because they overlap the lot. */
  hiddenInLot: number;
}

/** Typical carriageway widths (m) by OSM highway class. */
export const ROAD_WIDTHS: Record<string, number> = {
  motorway: 12,
  trunk: 10,
  primary: 9,
  secondary: 8,
  tertiary: 7,
  unclassified: 6,
  residential: 6,
  living_street: 5,
  service: 4,
  track: 3,
  pedestrian: 4,
  footway: 1.5,
  path: 1.5,
  cycleway: 2,
  steps: 1.5,
};

/** The subset of an Overpass `out geom` element we use. */
export interface OverpassWay {
  type: string;
  id: number;
  tags?: Record<string, string>;
  geometry?: { lat: number; lon: number }[];
}

/** Parse an OSM `height` value ("12", "12 m", "12.5m") in metres; null if unusable. */
export function parseHeight(v: string | undefined): number | null {
  if (!v) return null;
  const m = /^\s*(\d+(?:\.\d+)?)\s*(m)?\s*$/i.exec(v);
  if (!m) return null;
  const h = Number(m[1]);
  return h > 0 && h < 400 ? h : null;
}

export function buildingHeight(tags: Record<string, string> = {}): { height: number; heightSource: HeightSource } {
  const h = parseHeight(tags.height);
  if (h != null) return { height: h, heightSource: "height-tag" };
  const levels = Number(tags["building:levels"]);
  if (Number.isFinite(levels) && levels > 0 && levels < 100) return { height: levels * METRES_PER_LEVEL, heightSource: "levels-tag" };
  return { height: ESTIMATED_BUILDING_HEIGHT, heightSource: "estimate" };
}

/** Convert Overpass ways (buildings + highways) into site-frame surroundings. */
export function surroundingsFromOverpass(
  elements: OverpassWay[],
  site: { location: SiteLocation; orientation: SiteOrientation; lot: Vec2[] },
  radius: number,
  retrievedAt: string,
): Surroundings {
  const toSite = (p: { lat: number; lon: number }): Vec2 => {
    const [x, z] = geoToSite(p, site.location, site.orientation);
    return [round2(x), round2(z)];
  };
  const buildings: SurroundingBuilding[] = [];
  const roads: SurroundingRoad[] = [];
  let hiddenInLot = 0;
  for (const el of elements) {
    if (el.type !== "way" || !Array.isArray(el.geometry) || el.geometry.length < 2) continue;
    if (!el.geometry.every((g) => Number.isFinite(g.lat) && Number.isFinite(g.lon))) continue;
    const tags = el.tags ?? {};
    const pts = el.geometry.map(toSite);
    if (tags.building && tags.building !== "no") {
      // A closed way: drop the repeated last point.
      const closed = pts.length >= 4 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1];
      if (!closed) continue;
      const footprint = pts.slice(0, -1);
      if (polygonsOverlap(footprint, site.lot)) {
        hiddenInLot++;
        continue;
      }
      buildings.push({ id: `way/${el.id}`, footprint, ...buildingHeight(tags) });
    } else if (tags.highway && ROAD_WIDTHS[tags.highway] !== undefined) {
      roads.push({ id: `way/${el.id}`, kind: tags.highway, ...(tags.name ? { name: tags.name } : {}), width: ROAD_WIDTHS[tags.highway], points: pts });
    }
  }
  return {
    source: "openstreetmap",
    licence: "ODbL-1.0",
    attribution: OSM_ATTRIBUTION_TEXT,
    retrievedAt,
    radius,
    basis: { origin: { ...site.location.origin }, frontBearing: site.orientation.frontBearing },
    buildings,
    roads,
    hiddenInLot,
  };
}

/** True when the surroundings were converted for a different location or orientation. */
export function surroundingsOutOfDate(s: Surroundings, location: SiteLocation | null | undefined, orientation: SiteOrientation | null | undefined): boolean {
  if (!location || !orientation) return true;
  return (
    Math.abs(s.basis.origin.lat - location.origin.lat) > 1e-9 ||
    Math.abs(s.basis.origin.lon - location.origin.lon) > 1e-9 ||
    Math.abs(s.basis.frontBearing - orientation.frontBearing) > 1e-9
  );
}

export function heightSummary(s: Surroundings): Record<HeightSource, number> {
  const r: Record<HeightSource, number> = { "height-tag": 0, "levels-tag": 0, estimate: 0 };
  for (const b of s.buildings) r[b.heightSource]++;
  return r;
}

export function validateSurroundings(s: unknown): string[] {
  const e: string[] = [];
  const o = s as Partial<Surroundings>;
  if (!o || typeof o !== "object") return ["surroundings must be an object"];
  if (o.source !== "openstreetmap") e.push(`surroundings.source must be "openstreetmap"`);
  if (!Array.isArray(o.buildings) || !Array.isArray(o.roads)) return [...e, "surroundings.buildings and .roads must be arrays"];
  const okPts = (p: unknown, min: number) => Array.isArray(p) && p.length >= min && p.every((q) => Array.isArray(q) && q.length === 2 && q.every(Number.isFinite));
  o.buildings.forEach((b, i) => {
    if (!okPts(b?.footprint, 3)) e.push(`surroundings.buildings[${i}].footprint is invalid`);
    if (!(b?.height > 0)) e.push(`surroundings.buildings[${i}].height must be positive`);
  });
  o.roads.forEach((r, i) => {
    if (!okPts(r?.points, 2)) e.push(`surroundings.roads[${i}].points is invalid`);
    if (!(r?.width > 0)) e.push(`surroundings.roads[${i}].width must be positive`);
  });
  return e;
}

/** Do two simple polygons overlap (share any area or touch)? */
export function polygonsOverlap(a: Vec2[], b: Vec2[]): boolean {
  if (a.some((p) => pointInPolygon(p, b)) || b.some((p) => pointInPolygon(p, a))) return true;
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      if (segmentsCross(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length])) return true;
    }
  }
  return false;
}

function segmentsCross(p1: Vec2, p2: Vec2, q1: Vec2, q2: Vec2): boolean {
  const d = (a: Vec2, b: Vec2, c: Vec2) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const d1 = d(q1, q2, p1);
  const d2 = d(q1, q2, p2);
  const d3 = d(p1, p2, q1);
  const d4 = d(p1, p2, q2);
  return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0));
}

function round2(v: number): number {
  const r = Math.round(v * 100) / 100;
  return r === 0 ? 0 : r;
}

/** Ask our /api/osm-context route for the surroundings of a located site (browser only). */
export async function fetchSurroundings(
  site: { location: SiteLocation; orientation: SiteOrientation; lot: Vec2[] },
  radius = 150,
): Promise<Surroundings> {
  const { lat, lon } = site.location.origin;
  let res: Response;
  try {
    res = await fetch(`/api/osm-context?lat=${lat}&lon=${lon}&radius=${radius}`);
  } catch {
    throw new Error("Couldn't reach the app's server to load surroundings.");
  }
  const body = (await res.json().catch(() => null)) as { elements?: OverpassWay[]; retrievedAt?: string; error?: string } | null;
  if (!res.ok || !body?.elements) throw new Error(body?.error ?? "Surroundings are unavailable here.");
  return surroundingsFromOverpass(body.elements, site, radius, body.retrievedAt ?? new Date().toISOString());
}
