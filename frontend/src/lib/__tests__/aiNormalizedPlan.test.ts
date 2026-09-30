/**
 * The AI dataset pipeline (ai/ghai/to_house.py) writes project files for this app. This test
 * loads the pipeline's committed output for the hand-made two-storey CVAT fixture and checks
 * that the app accepts it unchanged: same file format, valid HouseModel, openings where the
 * annotation put them. Regenerate the fixture with the ai/ tests if the converter changes.
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { readProjectDocument } from "../projectDocument";
import { validateProjectModel } from "../projectModel";
import { validateHouseModel } from "../houseModel";

const fixture = fileURLToPath(new URL("../../../../ai/tests/fixtures/expected/demo-0001.project.json", import.meta.url));

describe("NormalizedPlan → HouseModel bridge (ai pipeline output)", () => {
  const loaded = readProjectDocument(JSON.parse(readFileSync(fixture, "utf8")));
  const house = loaded.project.house;

  it("loads as a current project with no validation errors", () => {
    expect(validateProjectModel(loaded.project)).toEqual([]);
    expect(validateHouseModel(house)).toEqual([]);
  });

  it("records where the house came from", () => {
    expect(house.source).toMatchObject({ kind: "normalized-plan", fileName: "demo-0001-L0.png", metresPerUnit: 0.02, scaleBasis: "declared" });
    expect(house.source?.assumptions.length).toBeGreaterThan(0);
  });

  it("keeps the annotated geometry: 8 m × 6 m outline, one interior wall, openings at their centres", () => {
    expect(house.walls).toHaveLength(5);
    expect(house.walls.filter((w) => !w.exterior)).toHaveLength(1);
    const xs = house.walls.flatMap((w) => [w.start[0], w.end[0]]);
    const zs = house.walls.flatMap((w) => [w.start[1], w.end[1]]);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(7.8, 3); // centre-lines of 0.2 m walls
    expect(Math.max(...zs) - Math.min(...zs)).toBeCloseTo(5.8, 3);
    const win = house.openings.find((o) => o.type === "window");
    expect(win).toMatchObject({ width: 1.2, offset: 1.5 });
    expect(house.openings.filter((o) => o.type === "door")).toHaveLength(2);
  });

  it("keeps room names and never invents one", () => {
    expect(house.rooms.map((r) => r.name).sort()).toEqual(["Bedroom", "Gallery"]);
  });
});
