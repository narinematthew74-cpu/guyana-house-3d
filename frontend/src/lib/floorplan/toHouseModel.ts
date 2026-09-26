/**
 * Detected plan features (plan metres) → the canonical HouseModel.
 * The one and only place imported geometry becomes a HouseModel.
 *
 * - Origin: shifted so the outer corner of the walls (exteriorBounds) is at
 *   (0, 0). Axes are not changed: plan +x = drawing right, plan +z =
 *   drawing down (docs/FLOOR_PLAN_IMPORT.md, "Coordinates").
 * - IDs are deterministic: walls w1…, doors d1…, windows win1…, rooms r1…,
 *   in geometric order.
 * - Values a floor plan does not contain (wall height, door/window heights,
 *   roof) come from explicit `ImportAssumptions` and are listed in
 *   `house.source.assumptions` for review — never silently.
 * - Openings that would fall off their wall or overlap another opening are
 *   dropped with a warning; the result is validated with validateHouseModel.
 */
import { type HouseModel, type HouseSource, type Opening, type Roof, type Room, type Vec2, type Wall, DEFAULT_WINDOW_SILL, validateHouseModel } from "../houseModel";
import type { DetectedOpening } from "./openings";
import type { DetectedRoom } from "./rooms";
import { type DetectedWall, WALL_RULES, wallOrder } from "./walls";
import { dot, round3, sub, unit } from "./planMath";

export interface ImportAssumptions {
  wallHeight: number;
  doorHeight: number;
  windowHeight: number;
  roof: Roof;
}

export const DEFAULT_IMPORT_ASSUMPTIONS: ImportAssumptions = {
  wallHeight: 2.7,
  doorHeight: 2.1,
  windowHeight: 1.2,
  roof: { type: "gable", pitchDeg: 25, overhang: 0.6, ridgeAxis: "auto" },
};

export interface FeatureSummary {
  walls: { id: string; rule: DetectedWall["rule"]; thickness: number; exterior: boolean }[];
  openings: { id: string; type: "door" | "window"; wall: string; rule: DetectedOpening["rule"]; bridged: boolean }[];
  rooms: { id: string; name: string; named: boolean; rule: DetectedRoom["rule"]; labels: string[] }[];
}

export interface HouseConversion {
  house: HouseModel;
  /** Plan metres → house coordinates is `p − origin`. */
  origin: Vec2;
  features: FeatureSummary;
  warnings: string[];
  errors: string[];
}

export function toHouseModel(
  input: { walls: DetectedWall[]; openings: DetectedOpening[]; rooms: DetectedRoom[]; exterior: boolean[] },
  meta: { id: string; name: string; source: Omit<HouseSource, "assumptions"> },
  assumptions: ImportAssumptions,
): HouseConversion {
  const warnings: string[] = [];
  const tol = WALL_RULES.tol;

  // Origin: outer corner of the walls, like exteriorBounds (end ± half thickness).
  let minX = Infinity;
  let minZ = Infinity;
  input.walls.forEach((w) => {
    for (const p of [w.start, w.end]) {
      minX = Math.min(minX, p[0] - w.thickness / 2);
      minZ = Math.min(minZ, p[1] - w.thickness / 2);
    }
  });
  const origin: Vec2 = Number.isFinite(minX) ? [minX, minZ] : [0, 0];
  const at = (p: Vec2): Vec2 => [round3(p[0] - origin[0]), round3(p[1] - origin[1])];

  // Deterministic wall order, then orient each wall so its doors' hinges are at the start side
  // (HouseModel hinges a door at offset − width/2).
  const order = input.walls.map((w, i) => ({ w, i })).sort((a, b) => wallOrder(a.w, b.w) || a.i - b.i);
  const wallId = new Map<number, string>();
  order.forEach(({ i }, k) => wallId.set(i, `w${k + 1}`));
  const oriented = new Map<number, { start: Vec2; end: Vec2 }>();
  for (const { w, i } of order) {
    const d = unit(sub(w.end, w.start));
    const doors = input.openings.filter((o) => o.type === "door" && o.wall === i);
    const hingeAtEnd = doors.filter((o) => dot(d, sub(o.a, o.b)) > 0).length;
    let flip = false;
    if (doors.length && hingeAtEnd === doors.length) flip = true;
    else if (hingeAtEnd > 0) warnings.push(`Wall ${wallId.get(i)} has doors hinged on opposite sides; HouseModel hinges all doors on one side, so ${hingeAtEnd} door(s) are shown hinged on the other jamb.`);
    oriented.set(i, flip ? { start: w.end, end: w.start } : { start: w.start, end: w.end });
  }

  // Default thickness = the most common one (mm), ties → thinner.
  const counts = new Map<number, number>();
  for (const w of input.walls) counts.set(round3(w.thickness), (counts.get(round3(w.thickness)) ?? 0) + 1);
  const defaultThickness = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0]?.[0] ?? 0;

  const walls: Wall[] = order.map(({ w, i }) => {
    const o = oriented.get(i)!;
    const t = round3(w.thickness);
    return { id: wallId.get(i)!, start: at(o.start), end: at(o.end), exterior: input.exterior[i] ?? false, ...(t !== defaultThickness ? { thickness: t } : {}) };
  });
  const byId = new Map(walls.map((w) => [w.id, w]));

  // Openings.
  type Placed = { o: DetectedOpening; wall: Wall; lo: number; hi: number };
  const placed: Placed[] = [];
  for (const o of input.openings) {
    const wall = byId.get(wallId.get(o.wall)!)!;
    const s: Vec2 = [wall.start[0] + origin[0], wall.start[1] + origin[1]];
    const e: Vec2 = [wall.end[0] + origin[0], wall.end[1] + origin[1]];
    const d = unit(sub(e, s));
    const L = Math.hypot(e[0] - s[0], e[1] - s[1]);
    let lo = Math.min(dot(d, sub(o.a, s)), dot(d, sub(o.b, s)));
    let hi = Math.max(dot(d, sub(o.a, s)), dot(d, sub(o.b, s)));
    if (lo < 0 && lo >= -tol) lo = 0;
    if (hi > L && hi <= L + tol) hi = L;
    if (lo < 0 || hi > L) {
      warnings.push(`A ${o.type} runs past the end of wall ${wall.id} and was not imported.`);
      continue;
    }
    placed.push({ o, wall, lo, hi });
  }
  placed.sort((a, b) => wallOrderIndex(a.wall.id) - wallOrderIndex(b.wall.id) || a.lo - b.lo);
  const openings: Opening[] = [];
  const summaries: FeatureSummary["openings"] = [];
  let doors = 0;
  let windows = 0;
  const lastByWall = new Map<string, number>();
  for (const p of placed) {
    const prevHi = lastByWall.get(p.wall.id);
    if (prevHi !== undefined && p.lo < prevHi - tol) {
      warnings.push(`A ${p.o.type} overlaps another opening on wall ${p.wall.id} and was not imported.`);
      continue;
    }
    lastByWall.set(p.wall.id, p.hi);
    const id = p.o.type === "door" ? `d${++doors}` : `win${++windows}`;
    const width = round3(p.hi - p.lo);
    const offset = round3((p.lo + p.hi) / 2);
    if (p.o.type === "door") {
      const d = unit(sub(p.wall.end, p.wall.start));
      const n: Vec2 = [-d[1], d[0]];
      const side = dot(n, sub(p.o.swingToward!, p.o.a));
      openings.push({ id, wallId: p.wall.id, type: "door", offset, width, height: assumptions.doorHeight, swing: side >= 0 ? 1 : -1 });
    } else {
      openings.push({ id, wallId: p.wall.id, type: "window", offset, width, height: assumptions.windowHeight });
    }
    summaries.push({ id, type: p.o.type, wall: p.wall.id, rule: p.o.rule, bridged: p.o.bridged });
  }

  // Rooms.
  let unnamed = 0;
  const rooms: Room[] = input.rooms.map((r, k) => ({ id: `r${k + 1}`, name: r.name ?? `Unnamed ${++unnamed}`, polygon: r.polygon.map(at) }));

  const assumptionList = [
    `Wall height ${assumptions.wallHeight} m (not in a floor plan)`,
    `Door height ${assumptions.doorHeight} m (not in a floor plan)`,
    `Window height ${assumptions.windowHeight} m and sill ${DEFAULT_WINDOW_SILL} m (not in a floor plan)`,
    `Roof: ${assumptions.roof.type}, ${assumptions.roof.pitchDeg}° pitch, ${assumptions.roof.overhang} m overhang (not in a floor plan)`,
  ];
  const house: HouseModel = {
    schemaVersion: 1,
    id: meta.id,
    name: meta.name,
    units: "meters",
    defaults: { wallHeight: assumptions.wallHeight, wallThickness: defaultThickness },
    walls,
    openings,
    rooms,
    roof: { ...assumptions.roof },
    source: { ...meta.source, assumptions: assumptionList },
  };
  const errors = input.walls.length ? validateHouseModel(house) : ["No walls were detected, so there is no house to import."];
  return {
    house,
    origin,
    features: {
      walls: order.map(({ w, i }) => ({ id: wallId.get(i)!, rule: w.rule, thickness: round3(w.thickness), exterior: input.exterior[i] ?? false })),
      openings: summaries,
      rooms: input.rooms.map((r, k) => ({ id: rooms[k].id, name: rooms[k].name, named: r.name !== null, rule: r.rule, labels: r.labels })),
    },
    warnings,
    errors,
  };
}

function wallOrderIndex(id: string): number {
  return Number(id.slice(1));
}
