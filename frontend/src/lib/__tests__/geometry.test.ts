import { describe, expect, it } from "vitest";
import sample from "../../data/sample-house.json";
import type { HouseModel, Wall } from "../houseModel";
import {
  buildBlockers,
  buildOpeningFills,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  resolveCollisions,
  spawnPoint,
  splitWall,
} from "../geometry";

const model = sample as unknown as HouseModel;
const wall = (id: string): Wall => model.walls.find((w) => w.id === id)!;

describe("splitWall", () => {
  it("leaves a wall without openings as one full-height box extended at the corners", () => {
    const pieces = splitWall(model, wall("w-bedrooms"));
    expect(pieces).toHaveLength(1);
    const [p] = pieces;
    expect(p.kind).toBe("solid");
    expect(p.size[0]).toBeCloseTo(5 + 0.12); // length + thickness
    expect(p.size[1]).toBeCloseTo(model.defaults.wallHeight);
  });

  it("cuts a door (lintel only) and windows (sill + lintel) out of the front wall", () => {
    const pieces = splitWall(model, wall("w-front"));
    const kinds = pieces.map((p) => p.kind);
    // 1 door + 2 windows → 4 solids, 3 lintels, 2 sills
    expect(kinds.filter((k) => k === "solid")).toHaveLength(4);
    expect(kinds.filter((k) => k === "lintel")).toHaveLength(3);
    expect(kinds.filter((k) => k === "sill")).toHaveLength(2);
  });

  it("preserves the wall's total length across all floor-level pieces", () => {
    const pieces = splitWall(model, wall("w-front")).filter((p) => p.kind !== "lintel");
    const openingsWidth = model.openings
      .filter((o) => o.wallId === "w-front" && o.type === "door")
      .reduce((s, o) => s + o.width, 0);
    const total = pieces.reduce((s, p) => s + p.size[0], 0);
    expect(total + openingsWidth).toBeCloseTo(12 + 0.2);
  });

  it("builds pieces for every wall", () => {
    const ids = new Set(buildWallPieces(model).map((p) => p.wallId));
    expect(ids.size).toBe(model.walls.length);
  });
});

describe("openings", () => {
  it("adds glass for windows and leaves for swinging doors only", () => {
    const fills = buildOpeningFills(model);
    const windows = model.openings.filter((o) => o.type === "window").length;
    const swingingDoors = model.openings.filter((o) => o.type === "door" && o.swing !== 0).length;
    expect(fills.filter((f) => f.kind === "glass")).toHaveLength(windows);
    expect(fills.filter((f) => f.kind === "door-leaf")).toHaveLength(swingingDoors);
  });
});

describe("buildRoof", () => {
  it("builds a gable roof along the long axis at the right pitch", () => {
    const roof = buildRoof(model);
    const b = exteriorBounds(model);
    expect(roof.ridgeAxis).toBe("x");
    const halfSpan = (b.maxZ - b.minZ) / 2;
    const expected = model.defaults.wallHeight + halfSpan * Math.tan((25 * Math.PI) / 180);
    expect(roof.ridgeHeight).toBeCloseTo(expected);
    expect(roof.eaveHeight).toBeLessThan(model.defaults.wallHeight);
    expect(roof.slopes).toHaveLength(2 * 2 * 3 * 3); // 2 quads × 2 tris × 3 verts × xyz
    expect(roof.gables).toHaveLength(2 * 3 * 3);
  });
});

describe("walk collisions", () => {
  const blockers = buildBlockers(buildWallPieces(model));
  const r = 0.25;

  it("stops you walking through a solid wall", () => {
    // Inside the living room, trying to step into the left exterior wall.
    const [x] = resolveCollisions([0.1, 2], r, blockers);
    expect(x).toBeGreaterThanOrEqual(0.1 + r - 1e-6);
  });

  it("lets you pass through a doorway", () => {
    // Front door is centred at x = 3.5 on the z = 0 wall.
    const [x, z] = resolveCollisions([3.5, 0], r, blockers);
    expect(x).toBeCloseTo(3.5);
    expect(z).toBeCloseTo(0);
  });

  it("does not move you when you're in open space", () => {
    expect(resolveCollisions([3.5, 2.5], r, blockers)).toEqual([3.5, 2.5]);
  });

  it("spawns inside the house, clear of walls", () => {
    const { position } = spawnPoint(model);
    expect(resolveCollisions(position, r, blockers)).toEqual(position);
  });
});
