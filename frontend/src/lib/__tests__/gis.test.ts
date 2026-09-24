import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import testParcelsFile from "../../data/test-parcels.geo.json";
import type { HouseModel } from "../houseModel";
import type { ProjectModel, SiteModel } from "../projectModel";
import { validateProjectModel, validateSiteModel } from "../projectModel";
import { GeoJSONError, parseGeoJSON, parseGeoJSONText, selfIntersects, validateGeometry } from "../gis/geojson";
import { measureParcel, normalizeParcelFeature, statusBadge, suppliedLabel } from "../gis/parcel";
import {
  OfficialParcelProvider,
  STATUS_PRIORITY,
  demoParcel,
  demoParcelProvider,
  parcelsFromGeoJSON,
  sortByPriority,
  testParcelProvider,
  userFileProvider,
} from "../gis/providers";
import { findPlacement, siteFromGeoParcel } from "../siteSetup";
import { geoToSite, metersPerDegree, northInSite, siteToGeo } from "../geo";
import { houseFitsLot, lotClearances } from "../placement";
import { DEFAULT_YARD_OPTIONS, applyYardOptions, frontLine } from "../yardPresets";
import { LocalProjectRepository, MemoryStore } from "../projectRepository";
import { createNewProject } from "../projectFactory";
import { DEMO_001 } from "../parcels";

const model = house as unknown as HouseModel;
const baseSite = projectFile.site as unknown as SiteModel;
const template: ProjectModel = { schemaVersion: 1, id: "t", name: "t", site: baseSite, house: model };

/** A square of `side` metres at (lat, lon), as a GeoJSON ring. */
function squareRing(lat: number, lon: number, side: number): [number, number][] {
  const m = metersPerDegree(lat);
  const dLat = side / m.lat;
  const dLon = side / m.lon;
  return [
    [lon, lat],
    [lon + dLon, lat],
    [lon + dLon, lat + dLat],
    [lon, lat + dLat],
    [lon, lat],
  ];
}
const feature = (geometry: unknown, properties: Record<string, unknown> = {}) => ({ type: "Feature", properties, geometry });

describe("GeoJSON parsing and validation", () => {
  it("accepts Point, Polygon and MultiPolygon (FeatureCollection, Feature or bare geometry)", () => {
    const poly = { type: "Polygon", coordinates: [squareRing(6.8, -58.15, 20)] };
    const multi = { type: "MultiPolygon", coordinates: [[squareRing(6.8, -58.15, 20)], [squareRing(6.801, -58.15, 5)]] };
    const r = parseGeoJSON({ type: "FeatureCollection", features: [feature({ type: "Point", coordinates: [-58.15, 6.8] }), feature(poly), feature(multi)] });
    expect(r.features.map((f) => f.geometry.type)).toEqual(["Point", "Polygon", "MultiPolygon"]);
    expect(r.rejected).toEqual([]);
    expect(parseGeoJSON(poly).features.length).toBe(1);
    expect(parseGeoJSON(feature(poly)).features.length).toBe(1);
  });

  it("drops altitudes and never keeps invalid features", () => {
    const ring = squareRing(6.8, -58.15, 20).map((p) => [...p, 3]);
    const r = parseGeoJSON(feature({ type: "Polygon", coordinates: [ring] }));
    expect((r.features[0].geometry.coordinates as number[][][])[0][0].length).toBe(2);
  });

  it("rejects invalid geometries with reasons", () => {
    const open = squareRing(6.8, -58.15, 20).slice(0, -1);
    const bowtie: [number, number][] = [[-58.15, 6.8], [-58.149, 6.801], [-58.149, 6.8], [-58.15, 6.801], [-58.15, 6.8]];
    expect(validateGeometry({ type: "Polygon", coordinates: [open] })[0]).toMatch(/not closed/);
    expect(validateGeometry({ type: "Polygon", coordinates: [bowtie] })[0]).toMatch(/crosses itself/);
    expect(validateGeometry({ type: "Polygon", coordinates: [[[-58.15, 6.8], [-58.14, 6.8], [-58.15, 6.8]]] })[0]).toMatch(/at least 4/);
    expect(validateGeometry({ type: "Polygon", coordinates: [[[-58.15, 6.8], [-58.14, 6.8], [-58.13, 6.8], [-58.15, 6.8]]] })[0]).toMatch(/no area/);
    expect(validateGeometry({ type: "LineString", coordinates: [] })[0]).toMatch(/unsupported geometry type/);
    expect(validateGeometry({ type: "Point", coordinates: ["a", 1] })[0]).toMatch(/finite numbers/);
    // UTM metres instead of degrees.
    expect(validateGeometry({ type: "Point", coordinates: [372000, 752000] })[0]).toMatch(/projected/);
    // [lat, lon] order for a Guyana point.
    expect(validateGeometry({ type: "Point", coordinates: [6.8, -58.15] })[0]).toMatch(/latitude, longitude/);
    // A hole outside its polygon.
    const hole = squareRing(6.81, -58.15, 2);
    expect(validateGeometry({ type: "Polygon", coordinates: [squareRing(6.8, -58.15, 20), hole] })[0]).toMatch(/not inside/);
    expect(selfIntersects(bowtie.slice(0, -1))).toBe(true);
  });

  it("refuses a non-WGS84 CRS member and non-JSON / non-GeoJSON input", () => {
    const utm = { type: "FeatureCollection", crs: { type: "name", properties: { name: "urn:ogc:def:crs:EPSG::32621" } }, features: [] };
    expect(() => parseGeoJSON(utm)).toThrow();
    const wgs = { ...utm, crs: { type: "name", properties: { name: "urn:ogc:def:crs:OGC:1.3:CRS84" } } };
    expect(parseGeoJSON(wgs).features).toEqual([]);
    expect(() => parseGeoJSONText("not json")).toThrow();
    expect(() => parseGeoJSON({ type: "Topology" })).toThrow();
    expect(() => parseGeoJSONText("x".repeat(11 * 1024 * 1024))).toThrow();
    let err: unknown = null;
    try {
      parseGeoJSON(utm);
    } catch (e) {
      err = e;
    }
    expect(err instanceof GeoJSONError && /re-project/i.test(err.message)).toBe(true);
  });

  it("reports rejected features individually and keeps the valid ones", () => {
    const r = parseGeoJSON({ type: "FeatureCollection", features: [feature({ type: "Polygon", coordinates: [squareRing(6.8, -58.15, 20)] }), feature({ type: "Polygon", coordinates: [[]] }), { type: "Nope" }] });
    expect(r.features.length).toBe(1);
    expect(r.rejected.map((x) => x.index)).toEqual([1, 2]);
  });
});

describe("parcel normalisation and measurements", () => {
  it("calculates area, perimeter, centroid and approximate dimensions for a known rectangle", () => {
    const m = metersPerDegree(6.8);
    const w = 15.24 / m.lon;
    const d = 30.48 / m.lat;
    const ring: [number, number][] = [[-58.15, 6.8], [-58.15 + w, 6.8], [-58.15 + w, 6.8 + d], [-58.15, 6.8 + d], [-58.15, 6.8]];
    const r = measureParcel({ type: "Polygon", coordinates: [ring] });
    expect(r.areaM2).toBeCloseTo(464.5, 0);
    expect(r.perimeterM).toBeCloseTo(91.44, 1);
    expect(r.approxWidthM).toBeCloseTo(15.24, 1);
    expect(r.approxDepthM).toBeCloseTo(30.48, 1);
    expect(r.centroid.lat).toBeCloseTo(6.8 + d / 2, 7);
    expect(r.centroid.lon).toBeCloseTo(-58.15 + w / 2, 7);
    expect(r.parts).toBe(1);
  });

  it("subtracts holes and sums MultiPolygon parts", () => {
    const outer = squareRing(6.8, -58.15, 20);
    const holeRing = squareRing(6.80005, -58.14995, 4);
    const withHole = measureParcel({ type: "Polygon", coordinates: [outer, holeRing] });
    expect(withHole.areaM2).toBeCloseTo(400 - 16, 0);
    expect(withHole.holes).toBe(1);
    const multi = measureParcel({ type: "MultiPolygon", coordinates: [[outer], [squareRing(6.801, -58.15, 10)]] });
    expect(multi.areaM2).toBeCloseTo(500, 0);
    expect(multi.parts).toBe(2);
  });

  it("normalises a feature: calculated vs supplied values, provenance, and never official unless the source is", () => {
    const f = parseGeoJSON(feature({ type: "Polygon", coordinates: [squareRing(6.8, -58.15, 20)] }, { parcel_id: "A-7", name: "Lot 7", area_m2: 401, frontage_m: 20, owner: "x" })).features[0];
    const provenance = { provider: "p", dataset: "d", retrievedAt: null, version: null, licence: null, attribution: null, authoritative: true };
    const user = normalizeParcelFeature(f, { status: "user", idPrefix: "USER-", provenance });
    expect(user.id).toBe("USER-A-7");
    expect(user.label).toBe("Lot 7");
    expect(user.provenance.sourceId).toBe("A-7");
    expect(user.provenance.authoritative).toBe(false); // a user file can't claim authority
    expect(user.supplied).toEqual({ areaM2: 401, frontageM: 20 });
    expect(user.calculated.areaM2).toBeCloseTo(400, 0);
    expect(user.metadata.owner).toBe("x");
    const official = normalizeParcelFeature(f, { status: "official", idPrefix: "OFF-", provenance });
    expect(official.provenance.authoritative).toBe(true);
    expect(statusBadge("user")).toBe("USER FILE (UNVERIFIED)");
    expect(statusBadge("test")).toBe("TEST DATA");
    expect(suppliedLabel("official")).toBe("Official");
    expect(suppliedLabel("user")).toBe("From file (unverified)");
    // A point is not a parcel.
    const point = parseGeoJSON(feature({ type: "Point", coordinates: [-58.15, 6.8] })).features[0];
    expect(() => normalizeParcelFeature(point, { status: "test", idPrefix: "", provenance })).toThrow();
  });
});

describe("parcel providers", () => {
  it("the bundled TEST parcels load, are test status and non-authoritative", async () => {
    const p = testParcelProvider();
    expect(p.info.authoritative).toBe(false);
    const all = p.all();
    expect(all.map((x) => x.id)).toEqual(["TEST-GJ-001", "TEST-GJ-002"]);
    expect(all.every((x) => x.status === "test" && !x.provenance.authoritative)).toBe(true);
    expect(all[1].geometry.type).toBe("MultiPolygon");
    expect(all[1].supplied.areaM2).toBe(528);
    expect(all[1].calculated.areaM2).toBeCloseTo(16 * 30 + 6 * 8, 0);
  });

  it("filters by bounding box", async () => {
    const p = testParcelProvider();
    const c = p.all()[0].calculated.centroid;
    expect((await p.listInBounds({ south: c.lat - 0.0002, north: c.lat + 0.0002, west: c.lon - 0.0002, east: c.lon + 0.0002 })).map((x) => x.id)).toContain("TEST-GJ-001");
    expect(await p.listInBounds({ south: 5, north: 5.1, west: -59, east: -58.9 })).toEqual([]);
    expect(await p.get("TEST-GJ-002")).toBeTruthy();
    expect(await p.get("nope")).toBeNull();
  });

  it("DEMO-001 converts to a geographic parcel with its known size", () => {
    const d = demoParcel();
    expect(d.status).toBe("demo");
    expect(d.calculated.areaM2).toBeCloseTo(464.5, 0);
    expect(d.calculated.approxWidthM).toBeCloseTo(15.24, 1);
    expect(d.supplied.frontageM).toBeCloseTo(15.24, 6);
    expect(demoParcelProvider().info.status).toBe("demo");
  });

  it("a user file is always 'user' status, never official, and invalid files are refused", () => {
    const text = JSON.stringify({ type: "FeatureCollection", features: [feature({ type: "Polygon", coordinates: [squareRing(6.8, -58.15, 25)] }, { parcel_id: "GLSC-123", status: "official" })] });
    const { provider } = userFileProvider(text, "my-lot.geojson", "2026-09-24T00:00:00Z");
    const p = provider.all()[0];
    expect(p.status).toBe("user");
    expect(p.provenance.authoritative).toBe(false);
    expect(p.provenance.dataset).toBe("my-lot.geojson");
    expect(() => userFileProvider("{}", "x")).toThrow();
    expect(() => userFileProvider(JSON.stringify(feature({ type: "Point", coordinates: [-58.15, 6.8] })), "x")).toThrow();
  });

  it("the official provider reports 'not connected' from the server and returns only official parcels", async () => {
    const fake = (body: unknown) => (async () => ({ ok: true, json: async () => body })) as unknown as typeof fetch;
    const off = new OfficialParcelProvider(fake({ available: false, reason: "No official Guyana parcel source is connected." }));
    expect(await off.availability()).toEqual({ available: false, reason: "No official Guyana parcel source is connected." });
    const mixed = new OfficialParcelProvider(fake({ parcels: [{ id: "a", status: "official" }, { id: "b", status: "test" }] }));
    expect((await mixed.listInBounds({ south: 6, north: 7, west: -59, east: -58 })).map((p) => p.id)).toEqual(["a"]);
    const broken = new OfficialParcelProvider((async () => {
      throw new Error("offline");
    }) as unknown as typeof fetch);
    expect((await broken.availability()).available).toBe(false);
  });

  it("orders sources official → user → test → demo", () => {
    expect(sortByPriority([{ status: "demo" as const }, { status: "official" as const }, { status: "test" as const }, { status: "user" as const }]).map((x) => x.status)).toEqual(["official", "user", "test", "demo"]);
    expect(STATUS_PRIORITY.official).toBe(0);
  });

  it("parcelsFromGeoJSON keeps provenance on every parcel", () => {
    const { parcels } = parcelsFromGeoJSON(testParcelsFile, { status: "test", idPrefix: "", provider: "t", dataset: "d", licence: "L", attribution: null, retrievedAt: "2026-01-01" });
    expect(parcels.every((p) => p.provenance.dataset === "d" && p.provenance.licence === "L")).toBe(true);
  });
});

describe("irregular parcel → site", () => {
  const [irregular, multi] = testParcelProvider().all();

  it("puts the front edge on z = 0 running +x, lot behind it (+z), origin at its midpoint", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite);
    const lot = r.site.lot.polygon;
    expect(lot.length).toBe(5);
    expect(lot[0][1]).toBeCloseTo(0, 3);
    expect(lot[1][1]).toBeCloseTo(0, 3);
    expect(lot[1][0] > lot[0][0]).toBe(true);
    expect((lot[0][0] + lot[1][0]) / 2).toBeCloseTo(0, 3);
    expect(lot.slice(2).every((p) => p[1] > 0)).toBe(true);
    expect(r.site.orientation?.source).toBe("assumed");
    expect(r.site.parcel?.status).toBe("test");
    expect(r.site.parcel?.calculated?.areaM2).toBeCloseTo(irregular.calculated.areaM2, 6);
  });

  it("converts the boundary exactly: every site vertex maps back to the source coordinates", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite);
    const src = (irregular.geometry.coordinates as [number, number][][])[0].slice(0, -1);
    for (const p of r.site.lot.polygon) {
      const g = siteToGeo(p, r.site.location!, r.site.orientation!);
      const nearest = Math.min(...src.map((q) => Math.hypot((q[0] - g.lon) * 110600, (q[1] - g.lat) * 110600)));
      expect(nearest).toBeLessThan(0.01); // < 1 cm
    }
  });

  it("the default front edge matches the street the test lot was drawn on (bearing ≈ 14.5°, facing NNE)", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite);
    expect(r.site.orientation!.frontBearing).toBeCloseTo(14.5, 0);
    expect(northInSite(r.site.orientation!.frontBearing)[1]).toBeLessThan(0); // north is towards the front (−z)
  });

  it("lets the user choose another frontage edge", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite, { frontEdge: 1, confirmed: true });
    expect(r.site.orientation?.source).toBe("user");
    expect(r.site.parcel?.frontEdge).toBe(1);
    expect(r.site.lot.polygon[0][1]).toBeCloseTo(0, 3);
    expect(r.edges.length).toBe(5);
  });

  it("places the house inside the irregular lot and the project is valid", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite);
    expect(r.houseFits).toBe(true);
    expect(houseFitsLot(model, r.site.housePlacement!, r.site.lot.polygon)).toBe(true);
    expect(validateSiteModel(r.site, model)).toEqual([]);
    expect(Math.min(...lotClearances(model, r.site.housePlacement!, r.site.lot.polygon).map((c) => c.distance))).toBeGreaterThan(0);
  });

  it("uses the largest part of a MultiPolygon and keeps the other part as an outline", () => {
    const r = siteFromGeoParcel(multi, model, baseSite);
    expect(r.site.lot.polygon.length).toBe(4);
    expect(r.site.lot.otherParts?.length).toBe(1);
    expect(r.warnings.join(" ")).toMatch(/2 separate parts/);
    expect(r.site.parcel?.part).toBe(0);
  });

  it("reports when the house does not fit", () => {
    const tiny = normalizeParcelFeature(parseGeoJSON(feature({ type: "Polygon", coordinates: [squareRing(6.8, -58.15, 8)] })).features[0], {
      status: "test",
      idPrefix: "",
      provenance: { provider: "t", dataset: "t", retrievedAt: null, version: null, licence: null, attribution: null, authoritative: false },
    });
    const r = siteFromGeoParcel(tiny, model, baseSite);
    expect(r.houseFits).toBe(false);
    expect(r.site.housePlacement).toBeUndefined();
    expect(findPlacement(model, r.site.lot.polygon)).toBeNull();
  });

  it("yard: fences follow the irregular boundary; front fence along the frontage", () => {
    const r = siteFromGeoParcel(irregular, model, baseSite);
    const yard = applyYardOptions(r.site, model, DEFAULT_YARD_OPTIONS);
    const lot = r.site.lot.polygon;
    const front = yard.fences!.find((f) => f.id === "fence-front")!;
    const boundary = yard.fences!.find((f) => f.id === "fence-boundary")!;
    expect(front.points).toEqual([lot[0], lot[1]]);
    expect(boundary.points.length).toBe(lot.length);
    expect(boundary.points[0]).toEqual(lot[1]);
    expect(boundary.points[boundary.points.length - 1]).toEqual(lot[0]);
    expect(validateSiteModel({ ...yard, walkways: [] }, model)).toEqual([]);
    // The drain runs along the frontage, outside the lot.
    expect(yard.drain!.line[0][1]).toBeLessThan(0);
  });

  it("frontLine is unchanged for the old rectangular lots", () => {
    const f = frontLine([[-5.1, -8.1], [17.1, -8.1], [17.1, 14.1], [-5.1, 14.1]]);
    expect(f.front).toEqual([[-5.1, -8.1], [17.1, -8.1]]);
    expect(f.boundary).toEqual([[17.1, -8.1], [17.1, 14.1], [-5.1, 14.1], [-5.1, -8.1]]);
    const reversed = frontLine([[-5.1, 14.1], [17.1, 14.1], [17.1, -8.1], [-5.1, -8.1]]);
    expect(reversed.front).toEqual([[-5.1, -8.1], [17.1, -8.1]]);
  });

  it("geo ↔ local round trip for a known Georgetown point", () => {
    const loc = { crs: "EPSG:4326" as const, origin: { lat: 6.8045, lon: -58.1553 }, elevation: null };
    const o = { frontBearing: 0, source: "assumed" as const };
    // 100 m north of the origin is z = −100 when the front faces north.
    const p = geoToSite({ lat: 6.8045 + 100 / metersPerDegree(6.8045).lat, lon: -58.1553 }, loc, o);
    expect(p[0]).toBeCloseTo(0, 6);
    expect(p[1]).toBeCloseTo(-100, 6);
    // 50 ft = 15.24 m.
    expect(50 * 0.3048).toBeCloseTo(15.24, 9);
  });
});

describe("integration: parcel → project → storage", () => {
  it("an irregular test parcel project saves and reloads identically (v2 format)", async () => {
    const [irregular] = testParcelProvider().all();
    const p0 = createNewProject(template, "Irregular", "p-irr");
    const r = siteFromGeoParcel(irregular, p0.house, p0.site);
    const p: ProjectModel = { ...p0, site: r.site };
    expect(validateProjectModel(p)).toEqual([]);
    const repo = new LocalProjectRepository(new MemoryStore());
    await repo.save(p);
    const loaded = await repo.load("p-irr");
    expect(loaded.project).toEqual(p);
    expect(loaded.project.site.parcel?.geometry).toEqual(irregular.geometry);
    expect(loaded.project.site.parcel?.provenance?.authoritative).toBe(false);
  });

  it("the demo lot still works exactly as before", () => {
    const d = demoParcel();
    const back = (d.geometry.coordinates as [number, number][][])[0].slice(0, -1).map((q) => geoToSite({ lon: q[0], lat: q[1] }, DEMO_001.location, DEMO_001.orientation));
    back.forEach((p, i) => {
      expect(p[0]).toBeCloseTo(DEMO_001.boundary[i][0], 6);
      expect(p[1]).toBeCloseTo(DEMO_001.boundary[i][1], 6);
    });
  });
});

