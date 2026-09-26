/**
 * Where the night lamps go (pure, testable; rendered by components/InteriorLights.tsx).
 * Plan-frame coordinates, like the HouseModel.
 */
import type { HouseModel, Vec2 } from "./houseModel";
import { wallLength, wallThickness } from "./houseModel";
import { exteriorBounds, labelPoint } from "./geometry";
import { MAX_DOOR_LIGHTS, MAX_ROOM_LIGHTS } from "./lighting";

export interface RoomLight {
  id: string;
  at: Vec2;
  y: number;
  scale: number;
  reach: number;
}

export function roomLights(model: HouseModel): RoomLight[] {
  const y = model.defaults.wallHeight - 0.35;
  return model.rooms
    .map((r) => ({ r, area: Math.abs(polygonArea(r.polygon)) }))
    .filter((x) => x.area > 0.5 && x.r.polygon.length >= 3)
    .sort((a, b) => b.area - a.area || a.r.id.localeCompare(b.r.id))
    .slice(0, MAX_ROOM_LIGHTS)
    .map(({ r, area }) => ({
      id: r.id,
      at: labelPoint(r.polygon),
      y,
      scale: Math.min(1.6, Math.max(0.6, area / 12)),
      reach: Math.max(5, Math.sqrt(area) * 2.4),
    }));
}

export interface DoorLight {
  id: string;
  at: Vec2;
  y: number;
  /** Unit vector pointing out of the house. */
  out: Vec2;
  yaw: number;
}

/** A lamp beside the hinge side of each exterior door, on the outside face, just above the door head. */
export function doorLights(model: HouseModel): DoorLight[] {
  const b = exteriorBounds(model);
  const center: Vec2 = [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
  const walls = new Map(model.walls.map((w) => [w.id, w]));
  const out: DoorLight[] = [];
  for (const o of model.openings) {
    if (o.type !== "door" || out.length >= MAX_DOOR_LIGHTS) continue;
    const w = walls.get(o.wallId);
    if (!w || !w.exterior) continue;
    const L = wallLength(w);
    const dir: Vec2 = [(w.end[0] - w.start[0]) / L, (w.end[1] - w.start[1]) / L];
    let n: Vec2 = [-dir[1], dir[0]];
    const mid: Vec2 = [w.start[0] + dir[0] * o.offset, w.start[1] + dir[1] * o.offset];
    if ((mid[0] - center[0]) * n[0] + (mid[1] - center[1]) * n[1] < 0) n = [-n[0], -n[1]];
    // Beside the door (towards the wall start), clamped onto the wall.
    const u = Math.max(0.2, o.offset - o.width / 2 - 0.3);
    const t = wallThickness(model, w) / 2 + 0.05;
    const at: Vec2 = [w.start[0] + dir[0] * u + n[0] * t, w.start[1] + dir[1] * u + n[1] * t];
    const y = Math.min(o.height + 0.25, model.defaults.wallHeight - 0.2);
    out.push({ id: `lamp-${o.id}`, at, y, out: n, yaw: Math.atan2(-dir[1], dir[0]) });
  }
  return out;
}

function polygonArea(p: Vec2[]): number {
  let s = 0;
  for (let i = 0; i < p.length; i++) {
    const a = p[i];
    const c = p[(i + 1) % p.length];
    s += a[0] * c[1] - c[0] * a[1];
  }
  return s / 2;
}
