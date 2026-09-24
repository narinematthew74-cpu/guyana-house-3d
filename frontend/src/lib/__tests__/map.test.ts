import { describe, expect, it } from "vitest";
import { OSM_ATTRIBUTION, OSM_TILE_URL, mapConfig } from "../mapConfig";
import { QUICK_PLACES, normalizeQuery, parseNominatim } from "../geocode";
import { isInGuyanaBounds } from "../geo";

describe("map configuration", () => {
  it("defaults to OpenStreetMap tiles with the required attribution", () => {
    const c = mapConfig({});
    expect(c.tileUrl).toBe(OSM_TILE_URL);
    expect(c.attribution).toBe(OSM_ATTRIBUTION);
    expect(c.attribution).toContain("openstreetmap.org/copyright");
    expect(c.maxNativeZoom).toBe(19);
  });

  it("a custom provider never inherits OSM's attribution silently", () => {
    const c = mapConfig({ NEXT_PUBLIC_MAP_TILE_URL: "https://tiles.example.com/{z}/{x}/{y}.png" });
    expect(c.attribution).toContain("not configured");
    const d = mapConfig({
      NEXT_PUBLIC_MAP_TILE_URL: "https://tiles.example.com/{z}/{x}/{y}.png",
      NEXT_PUBLIC_MAP_ATTRIBUTION: "© Example",
      NEXT_PUBLIC_MAP_MAX_ZOOM: "20",
    });
    expect(d.attribution).toBe("© Example");
    expect(d.maxNativeZoom).toBe(20);
    expect(mapConfig({ NEXT_PUBLIC_MAP_MAX_ZOOM: "99" }).maxNativeZoom).toBe(19);
  });
});

describe("place search helpers", () => {
  it("only sends sensible queries", () => {
    expect(normalizeQuery("  Diamond   East Bank ")).toBe("Diamond East Bank");
    expect(normalizeQuery("a")).toBeNull();
    expect(normalizeQuery("")).toBeNull();
    expect(normalizeQuery("x".repeat(121))).toBeNull();
    expect(normalizeQuery(null)).toBeNull();
  });

  it("parses Nominatim results and drops malformed rows", () => {
    const rows = [
      { display_name: "Linden, Upper Demerara-Berbice, Guyana", lat: "6.0", lon: "-58.3", category: "place", type: "town", boundingbox: ["5.9", "6.1", "-58.4", "-58.2"] },
      { display_name: "broken", lat: "x", lon: "1" },
      { lat: "6", lon: "-58" },
    ];
    const r = parseNominatim(rows);
    expect(r).toHaveLength(1);
    expect(r[0]).toEqual({ name: "Linden, Upper Demerara-Berbice, Guyana", lat: 6, lon: -58.3, kind: "place/town", bbox: [5.9, 6.1, -58.4, -58.2] });
    expect(parseNominatim({ error: "x" })).toEqual([]);
  });

  it("quick-jump towns are all in Guyana", () => {
    for (const p of QUICK_PLACES) expect(isInGuyanaBounds(p.at)).toBe(true);
  });
});
