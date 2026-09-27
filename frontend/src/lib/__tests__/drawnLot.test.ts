/** Map & land selection: lots drawn on the map → Parcel → SiteModel → house + yard. */
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { type ProjectModel, type SiteModel, validateProjectModel } from "../projectModel";
import { type LatLon, enuToGeo, geoToEnu, siteToGeo } from "../geo";
import {
  FT,
  LOT_SIZE_PRESETS,
  bearingTo,
  compassName,
  cornersArea,
  drawnLotIssues,
  drawnParcel,
  edgeLengths,
  rectangleCorners,
  rectangleIssues,
  streetHandle,
} from "../gis/drawnLot";
import { statusBadge } from "../gis/parcel";
import { validateParcelInfo } from "../parcels";
import { projectOnParcel } from "../projectEdits";
import { DEFAULT_YARD_OPTIONS, applyYardOptions, bbox } from "../yardPresets";
import { houseFitsLot, footprintInSite } from "../placement";
import { sitePlacement } from "../projectModel";
import { pointInPolygon } from "../geometry";
import { buildYard } from "../yard";

const model = house as unknown as HouseModel;
const templateSite = projectFile.site as unknown as SiteModel;
const project: ProjectModel = { schemaVersion: 1, id: "p", name: "p", site: structuredClone(templateSite), house: model };
/** Somewhere in Georgetown (arbitrary test point). */
const GT: LatLon = { lat: 6.8045, lon: -58.1553 };
const spec = (frontBearing = 0, frontageM = 50 * FT, depthM = 100 * FT) => ({ center: GT, frontageM, depthM, frontBearing });

describe("drawing a rectangular lot", () => {
  it("has the chosen size, street edge first", () => {
    const c = rectangleCorners(spec());
    const l = edgeLengths(c);
    expect(l[0]).toBeCloseTo(15.24, 1); // frontage
    expect(l[1]).toBeCloseTo(30.48, 1); // depth
    expect(l[2]).toBeCloseTo(15.24, 1);
    expect(l[3]).toBeCloseTo(30.48, 1);
    expect(cornersArea(c)).toBeCloseTo(15.24 * 30.48, 0);
  });

  it("puts the street edge on the side it faces", () => {
    const north = rectangleCorners(spec(0));
    expect(Math.min(north[0].lat, north[1].lat)).toBeGreaterThan(Math.max(north[2].lat, north[3].lat));
    const east = rectangleCorners(spec(90));
    expect(Math.min(east[0].lon, east[1].lon)).toBeGreaterThan(Math.max(east[2].lon, east[3].lon));
    // Centred on the click.
    const mid = geoToEnu({ lat: (north[0].lat + north[2].lat) / 2, lon: (north[0].lon + north[2].lon) / 2 }, GT);
    expect(Math.hypot(mid[0], mid[1])).toBeLessThan(0.01);
  });

  it("turns with the street handle", () => {
    for (const b of [0, 37, 104.5, 270]) {
      expect(bearingTo(GT, streetHandle(spec(b)))).toBeCloseTo(b, 1);
    }
    expect(compassName(0)).toBe("N");
    expect(compassName(104.5)).toBe("ESE");
    expect(compassName(359)).toBe("N");
  });

  it("refuses silly sizes", () => {
    expect(rectangleIssues(spec(0, 50 * FT, 100 * FT))).toEqual([]);
    expect(rectangleIssues(spec(0, 1, 30)).join()).toMatch(/frontage/);
    expect(rectangleIssues(spec(0, 20, 900)).join()).toMatch(/depth/);
    expect(rectangleIssues(spec(0, Number.NaN, 30)).length).toBeGreaterThan(0);
    for (const p of LOT_SIZE_PRESETS) expect(rectangleIssues(spec(0, p.frontageM, p.depthM))).toEqual([]);
  });
});

describe("tracing a lot", () => {
  const trace = (pts: [number, number][]) => pts.map((p) => enuToGeo(p, GT));

  it("accepts a simple polygon and rejects crossings, duplicates and tiny shapes", () => {
    expect(drawnLotIssues(trace([[0, 0], [15, 0], [17, 30], [-1, 28]]))).toEqual([]);
    expect(drawnLotIssues(trace([[0, 0], [15, 30], [15, 0], [0, 30]])).join()).toMatch(/cross/);
    expect(drawnLotIssues(trace([[0, 0], [0, 0.1], [15, 0], [15, 30]])).join()).toMatch(/on top of each other/);
    expect(drawnLotIssues(trace([[0, 0], [3, 0], [3, 3]])).join()).toMatch(/too small/);
    expect(drawnLotIssues(trace([[0, 0], [1, 0]])).join()).toMatch(/at least 3/);
  });
});

describe("the drawn parcel", () => {
  const corners = rectangleCorners(spec(104.5));
  const p = drawnParcel(corners, { kind: "rectangle", now: "2026-09-27T00:00:00Z" });

  it("is labelled as drawn, never official, with nothing 'supplied'", () => {
    expect(p.status).toBe("drawn");
    expect(statusBadge(p.status)).toBe("DRAWN BY YOU (NOT SURVEYED)");
    expect(p.provenance.authoritative).toBe(false);
    expect(p.provenance.provider).toBe("user-drawn");
    expect(p.supplied).toEqual({});
    expect(p.calculated.areaM2).toBeCloseTo(464.5, 0);
    expect(p.calculated.approxWidthM).toBeCloseTo(15.24, 1);
    expect(p.calculated.approxDepthM).toBeCloseTo(30.48, 1);
    expect(p.id).toMatch(/^DRAWN-[0-9A-F]{6}$/);
    expect(drawnParcel(corners, { kind: "rectangle", now: "x" }).id).toBe(p.id); // stable
    expect(p.geometry.type).toBe("Polygon");
  });

  it("throws for a shape that isn't a lot", () => {
    expect(() => drawnParcel(corners.slice(0, 2), { kind: "traced" })).toThrow(/at least 3/);
  });
});

describe("confirming a drawn lot: house + yard on the new site", () => {
  const bearing = 104.5;
  const corners = rectangleCorners(spec(bearing));
  const parcel = drawnParcel(corners, { kind: "rectangle", now: "2026-09-27T00:00:00Z" });
  const edited: ProjectModel = { ...project, site: { ...project.site, ground: { finish: "white-sand" }, apron: { width: 0.9 } } };
  const r = projectOnParcel(edited, parcel, templateSite, { frontEdge: 0, confirmed: true });
  if (!r.ok) throw new Error(r.error);
  const site = r.project.site;

  it("gives the SiteModel the boundary, the location and the orientation", () => {
    expect(validateProjectModel(r.project)).toEqual([]);
    expect(site.parcel?.status).toBe("drawn");
    expect(validateParcelInfo(site.parcel!)).toEqual([]);
    expect(site.orientation).toEqual({ frontBearing: bearing, source: "user" });
    // Origin = middle of the street edge.
    const mid = { lat: (corners[0].lat + corners[1].lat) / 2, lon: (corners[0].lon + corners[1].lon) / 2 };
    const d = geoToEnu(site.location!.origin, mid);
    expect(Math.hypot(d[0], d[1])).toBeLessThan(0.01);
    // Lot in site metres: the street edge on z = 0 along +x, the lot behind it.
    const b = bbox(site.lot.polygon);
    expect(b.maxX - b.minX).toBeCloseTo(15.24, 1);
    expect(b.maxZ - b.minZ).toBeCloseTo(30.48, 1);
    expect(b.minZ).toBeCloseTo(0, 2);
    // Every lot corner maps back onto a drawn corner.
    for (const q of site.lot.polygon) {
      const g = siteToGeo(q, site.location!, site.orientation!);
      expect(Math.min(...corners.map((c) => Math.hypot(...geoToEnu(g, c))))).toBeLessThan(0.01);
    }
  });

  it("places the house inside the lot and keeps the yard choices", () => {
    expect(houseFitsLot(model, sitePlacement(site), site.lot)).toBe(true);
    expect(site.ground.finish).toBe("white-sand");
    expect(site.apron.width).toBe(0.9);
    // The house footprint is behind the street edge.
    for (const q of footprintInSite(model, sitePlacement(site))) expect(q[1]).toBeGreaterThan(0);
  });

  it("lays the fences, drain and driveway out on the new lot", () => {
    const yard = applyYardOptions(site, model, { ...DEFAULT_YARD_OPTIONS, yardSlab: "front-back", sidePath: "right" });
    expect(yard.lot.polygon).toEqual(site.lot.polygon); // the lot is fixed by the parcel
    expect(yard.fences!.map((f) => f.id)).toEqual(["fence-front", "fence-boundary"]);
    for (const f of yard.fences!) for (const p of f.points) expect(site.lot.polygon.some((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) < 1e-6)).toBe(true);
    expect(yard.drain!.line[0][1]).toBeLessThan(0); // street side, outside the lot
    for (const pv of yard.pavements ?? []) {
      for (const q of pv.polygon) {
        const inside = pointInPolygon(q, site.lot.polygon) || Math.abs(q[1]) < 1e-6;
        expect(inside).toBe(true);
      }
    }
    expect(validateProjectModel({ ...r.project, site: yard })).toEqual([]);
    expect(buildYard(yard).boxes.length).toBeGreaterThan(20);
  });

  it("uses the edge you picked as the street side for a traced lot", () => {
    const pts = [[0, 0], [16, 0], [16, 32], [0, 32]].map((p) => enuToGeo(p as [number, number], GT));
    const traced = drawnParcel(pts, { kind: "traced", now: "t" });
    // Edge 1 runs from (16,0) to (16,32): the street is to the east.
    const t = projectOnParcel(project, traced, templateSite, { frontEdge: 1, confirmed: true });
    if (!t.ok) throw new Error(t.error);
    expect(t.project.site.orientation?.frontBearing).toBeCloseTo(90, 1);
    expect(t.project.site.parcel?.frontEdge).toBe(1);
    const b = bbox(t.project.site.lot.polygon);
    expect(b.maxX - b.minX).toBeCloseTo(32, 1);
  });

  it("refuses a lot the house doesn't fit, leaving the project unchanged", () => {
    const small = drawnParcel(rectangleCorners(spec(0, 8, 8)), { kind: "rectangle", now: "t" });
    const s = projectOnParcel(project, small, templateSite, { frontEdge: 0, confirmed: true });
    expect(s.ok).toBe(false);
    if (!s.ok) expect(s.error).toMatch(/the lot you drew/);
  });
});
