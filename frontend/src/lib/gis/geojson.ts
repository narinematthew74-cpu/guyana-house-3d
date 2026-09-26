/**
 * GeoJSON input (RFC 7946): parsing and strict validation of Point,
 * Polygon and MultiPolygon geometries in WGS84 longitude/latitude.
 *
 * Nothing invalid is accepted silently: every problem is reported, and a
 * feature with any problem is rejected. Coordinates must be WGS84 degrees
 * ([longitude, latitude]); projected data (e.g. UTM 21N metres) must be
 * re-projected before it reaches the app.
 */

/** [longitude, latitude] (an optional altitude is ignored). */
export type Position = [number, number];

export interface GeoPoint {
  type: "Point";
  coordinates: Position;
}
export interface GeoPolygon {
  type: "Polygon";
  /** Rings: [outer, ...holes]; each ring closed (first = last). */
  coordinates: Position[][];
}
export interface GeoMultiPolygon {
  type: "MultiPolygon";
  coordinates: Position[][][];
}
export type Geometry = GeoPoint | GeoPolygon | GeoMultiPolygon;
export type AreaGeometry = GeoPolygon | GeoMultiPolygon;

export interface GeoFeature<G extends Geometry = Geometry> {
  type: "Feature";
  id?: string | number;
  geometry: G;
  properties: Record<string, unknown>;
}

export class GeoJSONError extends Error {
  constructor(
    message: string,
    readonly issues: string[] = [],
  ) {
    super(message);
    this.name = "GeoJSONError";
  }
}

const WGS84_CRS_NAMES = new Set([
  "urn:ogc:def:crs:OGC:1.3:CRS84",
  "urn:ogc:def:crs:OGC::CRS84",
  "urn:ogc:def:crs:EPSG::4326",
  "EPSG:4326",
  "CRS84",
]);

/** Largest file the app will read as GeoJSON (parcel files are small). */
export const MAX_GEOJSON_BYTES = 10 * 1024 * 1024;
/**
 * Most positions allowed in one ring. A house lot has tens of vertices; the
 * self-intersection check is O(n²), so an unbounded ring (a 10 MB file can
 * hold one of ~300 000 positions) would freeze the page.
 */
export const MAX_RING_POSITIONS = 1000;

export interface ParseResult {
  features: GeoFeature[];
  /** Features that were rejected, with reasons (index in the input). */
  rejected: { index: number; id?: string | number; issues: string[] }[];
}

/** Parse GeoJSON text (FeatureCollection, Feature or bare Geometry). Never executes anything. */
export function parseGeoJSONText(text: string, maxBytes = MAX_GEOJSON_BYTES): ParseResult {
  if (text.length > maxBytes) throw new GeoJSONError(`The file is larger than ${Math.round(maxBytes / 1024 / 1024)} MB.`);
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new GeoJSONError("The file is not valid JSON.");
  }
  return parseGeoJSON(raw);
}

export function parseGeoJSON(raw: unknown): ParseResult {
  if (!isObject(raw)) throw new GeoJSONError("Not a GeoJSON object.");
  const crsIssue = checkCrsMember(raw.crs);
  if (crsIssue) throw new GeoJSONError(crsIssue);

  let items: unknown[];
  if (raw.type === "FeatureCollection") {
    if (!Array.isArray(raw.features)) throw new GeoJSONError('A FeatureCollection needs a "features" list.');
    items = raw.features;
  } else if (raw.type === "Feature") {
    items = [raw];
  } else if (typeof raw.type === "string" && "coordinates" in raw) {
    items = [{ type: "Feature", geometry: raw, properties: {} }];
  } else {
    throw new GeoJSONError(`Unsupported GeoJSON type "${String(raw.type)}".`);
  }

  const out: ParseResult = { features: [], rejected: [] };
  items.forEach((item, index) => {
    const issues: string[] = [];
    if (!isObject(item) || item.type !== "Feature") {
      out.rejected.push({ index, issues: ["not a Feature"] });
      return;
    }
    const crs = checkCrsMember(item.crs);
    if (crs) issues.push(crs);
    if (item.properties !== undefined && item.properties !== null && !isObject(item.properties)) issues.push("properties must be an object or null");
    issues.push(...validateGeometry(item.geometry));
    const id = typeof item.id === "string" || typeof item.id === "number" ? item.id : undefined;
    if (issues.length) out.rejected.push({ index, id, issues });
    else
      out.features.push({
        type: "Feature",
        ...(id !== undefined ? { id } : {}),
        geometry: normalizeGeometry(item.geometry as Geometry),
        properties: isObject(item.properties) ? { ...item.properties } : {},
      });
  });
  return out;
}

/** Every problem with a geometry; [] when valid. */
export function validateGeometry(g: unknown): string[] {
  if (!isObject(g)) return ["missing geometry"];
  switch (g.type) {
    case "Point":
      return checkPosition(g.coordinates, "Point");
    case "Polygon":
      return checkPolygon(g.coordinates, "Polygon");
    case "MultiPolygon": {
      if (!Array.isArray(g.coordinates) || g.coordinates.length === 0) return ["MultiPolygon needs at least one polygon"];
      return g.coordinates.flatMap((p, i) => checkPolygon(p, `MultiPolygon[${i}]`));
    }
    default:
      return [`unsupported geometry type "${String(g.type)}" (expected Point, Polygon or MultiPolygon)`];
  }
}

function checkCrsMember(crs: unknown): string | null {
  if (crs === undefined || crs === null) return null;
  const name = isObject(crs) && isObject(crs.properties) ? crs.properties.name : undefined;
  if (typeof name === "string" && WGS84_CRS_NAMES.has(name)) return null;
  return `Only WGS84 longitude/latitude (EPSG:4326 / CRS84) is accepted; this file declares ${JSON.stringify(name ?? crs)}. Re-project it first (e.g. from UTM zone 21N).`;
}

function checkPosition(p: unknown, at: string): string[] {
  if (!Array.isArray(p) || p.length < 2) return [`${at}: a position must be [longitude, latitude]`];
  const [lon, lat] = p as unknown[];
  if (typeof lon !== "number" || typeof lat !== "number" || !Number.isFinite(lon) || !Number.isFinite(lat)) {
    return [`${at}: coordinates must be finite numbers`];
  }
  if (Math.abs(lon) > 180 || Math.abs(lat) > 90) {
    return [`${at}: [${lon}, ${lat}] is not longitude/latitude — the data looks projected (e.g. UTM metres); re-project it to WGS84`];
  }
  // Guyana is at lon ≈ −61…−56, lat ≈ 1…9: [lat, lon] order would put a positive number first.
  if (lon > 0 && lon < 10 && lat < -55 && lat > -62) {
    return [`${at}: [${lon}, ${lat}] looks like [latitude, longitude]; GeoJSON requires [longitude, latitude]`];
  }
  return [];
}

function checkPolygon(rings: unknown, at: string): string[] {
  if (!Array.isArray(rings) || rings.length === 0) return [`${at}: a polygon needs at least an outer ring`];
  const issues: string[] = [];
  rings.forEach((ring, r) => {
    const where = `${at} ring ${r}${r === 0 ? " (outer)" : " (hole)"}`;
    if (!Array.isArray(ring) || ring.length < 4) {
      issues.push(`${where}: needs at least 4 positions (a closed triangle)`);
      return;
    }
    if (ring.length > MAX_RING_POSITIONS) {
      issues.push(`${where}: has ${ring.length} positions; at most ${MAX_RING_POSITIONS} are supported for a lot boundary`);
      return;
    }
    const posIssues = ring.flatMap((p, i) => checkPosition(p, `${where} position ${i}`));
    if (posIssues.length) {
      issues.push(...posIssues.slice(0, 3));
      return;
    }
    const pts = ring as Position[];
    const first = pts[0];
    const last = pts[pts.length - 1];
    if (first[0] !== last[0] || first[1] !== last[1]) issues.push(`${where}: is not closed (the last position must equal the first)`);
    const open = pts.slice(0, -1);
    if (new Set(open.map((p) => `${p[0]},${p[1]}`)).size < 3) issues.push(`${where}: has fewer than 3 distinct positions`);
    else if (selfIntersects(open)) issues.push(`${where}: crosses itself`);
    else if (Math.abs(signedArea(open)) < 1e-14) issues.push(`${where}: has no area`);
  });
  if (!issues.length) {
    const outer = (rings[0] as Position[]).slice(0, -1);
    for (let r = 1; r < rings.length; r++) {
      const hole = (rings[r] as Position[]).slice(0, -1);
      if (!hole.every((p) => pointInRing(p, outer))) issues.push(`${at} ring ${r} (hole): is not inside the outer ring`);
    }
  }
  return issues;
}

/** Drop altitudes; keep rings as given (validated closed). */
function normalizeGeometry(g: Geometry): Geometry {
  const pos = (p: number[]): Position => [p[0], p[1]];
  if (g.type === "Point") return { type: "Point", coordinates: pos(g.coordinates) };
  if (g.type === "Polygon") return { type: "Polygon", coordinates: g.coordinates.map((r) => r.map(pos)) };
  return { type: "MultiPolygon", coordinates: g.coordinates.map((poly) => poly.map((r) => r.map(pos))) };
}

/** Shoelace signed area in the coordinates' own units (degrees² here). */
export function signedArea(ring: Position[] | [number, number][]): number {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return s / 2;
}

export function pointInRing([x, y]: [number, number], ring: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Does an open ring cross itself (non-adjacent edges intersect)? O(n²), fine for parcels. */
export function selfIntersects(ring: [number, number][]): boolean {
  const n = ring.length;
  for (let i = 0; i < n; i++) {
    const a1 = ring[i];
    const a2 = ring[(i + 1) % n];
    for (let j = i + 1; j < n; j++) {
      if (j === i || (j + 1) % n === i || (i + 1) % n === j) continue; // adjacent edges share a vertex
      if (segmentsIntersect(a1, a2, ring[j], ring[(j + 1) % n])) return true;
    }
  }
  return false;
}

function segmentsIntersect(p1: [number, number], p2: [number, number], q1: [number, number], q2: [number, number]): boolean {
  const o = (a: [number, number], b: [number, number], c: [number, number]) => Math.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
  const onSeg = (a: [number, number], b: [number, number], c: [number, number]) =>
    Math.min(a[0], b[0]) <= c[0] && c[0] <= Math.max(a[0], b[0]) && Math.min(a[1], b[1]) <= c[1] && c[1] <= Math.max(a[1], b[1]);
  const d1 = o(q1, q2, p1);
  const d2 = o(q1, q2, p2);
  const d3 = o(p1, p2, q1);
  const d4 = o(p1, p2, q2);
  if (d1 !== d2 && d3 !== d4 && d1 !== 0 && d2 !== 0 && d3 !== 0 && d4 !== 0) return true;
  if (d1 === 0 && onSeg(q1, q2, p1)) return true;
  if (d2 === 0 && onSeg(q1, q2, p2)) return true;
  if (d3 === 0 && onSeg(p1, p2, q1)) return true;
  if (d4 === 0 && onSeg(p1, p2, q2)) return true;
  return false;
}

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
