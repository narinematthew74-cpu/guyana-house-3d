/** M8 floor-plan import — wall detection rules and cleanup (plan metres). */
import { describe, expect, it } from "vitest";
import { parseSvg } from "../floorplan/svgDocument";
import { normalizeSvgGeometry } from "../floorplan/svgNormalize";
import { planToMetres } from "../floorplan/normalizedPlan";
import { detectWalls } from "../floorplan/walls";

/** SVG in metres (data-plan-units="m"); walls in a "walls" layer. */
const walls = (body: string, mpu = 1) => {
  const p = normalizeSvgGeometry(parseSvg(`<svg xmlns="http://www.w3.org/2000/svg" data-plan-units="m"><g id="walls">${body}</g></svg>`));
  return detectWalls(planToMetres(p, mpu));
};
const r = (v: number) => Math.round(v * 1000) / 1000;
const seg = (w: { start: number[]; end: number[]; thickness: number }) => [w.start.map(r), w.end.map(r), r(w.thickness)];

describe("wall rule B: thick strokes", () => {
  it("a stroked rectangle outline gives four centre-line walls with the stroke as thickness", () => {
    const d = walls(`<rect x="0" y="0" width="10" height="8" fill="none" stroke="#000" stroke-width="0.2"/>`);
    expect(d.walls.map(seg)).toEqual([
      [[0, 0], [0, 8], 0.2],
      [[0, 0], [10, 0], 0.2],
      [[0, 8], [10, 8], 0.2],
      [[10, 0], [10, 8], 0.2],
    ]);
    expect(d.walls.every((w) => w.rule === "stroke")).toBe(true);
  });

  it("ignores strokes outside the plausible thickness range", () => {
    const d = walls(`<line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.9"/>`);
    expect(d.walls).toEqual([]);
    expect(d.warnings.join(" ")).toMatch(/wider than 0.6 m/);
  });

  it("only marked geometry is considered: an unmarked thick line is not a wall", () => {
    const p = normalizeSvgGeometry(parseSvg(`<svg data-plan-units="m"><line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.2"/></svg>`));
    expect(detectWalls(planToMetres(p, 1)).walls).toEqual([]);
  });
});

describe("wall rule C: filled thin rectangles", () => {
  it("becomes one wall on its long axis; thickness = short side", () => {
    const d = walls(`<rect x="0" y="-0.1" width="6" height="0.2"/>`);
    expect(d.walls.map(seg)).toEqual([[[0, 0], [6, 0], 0.2]]);
    expect(d.walls[0].rule).toBe("filled-rectangle");
  });

  it("closes an L corner of overlapping rectangles by junction snapping", () => {
    const d = walls(`<rect x="0" y="0" width="6" height="0.2"/><rect x="0" y="0" width="0.2" height="4"/>`);
    expect(d.walls.map(seg)).toEqual([
      [[0.1, 0.1], [0.1, 4], 0.2],
      [[0.1, 0.1], [6, 0.1], 0.2],
    ]);
  });
});

describe("wall rule A: parallel face lines", () => {
  it("pairs two parallel faces into one wall on the midline", () => {
    const d = walls(`<line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.01"/><line x1="0" y1="0.15" x2="5" y2="0.15" stroke="#000" stroke-width="0.01"/>`);
    expect(d.walls.map(seg)).toEqual([[[0, 0.075], [5, 0.075], 0.15]]);
    expect(d.walls[0].rule).toBe("face-pair");
  });

  it("a rectangular ring (outer + inner outline) becomes four walls meeting at centre-lines", () => {
    const d = walls(`<rect x="0" y="0" width="10" height="8" fill="none" stroke="#000" stroke-width="0.01"/><rect x="0.2" y="0.2" width="9.6" height="7.6" fill="none" stroke="#000" stroke-width="0.01"/>`);
    expect(d.walls.map(seg)).toEqual([
      [[0.1, 0.1], [0.1, 7.9], 0.2],
      [[0.1, 0.1], [9.9, 0.1], 0.2],
      [[0.1, 7.9], [9.9, 7.9], 0.2],
      [[9.9, 0.1], [9.9, 7.9], 0.2],
    ]);
  });

  it("a filled ring drawn as one path with a hole works the same way", () => {
    const d = walls(`<path fill-rule="evenodd" d="M0 0 H10 V8 H0 Z M0.2 0.2 V7.8 H9.8 V0.2 Z"/>`);
    expect(d.walls).toHaveLength(4);
    expect(d.walls.every((w) => r(w.thickness) === 0.2)).toBe(true);
  });

  it("a long face pairs with the pieces of a face broken by a T-junction, and the interior wall snaps to the centre-line", () => {
    const d = walls(`
      <line x1="0" y1="0" x2="10" y2="0" stroke="#000" stroke-width="0.01"/>
      <line x1="0" y1="0.2" x2="4.94" y2="0.2" stroke="#000" stroke-width="0.01"/>
      <line x1="5.06" y1="0.2" x2="10" y2="0.2" stroke="#000" stroke-width="0.01"/>
      <line x1="4.94" y1="0.2" x2="4.94" y2="5" stroke="#000" stroke-width="0.01"/>
      <line x1="5.06" y1="0.2" x2="5.06" y2="5" stroke="#000" stroke-width="0.01"/>`);
    expect(d.walls.map(seg)).toEqual([
      [[0, 0.1], [10, 0.1], 0.2],
      [[5, 0.1], [5, 5], 0.12],
    ]);
  });

  it("does not pair lines that are too far apart, and reports them", () => {
    const d = walls(`<line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.01"/><line x1="0" y1="1" x2="5" y2="1" stroke="#000" stroke-width="0.01"/>`);
    expect(d.walls).toEqual([]);
    expect(d.warnings.join(" ")).toMatch(/2 thin wall-layer line\(s\) have no parallel partner/);
  });

  it("across a corridor, each face pairs with its own wall's other face (nearest first)", () => {
    const f = (y: number) => `<line x1="0" y1="${y}" x2="6" y2="${y}" stroke="#000" stroke-width="0.01"/>`;
    const d = walls(f(0) + f(0.1) + f(0.5) + f(0.6));
    expect(d.walls.map(seg)).toEqual([
      [[0, 0.05], [6, 0.05], 0.1],
      [[0, 0.55], [6, 0.55], 0.1],
    ]);
  });
});

describe("cleanup (conservative, counted)", () => {
  it("removes exact duplicates and reversed duplicates", () => {
    const d = walls(`
      <line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="5" y1="0" x2="0" y2="0" stroke="#000" stroke-width="0.2"/>`);
    expect(d.walls.map(seg)).toEqual([[[0, 0], [5, 0], 0.2]]);
    expect(d.cleanup.duplicates).toBe(2);
  });

  it("merges collinear touching/overlapping pieces of the same stroke, but not different strokes or parallel offsets", () => {
    const d = walls(`
      <line x1="0" y1="0" x2="3" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="3" y1="0" x2="6" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="5" y1="0" x2="8" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="10" y1="0" x2="12" y2="0" stroke="#000" stroke-width="0.2"/>
      <line x1="0" y1="3" x2="3" y2="3" stroke="#000" stroke-width="0.2"/>
      <line x1="3" y1="3" x2="6" y2="3" stroke="#000" stroke-width="0.1"/>`);
    expect(d.walls.map(seg)).toEqual([
      [[0, 0], [8, 0], 0.2],
      [[0, 3], [3, 3], 0.2],
      [[3, 3], [6, 3], 0.1],
      [[10, 0], [12, 0], 0.2],
    ]);
    expect(d.cleanup.merged).toBe(2);
  });

  it("removes zero-length geometry and direction-normalises walls", () => {
    const d = walls(`<line x1="2" y1="2" x2="2.002" y2="2" stroke="#000" stroke-width="0.2"/><line x1="5" y1="1" x2="1" y2="1" stroke="#000" stroke-width="0.2"/>`);
    expect(d.walls.map(seg)).toEqual([[[1, 1], [5, 1], 0.2]]);
    expect(d.cleanup.zeroLength).toBe(1);
  });

  it("is deterministic: element order does not change the result", () => {
    const a = `<line x1="0" y1="0" x2="5" y2="0" stroke="#000" stroke-width="0.01"/>`;
    const b = `<line x1="0" y1="0.2" x2="5" y2="0.2" stroke="#000" stroke-width="0.01"/>`;
    const c = `<rect x="7" y="0" width="0.2" height="3"/>`;
    expect(walls(a + b + c).walls.map(seg)).toEqual(walls(c + b + a).walls.map(seg));
  });
});

describe("bounded work", () => {
  it("a wall layer with thousands of edges completes quickly", () => {
    let body = "";
    for (let i = 0; i < 1200; i++) body += `<line x1="0" y1="${i * 0.5}" x2="4" y2="${i * 0.5}" stroke="#000" stroke-width="0.001"/><line x1="0" y1="${i * 0.5 + 0.15}" x2="4" y2="${i * 0.5 + 0.15}" stroke="#000" stroke-width="0.001"/>`;
    for (let i = 0; i < 1200; i++) body += `<line x1="${5 + i * 0.037}" y1="0" x2="${5 + i * 0.037}" y2="4" stroke="#000" stroke-width="0.2"/>`;
    const t0 = Date.now();
    const d = walls(body);
    // About 0.2 s on its own; the budget leaves room for a slow PC running the
    // whole suite in parallel, while still catching a quadratic blow-up.
    expect(Date.now() - t0).toBeLessThan(15000);
    expect(d.walls.filter((w) => w.rule === "face-pair")).toHaveLength(1200);
  }, 30000);

  it("refuses a wall layer over the edge limit with a clear error", () => {
    const body = `<polyline stroke="#000" stroke-width="0.2" points="${Array.from({ length: 5002 }, (_, i) => `${i},${i % 2}`).join(" ")}"/>`;
    expect(() => walls(body)).toThrow(/more than 5000 edges/);
  });
});
