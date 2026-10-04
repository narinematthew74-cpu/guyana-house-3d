/**
 * DesignObjects: the things a user can point at and edit (a wall, a window,
 * the roof, a fence run, the driveway…), derived from the structured
 * ProjectModel — never from Three.js meshes. Each object has a stable
 * reference (kind + id), a label, the level it belongs to, and simple pick
 * shapes (oriented boxes and horizontal areas) in the site frame, so hover
 * and selection work the same whatever the renderer draws.
 *
 * This is the integration point for the future AI: once plans are
 * interpreted into the ProjectModel, their objects appear here and become
 * selectable/editable without any renderer changes. Object kinds that the
 * model can't express yet are listed in FUTURE_DESIGN_OBJECT_KINDS.
 *
 * Pure functions, no three.js.
 */
import type { HouseModel, Vec2 } from "./houseModel";
import { openingSill } from "./houseModel";
import type { Vec3 } from "./geometry";
import { exteriorBounds, wallFrame } from "./geometry";
import { houseFloors, houseRoof } from "./storeys";
import { type HousePlacement, houseToSite, placementRotationY } from "./placement";
import { type SiteModel, polylineLength, walkwayQuads } from "./projectModel";
import { SLAB_PAD } from "./details";
import { segments } from "./yard";
import type { LevelId } from "./levels";
import { pointInPolygon } from "./geometry";

export type DesignObjectKind =
  | "wall"
  | "window"
  | "door"
  | "roof"
  | "room"
  | "fence"
  | "gate"
  | "drain"
  | "bridge"
  | "driveway"
  | "slab"
  | "path"
  | "apron"
  | "lot";

/** Kinds the product will support once the model can describe them. */
export const FUTURE_DESIGN_OBJECT_KINDS = ["floor", "ceiling", "stair", "railing", "column", "beam", "plant", "tree", "outdoor-structure"] as const;

export const DESIGN_OBJECT_LABELS: Record<DesignObjectKind, string> = {
  wall: "Wall",
  window: "Window",
  door: "Door",
  roof: "Roof",
  room: "Room",
  fence: "Fence",
  gate: "Gate",
  drain: "Drain",
  bridge: "Bridge",
  driveway: "Driveway",
  slab: "Concrete slab",
  path: "Path",
  apron: "Apron",
  lot: "Lot",
};

export interface DesignObjectRef {
  kind: DesignObjectKind;
  id: string;
}

export type PickShape =
  | { type: "box"; center: Vec3; size: Vec3; rotationY: number }
  | { type: "area"; y: number; polygon: Vec2[]; holes?: Vec2[][] };

export interface DesignObject {
  ref: DesignObjectRef;
  label: string;
  /** Building level, or "site" for yard / lot objects. */
  level: LevelId | "site";
  shapes: PickShape[];
}

export interface DesignObjectInput {
  house: HouseModel;
  placement: HousePlacement;
  /** The resolved site layout (after applyYardOptions). */
  site: SiteModel;
  showRoof: boolean;
  showFences: boolean;
}

export const sameRef = (a: DesignObjectRef | null | undefined, b: DesignObjectRef | null | undefined) =>
  Boolean(a && b && a.kind === b.kind && a.id === b.id);

/** Every selectable object of the project, house first, then the site. */
export function collectDesignObjects({ house, placement, site, showRoof, showFences }: DesignObjectInput): DesignObject[] {
  const out: DesignObject[] = [];
  const rot = placementRotationY(placement);
  const toSite = (p: Vec2) => houseToSite(p, placement);
  const box = (center: Vec2, y: number, size: Vec3, rotationY: number): PickShape => {
    const [x, z] = toSite(center);
    return { type: "box", center: [x, y, z], size, rotationY: rotationY + rot };
  };
  const y0 = site.groundLevel;

  // ── House ─────────────────────────────────────────────────────────────
  const walls = new Map(house.walls.map((w) => [w.id, w]));
  for (const w of house.walls) {
    const f = wallFrame(house, w);
    const mid: Vec2 = [f.start[0] + (f.dir[0] * f.length) / 2, f.start[1] + (f.dir[1] * f.length) / 2];
    out.push({
      ref: { kind: "wall", id: w.id },
      label: w.exterior ? "Exterior wall" : "Interior wall",
      level: "ground",
      shapes: [box(mid, f.height / 2, [f.length + f.thickness, f.height, f.thickness], f.rotationY)],
    });
  }
  for (const o of house.openings) {
    const w = walls.get(o.wallId);
    if (!w) continue;
    const f = wallFrame(house, w);
    const at: Vec2 = [f.start[0] + f.dir[0] * o.offset, f.start[1] + f.dir[1] * o.offset];
    const sill = openingSill(o);
    // A little thicker than the wall, so the opening wins over the wall around it.
    out.push({
      ref: { kind: o.type, id: o.id },
      label: o.type === "door" ? "Door" : "Window",
      level: "ground",
      shapes: [box(at, sill + o.height / 2, [o.width, o.height, f.thickness + 0.06], f.rotationY)],
    });
  }
  for (const r of house.rooms) {
    out.push({ ref: { kind: "room", id: r.id }, label: r.name || "Room", level: "ground", shapes: [{ type: "area", y: 0.01, polygon: r.polygon.map(toSite) }] });
  }
  const top = houseFloors(house).at(-1)!;
  if (showRoof && top.model.walls.some((w) => w.exterior)) {
    const b = exteriorBounds(top.model);
    const roof = houseRoof(house);
    const oh = house.roof.overhang;
    const c: Vec2 = [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
    const bottom = roof.eaveHeight - 0.05;
    out.push({
      ref: { kind: "roof", id: "roof" },
      label: "Roof",
      level: "ground",
      shapes: [box(c, (bottom + roof.ridgeHeight + 0.05) / 2, [b.maxX - b.minX + 2 * oh, roof.ridgeHeight + 0.05 - bottom, b.maxZ - b.minZ + 2 * oh], 0)],
    });
  }

  // ── Site ──────────────────────────────────────────────────────────────
  const fenceLabel: Record<string, string> = { "fence-front": "Front fence", "fence-boundary": "Side & back fence" };
  if (showFences) {
    for (const run of site.fences ?? []) {
      const shapes: PickShape[] = segments(run.points).map((s) => ({
        type: "box",
        center: [s.a[0] + (s.dir[0] * s.length) / 2, y0 + (run.height + 0.2) / 2, s.a[1] + (s.dir[1] * s.length) / 2],
        size: [s.length, run.height + 0.2, 0.3],
        rotationY: s.rotationY,
      }));
      out.push({ ref: { kind: "fence", id: run.id }, label: fenceLabel[run.id] ?? "Fence", level: "site", shapes });
    }
    for (const g of site.gates ?? []) {
      const run = (site.fences ?? []).find((f) => f.id === g.fenceId);
      if (!run) continue;
      const s = segments(run.points).find((x) => g.offset >= x.startOffset - 1e-6 && g.offset <= x.startOffset + x.length + 1e-6);
      if (!s) continue;
      const u = g.offset - s.startOffset;
      const h = Math.max(run.height, 1.8);
      out.push({
        ref: { kind: "gate", id: g.id },
        label: g.style === "opening" ? "Driveway opening" : g.style === "grill-single" ? "Pedestrian gate" : "Driveway gate",
        level: "site",
        // Thicker than the fence, so the gate wins where they overlap.
        shapes: [{ type: "box", center: [s.a[0] + s.dir[0] * u, y0 + (h + 0.2) / 2, s.a[1] + s.dir[1] * u], size: [g.width + 0.3, h + 0.2, 0.5], rotationY: s.rotationY }],
      });
    }
  }
  if (site.drain) {
    const d = site.drain;
    const [s] = segments(d.line);
    if (s) {
      const outer = d.width + (d.kind === "concrete" ? 0.2 : 0);
      const mid: Vec3 = [s.a[0] + (s.dir[0] * s.length) / 2, y0 - d.depth / 2 + 0.025, s.a[1] + (s.dir[1] * s.length) / 2];
      out.push({ ref: { kind: "drain", id: "drain" }, label: d.kind === "concrete" ? "Street drain (concrete)" : "Street drain (earth)", level: "site", shapes: [{ type: "box", center: mid, size: [s.length, d.depth + 0.05, outer], rotationY: s.rotationY }] });
      for (const b of d.bridges) {
        const at: Vec3 = [s.a[0] + s.dir[0] * b.offset, y0 + 0.02, s.a[1] + s.dir[1] * b.offset];
        out.push({ ref: { kind: "bridge", id: b.id }, label: "Drain bridge", level: "site", shapes: [{ type: "box", center: at, size: [b.width, 0.2, outer + 0.6], rotationY: s.rotationY }] });
      }
    }
  }
  for (const p of site.pavements ?? []) {
    const isSlab = p.id.startsWith("slab-");
    out.push({
      ref: { kind: isSlab ? "slab" : "driveway", id: p.id },
      label: p.id === "slab-front" ? "Front yard slab" : p.id === "slab-back" ? "Back slab" : isSlab ? "Concrete slab" : "Driveway",
      level: "site",
      shapes: [{ type: "area", y: y0 + (isSlab ? 0.045 : 0.065), polygon: p.polygon }],
    });
  }
  for (const w of site.walkways) {
    out.push({
      ref: { kind: "path", id: w.id },
      label: w.id.startsWith("walk-side") ? "Side path" : "Path",
      level: "site",
      shapes: walkwayQuads(w.points, w.width).map((q) => ({ type: "area" as const, y: y0 + 0.06, polygon: q })),
    });
  }
  if (site.apron.width > 0 && house.walls.some((w) => w.exterior)) {
    const b = exteriorBounds(house);
    const e = SLAB_PAD + site.apron.width;
    const rect = (d: number): Vec2[] => [
      [b.minX - d, b.minZ - d],
      [b.maxX + d, b.minZ - d],
      [b.maxX + d, b.maxZ + d],
      [b.minX - d, b.maxZ + d],
    ];
    out.push({ ref: { kind: "apron", id: "apron" }, label: "Apron", level: "site", shapes: [{ type: "area", y: y0 + 0.05, polygon: rect(e).map(toSite), holes: [rect(SLAB_PAD).map(toSite)] }] });
  }
  out.push({ ref: { kind: "lot", id: "lot" }, label: "Lot", level: "site", shapes: [{ type: "area", y: y0, polygon: site.lot.polygon }] });
  return out;
}

/** Length of a fence / path etc., for the inspector. */
export function objectLength(site: SiteModel, ref: DesignObjectRef): number | null {
  if (ref.kind === "fence") {
    const f = (site.fences ?? []).find((x) => x.id === ref.id);
    return f ? polylineLength(f.points) : null;
  }
  if (ref.kind === "path") {
    const w = site.walkways.find((x) => x.id === ref.id);
    return w ? polylineLength(w.points) : null;
  }
  return null;
}

export interface PickHit {
  object: DesignObject;
  distance: number;
  point: Vec3;
}

/** The nearest object a ray hits (origin + t·dir, t > 0), or null. */
export function pickDesignObject(objects: DesignObject[], origin: Vec3, dir: Vec3): PickHit | null {
  let best: PickHit | null = null;
  for (const object of objects) {
    for (const s of object.shapes) {
      const t = s.type === "box" ? rayBox(origin, dir, s) : rayArea(origin, dir, s);
      if (t !== null && (!best || t < best.distance - 1e-6)) {
        best = { object, distance: t, point: [origin[0] + dir[0] * t, origin[1] + dir[1] * t, origin[2] + dir[2] * t] };
      }
    }
  }
  return best;
}

/** Ray vs oriented box (rotated about +y like THREE.Object3D.rotation.y). */
function rayBox(o: Vec3, d: Vec3, b: Extract<PickShape, { type: "box" }>): number | null {
  const c = Math.cos(b.rotationY);
  const s = Math.sin(b.rotationY);
  // World → box-local: rotate by −rotationY about y.
  const toLocal = (x: number, z: number): [number, number] => [x * c - z * s, x * s + z * c];
  const [ox, oz] = toLocal(o[0] - b.center[0], o[2] - b.center[2]);
  const [dx, dz] = toLocal(d[0], d[2]);
  const lo = [ox, o[1] - b.center[1], oz];
  const ld = [dx, d[1], dz];
  let t0 = -Infinity;
  let t1 = Infinity;
  for (let i = 0; i < 3; i++) {
    const h = b.size[i] / 2;
    if (Math.abs(ld[i]) < 1e-12) {
      if (lo[i] < -h || lo[i] > h) return null;
      continue;
    }
    let a = (-h - lo[i]) / ld[i];
    let e = (h - lo[i]) / ld[i];
    if (a > e) [a, e] = [e, a];
    t0 = Math.max(t0, a);
    t1 = Math.min(t1, e);
    if (t0 > t1) return null;
  }
  if (t1 < 0) return null;
  return t0 >= 0 ? t0 : null; // camera inside a box: ignore that box
}

/** Ray vs a horizontal polygon (hit from either side). */
function rayArea(o: Vec3, d: Vec3, a: Extract<PickShape, { type: "area" }>): number | null {
  if (Math.abs(d[1]) < 1e-9) return null;
  const t = (a.y - o[1]) / d[1];
  if (!(t > 0)) return null;
  const p: Vec2 = [o[0] + d[0] * t, o[2] + d[2] * t];
  if (!pointInPolygon(p, a.polygon)) return null;
  if (a.holes?.some((h) => pointInPolygon(p, h))) return null;
  return t;
}
