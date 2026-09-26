/**
 * Putting a house on a parcel: builds the SiteModel for a parcel from the
 * project's existing site settings (ground, apron, house-attached paths),
 * without touching the HouseModel.
 */
import type { HouseModel } from "./houseModel";
import type { ParcelRecord } from "./parcels";
import {
  type HousePlacement,
  type LotShape,
  defaultPlacement,
  footprintCenter,
  houseFitsLot,
  houseToSite,
  rotatePlacementAboutCenter,
  translatePlacement,
} from "./placement";
import type { Vec2 } from "./houseModel";
import { type LatLon, type SiteLocation, type SiteOrientation, enuToGeo, enuToSite, geoToEnu, normalizeBearing } from "./geo";
import { type Position, signedArea } from "./gis/geojson";
import { type Parcel, convexHull, minAreaRect } from "./gis/parcel";
import type { SiteModel } from "./projectModel";

export function siteFromParcel(parcel: ParcelRecord, house: HouseModel, base: SiteModel): SiteModel {
  const { location, orientation, boundary, ...info } = parcel;
  return {
    ground: base.ground,
    apron: base.apron,
    groundLevel: base.groundLevel,
    // Walkways are house-attached (plan frame), so they move with the house.
    walkways: base.walkways,
    lot: { polygon: boundary.map(([x, z]) => [x, z]) },
    pavements: [],
    fences: [],
    gates: [],
    drain: null,
    street: { width: 6 },
    location: { ...location, origin: { ...location.origin } },
    orientation: { ...orientation },
    terrain: { provider: "flat" },
    parcel: {
      ...info,
      source: { ...info.source },
      provenance: {
        provider: info.status === "demo" ? "demo" : "unknown",
        dataset: info.source.name,
        sourceId: info.id,
        retrievedAt: null,
        version: null,
        licence: info.source.licence ?? null,
        attribution: null,
        authoritative: false,
      },
    },
    housePlacement: defaultPlacement(house, boundary),
  };
}

// ---------------------------------------------------------------------------
// Geographic parcels (GeoJSON sources) → SiteModel
// ---------------------------------------------------------------------------

export interface GeoSiteResult {
  site: SiteModel;
  /** Lot edges in the site frame, for choosing the street frontage. */
  edges: { index: number; lengthM: number }[];
  /** False when the house does not fit anywhere on the lot. */
  houseFits: boolean;
  warnings: string[];
}

/**
 * Build a site for a parcel with a real (possibly irregular) boundary.
 *
 * - The lot is the outer ring of the largest polygon part. Its holes are
 *   kept and are excluded from the buildable area; the other parts are kept
 *   for display only (never buildable). The source parcel is not mutated.
 * - `frontEdge` (an edge of that ring, in the data's vertex order) faces the
 *   street. The data doesn't say which edge that is, so the default is a
 *   guess the user can change; orientation.source records whether it was
 *   "assumed" or chosen by the "user".
 * - Site frame: origin at the midpoint of the front edge, frontage facing −z
 *   (the front edge lies on z = 0, running +x), bearing = the edge's outward
 *   normal. The boundary is converted from WGS84 — never approximated.
 */
export function siteFromGeoParcel(
  parcel: Parcel,
  house: HouseModel,
  base: SiteModel,
  choice: { frontEdge?: number; confirmed?: boolean } = {},
): GeoSiteResult {
  const polys = parcel.geometry.type === "Polygon" ? [parcel.geometry.coordinates] : parcel.geometry.coordinates;
  // Largest part (by planar area on a local tangent plane).
  const ref: LatLon = parcel.calculated.centroid;
  const toEnu = (ring: Position[]) => ring.slice(0, -1).map((p) => geoToEnu({ lon: p[0], lat: p[1] }, ref));
  const areas = polys.map((p) => Math.abs(signedArea(toEnu(p[0]))));
  const part = areas.indexOf(Math.max(...areas));
  const outer = toEnu(polys[part][0]);
  const n = outer.length;
  // Work counter-clockwise in (east, north) so outward normals are well defined.
  const ccw = signedArea(outer) > 0;
  const edgeAt = (i: number): [Vec2, Vec2] => [outer[i], outer[(i + 1) % n]];
  const outward = (i: number): Vec2 => {
    const [a, b] = edgeAt(i);
    const d: Vec2 = [b[0] - a[0], b[1] - a[1]];
    const len = Math.hypot(d[0], d[1]) || 1;
    return ccw ? [d[1] / len, -d[0] / len] : [-d[1] / len, d[0] / len];
  };
  const lengths = outer.map((_, i) => Math.hypot(edgeAt(i)[1][0] - edgeAt(i)[0][0], edgeAt(i)[1][1] - edgeAt(i)[0][1]));
  const frontEdge = choice.frontEdge !== undefined && choice.frontEdge >= 0 && choice.frontEdge < n ? choice.frontEdge : guessFrontEdge(outer, lengths);

  const [fa, fb] = edgeAt(frontEdge);
  const mid: Vec2 = [(fa[0] + fb[0]) / 2, (fa[1] + fb[1]) / 2];
  const nrm = outward(frontEdge);
  const frontBearing = Math.round(normalizeBearing((Math.atan2(nrm[0], nrm[1]) * 180) / Math.PI) * 100) / 100;
  const originGeo = enuToGeo(mid, ref);
  const location: SiteLocation = { crs: "EPSG:4326", origin: { lat: round(originGeo.lat, 8), lon: round(originGeo.lon, 8) }, elevation: null };
  const orientation: SiteOrientation = { frontBearing, source: choice.confirmed ? "user" : "assumed" };
  const toSite = (p: Vec2): Vec2 => {
    const [x, z] = enuToSite([p[0] - mid[0], p[1] - mid[1]], frontBearing);
    return [round(x, 3), round(z, 3)];
  };

  // Ring starting at the front edge, with the front edge running +x.
  let ring = [...outer.slice(frontEdge), ...outer.slice(0, frontEdge)].map(toSite);
  if (ring[1][0] < ring[0][0]) ring = [ring[1], ring[0], ...ring.slice(2).reverse()];
  const otherParts = polys.filter((_, i) => i !== part).map((p) => toEnu(p[0]).map(toSite));
  const holes = polys[part].slice(1).map((h) => toEnu(h).map(toSite));

  const site: SiteModel = {
    ground: base.ground,
    apron: base.apron,
    groundLevel: base.groundLevel,
    // Walkways are house-attached (plan frame), so they move with the house.
    walkways: base.walkways,
    lot: { polygon: ring, ...(otherParts.length ? { otherParts } : {}), ...(holes.length ? { holes } : {}) },
    pavements: [],
    fences: [],
    gates: [],
    drain: null,
    street: { width: 6 },
    location,
    orientation,
    terrain: { provider: "flat" },
    parcel: {
      id: parcel.id,
      status: parcel.status,
      label: parcel.label,
      source: {
        name: parcel.provenance.dataset,
        ...(parcel.provenance.url ? { url: parcel.provenance.url } : {}),
        ...(parcel.provenance.licence ? { licence: parcel.provenance.licence } : {}),
        ...(parcel.provenance.retrievedAt ? { retrievedAt: parcel.provenance.retrievedAt } : {}),
      },
      ...(parcel.notes ? { notes: parcel.notes } : {}),
      provenance: { ...parcel.provenance },
      geometry: structuredClone(parcel.geometry),
      calculated: { ...parcel.calculated },
      supplied: { ...parcel.supplied },
      part,
      frontEdge,
    },
  };
  const placement = findPlacement(house, site.lot);
  const warnings: string[] = [];
  if (otherParts.length) {
    warnings.push(`This parcel has ${otherParts.length + 1} separate parts. Only the largest is used as the buildable lot; the others are shown as outlines and the house cannot be placed on them.`);
  }
  if (holes.length) warnings.push("This parcel has holes (excluded areas). The house cannot be placed over or touching them; they are shown as outlines.");
  if (!placement) warnings.push("The house does not fit on this lot.");
  else site.housePlacement = placement;
  return { site, edges: lengths.map((l, index) => ({ index, lengthM: round(l, 2) })), houseFits: Boolean(placement), warnings };
}

/**
 * Guess the street frontage: Guyanese house lots are usually deeper than
 * wide, so take the side closest in direction to the short side of the
 * lot's enclosing rectangle, preferring the longer such edge; ties → the
 * northernmost. Only a starting point — the user confirms it.
 */
function guessFrontEdge(ring: Vec2[], lengths: number[]): number {
  const hull = convexHull(ring);
  const rect = minAreaRect(hull);
  // Direction of the rectangle's short side.
  const shortAngle = rect.w <= rect.h ? rect.angle : rect.angle + Math.PI / 2;
  const dir: Vec2 = [Math.cos(shortAngle), Math.sin(shortAngle)];
  let best = 0;
  let bestScore = -Infinity;
  ring.forEach((a, i) => {
    const b = ring[(i + 1) % ring.length];
    const d: Vec2 = [b[0] - a[0], b[1] - a[1]];
    const len = lengths[i] || 1;
    const align = Math.abs((d[0] * dir[0] + d[1] * dir[1]) / len);
    const northness = (a[1] + b[1]) / 2;
    const score = align * len * 1000 + northness * 1e-3;
    if (score > bestScore) {
      bestScore = score;
      best = i;
    }
  });
  return best;
}

/** Upper bound on grid positions tried per rotation by `findPlacement`. */
export const PLACEMENT_SEARCH_MAX_CELLS = 10_000;

/**
 * A house placement that fits the lot (canonical check: `houseFitsLot`,
 * holes included): the default (centred, 6 m back), else the best spot on a
 * grid over the lot's bounding box, trying 0° and 90°. "Best" = closest to
 * the front centre (Manhattan distance to a point 10 m behind the front
 * line), 0° preferred on ties. Null when the house fits nowhere.
 *
 * Bounded work: the grid step is 0.5 m, coarsened when needed so each
 * rotation tries at most `PLACEMENT_SEARCH_MAX_CELLS` positions (a 50 × 50 m
 * lot is 10 000 cells at 0.5 m; a 1 km parcel is searched at ~10 m). Only
 * the current best candidate is kept, not a list. So on a very large parcel
 * a fit narrower than the step can be missed — the user can still move the
 * house by hand.
 */
export function findPlacement(house: HouseModel, lot: LotShape): HousePlacement | null {
  const ring = Array.isArray(lot) ? lot : lot.polygon;
  const first = defaultPlacement(house, ring);
  if (houseFitsLot(house, first, lot)) return first;
  const xs = ring.map((p) => p[0]);
  const zs = ring.map((p) => p[1]);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minZ = Math.min(...zs);
  const maxZ = Math.max(...zs);
  if (![minX, maxX, minZ, maxZ].every(Number.isFinite)) return null;
  const step = Math.max(0.5, Math.sqrt(((maxX - minX) * (maxZ - minZ)) / PLACEMENT_SEARCH_MAX_CELLS));
  const nx = Math.min(Math.floor((maxX - minX) / step), PLACEMENT_SEARCH_MAX_CELLS);
  const nz = Math.min(Math.floor((maxZ - minZ) / step), PLACEMENT_SEARCH_MAX_CELLS);
  const cx = (minX + maxX) / 2;
  const target = minZ + 10;
  let best: { p: HousePlacement; d: number } | null = null;
  for (const rot of [0, 90]) {
    const p0 = rot ? rotatePlacementAboutCenter(house, first, rot) : first;
    const c0 = houseToSite(footprintCenter(house), p0);
    for (let iz = 0; iz <= nz; iz++) {
      const z = minZ + iz * step;
      for (let ix = 0; ix <= nx; ix++) {
        const x = minX + ix * step;
        const d = Math.abs(x - cx) + Math.abs(z - target) + rot / 90;
        if (best && d >= best.d) continue; // can't beat the current best: skip the (costlier) fit test
        const p = translatePlacement(p0, x - c0[0], z - c0[1]);
        if (houseFitsLot(house, p, lot)) best = { p, d };
      }
    }
  }
  return best?.p ?? null;
}

function round(v: number, d: number) {
  const f = 10 ** d;
  const r = Math.round(v * f) / f;
  return r === 0 ? 0 : r;
}
