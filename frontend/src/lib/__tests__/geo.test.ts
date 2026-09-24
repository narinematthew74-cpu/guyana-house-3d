import { describe, expect, it } from "vitest";
import * as THREE from "three";
import {
  type SiteLocation,
  compassPoint,
  enuDirectionToSite,
  enuToGeo,
  enuToSite,
  geoToEnu,
  geoToSite,
  isInGuyanaBounds,
  metersPerDegree,
  normalizeBearing,
  northInSite,
  siteToEnu,
  siteToGeo,
  validateSiteLocation,
} from "../geo";

const georgetown: SiteLocation = { crs: "EPSG:4326", origin: { lat: 6.8045, lon: -58.1553 }, elevation: null };

describe("metres per degree (WGS84)", () => {
  // Reference: the ellipsoid's radii of curvature (a = 6 378 137 m, f = 1/298.257223563).
  const a = 6378137;
  const e2 = (2 - 1 / 298.257223563) / 298.257223563;
  const reference = (lat: number) => {
    const p = (lat * Math.PI) / 180;
    const w = 1 - e2 * Math.sin(p) ** 2;
    return { lat: ((a * (1 - e2)) / w ** 1.5) * (Math.PI / 180), lon: (a / Math.sqrt(w)) * Math.cos(p) * (Math.PI / 180) };
  };

  it.each([[0], [6.8], [8.5], [45], [60]])("matches the ellipsoid to within 0.5 m per degree at %s°", (lat) => {
    const m = metersPerDegree(lat);
    const r = reference(lat);
    expect(Math.abs(m.lat - r.lat)).toBeLessThan(0.5);
    expect(Math.abs(m.lon - r.lon)).toBeLessThan(0.5);
  });

  it("matches the textbook equator values", () => {
    expect(metersPerDegree(0).lat).toBeCloseTo(110574.3, 0);
    expect(metersPerDegree(0).lon).toBeCloseTo(111319.5, 0);
  });
});

describe("geographic ↔ ENU", () => {
  it("the origin maps to 0,0", () => {
    expect(geoToEnu(georgetown.origin, georgetown.origin)).toEqual([0, 0]);
  });

  it("north and east offsets are metres in the right direction", () => {
    const m = metersPerDegree(georgetown.origin.lat);
    const [e, n] = geoToEnu({ lat: georgetown.origin.lat + 10 / m.lat, lon: georgetown.origin.lon + 20 / m.lon }, georgetown.origin);
    expect(e).toBeCloseTo(20, 9);
    expect(n).toBeCloseTo(10, 9);
  });

  it("round-trips to well under a millimetre over a house lot", () => {
    for (const p of [[15.24, 30.48], [-40, 12.5], [100, -250]] as [number, number][]) {
      const back = geoToEnu(enuToGeo(p, georgetown.origin), georgetown.origin);
      expect(back[0]).toBeCloseTo(p[0], 6);
      expect(back[1]).toBeCloseTo(p[1], 6);
    }
  });
});

describe("ENU ↔ site frame", () => {
  it("with the front facing north, −z is north and +x is east", () => {
    expect(enuToSite([0, 1], 0)).toEqual([0, -1]);
    expect(enuToSite([1, 0], 0)).toEqual([1, 0]);
  });

  it("with the front facing east, −z is east and north is −x (a map turned so east is up)", () => {
    expect(enuToSite([1, 0], 90)).toEqual([0, -1]);
    expect(northInSite(90)).toEqual([-1, 0]);
  });

  it("preserves distances and round-trips for any bearing", () => {
    for (const bearing of [0, 20, 90, 135, 200, 359.5]) {
      const p: [number, number] = [7.3, -12.1];
      const s = enuToSite(p, bearing);
      expect(Math.hypot(...s)).toBeCloseTo(Math.hypot(...p), 9);
      const back = siteToEnu(s, bearing);
      expect(back[0]).toBeCloseTo(p[0], 9);
      expect(back[1]).toBeCloseTo(p[1], 9);
    }
  });

  it("geo → site → geo round-trips", () => {
    const orientation = { frontBearing: 20, source: "demo" as const };
    const g = siteToGeo([15.24, 30.48], georgetown, orientation);
    const s = geoToSite(g, georgetown, orientation);
    expect(s[0]).toBeCloseTo(15.24, 6);
    expect(s[1]).toBeCloseTo(30.48, 6);
  });

  it("a lot 30 m deep with the front facing north runs 30 m south", () => {
    const back = siteToGeo([0, 30], georgetown, { frontBearing: 0, source: "assumed" });
    const m = metersPerDegree(georgetown.origin.lat);
    expect((georgetown.origin.lat - back.lat) * m.lat).toBeCloseTo(30, 6);
    expect(back.lon).toBeCloseTo(georgetown.origin.lon, 12);
  });
});

describe("sun direction", () => {
  it("with the front facing north it is exactly the pre-Milestone-5 sun", () => {
    // Legacy SUN_DIRECTION was (0.52, 0.72, -0.46) with north = −z.
    const [x, y, z] = enuDirectionToSite({ east: 0.52, north: 0.46, up: 0.72 }, 0);
    expect([x, y, z]).toEqual([0.52, 0.72, -0.46]);
  });

  it("turns with the site but keeps its elevation", () => {
    const d = new THREE.Vector3(...enuDirectionToSite({ east: 0.52, north: 0.46, up: 0.72 }, 90));
    expect(d.y).toBe(0.72);
    // Front faces east: north is −x, east is −z.
    expect(d.x).toBeCloseTo(-0.46, 9);
    expect(d.z).toBeCloseTo(-0.52, 9);
  });
});

describe("helpers", () => {
  it("normalises bearings and names compass points", () => {
    expect(normalizeBearing(-20)).toBe(340);
    expect(normalizeBearing(725)).toBe(5);
    expect(compassPoint(20)).toBe("NNE");
    expect(compassPoint(359)).toBe("N");
    expect(compassPoint(180)).toBe("S");
  });

  it("knows roughly where Guyana is", () => {
    expect(isInGuyanaBounds(georgetown.origin)).toBe(true);
    expect(isInGuyanaBounds({ lat: 10.65, lon: -61.5 })).toBe(false); // Port of Spain
  });

  it("validates locations", () => {
    expect(validateSiteLocation(georgetown)).toEqual([]);
    expect(validateSiteLocation({ ...georgetown, origin: { lat: 95, lon: 0 } }).length).toBe(1);
    expect(validateSiteLocation({ ...georgetown, crs: "EPSG:3857" as "EPSG:4326" }).length).toBe(1);
  });
});
