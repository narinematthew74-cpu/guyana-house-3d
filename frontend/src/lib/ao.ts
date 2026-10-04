/**
 * Baked ambient occlusion computed from the model.
 *
 * Real rooms are darker where walls meet the floor and in corners, and the
 * ground is darker where it meets the slab and under the eaves. Screen-space
 * AO would cost every frame and add noise; because the geometry is simple and
 * static we can compute these terms analytically once and hand them to the
 * materials as `aoMap`s (which darken only indirect / sky light, as real AO
 * does — direct sunlight and shadows are unaffected).
 *
 * Pure TypeScript, no three.js. Outputs are single-channel values stored in
 * RGBA byte buffers (three.js reads AO from the red channel).
 */
import type { HouseModel } from "./houseModel";
import { type HousePlacement, IDENTITY_PLACEMENT, isIdentityPlacement, siteToHouse } from "./placement";
import { type Blocker, buildBlockers, buildWallPieces, exteriorBounds } from "./geometry";
import { houseRoof } from "./storeys";
import { SLAB_PAD } from "./details";

export interface AOMap {
  width: number;
  height: number;
  data: Uint8Array;
  /** World rectangle covered: x from minX, z from minZ (meters). */
  minX: number;
  minZ: number;
  sizeX: number;
  sizeZ: number;
}

/** Distance from a point to a blocker's rectangular footprint (0 inside). */
export function distanceToBlocker(x: number, z: number, b: Blocker): number {
  const rx = x - b.center[0];
  const rz = z - b.center[1];
  const u = Math.abs(rx * b.dir[0] + rz * b.dir[1]) - b.halfLength;
  const v = Math.abs(-rx * b.dir[1] + rz * b.dir[0]) - b.halfThickness;
  return Math.hypot(Math.max(u, 0), Math.max(v, 0));
}

/**
 * Floor AO: each wall contributes `strength · e^(−d/radius)` of occlusion,
 * combined multiplicatively, so corners (two walls) come out darker than
 * a straight wall base, and doorways stay open.
 */
export function floorAO(model: HouseModel, pxPerMeter = 32, strength = 0.55, radius = 0.22): AOMap {
  const blockers = buildBlockers(buildWallPieces(model));
  const b = exteriorBounds(model);
  const sizeX = b.maxX - b.minX;
  const sizeZ = b.maxZ - b.minZ;
  const width = Math.max(4, Math.ceil(sizeX * pxPerMeter));
  const height = Math.max(4, Math.ceil(sizeZ * pxPerMeter));
  const data = new Uint8Array(width * height * 4);
  const reach = radius * 6;
  for (let j = 0; j < height; j++) {
    const z = b.minZ + ((j + 0.5) / height) * sizeZ;
    for (let i = 0; i < width; i++) {
      const x = b.minX + ((i + 0.5) / width) * sizeX;
      let visible = 1;
      for (const bl of blockers) {
        const d = distanceToBlocker(x, z, bl);
        if (d > reach) continue;
        visible *= 1 - strength * Math.exp(-d / radius);
      }
      writeGray(data, j * width + i, visible);
    }
  }
  return { width, height, data, minX: b.minX, minZ: b.minZ, sizeX, sizeZ };
}

/**
 * Wall AO as a vertical profile (1 × N, v = height in meters / wallHeight):
 * darker at the floor junction and just under the ceiling / eaves.
 */
export function wallAOProfile(wallHeight: number, samples = 128): { data: Uint8Array; height: number } {
  const data = new Uint8Array(samples * 4);
  for (let j = 0; j < samples; j++) {
    const y = ((j + 0.5) / samples) * wallHeight;
    const floor = 1 - 0.45 * Math.exp(-y / 0.22);
    const ceiling = 1 - 0.3 * Math.exp(-(wallHeight - y) / 0.28);
    writeGray(data, j, floor * ceiling);
  }
  return { data, height: samples };
}

/**
 * Ground AO around the house: a contact band where the ground meets the slab
 * edge, plus the reduced sky view under the roof overhang.
 */
export function groundAO(
  model: HouseModel,
  area: { minX: number; minZ: number; maxX: number; maxZ: number },
  pxPerMeter = 10,
  /** Where the house sits on the site; `area` and the map are in the site frame. */
  placement: HousePlacement = IDENTITY_PLACEMENT,
): AOMap {
  const b = exteriorBounds(model);
  const slab = { minX: b.minX - SLAB_PAD, maxX: b.maxX + SLAB_PAD, minZ: b.minZ - SLAB_PAD, maxZ: b.maxZ + SLAB_PAD };
  const roof = houseRoof(model); // the top floor's roof: its eaves set how far the shade reaches
  const oh = model.roof.overhang;
  const eave = { minX: b.minX - oh, maxX: b.maxX + oh, minZ: b.minZ - oh, maxZ: b.maxZ + oh };
  const sizeX = area.maxX - area.minX;
  const sizeZ = area.maxZ - area.minZ;
  const width = Math.max(4, Math.ceil(sizeX * pxPerMeter));
  const height = Math.max(4, Math.ceil(sizeZ * pxPerMeter));
  const data = new Uint8Array(width * height * 4);
  const wallDist = (x: number, z: number, r: typeof slab) =>
    Math.hypot(Math.max(r.minX - x, 0, x - r.maxX), Math.max(r.minZ - z, 0, z - r.maxZ));
  // Height of the eave above the ground sets how far its occlusion reaches.
  const identity = isIdentityPlacement(placement);
  const eaveReach = Math.max(0.5, (roof.eaveHeight + 0.15) * 0.6);
  for (let j = 0; j < height; j++) {
    const sz = area.minZ + ((j + 0.5) / height) * sizeZ;
    for (let i = 0; i < width; i++) {
      const sx = area.minX + ((i + 0.5) / width) * sizeX;
      const [x, z] = identity ? [sx, sz] : siteToHouse([sx, sz], placement);
      const dSlab = wallDist(x, z, slab);
      const dEave = wallDist(x, z, eave);
      const contact = 1 - 0.6 * Math.exp(-dSlab / 0.18);
      const overhang = 1 - 0.28 * Math.exp(-dEave / eaveReach);
      writeGray(data, j * width + i, contact * overhang);
    }
  }
  return { width, height, data, minX: area.minX, minZ: area.minZ, sizeX, sizeZ };
}

function writeGray(buf: Uint8Array, i: number, v: number) {
  const b = Math.round(Math.min(1, Math.max(0, v)) * 255);
  const o = i * 4;
  buf[o] = b;
  buf[o + 1] = b;
  buf[o + 2] = b;
  buf[o + 3] = 255;
}
