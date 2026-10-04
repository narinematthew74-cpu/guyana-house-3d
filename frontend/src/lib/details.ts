/**
 * Architectural detail derived from a HouseModel: window frames, glass and
 * sills, door linings and architraves, roof fascia / barge boards / ridge cap
 * and door steps. These are what make a massing model read as a real house,
 * and they are computed from the existing model, so its format is unchanged.
 *
 * Pure functions, no three.js: every item is a box with a centre, size
 * (local x = length, y = height, z = depth) and an Euler rotation applied in
 * "YXZ" order (yaw first, then tilt about the box's own x axis).
 */
import {
  type HouseModel,
  type Opening,
  type Vec2,
  openingSill,
} from "./houseModel";
import { type Vec3, boundsCenter, buildRoof, exteriorBounds, wallFrame } from "./geometry";
import { DEFAULT_GROUND_LEVEL } from "./projectModel";

export type DetailKind =
  | "window-frame"
  | "window-glass"
  | "window-sill"
  | "door-lining"
  | "architrave"
  | "fascia"
  | "barge-board"
  | "ridge-cap"
  | "step"
  | "guard-rail";

export interface DetailBox {
  id: string;
  kind: DetailKind;
  center: Vec3;
  size: Vec3;
  /** Euler angles [x, y, z] in radians, order "YXZ". */
  rotation: Vec3;
}

// Typical dimensions (m).
export const FRAME_WIDTH = 0.05; // aluminium window frame face width
export const FRAME_DEPTH = 0.06;
const MULLION_WIDTH = 0.04;
const GLASS_THICKNESS = 0.008;
const SILL_HEIGHT = 0.05;
const SILL_PROJECTION = 0.05; // beyond the outer wall face
const LINING = 0.035; // door jamb lining thickness
const ARCHITRAVE_WIDTH = 0.07;
const ARCHITRAVE_DEPTH = 0.015;
const FASCIA_HEIGHT = 0.2;
const BOARD_THICKNESS = 0.025;
const SHEET_OVERHANG = 0.05; // roof sheet projects past the fascia
const RIDGE_CAP_WIDTH = 0.18; // each leg of the bent ridging
const STEP_DEPTH = 0.36;
const STEP_EXTRA_WIDTH = 0.5;
/** The house slab extends this far past the outer wall face (see HouseScene). */
export const SLAB_PAD = 0.4;

export function buildOpeningDetails(model: HouseModel, groundLevel = DEFAULT_GROUND_LEVEL): DetailBox[] {
  const walls = new Map(model.walls.map((w) => [w.id, w]));
  const center = boundsCenter(exteriorBounds(model));
  const out: DetailBox[] = [];
  for (const o of model.openings) {
    const wall = walls.get(o.wallId);
    if (!wall) continue;
    const f = wallFrame(model, wall);
    // Which side of the wall is outside (+1 = along the wall normal).
    const mid: Vec2 = [(wall.start[0] + wall.end[0]) / 2, (wall.start[1] + wall.end[1]) / 2];
    const side = wall.exterior
      ? Math.sign((mid[0] - center[0]) * f.normal[0] + (mid[1] - center[1]) * f.normal[1]) || 1
      : 1;
    const place = (u: number, y: number, n: number): Vec3 => [
      f.start[0] + f.dir[0] * u + f.normal[0] * n,
      y,
      f.start[1] + f.dir[1] * u + f.normal[1] * n,
    ];
    const box = (id: string, kind: DetailKind, u: number, y: number, n: number, size: Vec3): DetailBox => ({
      id: `${o.id}:${id}`,
      kind,
      center: place(u, y, n),
      size,
      rotation: [0, f.rotationY, 0],
    });
    const a = o.offset - o.width / 2;
    const b = o.offset + o.width / 2;
    const bottom = openingSill(o);
    const top = bottom + o.height;
    const t = f.thickness;

    if (o.type === "window") {
      out.push(...windowDetails(o, a, b, bottom, top, t, side, box));
    } else {
      out.push(...doorDetails(o, a, b, top, t, box));
      if (wall.exterior) {
        // Step down from the slab edge to the ground outside the door.
        const n = side * (t / 2 + SLAB_PAD + STEP_DEPTH / 2);
        const stepTop = groundLevel / 2; // halfway between ground and floor
        out.push(
          box("step", "step", o.offset, (groundLevel + stepTop) / 2, n, [
            o.width + STEP_EXTRA_WIDTH,
            stepTop - groundLevel,
            STEP_DEPTH,
          ]),
        );
      }
    }
  }
  return out;
}

type BoxFn = (id: string, kind: DetailKind, u: number, y: number, n: number, size: Vec3) => DetailBox;

function windowDetails(
  o: Opening,
  a: number,
  b: number,
  bottom: number,
  top: number,
  t: number,
  side: number,
  box: BoxFn,
): DetailBox[] {
  const fw = FRAME_WIDTH;
  const fd = FRAME_DEPTH;
  // Aluminium windows sit towards the outside face of the wall.
  const plane = side * (t / 2 - fd / 2 - 0.02);
  const w = b - a;
  const h = top - bottom;
  const items: DetailBox[] = [
    box("head", "window-frame", o.offset, top - fw / 2, plane, [w, fw, fd]),
    box("bottom", "window-frame", o.offset, bottom + fw / 2, plane, [w, fw, fd]),
    box("jamb-a", "window-frame", a + fw / 2, (bottom + top) / 2, plane, [fw, h - 2 * fw, fd]),
    box("jamb-b", "window-frame", b - fw / 2, (bottom + top) / 2, plane, [fw, h - 2 * fw, fd]),
    box("glass", "window-glass", o.offset, (bottom + top) / 2, plane, [w - 2 * fw, h - 2 * fw, GLASS_THICKNESS]),
  ];
  if (w > 0.9) {
    // Meeting rail of a two-pane sliding window.
    items.push(box("mullion", "window-frame", o.offset, (bottom + top) / 2, plane, [MULLION_WIDTH, h - 2 * fw, fd + 0.01]));
  }
  // Projecting sill: from the frame out past the outer face of the wall.
  const outer = side * (t / 2 + SILL_PROJECTION);
  items.push(
    box("sill", "window-sill", o.offset, bottom - SILL_HEIGHT / 2, (plane + outer) / 2, [
      w + 0.12,
      SILL_HEIGHT,
      Math.abs(outer - plane) + fd / 2,
    ]),
  );
  // Interior architrave around the opening.
  items.push(...architrave("in", o.offset, a, b, bottom, top, -side * (t / 2 + ARCHITRAVE_DEPTH / 2), false, box));
  return items;
}

function doorDetails(o: Opening, a: number, b: number, top: number, t: number, box: BoxFn): DetailBox[] {
  const depth = t + 0.02;
  const items: DetailBox[] = [
    box("lining-a", "door-lining", a + LINING / 2, top / 2, 0, [LINING, top, depth]),
    box("lining-b", "door-lining", b - LINING / 2, top / 2, 0, [LINING, top, depth]),
    box("lining-head", "door-lining", o.offset, top - LINING / 2, 0, [b - a, LINING, depth]),
  ];
  for (const s of [1, -1]) {
    items.push(...architrave(s > 0 ? "p" : "n", o.offset, a, b, 0, top, s * (t / 2 + ARCHITRAVE_DEPTH / 2), true, box));
  }
  return items;
}

function architrave(
  tag: string,
  centerU: number,
  a: number,
  b: number,
  bottom: number,
  top: number,
  n: number,
  toFloor: boolean,
  box: BoxFn,
): DetailBox[] {
  const aw = ARCHITRAVE_WIDTH;
  const low = toFloor ? 0 : bottom - aw;
  const height = top + aw - low;
  return [
    box(`arch-${tag}-a`, "architrave", a - aw / 2, low + height / 2, n, [aw, height, ARCHITRAVE_DEPTH]),
    box(`arch-${tag}-b`, "architrave", b + aw / 2, low + height / 2, n, [aw, height, ARCHITRAVE_DEPTH]),
    box(`arch-${tag}-head`, "architrave", centerU, top + aw / 2, n, [b - a, aw, ARCHITRAVE_DEPTH]),
    ...(toFloor ? [] : [box(`arch-${tag}-foot`, "architrave", centerU, bottom - aw / 2, n, [b - a, aw, ARCHITRAVE_DEPTH])]),
  ];
}

/** Fascia boards along the eaves, barge boards up the gables, ridge cap. */
export function buildRoofTrim(model: HouseModel): DetailBox[] {
  const roof = buildRoof(model);
  const b = exteriorBounds(model);
  const oh = model.roof.overhang;
  const pitch = (model.roof.pitchDeg * Math.PI) / 180;
  const tan = Math.tan(pitch);
  const axis = roof.ridgeAxis;
  const [a0, a1, b0, b1] = axis === "x" ? [b.minX, b.maxX, b.minZ, b.maxZ] : [b.minZ, b.maxZ, b.minX, b.maxX];
  const am = (a0 + a1) / 2;
  const bm = (b0 + b1) / 2;
  const half = (b1 - b0) / 2;
  const length = a1 - a0 + 2 * oh;
  // Local frame: x along the ridge, z across it. For a z-axis ridge, a +90°
  // yaw maps local x → −z and local z → +x, which keeps the tilt sense.
  const yaw = axis === "x" ? 0 : Math.PI / 2;
  const toWorld = (a: number, y: number, bb: number): Vec3 => (axis === "x" ? [a, y, bb] : [bb, y, a]);
  const items: DetailBox[] = [];

  for (const s of [-1, 1]) {
    // Fascia: vertical board just inside the sheet edge.
    const bf = bm + s * (half + oh - SHEET_OVERHANG);
    const yTop = roof.eaveHeight + SHEET_OVERHANG * tan;
    items.push({
      id: `fascia:${s > 0 ? "p" : "n"}`,
      kind: "fascia",
      center: toWorld(am, yTop - FASCIA_HEIGHT / 2, bf + s * (BOARD_THICKNESS / 2)),
      size: [length, FASCIA_HEIGHT, BOARD_THICKNESS],
      rotation: [0, yaw, 0],
    });

    // Ridge cap: two narrow bent legs lying on the sheets either side.
    const rc = RIDGE_CAP_WIDTH;
    items.push({
      id: `ridge:${s > 0 ? "p" : "n"}`,
      kind: "ridge-cap",
      center: toWorld(am, roof.ridgeHeight - (rc / 2) * Math.sin(pitch) + 0.025, bm + s * (rc / 2) * Math.cos(pitch)),
      size: [length + 0.02, 0.006, rc],
      rotation: [s * pitch, yaw, 0],
    });

    // Barge boards: follow the roof edge from eave to ridge on each gable.
    const rafter = (half + oh) / Math.cos(pitch);
    for (const g of [-1, 1]) {
      const ag = g < 0 ? a0 - oh : a1 + oh;
      const midB = bm + s * (half + oh) / 2;
      const midY = (roof.eaveHeight + roof.ridgeHeight) / 2;
      items.push({
        id: `barge:${g > 0 ? "p" : "n"}:${s > 0 ? "p" : "n"}`,
        kind: "barge-board",
        center: toWorld(ag - g * (BOARD_THICKNESS / 2), midY - FASCIA_HEIGHT / 2 / Math.cos(pitch) + 0.02, midB),
        size: [BOARD_THICKNESS, FASCIA_HEIGHT, rafter],
        rotation: [s * pitch, yaw, 0],
      });
    }
  }
  return items;
}
