/**
 * Milestone 7.5: the canonical "is the house footprint on the lot?" check.
 *
 * Every case marked (corner-only would pass) is one the old implementation —
 * "all four footprint corners are inside the lot polygon" — got wrong. Those
 * tests assert both that the corners really are all inside (so the case is a
 * true regression test) and that the canonical check rejects the placement.
 */
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel, Vec2 } from "../houseModel";
import type { SiteModel } from "../projectModel";
import { lotGeometryIssues, validateSiteModel } from "../projectModel";
import { exteriorBounds } from "../geometry";
import {
  type HousePlacement,
  IDENTITY_PLACEMENT,
  footprintInSite,
  houseFitsLot,
  placementIssue,
  rotatePlacementAboutCenter,
  translatePlacement,
} from "../placement";
import { PLACEMENT_EPSILON, footprintParcelIssue, pointInRing, ringIssues } from "../polygon";
import { PLACEMENT_SEARCH_MAX_CELLS, findPlacement, siteFromGeoParcel } from "../siteSetup";
import { parseGeoJSON } from "../gis/geojson";
import { normalizeParcelFeature } from "../gis/parcel";
import { metersPerDegree } from "../geo";

const model = house as unknown as HouseModel;
const baseSite = projectFile.site as unknown as SiteModel;

/** The sample house's exterior-wall rectangle in the plan frame (identity placement = site frame). */
const B = exteriorBounds(model);
const W = B.maxX - B.minX;
const D = B.maxZ - B.minZ;
const rect = (x0: number, z0: number, x1: number, z1: number): Vec2[] => [
  [x0, z0],
  [x1, z0],
  [x1, z1],
  [x0, z1],
];
/** A lot `m` metres bigger than the footprint on every side. */
const around = (m: number) => rect(B.minX - m, B.minZ - m, B.maxX + m, B.maxZ + m);
const cornersInside = (p: HousePlacement, lot: Vec2[]) => footprintInSite(model, p).every((q) => pointInRing(q, lot));
const siteWith = (lot: SiteModel["lot"], p: HousePlacement = IDENTITY_PLACEMENT): SiteModel => ({
  ...baseSite,
  walkways: [],
  pavements: [],
  fences: [],
  gates: [],
  drain: null,
  lot,
  housePlacement: p,
});
const placementErrors = (site: SiteModel) => validateSiteModel(site, model).filter((e) => e.startsWith("House footprint"));

/** A concave lot: `around(6)` with a narrow notch cut from the back edge down to depth `tipZ`, at x = cx ± half. */
function notched(cx: number, half: number, tipZ: number): Vec2[] {
  const o = around(6);
  const [x0, z0] = o[0];
  const [x1, z1] = o[2];
  return [
    [x0, z0],
    [x1, z0],
    [x1, z1],
    [cx + half, z1],
    [cx + half, tipZ],
    [cx - half, tipZ],
    [cx - half, z1],
    [x0, z1],
  ];
}

describe("canonical lot containment (A–K)", () => {
  it("A: a rectangle well inside the lot fits", () => {
    const lot = around(3);
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, lot)).toBe(true);
    expect(placementErrors(siteWith({ polygon: lot }))).toEqual([]);
  });

  it("B: a rectangle crossing a straight lot boundary does not fit", () => {
    const lot = rect(B.minX - 3, B.minZ - 3, B.minX + W / 2, B.maxZ + 3);
    expect(placementIssue(model, IDENTITY_PLACEMENT, lot)).toBe("outside");
    expect(placementErrors(siteWith({ polygon: lot }))).toEqual(["House footprint extends outside the lot"]);
  });

  it("C: concave lot — all four corners inside but a notch cuts through the house (corner-only would pass)", () => {
    const lot = notched((B.minX + B.maxX) / 2, 0.5, (B.minZ + B.maxZ) / 2);
    expect(ringIssues(lot, "lot")).toEqual([]);
    expect(cornersInside(IDENTITY_PLACEMENT, lot)).toBe(true);
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, lot)).toBe(false);
    expect(placementErrors(siteWith({ polygon: lot }))).toEqual(["House footprint extends outside the lot"]);
  });

  it("C': a notch that stops short of the house is fine", () => {
    const lot = notched((B.minX + B.maxX) / 2, 0.5, B.maxZ + 1);
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, lot)).toBe(true);
  });

  it("D: a hole entirely under the house (corner-only would pass)", () => {
    const hole = rect(B.minX + W / 3, B.minZ + D / 3, B.minX + (2 * W) / 3, B.minZ + (2 * D) / 3);
    const lot = { polygon: around(4), holes: [hole] };
    expect(cornersInside(IDENTITY_PLACEMENT, lot.polygon)).toBe(true);
    expect(footprintInSite(model, IDENTITY_PLACEMENT).some((q) => pointInRing(q, hole))).toBe(false);
    expect(placementIssue(model, IDENTITY_PLACEMENT, lot)).toBe("overlaps-hole");
    expect(placementErrors(siteWith(lot))).toEqual(["House footprint overlaps an excluded area (hole) in the lot"]);
  });

  it("E: a hole partly under the house", () => {
    const hole = rect(B.maxX - 1, B.minZ + 1, B.maxX + 2, B.minZ + 3);
    expect(placementIssue(model, IDENTITY_PLACEMENT, { polygon: around(4), holes: [hole] })).toBe("overlaps-hole");
  });

  it("F: the house entirely inside a hole", () => {
    const hole = around(1);
    const lot = { polygon: around(5), holes: [hole] };
    expect(footprintInSite(model, IDENTITY_PLACEMENT).every((q) => pointInRing(q, hole))).toBe(true);
    expect(placementIssue(model, IDENTITY_PLACEMENT, lot)).toBe("overlaps-hole");
  });

  it("F': a hole elsewhere on the lot does not block the house", () => {
    const hole = rect(B.maxX + 1, B.minZ, B.maxX + 3, B.minZ + 2);
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, { polygon: around(5), holes: [hole] })).toBe(true);
  });

  it(`G: touching the lot line is NOT inside (tolerance ${PLACEMENT_EPSILON} m)`, () => {
    const touching = rect(B.minX, B.minZ - 3, B.maxX + 3, B.maxZ + 3);
    expect(placementIssue(model, IDENTITY_PLACEMENT, touching)).toBe("on-boundary");
    expect(placementErrors(siteWith({ polygon: touching }))[0]).toMatch(/touches the lot boundary/);
    const within = rect(B.minX - PLACEMENT_EPSILON / 2, B.minZ - 3, B.maxX + 3, B.maxZ + 3);
    expect(placementIssue(model, IDENTITY_PLACEMENT, within)).toBe("on-boundary");
    const clear = rect(B.minX - 2 * PLACEMENT_EPSILON, B.minZ - 3, B.maxX + 3, B.maxZ + 3);
    expect(placementIssue(model, IDENTITY_PLACEMENT, clear)).toBeNull();
    // Touching a hole is also refused.
    const hole = rect(B.maxX, B.minZ, B.maxX + 2, B.minZ + 2);
    expect(placementIssue(model, IDENTITY_PLACEMENT, { polygon: around(5), holes: [hole] })).toBe("overlaps-hole");
  });

  it("H: an irregular convex lot that contains the house", () => {
    const cx = (B.minX + B.maxX) / 2;
    const cz = (B.minZ + B.maxZ) / 2;
    const r = Math.hypot(W, D) / 2 + 1;
    const lot: Vec2[] = [0, 50, 110, 170, 230, 300].map((deg) => [cx + r * 1.2 * Math.cos((deg * Math.PI) / 180), cz + r * Math.sin((deg * Math.PI) / 180)]);
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, lot)).toBe(true);
  });

  it("I: a rotated house inside the lot", () => {
    const p = rotatePlacementAboutCenter(model, IDENTITY_PLACEMENT, 30);
    expect(houseFitsLot(model, p, around(6))).toBe(true);
    expect(placementErrors(siteWith({ polygon: around(6) }, p))).toEqual([]);
  });

  it("J: a rotated house whose corners are all inside but whose edge crosses a notch (corner-only would pass)", () => {
    const p = rotatePlacementAboutCenter(model, IDENTITY_PLACEMENT, 45);
    const cx = (B.minX + B.maxX) / 2;
    const cz = (B.minZ + B.maxZ) / 2;
    const lot = notched(cx, 0.3, cz);
    // Big enough outer square so the 45° house's corners stay inside.
    const r = Math.hypot(W, D) / 2 + 2;
    const big = lot.map(([x, z]): Vec2 => [x < cx - 1 ? Math.min(x, cx - r) : x > cx + 1 ? Math.max(x, cx + r) : x, z < cz - 1 ? Math.min(z, cz - r) : z > cz + 1 ? Math.max(z, cz + r) : z]);
    expect(ringIssues(big, "lot")).toEqual([]);
    expect(cornersInside(p, big)).toBe(true);
    expect(houseFitsLot(model, p, big)).toBe(false);
    expect(placementErrors(siteWith({ polygon: big }, p))).toEqual(["House footprint extends outside the lot"]);
  });

  it("K: multi-part lots — only the main polygon is buildable; the house may not sit on or span to another part", () => {
    const main = around(3);
    const w = B.maxX + 3 - (B.minX - 3);
    const other = main.map(([x, z]): Vec2 => [x + w, z]); // a separate part sharing the right edge
    const lot = { polygon: main, otherParts: [other] };
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, lot)).toBe(true);
    // Entirely on the other part.
    expect(placementIssue(model, translatePlacement(IDENTITY_PLACEMENT, w, 0), lot)).toBe("outside");
    // Spanning both parts (they touch, but are NOT one continuous lot).
    expect(placementIssue(model, translatePlacement(IDENTITY_PLACEMENT, w / 2, 0), lot)).toBe("outside");
    expect(placementErrors(siteWith(lot, translatePlacement(IDENTITY_PLACEMENT, w / 2, 0)))).toEqual(["House footprint extends outside the lot"]);
  });
});

describe("one canonical check everywhere", () => {
  it("validateSiteModel agrees with houseFitsLot for a sweep of placements, rotations and lots", () => {
    const lots: SiteModel["lot"][] = [
      { polygon: around(2) },
      { polygon: notched((B.minX + B.maxX) / 2, 0.5, B.maxZ - 1) },
      { polygon: around(4), holes: [rect(B.maxX + 0.5, B.minZ, B.maxX + 2, B.minZ + 2)] },
    ];
    let disagreements = 0;
    let checked = 0;
    for (const lot of lots) {
      for (const rot of [0, 15, 45, 90]) {
        for (let dx = -3; dx <= 3; dx += 1.5) {
          for (let dz = -3; dz <= 3; dz += 1.5) {
            const p = translatePlacement(rotatePlacementAboutCenter(model, IDENTITY_PLACEMENT, rot), dx, dz);
            const fits = houseFitsLot(model, p, lot);
            const valid = placementErrors(siteWith(lot, p)).length === 0;
            if (fits !== valid) disagreements++;
            checked++;
          }
        }
      }
    }
    expect(checked).toBe(300);
    expect(disagreements).toBe(0);
  });

  it("footprintInSite respects rotation and full wall thickness", () => {
    const fp = footprintInSite(model, IDENTITY_PLACEMENT);
    expect(fp).toEqual(rect(B.minX, B.minZ, B.maxX, B.maxZ));
    // exteriorBounds includes half the wall thickness beyond the centre-lines.
    const ext = model.walls.filter((w) => w.exterior);
    expect(B.minX).toBeLessThan(Math.min(...ext.flatMap((w) => [w.start[0], w.end[0]])));
    const p = rotatePlacementAboutCenter(model, IDENTITY_PLACEMENT, 90);
    const r = footprintInSite(model, p);
    const xs = r.map((q) => q[0]);
    const zs = r.map((q) => q[1]);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(D, 6);
    expect(Math.max(...zs) - Math.min(...zs)).toBeCloseTo(W, 6);
  });

  it("the eaves pad is optional and not used for lot checks", () => {
    // A lot 0.3 m bigger than the walls: fits, even though a 0.6 m eave would overhang.
    expect(houseFitsLot(model, IDENTITY_PLACEMENT, around(0.3))).toBe(true);
    const eaves = footprintInSite(model, IDENTITY_PLACEMENT, 0.6);
    expect(footprintParcelIssue(eaves, { outer: around(0.3) })).toBe("outside");
  });
});

describe("lot geometry validation (malformed data is rejected cleanly)", () => {
  it("rejects too few points, non-numbers, zero area and self-crossing lots", () => {
    expect(lotGeometryIssues({ polygon: [[0, 0], [1, 1]] })[0]).toMatch(/at least 3 points/);
    expect(lotGeometryIssues({ polygon: [[0, 0], [10, 0], [NaN, 5]] as Vec2[] })[0]).toMatch(/number pairs/);
    expect(lotGeometryIssues({ polygon: [[0, 0], [10, 0], [20, 0]] })[0]).toMatch(/no area/);
    expect(lotGeometryIssues({ polygon: [[0, 0], [10, 10], [10, 0], [0, 10]] })[0]).toMatch(/crosses itself/);
    expect(lotGeometryIssues({ polygon: "nope" as unknown as Vec2[] })[0]).toMatch(/at least 3 points/);
  });

  it("rejects holes outside the lot or crossing its boundary, and malformed other parts", () => {
    const polygon = rect(0, 0, 20, 30);
    expect(lotGeometryIssues({ polygon, holes: [rect(2, 2, 4, 4)] })).toEqual([]);
    expect(lotGeometryIssues({ polygon, holes: [rect(25, 2, 28, 4)] })).toEqual(["site.lot.holes[0] must lie inside the lot polygon"]);
    expect(lotGeometryIssues({ polygon, holes: [rect(18, 2, 22, 4)] })).toEqual(["site.lot.holes[0] must lie inside the lot polygon"]);
    expect(lotGeometryIssues({ polygon, otherParts: [[[0, 0], [1, 1]]] })[0]).toMatch(/otherParts\[0\] needs at least 3 points/);
  });

  it("validateSiteModel reports lot errors and skips the (meaningless) placement check on a broken lot", () => {
    const errs = validateSiteModel(siteWith({ polygon: [[0, 0], [10, 10], [10, 0], [0, 10]] }), model);
    expect(errs).toEqual(["site.lot.polygon crosses itself"]);
  });
});

describe("placement search and GIS parcels", () => {
  const prov = { provider: "t", dataset: "t", retrievedAt: null, version: null, licence: null, attribution: null, authoritative: false };
  function ring(lat: number, lon: number, e0: number, n0: number, e1: number, n1: number): [number, number][] {
    const m = metersPerDegree(lat);
    const at = (e: number, n: number): [number, number] => [lon + e / m.lon, lat + n / m.lat];
    return [at(e0, n0), at(e1, n0), at(e1, n1), at(e0, n1), at(e0, n0)];
  }
  const parcelOf = (geometry: unknown) =>
    normalizeParcelFeature(parseGeoJSON({ type: "Feature", properties: {}, geometry }).features[0], { status: "test", idPrefix: "", provenance: prov });

  it("findPlacement avoids holes", () => {
    const lot = around(12);
    const first = findPlacement(model, lot)!;
    const hole = footprintInSite(model, first, 0.5); // exactly where it would go first
    const withHole = { polygon: lot, holes: [hole] };
    const p = findPlacement(model, withHole);
    expect(p).not.toBeNull();
    expect(houseFitsLot(model, p!, withHole)).toBe(true);
  });

  it("findPlacement is bounded on a very large parcel", () => {
    const big = rect(0, 0, 3000, 3000); // 9 km²
    // The default spot is blocked by a hole the size of most of the lot's front, forcing a grid search.
    const hole = rect(1, 1, 2999, 2000);
    const t0 = Date.now();
    const p = findPlacement(model, { polygon: big, holes: [hole] });
    const ms = Date.now() - t0;
    expect(p).not.toBeNull();
    expect(houseFitsLot(model, p!, { polygon: big, holes: [hole] })).toBe(true);
    expect(PLACEMENT_SEARCH_MAX_CELLS).toBe(10_000);
    expect(ms).toBeLessThan(5000);
  });

  it("siteFromGeoParcel: largest part active, holes kept and enforced, source not mutated", () => {
    const lat = 6.8;
    const lon = -58.15;
    const geometry = {
      type: "MultiPolygon",
      coordinates: [
        [ring(lat, lon, 100, 0, 106, 6)], // small part
        [ring(lat, lon, 0, 0, 40, 60), ring(lat, lon, 15, 5, 25, 20)], // large part with a hole near the front
      ],
    };
    const parcel = parcelOf(geometry);
    const before = JSON.stringify(parcel);
    const r = siteFromGeoParcel(parcel, model, baseSite);
    expect(JSON.stringify(parcel)).toBe(before);
    expect(r.site.parcel?.part).toBe(1);
    expect(r.site.lot.otherParts?.length).toBe(1);
    expect(r.site.lot.holes?.length).toBe(1);
    expect(r.houseFits).toBe(true);
    expect(houseFitsLot(model, r.site.housePlacement!, r.site.lot)).toBe(true);
    expect(validateSiteModel(r.site, model)).toEqual([]);
    expect(r.warnings.join(" ")).toMatch(/cannot be placed over or touching them/);
    expect(r.warnings.join(" ")).toMatch(/Only the largest is used as the buildable lot/);
    // Deterministic: same input → same site.
    expect(JSON.stringify(siteFromGeoParcel(parcel, model, baseSite).site)).toBe(JSON.stringify(r.site));
  });
});

describe("bounded work on untrusted GeoJSON", () => {
  it("refuses a ring with too many positions before the O(n²) self-intersection check", async () => {
    const { MAX_RING_POSITIONS } = await import("../gis/geojson");
    const n = MAX_RING_POSITIONS + 500;
    const ring: [number, number][] = [];
    for (let i = 0; i < n; i++) {
      const a = (2 * Math.PI * i) / n;
      ring.push([-58.15 + 0.0005 * Math.cos(a), 6.8 + 0.0005 * Math.sin(a)]);
    }
    ring.push(ring[0]);
    const t0 = Date.now();
    const r = parseGeoJSON({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [ring] } });
    expect(Date.now() - t0).toBeLessThan(2000);
    expect(r.features.length).toBe(0);
    expect(JSON.stringify(r.rejected)).toMatch(/at most 1000 are supported/);
  });
});
