/**
 * The app's own parcel schema. Every provider (official, user file, test,
 * demo) normalises its data into `Parcel`; nothing provider-specific leaks
 * further into the app.
 *
 * Values are kept in three clearly separate groups:
 *  - `geometry`   — the boundary as supplied (WGS84 GeoJSON).
 *  - `supplied`   — measurements the data source states (official only when
 *                   the source is authoritative; otherwise "claimed by file").
 *  - `calculated` — what this app computed from the geometry (area, centroid,
 *                   bounding box, approximate width/depth). Never official.
 * Plus `provenance`, which says where it came from and whether that source
 * is authoritative.
 */
import type { LatLon } from "../geo";
import { geoToEnu, enuToGeo } from "../geo";
import { type AreaGeometry, type GeoFeature, GeoJSONError, type Position, signedArea } from "./geojson";

/** official = authoritative government data; user = a file the user imported (unverified);
 *  drawn = a boundary the user drew on the map (not surveyed);
 *  test = made-up test data shipped with the app; demo = the DEMO-001 development lot. */
export type ParcelStatus = "official" | "user" | "drawn" | "test" | "demo";

export const PARCEL_STATUSES: readonly ParcelStatus[] = ["official", "user", "drawn", "test", "demo"];

export interface Provenance {
  /** Provider id, e.g. "test-geojson". */
  provider: string;
  /** Dataset name as the source calls it. */
  dataset: string;
  /** The source's own identifier for this parcel, if it has one. */
  sourceId: string | null;
  /** ISO date/time the data was retrieved or loaded. */
  retrievedAt: string | null;
  /** Dataset version/date, if the source states one. */
  version: string | null;
  licence: string | null;
  attribution: string | null;
  /** True only for data published by the mandated authority. */
  authoritative: boolean;
  url?: string | null;
}

/** Values computed by this app from the geometry — labelled "calculated" in the UI. */
export interface ParcelMeasures {
  areaM2: number;
  perimeterM: number;
  centroid: LatLon;
  bbox: { south: number; west: number; north: number; east: number };
  /** Short and long side of the smallest enclosing rectangle — an approximation, not the legal frontage/depth. */
  approxWidthM: number;
  approxDepthM: number;
  /** Number of polygon parts (MultiPolygon > 1). */
  parts: number;
  holes: number;
}

/** Values stated by the source (e.g. official area). Meaning depends on `status`. */
export interface SuppliedMeasures {
  parcelNumber?: string;
  areaM2?: number;
  frontageM?: number;
  depthM?: number;
}

export interface Parcel {
  id: string;
  label: string;
  status: ParcelStatus;
  crs: "EPSG:4326";
  geometry: AreaGeometry;
  calculated: ParcelMeasures;
  supplied: SuppliedMeasures;
  provenance: Provenance;
  /** Other source properties (strings/numbers/booleans only), for display. */
  metadata: Record<string, string | number | boolean | null>;
  notes?: string;
}

export interface NormalizeOptions {
  status: ParcelStatus;
  provenance: Omit<Provenance, "sourceId">;
  /** Id prefix for parcels without an id, and to keep providers' ids apart. */
  idPrefix: string;
  /** Property names to read the id / label / supplied values from. */
  idProperty?: string;
  labelProperty?: string;
}

/** Turn a validated GeoJSON feature into a Parcel. Points are not parcels. */
export function normalizeParcelFeature(f: GeoFeature, opts: NormalizeOptions, index = 0): Parcel {
  if (f.geometry.type !== "Polygon" && f.geometry.type !== "MultiPolygon") {
    throw new GeoJSONError(`Feature ${f.id ?? index} is a ${f.geometry.type}; a parcel needs a Polygon or MultiPolygon boundary.`);
  }
  const props = f.properties ?? {};
  const rawId = props[opts.idProperty ?? "parcel_id"] ?? props.id ?? f.id ?? null;
  const sourceId = rawId === null || rawId === undefined ? null : String(rawId);
  const id = `${opts.idPrefix}${sourceId ?? `feature-${index + 1}`}`;
  const labelRaw = props[opts.labelProperty ?? "name"] ?? props.label;
  const num = (k: string) => (typeof props[k] === "number" && Number.isFinite(props[k]) && (props[k] as number) > 0 ? (props[k] as number) : undefined);
  const supplied: SuppliedMeasures = {};
  if (typeof props.parcel_number === "string") supplied.parcelNumber = props.parcel_number;
  if (num("area_m2")) supplied.areaM2 = num("area_m2");
  if (num("frontage_m")) supplied.frontageM = num("frontage_m");
  if (num("depth_m")) supplied.depthM = num("depth_m");
  const metadata: Parcel["metadata"] = {};
  for (const [k, v] of Object.entries(props)) {
    if (v === null || typeof v === "string" || typeof v === "number" || typeof v === "boolean") metadata[k] = v;
  }
  return {
    id,
    label: typeof labelRaw === "string" && labelRaw.trim() ? labelRaw.trim().slice(0, 120) : id,
    status: opts.status,
    crs: "EPSG:4326",
    geometry: f.geometry,
    calculated: measureParcel(f.geometry),
    supplied,
    provenance: { ...opts.provenance, sourceId, authoritative: opts.status === "official" && opts.provenance.authoritative },
    metadata,
    ...(typeof props.notes === "string" ? { notes: props.notes.slice(0, 500) } : {}),
  };
}

/** The outer rings (open, [lon, lat]) of each polygon part. */
export function outerRings(g: AreaGeometry): Position[][] {
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  return polys.map((p) => p[0].slice(0, -1));
}

/** Area, centroid, bbox and approximate dimensions, computed on a local tangent plane at the parcel. */
export function measureParcel(g: AreaGeometry): ParcelMeasures {
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  const all = polys.flatMap((p) => p[0]);
  const lons = all.map((p) => p[0]);
  const lats = all.map((p) => p[1]);
  const bbox = { south: Math.min(...lats), west: Math.min(...lons), north: Math.max(...lats), east: Math.max(...lons) };
  const origin: LatLon = { lat: (bbox.south + bbox.north) / 2, lon: (bbox.west + bbox.east) / 2 };
  const toM = (ring: Position[]) => ring.slice(0, -1).map((p) => geoToEnu({ lon: p[0], lat: p[1] }, origin));

  let area = 0;
  let cx = 0;
  let cy = 0;
  let perimeter = 0;
  let holes = 0;
  for (const poly of polys) {
    poly.forEach((ring, r) => {
      const m = toM(ring);
      const a = Math.abs(signedArea(m));
      const c = ringCentroid(m);
      const sign = r === 0 ? 1 : -1;
      area += sign * a;
      cx += sign * a * c[0];
      cy += sign * a * c[1];
      if (r === 0) perimeter += ringPerimeter(m);
      else holes++;
    });
  }
  const centroid = enuToGeo([cx / area, cy / area], origin);
  const hull = convexHull(polys.flatMap((p) => toM(p[0])));
  const rect = minAreaRect(hull);
  return {
    areaM2: round(area, 2),
    perimeterM: round(perimeter, 2),
    centroid: { lat: round(centroid.lat, 8), lon: round(centroid.lon, 8) },
    bbox,
    approxWidthM: round(Math.min(rect.w, rect.h), 2),
    approxDepthM: round(Math.max(rect.w, rect.h), 2),
    parts: polys.length,
    holes,
  };
}

export function ringPerimeter(ring: [number, number][]): number {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    s += Math.hypot(b[0] - a[0], b[1] - a[1]);
  }
  return s;
}

function ringCentroid(ring: [number, number][]): [number, number] {
  let a = 0;
  let x = 0;
  let y = 0;
  for (let i = 0; i < ring.length; i++) {
    const p = ring[i];
    const q = ring[(i + 1) % ring.length];
    const cross = p[0] * q[1] - q[0] * p[1];
    a += cross;
    x += (p[0] + q[0]) * cross;
    y += (p[1] + q[1]) * cross;
  }
  return [x / (3 * a), y / (3 * a)];
}

/** Andrew's monotone chain convex hull. */
export function convexHull(points: [number, number][]): [number, number][] {
  const p = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o: [number, number], a: [number, number], b: [number, number]) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: [number, number][] = [];
  for (const q of p) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0) lower.pop();
    lower.push(q);
  }
  const upper: [number, number][] = [];
  for (let i = p.length - 1; i >= 0; i--) {
    const q = p[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0) upper.pop();
    upper.push(q);
  }
  return [...lower.slice(0, -1), ...upper.slice(0, -1)];
}

/** Smallest-area enclosing rectangle of a convex hull (edge-aligned search). */
export function minAreaRect(hull: [number, number][]): { w: number; h: number; angle: number } {
  let best = { w: 0, h: 0, angle: 0, area: Infinity };
  for (let i = 0; i < hull.length; i++) {
    const a = hull[i];
    const b = hull[(i + 1) % hull.length];
    const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
    const c = Math.cos(-ang);
    const s = Math.sin(-ang);
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const [x, y] of hull) {
      const rx = x * c - y * s;
      const ry = x * s + y * c;
      minX = Math.min(minX, rx);
      maxX = Math.max(maxX, rx);
      minY = Math.min(minY, ry);
      maxY = Math.max(maxY, ry);
    }
    const w = maxX - minX;
    const h = maxY - minY;
    if (w * h < best.area) best = { w, h, angle: ang, area: w * h };
  }
  return { w: best.w, h: best.h, angle: best.angle };
}

/** Does a parcel's bounding box intersect a query box? */
export function parcelInBounds(p: Parcel, b: { south: number; west: number; north: number; east: number }): boolean {
  const q = p.calculated.bbox;
  return q.south <= b.north && q.north >= b.south && q.west <= b.east && q.east >= b.west;
}

/** Badge text for a parcel status — only authoritative data may say "official". */
export function statusBadge(status: ParcelStatus): string {
  return status === "official"
    ? "OFFICIAL PARCEL"
    : status === "user"
      ? "USER FILE (UNVERIFIED)"
      : status === "drawn"
        ? "DRAWN BY YOU (NOT SURVEYED)"
        : status === "test"
          ? "TEST DATA"
          : "DEMO LOCATION";
}

/** How to label `supplied` values for a status. */
export function suppliedLabel(status: ParcelStatus): string {
  return status === "official" ? "Official" : status === "user" ? "From file (unverified)" : status === "drawn" ? "Entered by you" : "Test value";
}

function round(v: number, d: number) {
  const f = 10 ** d;
  return Math.round(v * f) / f;
}
