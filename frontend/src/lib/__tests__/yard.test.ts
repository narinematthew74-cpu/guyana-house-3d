import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel } from "../houseModel";
import { exteriorBounds } from "../geometry";
import { type SiteModel, polylineLength, validateSiteModel } from "../projectModel";
import {
  DEFAULT_YARD_OPTIONS,
  DRIVE_GATE_WIDTH,
  FENCE_HEIGHT,
  YARD_CHOICES,
  type YardOptions,
  applyYardOptions,
  bbox,
} from "../yardPresets";
import { buildDrain, buildFence, buildGate, buildYard, segments, solidIntervals, spacedPositions } from "../yard";

const model = house as unknown as HouseModel;
const base = projectFile.site as unknown as SiteModel;
const site = applyYardOptions(base, model, DEFAULT_YARD_OPTIONS);

describe("applyYardOptions", () => {
  it("produces a valid site with fences, gates, a drain and a driveway", () => {
    expect(validateSiteModel(site, model)).toEqual([]);
    expect(site.fences?.map((f) => f.id)).toEqual(["fence-front", "fence-boundary"]);
    expect(site.gates?.find((g) => g.id === "gate-drive")?.width).toBe(DRIVE_GATE_WIDTH);
    expect(site.gates?.some((g) => g.style === "grill-single")).toBe(true);
    expect(site.drain?.bridges.length).toBe(2);
    expect(site.pavements?.[0].id).toBe("driveway");
  });

  it("keeps the driveway clear of the house", () => {
    const hb = exteriorBounds(model);
    const d = bbox(site.pavements![0].polygon);
    const overlapsX = d.minX < hb.maxX && d.maxX > hb.minX;
    const overlapsZ = d.minZ < hb.maxZ && d.maxZ > hb.minZ;
    expect(overlapsX && overlapsZ).toBe(false);
  });

  it("puts the drain outside the lot, in front of it", () => {
    const lot = bbox(site.lot.polygon);
    expect(site.drain!.line[0][1]).toBeLessThan(lot.minZ);
  });

  it("fits a 50 × 100 ft lot and brings the driveway up to the front of the house", () => {
    const s = applyYardOptions(base, model, { ...DEFAULT_YARD_OPTIONS, lot: "50x100ft" });
    expect(validateSiteModel(s, model)).toEqual([]);
    const lot = bbox(s.lot.polygon);
    expect(lot.maxX - lot.minX).toBeCloseTo(15.24);
    expect(lot.maxZ - lot.minZ).toBeCloseTo(30.48);
    const d = bbox(s.pavements![0].polygon);
    expect(d.maxZ).toBeLessThanOrEqual(exteriorBounds(model).minZ);
  });

  it("builds every combination of fence, gate, drain and surface without errors", () => {
    let count = 0;
    for (const lot of YARD_CHOICES.lot)
      for (const f of YARD_CHOICES.fence)
        for (const g of YARD_CHOICES.gate)
          for (const d of YARD_CHOICES.drain)
            for (const surf of ["none", "concrete", "pavers-brick-terracotta"] as const) {
              const o: YardOptions = {
                ...DEFAULT_YARD_OPTIONS,
                lot: lot.id,
                frontFence: f.id,
                boundaryFence: f.id,
                gate: g.id,
                drain: d.id,
                driveway: surf,
              };
              const s = applyYardOptions(base, model, o);
              const errors = validateSiteModel(s, model);
              if (errors.length) throw new Error(`${JSON.stringify(o)}: ${errors.join("; ")}`);
              const y = buildYard(s);
              for (const b of y.boxes) {
                if (!b.size.every((v) => v > 0 && Number.isFinite(v))) throw new Error(`bad box in ${JSON.stringify(o)}`);
              }
              count++;
            }
    expect(count).toBeGreaterThan(100);
    // Exhaustive (every lot x fence x gate x drain x surface): ~1-8 s depending on machine load,
    // so it gets its own timeout instead of Vitest's 5 s default.
  }, 30_000);
});

describe("fence geometry", () => {
  const front = site.fences!.find((f) => f.id === "fence-front")!;

  it("cuts gate openings out of the fence run", () => {
    const [s] = segments(front.points);
    const intervals = solidIntervals(s, site.gates!);
    const gatesOnFront = site.gates!.filter((g) => g.fenceId === front.id).length;
    expect(intervals.length).toBe(gatesOnFront + 1);
    const solid = intervals.reduce((sum, [a, b]) => sum + (b - a), 0);
    const open = site.gates!.filter((g) => g.fenceId === front.id).reduce((sum, g) => sum + g.width, 0);
    expect(solid + open).toBeCloseTo(polylineLength(front.points));
  });

  it("spaces chain-link posts no more than 2.5 m apart", () => {
    const run = { ...front, style: "chain-link" as const, height: FENCE_HEIGHT["chain-link"] };
    const g = buildFence(run, [], -0.15);
    const posts = g.boxes.filter((b) => b.material === "galv" && b.size[1] > 1);
    const len = polylineLength(run.points);
    expect(posts.length).toBeGreaterThanOrEqual(Math.ceil(len / 2.5) + 1);
    expect(g.panels).toHaveLength(1);
    expect(g.panels[0].material).toBe("chain-mesh");
  });

  it("gives a block-grill fence a low wall, pillars and grill bars", () => {
    const g = buildFence({ ...front, style: "block-grill" }, [], -0.15);
    const walls = g.boxes.filter((b) => b.material === "plaster" && b.size[0] > 1);
    expect(walls.every((w) => w.size[1] < 1)).toBe(true);
    expect(g.boxes.filter((b) => b.material === "steel").length).toBeGreaterThan(50);
  });

  it("evenly spaces positions including both ends", () => {
    const p = spacedPositions(0, 10, 3);
    expect(p[0]).toBe(0);
    expect(p[p.length - 1]).toBe(10);
    expect(p.length).toBe(5);
  });
});

describe("gates", () => {
  const front = site.fences!.find((f) => f.id === "fence-front")!;
  const drive = site.gates!.find((g) => g.id === "gate-drive")!;

  it("double gates have two leaves of bars between pillars", () => {
    const parts = buildGate(drive, front, -0.15);
    expect(parts.filter((b) => b.material === "plaster").length).toBe(2); // pillars
    expect(parts.filter((b) => b.material === "steel").length).toBeGreaterThan(20);
  });

  it("an opening has pillars but no leaves", () => {
    const parts = buildGate({ ...drive, style: "opening" }, front, -0.15);
    expect(parts.every((b) => b.material !== "steel")).toBe(true);
  });

  it("a solid gate uses sheet infill", () => {
    const parts = buildGate({ ...drive, style: "solid-double" }, front, -0.15);
    expect(parts.filter((b) => b.material === "sheet")).toHaveLength(2);
  });
});

describe("drain", () => {
  it("builds a square concrete drain with bridges and a hole in the ground", () => {
    const d = buildDrain(site.drain!, -0.15);
    expect(d.trench).toBeNull();
    expect(d.boxes.length).toBe(3 + site.drain!.bridges.length);
    const holeWidth = Math.abs(d.hole[2][1] - d.hole[1][1]);
    expect(holeWidth).toBeCloseTo(0.6 + 0.2);
    expect(d.water.center[1]).toBeLessThan(-0.15);
  });

  it("builds an earth trench as sloped surfaces", () => {
    const s = applyYardOptions(base, model, { ...DEFAULT_YARD_OPTIONS, drain: "earth" });
    const d = buildDrain(s.drain!, -0.15);
    expect(d.trench!.positions.length).toBe(3 * 6 * 3);
    expect(d.trench!.uvs.length).toBe(3 * 6 * 2);
  });
});
