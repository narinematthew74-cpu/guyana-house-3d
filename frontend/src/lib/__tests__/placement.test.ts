import { describe, expect, it } from "vitest";
import * as THREE from "three";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { buildBlockers, buildWallPieces, exteriorBounds } from "../geometry";
import {
  IDENTITY_PLACEMENT,
  blockersToSite,
  defaultPlacement,
  footprintCenter,
  footprintInSite,
  houseFitsLot,
  houseToSite,
  lotClearances,
  placementRotationY,
  rotatePlacementAboutCenter,
  siteToHouse,
  translatePlacement,
} from "../placement";
import { DEMO_001, DemoParcelProvider, parcelBadge, parcelBoundaryGeo, validateParcelInfo } from "../parcels";
import { siteFromParcel } from "../siteSetup";
import { type SiteModel, polygonArea, validateProjectModel, validateSiteModel } from "../projectModel";
import { DEFAULT_YARD_OPTIONS, applyYardOptions, bbox } from "../yardPresets";
import { geoToSite } from "../geo";
import { FlatTerrainProvider, flatTerrain, heightAt, isFlat, terrainProviderFor } from "../terrain";
import { groundAO } from "../ao";

const model = house as unknown as HouseModel;
const base = projectFile.site as unknown as SiteModel;

describe("house placement", () => {
  it("identity leaves plan coordinates unchanged", () => {
    expect(houseToSite([3.5, -2], IDENTITY_PLACEMENT)).toEqual([3.5, -2]);
    expect(siteToHouse([3.5, -2], IDENTITY_PLACEMENT)).toEqual([3.5, -2]);
  });

  it("rotation is clockwise seen from above, like three.js rotation.y with the sign flipped", () => {
    const p = { position: [10, 5] as [number, number], rotation: 90 };
    // Plan +x (right on screen from above) turns to +z (down on screen): clockwise.
    const q = houseToSite([1, 0], p);
    expect(q[0]).toBeCloseTo(10, 12);
    expect(q[1]).toBeCloseTo(6, 12);
    // Agrees with a three.js group using placementRotationY.
    const g = new THREE.Object3D();
    g.position.set(10, 0, 5);
    g.rotation.y = placementRotationY(p);
    g.updateMatrixWorld();
    const v = new THREE.Vector3(2.5, 0, -1.25).applyMatrix4(g.matrixWorld);
    const r = houseToSite([2.5, -1.25], p);
    expect(v.x).toBeCloseTo(r[0], 9);
    expect(v.z).toBeCloseTo(r[1], 9);
  });

  it("siteToHouse inverts houseToSite", () => {
    const p = { position: [4.2, 7.1] as [number, number], rotation: 33 };
    const back = siteToHouse(houseToSite([1.5, -3], p), p);
    expect(back[0]).toBeCloseTo(1.5, 9);
    expect(back[1]).toBeCloseTo(-3, 9);
  });

  it("rotating about the centre keeps the footprint centre in place", () => {
    const p0 = { position: [2, 3] as [number, number], rotation: 0 };
    const p1 = rotatePlacementAboutCenter(model, p0, 90);
    const c = footprintCenter(model);
    const a = houseToSite(c, p0);
    const b = houseToSite(c, p1);
    expect(b[0]).toBeCloseTo(a[0], 3);
    expect(b[1]).toBeCloseTo(a[1], 3);
    expect(p1.rotation).toBe(90);
    expect(rotatePlacementAboutCenter(model, p1, -135).rotation).toBe(315);
  });

  it("moves wall blockers with the house", () => {
    const blockers = buildBlockers(buildWallPieces(model));
    const p = { position: [5, 6] as [number, number], rotation: 90 };
    const moved = blockersToSite(blockers, p);
    expect(moved[0].center).toEqual(houseToSite(blockers[0].center, p));
    expect(Math.hypot(...moved[0].dir)).toBeCloseTo(1, 9);
    expect(blockersToSite(blockers, IDENTITY_PLACEMENT)).toBe(blockers);
  });
});

describe("DEMO-001 parcel", () => {
  it("is clearly a demo parcel", async () => {
    const provider = new DemoParcelProvider();
    expect(provider.demo).toBe(true);
    const parcels = await provider.list();
    expect(parcels.every((p) => p.status === "demo")).toBe(true);
    expect(parcelBadge(DEMO_001.status)).toBe("DEMO LOCATION");
    expect(await provider.get("DEMO-001")).toBe(DEMO_001);
    expect(await provider.get("nope")).toBeNull();
  });

  it("is a 50 × 100 ft lot", () => {
    expect(DEMO_001.frontage).toBeCloseTo(15.24, 9);
    expect(DEMO_001.depth).toBeCloseTo(30.48, 9);
    expect(Math.abs(polygonArea(DEMO_001.boundary))).toBeCloseTo(464.5, 1);
  });

  it("its geographic corners convert back to the same lot", () => {
    const geo = parcelBoundaryGeo(DEMO_001);
    expect(geo).toHaveLength(4);
    geo.forEach((g, i) => {
      const s = geoToSite(g, DEMO_001.location, DEMO_001.orientation);
      expect(s[0]).toBeCloseTo(DEMO_001.boundary[i][0], 6);
      expect(s[1]).toBeCloseTo(DEMO_001.boundary[i][1], 6);
    });
  });

  it("cannot be passed off as official without source metadata", () => {
    expect(validateParcelInfo(DEMO_001)).toEqual([]);
    expect(validateParcelInfo({ ...DEMO_001, status: "official" }).length).toBe(1);
  });
});

describe("house on the demo parcel", () => {
  const site = siteFromParcel(DEMO_001, model, base);
  const placement = site.housePlacement!;

  it("gives a valid project with location, orientation, terrain and parcel info", () => {
    expect(validateProjectModel({ schemaVersion: 1, id: "p", name: "p", site, house: model })).toEqual([]);
    expect(site.location?.origin).toEqual(DEMO_001.location.origin);
    expect(site.orientation?.frontBearing).toBe(14.5);
    expect(site.parcel?.status).toBe("demo");
    expect(site.terrain?.provider).toBe("flat");
    // The source parcel isn't mutated through the site.
    site.lot.polygon[0][0] = 0;
    expect(DEMO_001.boundary[0]).toEqual([0, 0]);
  });

  it("centres the house across the lot, 6 m back from the front line", () => {
    const fp = footprintInSite(model, placement);
    const xs = fp.map((p) => p[0]);
    const zs = fp.map((p) => p[1]);
    expect((Math.min(...xs) + Math.max(...xs)) / 2).toBeCloseTo(15.24 / 2, 6);
    expect(Math.min(...zs)).toBeCloseTo(6, 6);
    expect(houseFitsLot(model, placement, site.lot.polygon)).toBe(true);
  });

  it("measures the distance to every lot line", () => {
    const c = lotClearances(model, placement, site.lot.polygon);
    const w = exteriorBounds(model).maxX - exteriorBounds(model).minX;
    expect(c.find((e) => e.label === "front")?.distance).toBeCloseTo(6, 3);
    expect(c.map((e) => e.label)).toEqual(["front", "left", "back", "right"]);
    const sides = c.filter((e) => e.label === "left" || e.label === "right").map((e) => e.distance);
    expect(sides).toHaveLength(2);
    expect(sides[0]).toBeCloseTo((15.24 - w) / 2, 3);
    expect(sides[1]).toBeCloseTo((15.24 - w) / 2, 3);
  });

  it("flags a house moved over the lot line", () => {
    const off = translatePlacement(placement, 3, 0);
    expect(houseFitsLot(model, off, site.lot.polygon)).toBe(false);
    expect(Math.min(...lotClearances(model, off, site.lot.polygon).map((e) => e.distance))).toBeLessThan(0);
    expect(validateSiteModel({ ...site, housePlacement: off }, model)).toContain("House footprint extends outside the lot");
  });

  it("the yard uses the parcel's lot, and the front path follows the house", () => {
    const yard = applyYardOptions(site, model, { ...DEFAULT_YARD_OPTIONS, lot: "50x100ft" });
    expect(yard.lot.polygon).toEqual(site.lot.polygon);
    expect(validateSiteModel({ ...yard, walkways: [] }, model)).toEqual([]);
    const front = yard.walkways.find((w) => w.id === "walk-front")!;
    const box = bbox(site.lot.polygon);
    expect(front.points[front.points.length - 1][1]).toBe(box.minZ);
    // Its door end moves with the house.
    const moved = applyYardOptions({ ...site, housePlacement: translatePlacement(placement, 1, 2) }, model, DEFAULT_YARD_OPTIONS);
    const door0 = front.points[0];
    const door1 = moved.walkways.find((w) => w.id === "walk-front")!.points[0];
    expect(door1[0] - door0[0]).toBeCloseTo(1, 6);
    expect(door1[1] - door0[1]).toBeCloseTo(2, 6);
    // The front fence runs along the parcel's front line.
    expect(yard.fences?.[0].points).toEqual([
      [box.minX, box.minZ],
      [box.maxX, box.minZ],
    ]);
  });

  it("the sample project is unchanged: identity placement, same yard as before", () => {
    const yard = applyYardOptions(base, model, DEFAULT_YARD_OPTIONS);
    expect(yard.walkways.map((w) => w.points)).toEqual([
      [[3.5, 0], [3.5, -8.1]],
      [[5, 8], [5, 11.5]],
    ]);
    expect(defaultPlacement(model, base.lot.polygon).rotation).toBe(0);
  });

  it("ground AO follows the placed house", () => {
    const area = { minX: 0, minZ: 0, maxX: 15.24, maxZ: 30.48 };
    const ao = groundAO(model, area, 4, placement);
    const sample = ([x, z]: [number, number]) => {
      const i = Math.floor(((x - area.minX) / (area.maxX - area.minX)) * ao.width);
      const j = Math.floor(((z - area.minZ) / (area.maxZ - area.minZ)) * ao.height);
      return ao.data[(j * ao.width + i) * 4];
    };
    const fp = footprintInSite(model, placement);
    // Darker right at the house wall than out in the back yard.
    expect(sample([fp[0][0] + 1, fp[0][1] - 0.05])).toBeLessThan(sample([7.6, 29]));
  });
});

describe("terrain", () => {
  it("the flat provider is a labelled placeholder at ground level", async () => {
    const site = { ...base, terrain: { provider: "flat" as const } };
    const bounds = { minX: -10, minZ: -10, maxX: 10, maxZ: 10 };
    const t = await new FlatTerrainProvider().getTerrain({ site, bounds });
    expect(t.placeholder).toBe(true);
    expect(isFlat(t)).toBe(true);
    expect(heightAt(t, [3, 4])).toBeCloseTo(base.groundLevel, 6);
    expect(heightAt(t, [300, -400])).toBeCloseTo(base.groundLevel, 6);
    expect(flatTerrain({ site, bounds })).toEqual(t);
    expect(terrainProviderFor(undefined).id).toBe("flat");
  });

  it("interpolates a height grid bilinearly", () => {
    const t = { ...flatTerrain({ site: base, bounds: { minX: 0, minZ: 0, maxX: 2, maxZ: 2 } }), heights: new Float32Array([0, 1, 2, 3]) };
    expect(heightAt(t, [1, 1])).toBeCloseTo(1.5, 9);
    expect(heightAt(t, [2, 0])).toBeCloseTo(1, 9);
    expect(isFlat(t)).toBe(false);
  });
});
