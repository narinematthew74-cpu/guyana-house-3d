/** Day / night lighting presets and night-lamp placement (the renderer reads these). */
import { describe, expect, it } from "vitest";
import house from "../../data/sample-house.json";
import type { HouseModel } from "../houseModel";
import { LIGHTING, MAX_DOOR_LIGHTS, MAX_ROOM_LIGHTS, TIMES_OF_DAY, enuFromAngles } from "../lighting";
import { doorLights, roomLights } from "../interiorLights";
import { exteriorBounds, pointInPolygon } from "../geometry";
import { DEFAULT_SELECTION, MATERIAL_PRESETS, getPreset } from "../materials";

const model = house as unknown as HouseModel;
const luminance = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  const lin = (c: number) => ((c / 255) <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
  return 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
};

describe("lighting presets", () => {
  it("has a day and a night preset with unit key directions above the horizon", () => {
    expect(TIMES_OF_DAY).toEqual(["day", "night"]);
    for (const t of TIMES_OF_DAY) {
      const d = LIGHTING[t].key.direction;
      expect(Math.hypot(d.east, d.north, d.up)).toBeCloseTo(1, 9);
      expect(d.up).toBeGreaterThan(0.3);
    }
  });

  it("day is a low, warm sun: about 28° up, same north-east bearing as before", () => {
    const d = LIGHTING.day.key.direction;
    expect((Math.asin(d.up) * 180) / Math.PI).toBeCloseTo(28, 6);
    expect((Math.atan2(d.east, d.north) * 180) / Math.PI).toBeCloseTo(48.5, 6);
    const [r, , b] = [1, 3, 5].map((i) => parseInt(LIGHTING.day.key.color.slice(i, i + 2), 16));
    expect(r).toBeGreaterThan(b); // warm
  });

  it("exposure stays below 1 by day, so whites don't blow out", () => {
    expect(LIGHTING.day.exposure).toBeLessThan(1);
    expect(LIGHTING.day.indoorExposure).toBeGreaterThan(LIGHTING.day.exposure);
  });

  it("night is far darker than day, with a dark sky and warm interior light", () => {
    const n = LIGHTING.night;
    const d = LIGHTING.day;
    expect(n.key.intensity).toBeLessThan(d.key.intensity / 3);
    expect(luminance(n.sky.zenith)).toBeLessThan(0.01);
    expect(luminance(n.sky.zenith)).toBeLessThan(luminance(d.sky.zenith) / 20);
    expect(n.sky.stars).toBeGreaterThan(0);
    expect(d.sky.stars).toBe(0);
    expect(n.interior.roomIntensity).toBeGreaterThan(0);
    expect(n.interior.windowGlow).toBeGreaterThan(0);
    // No lamps by day (they would cost performance for nothing).
    expect(d.interior.roomIntensity).toBe(0);
    expect(d.interior.doorIntensity).toBe(0);
    expect(d.interior.windowGlow).toBe(0);
  });

  it("enuFromAngles follows compass conventions", () => {
    const e = enuFromAngles(90, 0);
    expect(e.east).toBeCloseTo(1, 9);
    expect(e.north).toBeCloseTo(0, 9);
    expect(enuFromAngles(0, 90).up).toBeCloseTo(1, 9);
  });
});

describe("night lamps", () => {
  it("one ceiling lamp per room (capped), inside the room, below the ceiling", () => {
    const lamps = roomLights(model);
    expect(lamps.length).toBe(Math.min(model.rooms.length, MAX_ROOM_LIGHTS));
    for (const l of lamps) {
      const room = model.rooms.find((r) => r.id === l.id)!;
      expect(pointInPolygon(l.at, room.polygon)).toBe(true);
      expect(l.y).toBeLessThan(model.defaults.wallHeight);
      expect(l.reach).toBeGreaterThanOrEqual(5);
    }
  });

  it("caps room lamps for big imported houses", () => {
    const rooms = Array.from({ length: 20 }, (_, i) => ({ id: `r${i}`, name: `R${i}`, polygon: [[i * 4, 0], [i * 4 + 4, 0], [i * 4 + 4, 4], [i * 4, 4]] as [number, number][] }));
    expect(roomLights({ ...model, rooms }).length).toBe(MAX_ROOM_LIGHTS);
  });

  it("door lamps sit outside exterior doors (capped)", () => {
    const lamps = doorLights(model);
    const exteriorDoors = model.openings.filter((o) => o.type === "door" && model.walls.find((w) => w.id === o.wallId)?.exterior);
    expect(lamps.length).toBe(Math.min(exteriorDoors.length, MAX_DOOR_LIGHTS));
    const b = exteriorBounds(model);
    for (const l of lamps) {
      const inside = l.at[0] > b.minX + 0.001 && l.at[0] < b.maxX - 0.001 && l.at[1] > b.minZ + 0.001 && l.at[1] < b.maxZ - 0.001;
      expect(inside).toBe(false); // on the outside face of the wall
      expect(Math.hypot(l.out[0], l.out[1])).toBeCloseTo(1, 9);
    }
  });
});

describe("wall paint defaults", () => {
  it("new projects start with a matte warm off-white, not brilliant white", () => {
    expect(DEFAULT_SELECTION.walls).toBe("acrylic-off-white");
    expect(getPreset("walls", DEFAULT_SELECTION.walls).roughness).toBeGreaterThan(0.85);
  });

  it("no wall paint reflects more than ~82 % (real white paint), so walls can't read as pure white", () => {
    for (const p of MATERIAL_PRESETS.walls) expect(luminance(p.color)).toBeLessThan(0.82);
  });

  it("painted roof sheets are a dielectric paint finish (colour isn't greyed out by metalness)", () => {
    const blue = getPreset("roof", "painted-blue");
    expect(blue.metalness).toBeLessThanOrEqual(0.1);
    expect(blue.roughness).toBeGreaterThan(0.3);
  });
});
