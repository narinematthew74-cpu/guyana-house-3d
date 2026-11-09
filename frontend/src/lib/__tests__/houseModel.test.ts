import { describe, expect, it } from "vitest";
import sample from "../../data/sample-house.json";
import twoStoreySample from "../../data/sample-two-storey.json";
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

  describe.each(["ground", "upper"] as const)("%s floor openings", (floor) => {
    const withOpenings = () => {
      const house = structuredClone(twoStoreySample) as unknown as HouseModel;
      const level = floor === "ground" ? house : house.upperFloors![0];
      level.openings = [
        { id: "test-door-a", wallId: level.walls[0].id, type: "door", offset: 1.5, width: 1, height: 2 },
        { id: "test-door-b", wallId: level.walls[0].id, type: "door", offset: 4, width: 1, height: 2 },
      ];
      return { house, level };
    };

    it("accepts separated and touching openings", () => {
      const { house, level } = withOpenings();
      expect(validateHouseModel(house)).toEqual([]);
      level.openings[1].offset = 2.5;
      expect(validateHouseModel(house)).toEqual([]);
    });

    it.each([
      ["width", 0], ["width", -1], ["height", 0], ["height", -1],
    ] as const)("rejects %s of %s", (dimension, value) => {
      const { house, level } = withOpenings();
      level.openings[0][dimension] = value;
      expect(validateHouseModel(house).join("\n")).toContain('Opening "test-door-a" must have positive width and height');
    });

    it.each([
      ["partially overlapping", 2.5, 2],
      ["nested", 2, 0.5],
    ] as const)("rejects %s openings before wall geometry is generated", (_kind, offset, width) => {
      const { house, level } = withOpenings();
      level.openings[0].width = 2;
      level.openings[1].offset = offset;
      level.openings[1].width = width;
      expect(validateHouseModel(house).join("\n")).toContain('Openings "test-door-a" and "test-door-b" overlap');
    });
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
