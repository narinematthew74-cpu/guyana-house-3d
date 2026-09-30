/**
 * Yard & site tools: ground treatment, concrete-post chain-link fencing,
 * fence height, yard slabs, paths, lot markers, and loading older projects.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import house from "../../data/sample-house.json";
import projectFile from "../../data/sample-project.json";
import type { HouseModel, Vec2 } from "../houseModel";
import { exteriorBounds, pointInPolygon } from "../geometry";
import { GROUND_FINISHES, type ProjectModel, type SiteModel, validateSiteModel } from "../projectModel";
import { SLAB_PAD } from "../details";
import {
  BACK_SLAB_DEPTH,
  CHAIN_LINK_HEIGHT,
  DEFAULT_YARD_OPTIONS,
  FENCE_HEIGHT,
  YARD_CHOICES,
  type YardOptions,
  applyYardOptions,
  bbox,
  clipToRect,
  fenceHeightFor,
} from "../yardPresets";
import { CONCRETE_CHAIN, LOT_MARKER, buildFence, buildGate, buildYard, lotMarkers, segments, solidIntervals } from "../yard";
import { effectiveYard, projectWarnings } from "../projectDocument";
import { generateTextureSet } from "../textures";
import { SITE_PRESETS } from "../materials";
import { planPolygonSides } from "../../components/meshUtils";

const model = house as unknown as HouseModel;
const base = projectFile.site as unknown as SiteModel;
const yard = (o: Partial<YardOptions> = {}) => applyYardOptions(base, model, { ...DEFAULT_YARD_OPTIONS, ...o });
const houseBox = () => {
  const b = exteriorBounds(model);
  const e = SLAB_PAD + base.apron.width;
  return { minX: b.minX - e, maxX: b.maxX + e, minZ: b.minZ - e, maxZ: b.maxZ + e };
};
const onOrInside = (p: Vec2, poly: Vec2[]) => {
  if (pointInPolygon(p, poly)) return true;
  // On the boundary (within 1 mm).
  return poly.some((a, i) => {
    const b = poly[(i + 1) % poly.length];
    const l2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2;
    const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l2));
    return Math.hypot(p[0] - (a[0] + t * (b[0] - a[0])), p[1] - (a[1] + t * (b[1] - a[1]))) < 1e-3;
  });
};

describe("chain-link on concrete posts", () => {
  const site = yard();
  const run = site.fences!.find((f) => f.id === "fence-boundary")!;
  const g = buildFence(run, site.gates!, site.groundLevel);

  it("is the default side & back fence, at the 5 ft height", () => {
    expect(DEFAULT_YARD_OPTIONS.boundaryFence).toBe("chain-link-concrete");
    expect(run.style).toBe("chain-link-concrete");
    expect(run.height).toBe(CHAIN_LINK_HEIGHT["5ft"]);
    expect(validateSiteModel(site, model)).toEqual([]);
  });

  it("stands on concrete posts no more than 2.7 m apart, heavier at the corners and ends", () => {
    const posts = g.boxes.filter((b) => b.material === "concrete" && b.size[1] > run.height && !b.tilt);
    const len = segments(run.points).reduce((s, x) => s + x.length, 0);
    expect(posts.length).toBeGreaterThanOrEqual(Math.ceil(len / CONCRETE_CHAIN.spacing) + 1);
    expect(posts.every((p) => p.size[1] === run.height + CONCRETE_CHAIN.postAbove)).toBe(true);
    const sizes = new Set(posts.map((p) => p.size[0]));
    expect([...sizes].sort()).toEqual([CONCRETE_CHAIN.post, CONCRETE_CHAIN.endPost]);
    // One straining post per corner of the lot run (3 segments → 4 ends).
    const heavy = posts.filter((p) => p.size[0] === CONCRETE_CHAIN.endPost);
    expect(heavy.length).toBeGreaterThanOrEqual(segments(run.points).length * 2);
    // Spacing along each segment.
    for (const s of segments(run.points)) {
      const us = posts
        .map((p) => (p.center[0] - s.a[0]) * s.dir[0] + (p.center[2] - s.a[1]) * s.dir[1])
        .filter((u, i) => {
          const p = posts[i];
          const n = (p.center[0] - s.a[0]) * s.normal[0] + (p.center[2] - s.a[1]) * s.normal[1];
          return Math.abs(n) < 1e-6 && u > -1e-6 && u < s.length + 1e-6;
        })
        .sort((a, b) => a - b);
      for (let i = 1; i < us.length; i++) expect(us[i] - us[i - 1]).toBeLessThanOrEqual(CONCRETE_CHAIN.spacing + 1e-6);
    }
  });

  it("has a concrete kerb, raking struts at the straining posts and three line wires", () => {
    const kerbs = g.boxes.filter((b) => b.material === "concrete" && b.size[2] === CONCRETE_CHAIN.kerbWidth && b.size[0] > 1);
    expect(kerbs.length).toBe(segments(run.points).length);
    expect(kerbs.every((k) => k.center[1] + k.size[1] / 2 === site.groundLevel + CONCRETE_CHAIN.kerbHeight)).toBe(true);
    const struts = g.boxes.filter((b) => b.tilt);
    expect(struts.length).toBe(segments(run.points).length * 2);
    for (const s of struts) {
      expect(Math.abs(s.tilt!)).toBeGreaterThan(0.3);
      expect(Math.abs(s.tilt!)).toBeLessThan(1.2);
      // The strut stays between the kerb top and the post.
      expect(s.center[1]).toBeGreaterThan(site.groundLevel + CONCRETE_CHAIN.kerbHeight);
      expect(s.center[1]).toBeLessThan(site.groundLevel + run.height);
    }
    const wires = g.boxes.filter((b) => b.material === "galv");
    expect(wires.length).toBe(3 * segments(run.points).length);
    expect(g.panels.every((p) => p.material === "chain-mesh" && p.bottom > site.groundLevel + CONCRETE_CHAIN.kerbHeight)).toBe(true);
    expect(g.panels.every((p) => Math.abs(p.top - (site.groundLevel + run.height)) < 1e-9)).toBe(true);
  });

  it("frames gate openings with its own straining posts (no extra gate posts)", () => {
    const front = { ...yard().fences!.find((f) => f.id === "fence-front")!, style: "chain-link-concrete" as const, height: 1.6 };
    const gate = yard().gates!.find((x) => x.id === "gate-drive")!;
    const parts = buildGate(gate, front, -0.15);
    expect(parts.some((b) => b.material === "concrete")).toBe(false);
    expect(parts.filter((b) => b.material === "steel").length).toBeGreaterThan(20);
    const fence = buildFence(front, [gate], -0.15);
    const [s] = segments(front.points);
    const edges = solidIntervals(s, [gate]).flat().filter((u) => u > 1e-6 && u < s.length - 1e-6);
    const posts = fence.boxes.filter((b) => b.material === "concrete" && b.size[0] === CONCRETE_CHAIN.endPost && !b.tilt);
    for (const e of edges) {
      const near = posts.filter((p) => Math.abs(p.center[0] - (s.a[0] + s.dir[0] * e)) < CONCRETE_CHAIN.endPost / 2 + 1e-6);
      expect(near.length).toBe(1);
      // Beside the opening, not in it.
      const u = near[0].center[0] - s.a[0];
      expect(u < gate.offset - gate.width / 2 + 1e-6 || u > gate.offset + gate.width / 2 - 1e-6).toBe(true);
    }
  });

  it("every box is finite and positive-sized, for every fence height", () => {
    for (const h of YARD_CHOICES.fenceHeight) {
      const s = yard({ fenceHeight: h.id, frontFence: "chain-link-concrete" });
      expect(validateSiteModel(s, model)).toEqual([]);
      for (const b of buildYard(s).boxes) {
        expect(b.size.every((v) => v > 0 && Number.isFinite(v))).toBe(true);
        expect(b.center.every(Number.isFinite)).toBe(true);
      }
    }
  });
});

describe("fence height", () => {
  it("sets the chain-link fences only", () => {
    for (const h of ["4ft", "5ft", "6ft"] as const) {
      const s = yard({ fenceHeight: h, frontFence: "block-grill", boundaryFence: "chain-link" });
      expect(s.fences!.find((f) => f.id === "fence-boundary")!.height).toBe(CHAIN_LINK_HEIGHT[h]);
      expect(s.fences!.find((f) => f.id === "fence-front")!.height).toBe(FENCE_HEIGHT["block-grill"]);
    }
    expect(CHAIN_LINK_HEIGHT["4ft"]).toBeLessThan(CHAIN_LINK_HEIGHT["5ft"]);
    expect(CHAIN_LINK_HEIGHT["5ft"]).toBeLessThan(CHAIN_LINK_HEIGHT["6ft"]);
    // 5 ft keeps the height chain-link fences had before.
    expect(fenceHeightFor("chain-link", "5ft")).toBe(1.6);
    expect(fenceHeightFor("zinc-sheet", "6ft")).toBe(FENCE_HEIGHT["zinc-sheet"]);
  });
});

describe("yard slabs", () => {
  it("adds none by default", () => {
    expect(yard().pavements!.map((p) => p.id)).toEqual(["driveway"]);
  });

  it("concretes the front yard inside the lot, stopping at the house apron", () => {
    const s = yard({ yardSlab: "front" });
    const slab = s.pavements!.find((p) => p.id === "slab-front")!;
    expect(slab.finish).toBe("concrete");
    const lot = s.lot.polygon;
    for (const p of slab.polygon) expect(onOrInside(p, lot)).toBe(true);
    const b = bbox(slab.polygon);
    const hb = houseBox();
    expect(b.maxZ).toBeCloseTo(hb.minZ, 9);
    expect(b.minZ).toBeGreaterThan(bbox(lot).minZ); // clear of the front fence
    expect(validateSiteModel(s, model)).toEqual([]);
  });

  it("puts a 3 m slab behind the house, the width of the apron", () => {
    const s = yard({ yardSlab: "back" });
    const slab = s.pavements!.find((p) => p.id === "slab-back")!;
    const b = bbox(slab.polygon);
    const hb = houseBox();
    expect(b.minZ).toBeCloseTo(hb.maxZ, 9);
    expect(b.maxZ - b.minZ).toBeLessThanOrEqual(BACK_SLAB_DEPTH + 1e-9);
    expect(b.minX).toBeCloseTo(hb.minX, 9);
    expect(b.maxX).toBeCloseTo(hb.maxX, 9);
    for (const p of slab.polygon) expect(onOrInside(p, s.lot.polygon)).toBe(true);
  });

  it("does both, and never overlaps the house", () => {
    const s = yard({ yardSlab: "front-back" });
    const hb = exteriorBounds(model);
    for (const id of ["slab-front", "slab-back"]) {
      const b = bbox(s.pavements!.find((p) => p.id === id)!.polygon);
      const overlap = b.minX < hb.maxX && b.maxX > hb.minX && b.minZ < hb.maxZ && b.maxZ > hb.minZ;
      expect(overlap).toBe(false);
    }
  });

  it("reports a slab that doesn't fit (house at the back of the lot)", () => {
    const tight: SiteModel = { ...base, lot: { polygon: [[-5.1, -8.1], [17.1, -8.1], [17.1, 8.9], [-5.1, 8.9]] } };
    const s = applyYardOptions(tight, model, { ...DEFAULT_YARD_OPTIONS, yardSlab: "back" });
    expect(s.pavements!.some((p) => p.id === "slab-back")).toBe(false);
    expect(s.yardNotes?.some((n) => n.includes("back slab"))).toBe(true);
  });

  it("clips polygons to a rectangle (irregular lots)", () => {
    const tri: Vec2[] = [[0, 0], [10, 0], [0, 10]];
    const c = clipToRect(tri, { minX: 1, maxX: 20, minZ: 1, maxZ: 20 });
    expect(c.length).toBe(3);
    expect(c.every(([x, z]) => x >= 1 - 1e-9 && z >= 1 - 1e-9 && x + z <= 10 + 1e-9)).toBe(true);
    expect(clipToRect(tri, { minX: 20, maxX: 30, minZ: 0, maxZ: 5 })).toEqual([]);
  });
});

describe("paths", () => {
  it("keeps each path's own width unless a width is chosen", () => {
    expect(yard().walkways.map((w) => w.width)).toEqual(base.walkways.map((w) => w.width));
    expect(yard({ pathWidth: "0.9" }).walkways.every((w) => w.width === 0.9)).toBe(true);
    expect(yard({ pathWidth: "1.5" }).walkways.every((w) => w.width === 1.5)).toBe(true);
  });

  it("runs a side path down the right (−x, as seen from the street) inside the lot and clear of the house", () => {
    const s = yard({ sidePath: "right" });
    const side = s.walkways.find((w) => w.id === "walk-side-right")!;
    expect(side.finish).toBe(DEFAULT_YARD_OPTIONS.paths);
    const hb = houseBox();
    expect(side.points[1][0]).toBeLessThan(hb.minX);
    for (const p of side.points) expect(pointInPolygon(p, s.lot.polygon)).toBe(true);
    // The path's inner edge meets the apron, never the house.
    expect(side.points[1][0] + side.width / 2).toBeCloseTo(hb.minX, 9);
    expect(side.points[2][1]).toBeGreaterThan(exteriorBounds(model).maxZ);
    expect(validateSiteModel(s, model)).toEqual([]);
  });

  it("left is the +x side; skipped (with a note) where the driveway already runs", () => {
    const s = yard({ sidePath: "left" });
    expect(s.walkways.some((w) => w.id === "walk-side-left")).toBe(false);
    expect(s.yardNotes?.some((n) => n.includes("driveway already"))).toBe(true);
    const noDrive = yard({ sidePath: "left", driveway: "none" });
    const side = noDrive.walkways.find((w) => w.id === "walk-side-left")!;
    expect(side.points[1][0]).toBeGreaterThan(houseBox().maxX);
  });

  it("every combination of slab, side path, width and height lays out a valid site", () => {
    for (const slab of YARD_CHOICES.yardSlab)
      for (const side of YARD_CHOICES.sidePath)
        for (const w of YARD_CHOICES.pathWidth)
          for (const lot of YARD_CHOICES.lot) {
            const s = yard({ yardSlab: slab.id, sidePath: side.id, pathWidth: w.id, lot: lot.id });
            expect(validateSiteModel(s, model)).toEqual([]);
          }
  });
});

describe("lot boundary", () => {
  it("marks the lot corners with concrete marks when no fence is shown", () => {
    const s = yard();
    const shown = buildYard(s);
    const hidden = buildYard(s, { showFences: false });
    expect(shown.panels.length).toBeGreaterThan(0);
    expect(hidden.panels).toEqual([]);
    expect(hidden.boxes).toHaveLength(s.lot.polygon.length);
    hidden.boxes.forEach((b, i) => {
      expect(b.center[0]).toBe(s.lot.polygon[i][0]);
      expect(b.center[2]).toBe(s.lot.polygon[i][1]);
      expect(b.center[1] + b.size[1] / 2).toBeCloseTo(s.groundLevel + LOT_MARKER.above, 9);
    });
    // Hiding fences is a view setting: the SiteModel still has them.
    expect(s.fences!.length).toBe(2);
    expect(lotMarkers([[0, 0], [1, 0], [1, 1]], 0)).toHaveLength(3);
  });
});

describe("ground treatment", () => {
  it("offers lawn, worn grass and white sand, stored on the SiteModel", () => {
    expect(GROUND_FINISHES).toEqual(["grass", "worn-grass", "white-sand"]);
    expect(YARD_CHOICES.ground.map((c) => c.id)).toEqual([...GROUND_FINISHES]);
    for (const finish of GROUND_FINISHES) {
      const s: SiteModel = { ...base, ground: { finish } };
      expect(validateSiteModel(s, model)).toEqual([]);
      expect(applyYardOptions(s, model, DEFAULT_YARD_OPTIONS).ground.finish).toBe(finish);
    }
  });

  it("generates a tileable white sand texture, much lighter than the lawn", () => {
    const t = generateTextureSet(SITE_PRESETS.sand.finish, SITE_PRESETS.sand, 128, 3);
    expect(t.tileMeters).toEqual([2, 2]);
    let sum = 0;
    for (let i = 0; i < t.width * t.height; i++) sum += t.color[i * 4 + 1];
    const g = generateTextureSet(SITE_PRESETS.grass.finish, SITE_PRESETS.grass, 128, 3);
    let gsum = 0;
    for (let i = 0; i < g.width * g.height; i++) gsum += g.color[i * 4 + 1];
    expect(sum / (t.width * t.height)).toBeGreaterThan(190);
    expect(sum).toBeGreaterThan(gsum * 1.6);
    expect(t.normal.every((v) => Number.isFinite(v))).toBe(true);
  });

  it("apron widths are limited to something sensible", () => {
    expect(validateSiteModel({ ...base, apron: { width: 1.2 } }, model)).toEqual([]);
    expect(validateSiteModel({ ...base, apron: { width: 5 } }, model).join()).toMatch(/apron/);
  });
});

describe("older projects", () => {
  const project = (yardData: unknown, ground?: unknown): ProjectModel =>
    ({
      schemaVersion: 1,
      id: "p",
      name: "p",
      house: model,
      site: { ...base, ...(ground !== undefined ? { ground: { finish: ground } } : {}) },
      yard: yardData,
    }) as unknown as ProjectModel;

  it("load without the new yard options: defaults, same look, no warnings", () => {
    const old = {
      lot: "sample",
      frontFence: "block-grill",
      boundaryFence: "chain-link",
      wallColor: "#ece5d6",
      gate: "grill-double",
      steelColor: "#1f2326",
      drain: "concrete",
      driveway: "concrete",
      paths: "pavers-brick-charcoal",
    };
    const p = project(old);
    const eff = effectiveYard(p);
    expect(eff.boundaryFence).toBe("chain-link"); // their saved choice is kept
    expect(eff.fenceHeight).toBe("5ft");
    expect(eff.yardSlab).toBe("none");
    expect(eff.pathWidth).toBe("as-drawn");
    expect(eff.sidePath).toBe("none");
    expect(projectWarnings(p)).toEqual([]);
    const s = applyYardOptions(p.site, model, eff);
    expect(s.fences!.find((f) => f.id === "fence-boundary")!.height).toBe(1.6);
    expect(s.pavements!.map((x) => x.id)).toEqual(["driveway"]);
  });

  it("warn (and fall back) for unknown new values and an unknown ground finish", () => {
    const p = project({ ...DEFAULT_YARD_OPTIONS, fenceHeight: "9ft", yardSlab: "marble" }, "astroturf");
    const w = projectWarnings(p);
    expect(w.some((x) => x.includes("fenceHeight"))).toBe(true);
    expect(w.some((x) => x.includes("yardSlab"))).toBe(true);
    expect(w.some((x) => x.includes("astroturf"))).toBe(true);
    expect(effectiveYard(p).fenceHeight).toBe("5ft");
  });
});

describe("slab edges", () => {
  it("face outward for either winding", () => {
    const sq: Vec2[] = [[0, 0], [2, 0], [2, 1], [0, 1]];
    for (const poly of [sq, [...sq].reverse()]) {
      const g = planPolygonSides(poly, 0.05);
      const pos = g.getAttribute("position");
      const nor = g.getAttribute("normal");
      expect(pos.count).toBe(4 * 6);
      for (let i = 0; i < pos.count; i += 3) {
        const cx = (pos.getX(i) + pos.getX(i + 1) + pos.getX(i + 2)) / 3;
        const cz = (pos.getZ(i) + pos.getZ(i + 1) + pos.getZ(i + 2)) / 3;
        const n = new THREE.Vector3(nor.getX(i), nor.getY(i), nor.getZ(i));
        const out = new THREE.Vector3(cx - 1, 0, cz - 0.5);
        expect(n.dot(out)).toBeGreaterThan(0);
        expect(Math.abs(n.y)).toBeLessThan(1e-9);
      }
      g.dispose();
    }
  });
});

describe("chain-link texture", () => {
  it("keeps the wire colour in see-through texels, so distant mipmaps don't darken to black", async () => {
    const { generateChainLink } = await import("../textures");
    const t = generateChainLink(64);
    let open = 0;
    let wires = 0;
    for (let i = 0; i < t.width * t.height; i++) {
      if (t.color[i * 4 + 3] === 0) {
        open++;
        expect(t.color[i * 4]).toBeGreaterThan(100);
      } else wires++;
    }
    expect(open).toBeGreaterThan(wires); // mostly holes
    expect(wires).toBeGreaterThan(0);
  });
});
