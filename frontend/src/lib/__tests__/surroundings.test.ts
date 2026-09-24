import { describe, expect, it } from "vitest";
import { DEMO_001 } from "../parcels";
import { siteToGeo } from "../geo";
import type { Vec2 } from "../houseModel";
import {
  ESTIMATED_BUILDING_HEIGHT,
  type OverpassWay,
  buildingHeight,
  heightSummary,
  parseHeight,
  polygonsOverlap,
  surroundingsFromOverpass,
  surroundingsOutOfDate,
  validateSurroundings,
} from "../surroundings";

// A synthetic Overpass response (made-up ids and shapes, placed with the
// site's own conversion so the expected site coordinates are known).
const site = { location: DEMO_001.location, orientation: DEMO_001.orientation, lot: DEMO_001.boundary };
const ring = (pts: Vec2[]) => [...pts, pts[0]].map((p) => siteToGeo(p, site.location, site.orientation));
const elements: OverpassWay[] = [
  { type: "way", id: 1, tags: { building: "house" }, geometry: ring([[20, 5], [30, 5], [30, 15], [20, 15]]) },
  { type: "way", id: 2, tags: { building: "yes", "building:levels": "3" }, geometry: ring([[-20, 5], [-10, 5], [-10, 15], [-20, 15]]) },
  { type: "way", id: 3, tags: { building: "yes", height: "12.5 m" }, geometry: ring([[20, 40], [30, 40], [30, 50], [20, 50]]) },
  // Overlaps the lot → hidden.
  { type: "way", id: 4, tags: { building: "yes" }, geometry: ring([[5, 10], [9, 10], [9, 14], [5, 14]]) },
  // Not closed → ignored.
  { type: "way", id: 5, tags: { building: "yes" }, geometry: [[0, 0], [1, 0], [1, 1]].map((p) => siteToGeo(p as Vec2, site.location, site.orientation)) },
  { type: "way", id: 6, tags: { highway: "residential", name: "Test Street" }, geometry: [[-50, -8], [60, -8]].map((p) => siteToGeo(p as Vec2, site.location, site.orientation)) },
  { type: "way", id: 7, tags: { highway: "footway" }, geometry: [[-5, -3], [-5, 40]].map((p) => siteToGeo(p as Vec2, site.location, site.orientation)) },
  // Unsupported highway class (e.g. a bus stop line) → ignored.
  { type: "way", id: 8, tags: { highway: "platform" }, geometry: [[0, -20], [5, -20]].map((p) => siteToGeo(p as Vec2, site.location, site.orientation)) },
  { type: "node", id: 9 },
];

describe("OpenStreetMap surroundings", () => {
  const s = surroundingsFromOverpass(elements, site, 150, "2026-09-24T12:00:00.000Z");

  it("converts buildings to site-frame footprints (never raw lat/lon)", () => {
    expect(s.buildings.map((b) => b.id)).toEqual(["way/1", "way/2", "way/3"]);
    const b = s.buildings[0].footprint;
    expect(b.length).toBe(4);
    expect(b[0][0]).toBeCloseTo(20, 2);
    expect(b[0][1]).toBeCloseTo(5, 2);
    expect(b[2][0]).toBeCloseTo(30, 2);
    expect(b[2][1]).toBeCloseTo(15, 2);
  });

  it("uses OSM height tags, then levels, else an explicit estimate", () => {
    expect(s.buildings.map((b) => [b.height, b.heightSource])).toEqual([
      [ESTIMATED_BUILDING_HEIGHT, "estimate"],
      [9, "levels-tag"],
      [12.5, "height-tag"],
    ]);
    expect(heightSummary(s)).toEqual({ "height-tag": 1, "levels-tag": 1, estimate: 1 });
    expect(parseHeight("7")).toBe(7);
    expect(parseHeight("7m")).toBe(7);
    expect(parseHeight("tall")).toBeNull();
    expect(parseHeight("25'")).toBeNull();
    expect(buildingHeight({ "building:levels": "-1" }).heightSource).toBe("estimate");
  });

  it("hides mapped buildings that overlap the lot, and counts them", () => {
    expect(s.hiddenInLot).toBe(1);
  });

  it("keeps roads with typical widths and names", () => {
    expect(s.roads.map((r) => [r.id, r.kind, r.width, r.name ?? null])).toEqual([
      ["way/6", "residential", 6, "Test Street"],
      ["way/7", "footway", 1.5, null],
    ]);
    expect(s.roads[0].points[0][1]).toBeCloseTo(-8, 2);
  });

  it("records source, licence, attribution and the basis it was converted for", () => {
    expect(s.source).toBe("openstreetmap");
    expect(s.licence).toBe("ODbL-1.0");
    expect(s.attribution).toContain("OpenStreetMap contributors");
    expect(s.radius).toBe(150);
    expect(surroundingsOutOfDate(s, site.location, site.orientation)).toBe(false);
    expect(surroundingsOutOfDate(s, site.location, { ...site.orientation, frontBearing: 90 })).toBe(true);
    expect(surroundingsOutOfDate(s, null, null)).toBe(true);
    expect(validateSurroundings(s)).toEqual([]);
    expect(validateSurroundings({ ...s, buildings: [{ footprint: [[0, 0]], height: 0 }] }).length).toBe(2);
  });

  it("detects polygon overlap", () => {
    const sq: Vec2[] = [[0, 0], [10, 0], [10, 10], [0, 10]];
    expect(polygonsOverlap(sq, [[5, 5], [6, 5], [6, 6], [5, 6]])).toBe(true);
    expect(polygonsOverlap(sq, [[-5, 4], [15, 4], [15, 6], [-5, 6]])).toBe(true); // crossing, no vertex inside
    expect(polygonsOverlap(sq, [[20, 20], [21, 20], [21, 21]])).toBe(false);
  });
});
