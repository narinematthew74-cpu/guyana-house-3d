/** M8 floor-plan import — dimension parsing, scale rules, openings and rooms in isolation. */
import { describe, expect, it } from "vitest";
import { looksLikeMeasurement, parseDimensionText } from "../floorplan/dimensions";
import { calibrate } from "../floorplan/scale";
import { importSvgFloorPlan } from "../floorplan/importSvg";

const m = (s: string) => {
  const r = parseDimensionText(s);
  return r ? [Math.round(r.metres * 1e6) / 1e6, r.unit] : null;
};

describe("dimension strings", () => {
  it("parses feet and inches", () => {
    expect(m(`10'-0"`)).toEqual([3.048, "ft-in"]);
    expect(m(`12'-6"`)).toEqual([3.81, "ft-in"]);
    expect(m(`12' 6"`)).toEqual([3.81, "ft-in"]);
    expect(m(`12'6"`)).toEqual([3.81, "ft-in"]);
    expect(m(`10'`)).toEqual([3.048, "ft-in"]);
    expect(m(`6"`)).toEqual([0.1524, "ft-in"]);
    expect(m(`12'-6 1/2"`)).toEqual([3.8227, "ft-in"]);
    expect(m(`1/2"`)).toEqual([0.0127, "ft-in"]);
    expect(m("3 ft 6 in")).toEqual([1.0668, "ft-in"]);
    expect(m("12′-6″")).toEqual([3.81, "ft-in"]);
  });

  it("parses metric lengths with a unit", () => {
    expect(m("3000 mm")).toEqual([3, "mm"]);
    expect(m("3000mm")).toEqual([3, "mm"]);
    expect(m("300 cm")).toEqual([3, "cm"]);
    expect(m("3.5 m")).toEqual([3.5, "m"]);
    expect(m("3.5M")).toEqual([3.5, "m"]);
  });

  it("refuses anything ambiguous or unsupported rather than guessing", () => {
    for (const s of ["3500", "3,500 mm", "3,5 m", "about 3 m", "3 m x 4 m", "", "0 mm", "12'-6", "BEDROOM", "1/0\""]) expect(parseDimensionText(s)).toBeNull();
  });

  it("tells measurements and areas from room names", () => {
    for (const s of [`12'-6"`, "3.5 m", "12 m²", "10' x 12'", "14 sq ft"]) expect(looksLikeMeasurement(s)).toBe(true);
    for (const s of ["BEDROOM", "Bed 2", "W.C.", "Kitchen / Dining"]) expect(looksLikeMeasurement(s)).toBe(false);
  });
});

describe("manual calibration", () => {
  it("is real length ÷ drawn length, and refuses nonsense", () => {
    expect(calibrate(500, 5)).toBe(0.01);
    expect(calibrate(0, 5)).toBeNull();
    expect(calibrate(500, -1)).toBeNull();
    expect(calibrate(Number.NaN, 1)).toBeNull();
  });
});

/** A 10 × 8 m box of 0.2 m stroked walls (metres), plus extra content. */
const box = (extra: string, walls = `<rect x="0.1" y="0.1" width="9.8" height="7.8"/>`) =>
  importSvgFloorPlan(`<svg data-plan-units="m"><g id="walls" fill="none" stroke="#000" stroke-width="0.2">${walls}</g>${extra}</svg>`, { now: () => "T" });

describe("openings", () => {
  it("a double door (two leaves meeting in one gap) becomes two adjacent doors", () => {
    const walls = `<polyline points="3,0.1 0.1,0.1 0.1,7.9 9.9,7.9 9.9,0.1 4.6,0.1"/>`;
    const r = box(
      `<g id="doors" fill="none" stroke="#000" stroke-width="0.02">
        <g><path d="M 3 0.1 L 3 -0.7 A 0.8 0.8 0 0 1 3.8 0.1"/></g>
        <g><path d="M 4.6 0.1 L 4.6 -0.7 A 0.8 0.8 0 0 0 3.8 0.1"/></g>
      </g>`,
      walls,
    );
    expect(r.status).toBe("ready");
    const doors = r.house!.openings;
    expect(doors.map((d) => [d.width, d.offset])).toEqual([[0.8, 3.3], [0.8, 4.1]]);
    expect(r.warnings.join(" ")).toMatch(/hinged on opposite sides/);
  });

  it("a window spanning a wall gap joins the wall pieces; the gap is the opening", () => {
    const walls = `<polyline points="4,7.9 0.1,7.9 0.1,0.1 9.9,0.1 9.9,7.9 5.5,7.9"/>`;
    const r = box(`<g id="windows" fill="none" stroke="#000" stroke-width="0.01"><rect x="3.95" y="7.85" width="1.6" height="0.1"/></g>`, walls);
    expect(r.house!.walls).toHaveLength(4);
    expect(r.house!.openings).toEqual([{ id: "win1", wallId: "w3", type: "window", offset: 4.65, width: 1.5, height: 1.2 }]);
  });

  it("a wall gap with no door or window symbol stays a gap (a passage), not an invented opening", () => {
    const walls = `<polyline points="4,7.9 0.1,7.9 0.1,0.1 9.9,0.1 9.9,7.9 5.5,7.9"/>`;
    const r = box("", walls);
    expect(r.house!.walls).toHaveLength(5);
    expect(r.house!.openings).toEqual([]);
  });

  it("a window symbol that isn't inside a wall is not imported", () => {
    const r = box(`<g id="windows" fill="none" stroke="#000" stroke-width="0.01"><rect x="3" y="3" width="1.5" height="0.1"/></g>`);
    expect(r.house!.openings).toEqual([]);
    expect(r.warnings.join(" ")).toMatch(/does not lie within one wall/);
  });

  it("door arcs of the wrong sweep or size are reported, not imported", () => {
    const r = box(`<g id="doors" fill="none" stroke="#000" stroke-width="0.02">
      <g><path d="M 2 0.1 A 0.9 0.9 0 0 1 2.9 1"/></g>
      <g><path d="M 5 0.1 L 5 -3 A 3.1 3.1 0 0 1 8.1 0.1"/></g></g>`);
    expect(r.house!.openings).toEqual([]);
    expect(r.warnings.join(" ")).toMatch(/radius \(outside 0.5–1.5 m\)|m radius/);
  });
});

describe("rooms", () => {
  it("shapes marked as rooms are used as room outlines instead of wall enclosures", () => {
    const r = box(`<g id="rooms" fill="none"><polygon points="0.1,0.1 5,0.1 5,7.9 0.1,7.9"/><text x="1" y="1">Lounge</text></g>`);
    expect(r.house!.rooms).toEqual([{ id: "r1", name: "Lounge", polygon: [[0.1, 0.1], [5, 0.1], [5, 7.9], [0.1, 7.9]] }]);
    expect(r.features!.rooms[0].rule).toBe("marked-shape");
  });

  it("measurement texts and dimension labels are never used as room names", () => {
    const r = box(`<text x="2" y="2">12 m²</text><text x="3" y="3">3.5 m</text>`);
    expect(r.house!.rooms[0].name).toBe("Unnamed 1");
    expect(r.features!.rooms[0].named).toBe(false);
  });

  it("a wall layout that encloses nothing gives no rooms (none invented)", () => {
    const r = box("", `<line x1="0" y1="0" x2="8" y2="0"/><line x1="0" y1="3" x2="8" y2="3"/>`);
    expect(r.house!.rooms).toEqual([]);
    expect(r.house!.walls.every((w) => w.exterior)).toBe(true);
  });
});
