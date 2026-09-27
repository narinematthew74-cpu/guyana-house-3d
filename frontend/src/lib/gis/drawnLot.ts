/**
 * Lots the user draws on the map: a rectangle (centre, frontage × depth,
 * the direction the street side faces) or a traced polygon (corners
 * clicked in order). Both become an ordinary `Parcel` with status "drawn",
 * so the rest of the app (siteFromGeoParcel → SiteModel → yard layout)
 * treats them like any other boundary.
 *
 * A drawn lot is the user's own sketch: it is never official, never
 * surveyed, and no measurement is "supplied" — everything shown for it is
 * calculated from the drawn corners. Pure functions, no Leaflet.
 */
import type { Vec2 } from "../houseModel";
import { type LatLon, enuToGeo, geoToEnu, normalizeBearing } from "../geo";
import type { GeoPolygon, Position } from "./geojson";
import { selfIntersects, signedArea } from "./geojson";
import { type Parcel, measureParcel } from "./parcel";

export const FT = 0.3048;

/** Limits for a drawn lot (a house lot, not a district). */
export const DRAWN_LOT_LIMITS = {
  minSideM: 3,
  maxSideM: 500,
  minAreaM2: 20,
  maxAreaM2: 250_000,
  maxCorners: 50,
  /** Corners closer than this are treated as the same point. */
  minEdgeM: 0.3,
};

export interface RectangleLotSpec {
  /** Centre of the lot. */
  center: LatLon;
  /** Width along the street (m). */
  frontageM: number;
  /** Depth away from the street (m). */
  depthM: number;
  /** Compass bearing (deg, clockwise from north) the street side faces. */
  frontBearing: number;
}

/** Quick sizes offered in the UI (frontage × depth, feet). */
export const LOT_SIZE_PRESETS: { id: string; label: string; frontageM: number; depthM: number }[] = [
  { id: "50x100ft", label: "50 × 100 ft", frontageM: 50 * FT, depthM: 100 * FT },
  { id: "40x80ft", label: "40 × 80 ft", frontageM: 40 * FT, depthM: 80 * FT },
  { id: "60x120ft", label: "60 × 120 ft", frontageM: 60 * FT, depthM: 120 * FT },
  { id: "25x100ft", label: "25 × 100 ft", frontageM: 25 * FT, depthM: 100 * FT },
];

/** Unit vectors (east, north) of the street-facing normal and of the frontage direction. */
function axes(frontBearing: number): { n: Vec2; t: Vec2 } {
  const b = (frontBearing * Math.PI) / 180;
  return { n: [Math.sin(b), Math.cos(b)], t: [Math.cos(b), -Math.sin(b)] };
}

/**
 * The rectangle's four corners, in order round the lot, starting with the
 * two street corners: edge 0 (corner 0 → 1) is the street frontage.
 */
export function rectangleCorners(spec: RectangleLotSpec): LatLon[] {
  const { n, t } = axes(spec.frontBearing);
  const hw = spec.frontageM / 2;
  const hd = spec.depthM / 2;
  const at = (a: number, b: number): LatLon => {
    const g = enuToGeo([n[0] * a + t[0] * b, n[1] * a + t[1] * b], spec.center);
    return { lat: round(g.lat, 9), lon: round(g.lon, 9) };
  };
  return [at(hd, -hw), at(hd, hw), at(-hd, hw), at(-hd, -hw)];
}

/** Where the "turn" handle sits: beyond the middle of the street edge. */
export function streetHandle(spec: RectangleLotSpec): LatLon {
  const { n } = axes(spec.frontBearing);
  const d = spec.depthM / 2 + Math.max(4, spec.depthM * 0.2);
  return enuToGeo([n[0] * d, n[1] * d], spec.center);
}

/** Compass bearing (deg) from one point to another (local plane; fine at lot scale). */
export function bearingTo(from: LatLon, to: LatLon): number {
  const [e, n] = geoToEnu(to, from);
  return round(normalizeBearing((Math.atan2(e, n) * 180) / Math.PI), 2);
}

export function compassName(bearing: number): string {
  const names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  return names[Math.round(normalizeBearing(bearing) / 22.5) % 16];
}

/** Edge lengths (m) of an open ring of corners, edge i = corner i → i+1. */
export function edgeLengths(corners: LatLon[]): number[] {
  if (corners.length < 2) return [];
  const ref = corners[0];
  const m = corners.map((c) => geoToEnu(c, ref));
  return m.map((a, i) => {
    const b = m[(i + 1) % m.length];
    return round(Math.hypot(b[0] - a[0], b[1] - a[1]), 2);
  });
}

/** Area (m²) of an open ring of corners on a local plane. */
export function cornersArea(corners: LatLon[]): number {
  if (corners.length < 3) return 0;
  const ref = corners[0];
  return round(Math.abs(signedArea(corners.map((c) => geoToEnu(c, ref)))), 2);
}

/** Why these corners can't be a lot (empty = fine). */
export function drawnLotIssues(corners: LatLon[]): string[] {
  const L = DRAWN_LOT_LIMITS;
  if (corners.length < 3) return ["A lot needs at least 3 corners."];
  if (corners.length > L.maxCorners) return [`A drawn lot can have at most ${L.maxCorners} corners.`];
  if (!corners.every((c) => Number.isFinite(c.lat) && Number.isFinite(c.lon) && Math.abs(c.lat) <= 85 && Math.abs(c.lon) <= 180)) {
    return ["The corners must be valid map positions."];
  }
  const issues: string[] = [];
  const ref = corners[0];
  const m = corners.map((c) => geoToEnu(c, ref));
  const lengths = edgeLengths(corners);
  if (lengths.some((l) => l < L.minEdgeM)) issues.push("Two corners are on top of each other; remove one.");
  else if (selfIntersects(m)) issues.push("The edges cross each other; place the corners in order around the lot.");
  const area = Math.abs(signedArea(m));
  if (!issues.length) {
    if (area < L.minAreaM2) issues.push(`The lot is too small (${area.toFixed(1)} m²; at least ${L.minAreaM2} m²).`);
    if (area > L.maxAreaM2) issues.push(`The lot is too large (${Math.round(area).toLocaleString("en")} m²); draw a single house lot.`);
    const xs = m.map((p) => p[0]);
    const ys = m.map((p) => p[1]);
    if (Math.max(...xs) - Math.min(...xs) > 2 * L.maxSideM || Math.max(...ys) - Math.min(...ys) > 2 * L.maxSideM) {
      issues.push("The lot is too long; draw a single house lot.");
    }
  }
  return issues;
}

export function rectangleIssues(spec: RectangleLotSpec): string[] {
  const L = DRAWN_LOT_LIMITS;
  const issues: string[] = [];
  for (const [v, name] of [
    [spec.frontageM, "frontage"],
    [spec.depthM, "depth"],
  ] as const) {
    if (!Number.isFinite(v) || v < L.minSideM) issues.push(`The ${name} must be at least ${L.minSideM} m.`);
    else if (v > L.maxSideM) issues.push(`The ${name} must be at most ${L.maxSideM} m.`);
  }
  if (!Number.isFinite(spec.frontBearing)) issues.push("The street direction is missing.");
  return issues.length ? issues : drawnLotIssues(rectangleCorners(spec));
}

/** Short, stable id from the corners (same drawing → same id). */
function drawnId(corners: LatLon[]): string {
  let h = 0x811c9dc5;
  for (const c of corners) {
    for (const ch of `${c.lat.toFixed(7)},${c.lon.toFixed(7)};`) {
      h ^= ch.charCodeAt(0);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
  }
  return `DRAWN-${h.toString(16).toUpperCase().padStart(8, "0").slice(0, 6)}`;
}

/**
 * A Parcel for drawn corners (open ring, the street edge = `frontEdge`,
 * edge i from corner i to i+1). Throws when the corners aren't a usable lot.
 */
export function drawnParcel(corners: LatLon[], opts: { kind: "rectangle" | "traced"; now?: string }): Parcel {
  const issues = drawnLotIssues(corners);
  if (issues.length) throw new Error(issues[0]);
  const ring: Position[] = corners.map((c) => [round(c.lon, 9), round(c.lat, 9)]);
  const geometry: GeoPolygon = { type: "Polygon", coordinates: [[...ring, ring[0]]] };
  const calculated = measureParcel(geometry);
  const id = drawnId(corners);
  const size = opts.kind === "rectangle" ? ` (${calculated.approxWidthM.toFixed(1)} × ${calculated.approxDepthM.toFixed(1)} m)` : ` (${calculated.areaM2.toFixed(0)} m²)`;
  return {
    id,
    label: `Lot drawn on the map${size}`,
    status: "drawn",
    crs: "EPSG:4326",
    geometry,
    calculated,
    supplied: {},
    provenance: {
      provider: "user-drawn",
      dataset: opts.kind === "rectangle" ? "Drawn on the map (rectangle)" : "Drawn on the map (traced corners)",
      sourceId: null,
      retrievedAt: opts.now ?? new Date().toISOString(),
      version: null,
      licence: null,
      attribution: null,
      authoritative: false,
    },
    metadata: {},
    notes: "Drawn by you on an OpenStreetMap background. Not surveyed and not an official boundary.",
  };
}

function round(v: number, d: number) {
  const f = 10 ** d;
  return Math.round(v * f) / f;
}
