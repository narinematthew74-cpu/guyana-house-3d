/**
 * Two floor plans → ONE house, end to end on the app's side. The AI pipeline
 * (ai/ghai/to_house.py to_house_levels) converts a controlled two-storey drawing
 * package — the two-storey sample house drawn as two separate annotated sheets —
 * into a project file. Here the app loads that committed file with its own loader
 * and must treat it like any house: valid, two floors, the stair joining them, and
 * walkable from the ground floor up to the first floor. Regenerate the fixture
 * with the ai/ tests if the converter changes.
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { readProjectDocument } from "../projectDocument";
import { validateProjectModel } from "../projectModel";
import { validateHouseModel } from "../houseModel";
import { resolveCollisions } from "../geometry";
import { houseFloors, walkMove, walkWorld, type WalkState } from "../storeys";

const fixture = fileURLToPath(new URL("../../../../ai/tests/fixtures/expected/two-storey.project.json", import.meta.url));

describe("two floor plans → one two-storey house (ai pipeline output)", () => {
  const loaded = readProjectDocument(JSON.parse(readFileSync(fixture, "utf8")));
  const house = loaded.project.house;

  it("loads as a current project with no validation errors", () => {
    expect(validateProjectModel(loaded.project)).toEqual([]);
    expect(validateHouseModel(house)).toEqual([]);
    expect(loaded.project.brief?.projectType).toBe("two-storey");
  });

  it("is the canonical HouseModel: ground floor + one upper floor + a stair", () => {
    const floors = houseFloors(house);
    expect(floors.map((f) => f.id)).toEqual(["ground", "first"]);
    expect(floors[1].elevation).toBe(3);
    expect(house.rooms.map((r) => r.name).sort()).toEqual(["Bath", "Kitchen", "Living Room", "Stair Hall", "Store"]);
    expect(house.upperFloors![0].rooms.map((r) => r.name).sort()).toEqual(["Bath", "Bedroom 1", "Bedroom 2", "Landing", "Study"]);
    expect(house.stairs).toHaveLength(1);
    expect(house.stairs![0]).toMatchObject({ from: "ground", to: "first", width: 1 });
    expect(house.source).toMatchObject({ kind: "normalized-plan", fileName: "two-storey-fixture-L0.png" });
  });

  it("walk mode goes from the ground floor up the stair to the first floor", () => {
    const world = walkWorld(house);
    const st = house.stairs![0];
    let state: WalkState = { pos: [st.start[0], st.start[1] - 0.4], floor: "ground", stair: null };
    let y = 0;
    for (let i = 0; i < 160; i++) {
      const r = walkMove(world, state, [state.pos[0], state.pos[1] + 0.04], 0.25, resolveCollisions);
      state = r.state;
      y = r.y;
    }
    expect(state.floor).toBe("first");
    expect(y).toBe(3);
  });
});
