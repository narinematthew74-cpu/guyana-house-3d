import { describe, expect, it } from "vitest";
import sample from "../../data/sample-house.json";
import type { HouseModel } from "../houseModel";
import { buildRoof, exteriorBounds } from "../geometry";
import { SLAB_PAD, buildOpeningDetails, buildRoofTrim } from "../details";

const model = sample as unknown as HouseModel;
const details = buildOpeningDetails(model);
const byOpening = (id: string) => details.filter((d) => d.id.startsWith(`${id}:`));

describe("window details", () => {
  it("frames every window with head, bottom rail, two jambs and glass", () => {
    for (const o of model.openings.filter((x) => x.type === "window")) {
      const items = byOpening(o.id);
      expect(items.filter((d) => d.kind === "window-frame").length).toBe(o.width > 0.9 ? 5 : 4);
      expect(items.filter((d) => d.kind === "window-glass")).toHaveLength(1);
      expect(items.filter((d) => d.kind === "window-sill")).toHaveLength(1);
    }
  });

  it("projects the sill past the outside face of the wall", () => {
    // Front wall runs along z = 0 with the outside towards −z.
    const sill = byOpening("win-living-front").find((d) => d.kind === "window-sill")!;
    const outerEdge = sill.center[2] - sill.size[2] / 2;
    expect(outerEdge).toBeLessThan(-0.1 - 0.04);
    expect(sill.center[1] + sill.size[1] / 2).toBeCloseTo(0.9); // top of sill = window sill height
  });

  it("keeps the glass inside the opening", () => {
    const o = model.openings.find((x) => x.id === "win-living-front")!;
    const glass = byOpening(o.id).find((d) => d.kind === "window-glass")!;
    expect(glass.size[0]).toBeLessThan(o.width);
    expect(glass.center[0]).toBeCloseTo(o.offset);
    expect(glass.center[1]).toBeCloseTo(0.9 + o.height / 2);
  });
});

describe("door details", () => {
  it("lines every door opening and adds architraves on both faces", () => {
    for (const o of model.openings.filter((x) => x.type === "door")) {
      const items = byOpening(o.id);
      expect(items.filter((d) => d.kind === "door-lining")).toHaveLength(3);
      expect(items.filter((d) => d.kind === "architrave")).toHaveLength(6);
    }
  });

  it("adds a step outside each exterior door, beyond the slab edge", () => {
    const steps = details.filter((d) => d.kind === "step");
    expect(steps.map((s) => s.id.split(":")[0]).sort()).toEqual(["d-back", "d-front"]);
    const front = steps.find((s) => s.id.startsWith("d-front"))!;
    expect(front.center[2]).toBeLessThan(-(0.1 + SLAB_PAD));
    expect(front.center[1] + front.size[1] / 2).toBeLessThan(0);
  });
});

describe("roof trim", () => {
  const trim = buildRoofTrim(model);
  const roof = buildRoof(model);

  it("has two fascias, four barge boards and a two-leg ridge cap", () => {
    expect(trim.filter((d) => d.kind === "fascia")).toHaveLength(2);
    expect(trim.filter((d) => d.kind === "barge-board")).toHaveLength(4);
    expect(trim.filter((d) => d.kind === "ridge-cap")).toHaveLength(2);
  });

  it("runs the fascia the full length of the eave", () => {
    const b = exteriorBounds(model);
    const f = trim.find((d) => d.kind === "fascia")!;
    expect(f.size[0]).toBeCloseTo(b.maxX - b.minX + 2 * model.roof.overhang);
  });

  it("sits the ridge cap on the ridge, tilted to the roof pitch", () => {
    const pitch = (model.roof.pitchDeg * Math.PI) / 180;
    for (const r of trim.filter((d) => d.kind === "ridge-cap")) {
      expect(Math.abs(r.rotation[0])).toBeCloseTo(pitch);
      expect(r.center[1]).toBeGreaterThan(roof.ridgeHeight - 0.1);
      expect(r.center[1]).toBeLessThan(roof.ridgeHeight + 0.05);
    }
  });

  it("works for a roof whose ridge runs along z", () => {
    const m = structuredClone(model);
    m.roof.ridgeAxis = "z";
    const t = buildRoofTrim(m);
    const fascia = t.filter((d) => d.kind === "fascia");
    // Fascias now run along z, on the x = min / max sides.
    expect(fascia.every((f) => Math.abs(f.rotation[1] - Math.PI / 2) < 1e-9)).toBe(true);
    const xs = fascia.map((f) => f.center[0]).sort((a, b) => a - b);
    expect(xs[0]).toBeLessThan(0);
    expect(xs[1]).toBeGreaterThan(12);
  });
});
