/**
 * Geographic ↔ local coordinate conversion.
 *
 * Three frames, and raw latitude/longitude never enter the Three.js scene:
 *
 *   1. Geographic  — WGS84 latitude/longitude in degrees (EPSG:4326), plus
 *                    an optional elevation in metres.
 *   2. Local ENU   — metres East / North of the site origin on a local
 *                    tangent plane (Up is +elevation).
 *   3. Site frame  — the frame SiteModel and the Three.js world use: metres,
 *                    +y up, the lot's street frontage faces −z. It is ENU
 *                    rotated about the vertical by the site bearing.
 *
 * The house has its own plan frame (HouseModel coordinates); `housePlacement`
 * maps it into the site frame (see placement.ts).
 *
 * Accuracy: the ENU step uses the local meters-per-degree of the WGS84
 * ellipsoid at the origin latitude (an equirectangular tangent plane). For a
 * house lot (tens of metres) the error is well under a millimetre, and under
 * ~1 cm within 1 km of the origin — far below map/parcel accuracy. It is not
 * meant for distances of many kilometres. See docs/COORDINATES.md.
 */
import type { Vec2 } from "./houseModel";

/** A WGS84 position. */
export interface LatLon {
  lat: number;
  lon: number;
}

/**
 * Where a site is on Earth. `origin` is the geographic position of the site
 * frame's origin (0, 0). Only WGS84 is supported for now.
 */
export interface SiteLocation {
  crs: "EPSG:4326";
  origin: LatLon;
  /** Ground elevation at the origin, metres above mean sea level, if known. */
  elevation?: number | null;
}

/**
 * How the site frame is turned relative to true north.
 *
 * `frontBearing` is the compass direction the lot's street frontage faces
 * (the site's −z direction), in degrees clockwise from true north:
 * 0 = the front faces north, 90 = east, 180 = south, 270 = west.
 */
export interface SiteOrientation {
  frontBearing: number;
  /**
   * "survey": stated by authoritative data; "user": chosen/confirmed by the
   * user (e.g. which lot edge faces the street); "demo": demo data;
   * "assumed": a default nobody has confirmed.
   */
  source: "assumed" | "demo" | "survey" | "user";
}

const DEG = Math.PI / 180;

/** Metres per degree of latitude and longitude at a latitude (WGS84). */
export function metersPerDegree(latDeg: number): { lat: number; lon: number } {
  const p = latDeg * DEG;
  return {
    lat: 111132.92 - 559.82 * Math.cos(2 * p) + 1.175 * Math.cos(4 * p) - 0.0023 * Math.cos(6 * p),
    lon: 111412.84 * Math.cos(p) - 93.5 * Math.cos(3 * p) + 0.118 * Math.cos(5 * p),
  };
}

/** Geographic → local East/North metres relative to `origin`. */
export function geoToEnu(p: LatLon, origin: LatLon): Vec2 {
  const m = metersPerDegree(origin.lat);
  return [(p.lon - origin.lon) * m.lon, (p.lat - origin.lat) * m.lat];
}

/** Local East/North metres → geographic. */
export function enuToGeo([e, n]: Vec2, origin: LatLon): LatLon {
  const m = metersPerDegree(origin.lat);
  return { lat: origin.lat + n / m.lat, lon: origin.lon + e / m.lon };
}

/** East/North → site frame [x, z] for a front bearing in degrees. */
export function enuToSite([e, n]: Vec2, frontBearing: number): Vec2 {
  const t = frontBearing * DEG;
  const c = Math.cos(t);
  const s = Math.sin(t);
  return [clean(e * c - n * s), clean(-(e * s + n * c))];
}

/** Site frame [x, z] → East/North. */
export function siteToEnu([x, z]: Vec2, frontBearing: number): Vec2 {
  const t = frontBearing * DEG;
  const c = Math.cos(t);
  const s = Math.sin(t);
  return [clean(x * c - z * s), clean(-x * s - z * c)];
}

export function geoToSite(p: LatLon, location: SiteLocation, orientation: SiteOrientation): Vec2 {
  return enuToSite(geoToEnu(p, location.origin), orientation.frontBearing);
}

export function siteToGeo(p: Vec2, location: SiteLocation, orientation: SiteOrientation): LatLon {
  return enuToGeo(siteToEnu(p, orientation.frontBearing), location.origin);
}

/**
 * A direction given in ENU (x = east, y = up, z = north) as a site/world
 * direction [x, y, z]. Used to aim the sun: its azimuth is geographic, so it
 * turns with the site.
 */
export function enuDirectionToSite(dir: { east: number; north: number; up: number }, frontBearing: number): [number, number, number] {
  const [x, z] = enuToSite([dir.east, dir.north], frontBearing);
  return [x, dir.up, z];
}

/** The site-frame direction [x, z] that points to true north. */
export function northInSite(frontBearing: number): Vec2 {
  return enuToSite([0, 1], frontBearing);
}

/** Normalise an angle in degrees to [0, 360). */
export function normalizeBearing(deg: number): number {
  const r = deg % 360;
  return clean(r < 0 ? r + 360 : r);
}

/** 16-point compass name for a bearing, e.g. 20 → "NNE". */
export function compassPoint(deg: number): string {
  const names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
  return names[Math.round(normalizeBearing(deg) / 22.5) % 16];
}

/** Rough bounding box of Guyana (for input validation, not borders). */
export const GUYANA_BOUNDS = { south: 1.1, north: 8.7, west: -61.5, east: -56.4 };

export function isInGuyanaBounds(p: LatLon): boolean {
  const b = GUYANA_BOUNDS;
  return p.lat >= b.south && p.lat <= b.north && p.lon >= b.west && p.lon <= b.east;
}

export function validateSiteLocation(loc: SiteLocation): string[] {
  const errors: string[] = [];
  if (loc.crs !== "EPSG:4326") errors.push(`location.crs must be "EPSG:4326"`);
  const { lat, lon } = loc.origin ?? ({} as LatLon);
  if (!Number.isFinite(lat) || lat < -90 || lat > 90) errors.push("location.origin.lat must be between -90 and 90");
  if (!Number.isFinite(lon) || lon < -180 || lon > 180) errors.push("location.origin.lon must be between -180 and 180");
  if (loc.elevation != null && !Number.isFinite(loc.elevation)) errors.push("location.elevation must be a number or null");
  return errors;
}

/** Avoid -0 and 1e-17 noise in results. */
function clean(v: number): number {
  const r = Math.abs(v) < 1e-12 ? 0 : v;
  return r === 0 ? 0 : r;
}
