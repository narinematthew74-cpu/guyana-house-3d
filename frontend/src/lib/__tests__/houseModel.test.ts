import { describe, expect, it } from "vitest";
import sample from "../../data/sample-house.json";
import { type HouseModel, validateHouseModel } from "../houseModel";
import { DEFAULT_SELECTION, MATERIAL_PRESETS, getPreset } from "../materials";

const model = sample as unknown as HouseModel;
const clone = (): HouseModel => structuredClone(model);

describe("validateHouseModel", () => {
  it("accepts the sample house", () => {
    expect(validateHouseModel(model)).toEqual([]);
  });

  it("has walls, a floor (rooms), a roof and doors", () => {
    expect(model.walls.filter((w) => w.exterior).length).toBeGreaterThanOrEqual(4);
    expect(model.rooms.length).toBeGreaterThanOrEqual(2);
    expect(model.openings.some((o) => o.type === "door")).toBe(true);
    expect(model.roof.type).toBe("gable");
  });

  it("flags an opening on an unknown wall", () => {
    const m = clone();
    m.openings[0].wallId = "nope";
    expect(validateHouseModel(m).join()).toMatch(/unknown wall "nope"/);
  });

  it("flags an opening that runs past the end of its wall", () => {
    const m = clone();
    m.openings[0].offset = 11.9;
    expect(validateHouseModel(m).join()).toMatch(/extends past/);
  });

  it("flags overlapping openings and duplicate ids", () => {
    const m = clone();
    m.openings.push({ ...m.openings[0], offset: m.openings[0].offset + 0.2 });
    const errors = validateHouseModel(m).join("\n");
    expect(errors).toMatch(/Duplicate id/);
    expect(errors).toMatch(/overlap/);
  });
});

describe("materials", () => {
  it("defaults point at real presets for every surface", () => {
    for (const surface of ["walls", "floor", "roof"] as const) {
      const ids = MATERIAL_PRESETS[surface].map((p) => p.id);
      expect(ids).toContain(DEFAULT_SELECTION[surface]);
      expect(new Set(ids).size).toBe(ids.length);
    }
  });

  it("falls back to the first preset for an unknown id", () => {
    expect(getPreset("roof", "missing").id).toBe(MATERIAL_PRESETS.roof[0].id);
  });
});
