import { describe, expect, it } from "vitest";
import type { HouseModel, Vec2 } from "../houseModel";
import { validateHouseModel } from "../houseModel";
import { exteriorBounds, resolveCollisions } from "../geometry";
import { houseLevels } from "../levels";
import {
  FLOOR_THICKNESS,
  type WalkState,
  ceilingHoles,
  floorPlates,
  guardRails,
  houseFloors,
  houseRoof,
  stairShape,
  walkMove,
  walkWorld,
} from "../storeys";
import bungalowJson from "../../data/sample-house.json";
import twoStoreyJson from "../../data/sample-two-storey.json";
import raisedJson from "../../data/sample-raised-house.json";

const bungalow = bungalowJson as unknown as HouseModel;
const twoStorey = twoStoreyJson as unknown as HouseModel;
const raised = raisedJson as unknown as HouseModel;

/** Walk in a straight line, as walk mode does (small sub-steps), and return where you end up. */
function walk(house: HouseModel, from: Vec2, dir: Vec2, metres: number, floor = "ground") {
  const world = walkWorld(house);
  let state: WalkState = { pos: from, floor, stair: null };
  let y = 0;
  let maxY = 0;
  const step = 0.04;
  for (let d = 0; d < metres; d += step) {
    const r = walkMove(world, state, [state.pos[0] + dir[0] * step, state.pos[1] + dir[1] * step], 0.25, resolveCollisions);
    state = r.state;
    y = r.y;
    maxY = Math.max(maxY, y);
  }
  return { state, y, maxY };
}

describe("multi-storey houses", () => {
  it("the samples are valid houses", () => {
    expect(validateHouseModel(bungalow)).toEqual([]);
    expect(validateHouseModel(twoStorey)).toEqual([]);
    expect(validateHouseModel(raised)).toEqual([]);
  });

  it("a single-storey house is one floor, exactly as before", () => {
    const floors = houseFloors(bungalow);
    expect(floors.length).toBe(1);
    expect(floors[0].wallHeight).toBe(bungalow.defaults.wallHeight);
    expect(floors[0].ceilingHeight).toBe(bungalow.defaults.wallHeight);
    expect(houseLevels(bungalow).map((l) => l.id)).toEqual(["ground"]);
    expect(houseRoof(bungalow).eaveHeight).toBeLessThan(bungalow.defaults.wallHeight);
  });

  it("lower floors' walls run up to the floor above; the ceiling is the slab's underside", () => {
    const [g, u] = houseFloors(twoStorey);
    expect(g.wallHeight).toBe(3.0);
    expect(g.ceilingHeight).toBeCloseTo(3.0 - FLOOR_THICKNESS, 6);
    expect(u.elevation).toBe(3.0);
    expect(u.wallHeight).toBe(2.7);
    expect(u.isTop).toBe(true);
    expect(houseLevels(twoStorey).map((l) => l.id)).toEqual(["ground", "first"]);
    // the roof sits on the top floor
    expect(houseRoof(twoStorey).eaveHeight).toBeGreaterThan(3.0 + 2.0);
  });

  it("the stair arrives through a stairwell cut in the floor above, and the ceiling below", () => {
    const landing = floorPlates(twoStorey, "first").find((p) => p.room.id === "u-room-landing")!;
    expect(landing.holes.length).toBe(1);
    const xs = landing.holes[0].map((p) => p[0]);
    expect(Math.min(...xs)).toBeCloseTo(8.9, 6);
    expect(Math.max(...xs)).toBeCloseTo(9.9, 6);
    expect(floorPlates(twoStorey, "first").filter((p) => p.holes.length).length).toBe(1);
    expect(ceilingHoles(twoStorey, "ground").get("g-room-hall")?.length).toBe(1);
    expect(ceilingHoles(twoStorey, "ground").get("g-room-living")?.length).toBe(0);
  });

  it("stairs: solid steps, a handrail only on the open side", () => {
    const sh = stairShape(twoStorey, twoStorey.stairs![0])!;
    expect(sh.risers).toBe(17);
    expect(sh.steps.length).toBe(16);
    expect(sh.rise).toBe(3.0);
    expect(sh.openSides).toEqual([true, false]); // its right side runs along the outside wall
    expect(sh.rails.length).toBe(1);
    const out = stairShape(raised, raised.stairs![0])!;
    expect(out.openSides).toEqual([true, true]); // an outside stair: rails both sides
    expect(out.rise / out.risers).toBeCloseTo(0.18, 2);
  });

  it("guard rails round the stairwell (not where you arrive) and along an open gallery", () => {
    const rails = guardRails(twoStorey, "first");
    const len = (r: { a: Vec2; b: Vec2 }) => Math.hypot(r.b[0] - r.a[0], r.b[1] - r.a[1]);
    // the stairwell's open long side (x = 8.9) and its foot edge (z = 0.8); the wall side and the head edge are not railed
    expect(rails.some((r) => Math.abs(r.a[0] - 8.9) < 1e-6 && Math.abs(r.b[0] - 8.9) < 1e-6 && len(r) > 3.5)).toBe(true);
    expect(rails.some((r) => Math.abs(r.a[1] - 0.8) < 1e-6 && Math.abs(r.b[1] - 0.8) < 1e-6)).toBe(true);
    expect(rails.some((r) => Math.abs(r.a[1] - 4.96) < 1e-3 && Math.abs(r.b[1] - 4.96) < 1e-3)).toBe(false);
    expect(guardRails(twoStorey, "ground")).toEqual([]);
    const gallery = guardRails(raised, "first");
    expect(gallery.some((r) => Math.abs(r.a[1] + 2) < 1e-6 && Math.abs(r.b[1] + 2) < 1e-6 && len(r) > 8.5)).toBe(true); // the front edge
    // the gallery's left end is open only where the stair arrives (z −1.5…−0.5)
    const leftEnd = gallery.filter((r) => Math.abs(r.a[0]) < 1e-6 && Math.abs(r.b[0]) < 1e-6);
    for (const r of leftEnd) for (const z of [r.a[1], r.b[1]]) expect(z <= -1.5 + 1e-6 || z >= -0.5 - 1e-6).toBe(true);
  });

  it("the footprint covers every floor, the columns and an outside stair", () => {
    const b = exteriorBounds(raised);
    expect(b.minX).toBeLessThan(-3.9); // the outside stair
    expect(b.minZ).toBeLessThan(-1.9); // gallery columns
    expect(b.maxZ).toBeGreaterThan(10);
  });

  it("walk mode: up the inside stair to the first floor, and back down", () => {
    const up = walk(twoStorey, [9.4, 0.4], [0, 1], 5.0);
    expect(up.state.floor).toBe("first");
    expect(up.state.stair).toBe(null);
    expect(up.y).toBeCloseTo(3.0, 6);
    const down = walk(twoStorey, up.state.pos, [0, -1], 5.0, "first");
    expect(down.state.floor).toBe("ground");
    expect(down.y).toBe(0);
  });

  it("walk mode: you can't step onto a flight from its side or walk under it", () => {
    const side = walk(twoStorey, [8.2, 3.0], [1, 0], 2.0); // from the hall, sideways into the flight
    expect(side.state.stair).toBe(null);
    expect(side.maxY).toBe(0);
    expect(side.state.pos[0]).toBeLessThan(8.9);
  });

  it("walk mode: up the outside stair to the gallery; the guard rail stops you at its edge", () => {
    const start = raised.spawn!.position;
    const up = walk(raised, start, [1, 0], 6.5);
    expect(up.state.floor).toBe("first");
    expect(up.y).toBeCloseTo(2.7, 6);
    const edge = walk(raised, up.state.pos, [0, -1], 3.0, "first"); // towards the gallery's front edge
    expect(edge.state.floor).toBe("first");
    expect(edge.y).toBeCloseTo(2.7, 6);
    expect(edge.state.pos[1]).toBeGreaterThan(-2);
  });

  it("validation catches impossible floors and stairs", () => {
    const bad = structuredClone(twoStorey);
    bad.upperFloors![0].elevation = 1.2;
    expect(validateHouseModel(bad).some((e) => e.includes("at least"))).toBe(true);
    const steep = structuredClone(twoStorey);
    steep.stairs![0].end = [9.4, 1.5];
    expect(validateHouseModel(steep).some((e) => e.includes("too steep"))).toBe(true);
    const lost = structuredClone(twoStorey);
    lost.stairs![0].to = "attic";
    expect(validateHouseModel(lost).some((e) => e.includes("unknown floor"))).toBe(true);
    const noWalls = structuredClone(raised);
    noWalls.upperFloors![0].walls = noWalls.upperFloors![0].walls.map((w) => ({ ...w, exterior: false }));
    noWalls.walls = [];
    noWalls.openings = [];
    expect(validateHouseModel(noWalls)).toContain("Model has no exterior walls");
  });
});
