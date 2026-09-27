/**
 * Small three.js geometry helpers shared by the house and site renderers.
 * All texture coordinates are in meters so procedural textures tile at
 * real-world scale.
 */
import * as THREE from "three";
import type { BoxPiece } from "@/lib/geometry";
import type { Vec2 } from "@/lib/houseModel";

export function trianglesToGeometry(positions: number[], uvs: number[]): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.computeVertexNormals();
  return geometry;
}

/**
 * Box for a wall piece with UVs in meters, offset by the piece's position
 * along the wall and its height above the floor, so textures run
 * continuously across neighbouring pieces (around windows and doors).
 *
 * `uv1` carries the normalised height (0 at the floor, 1 at `wallHeight`)
 * for the baked wall ambient-occlusion profile. Top and bottom faces get a
 * neutral mid value so wall tops don't darken in the plan view.
 */
export function wallPieceGeometry(p: BoxPiece, wallHeight: number): THREE.BoxGeometry {
  // Neighbouring pieces meet at T-junctions (a full-height piece beside a
  // sill or lintel), which can show hairline cracks. Overlapping each piece
  // by a millimetre on both ends closes them; the overlap is invisible
  // because both pieces share the same continuous UVs and material.
  const OVERLAP = 0.001;
  const [baseLen, hgt, thk] = p.size;
  const len = baseLen + 2 * OVERLAP;
  const geometry = new THREE.BoxGeometry(len, hgt, thk);
  const uv = geometry.getAttribute("uv") as THREE.BufferAttribute;
  const dirX = Math.cos(p.rotationY);
  const dirZ = -Math.sin(p.rotationY);
  const u0 = p.center[0] * dirX + p.center[2] * dirZ - len / 2;
  const v0 = p.center[1] - hgt / 2;
  // BoxGeometry face order: +x, −x, +y, −y, +z, −z (4 vertices each).
  const faces: [number, number, number, number][] = [
    [thk, hgt, 0, v0],
    [thk, hgt, 0, v0],
    [len, thk, u0, 0],
    [len, thk, u0, 0],
    [len, hgt, u0, v0],
    [len, hgt, u0, v0],
  ];
  const uv1 = new Float32Array(24 * 2);
  for (let f = 0; f < 6; f++) {
    const [su, sv, ou, ov] = faces[f];
    const vertical = f !== 2 && f !== 3;
    for (let k = 0; k < 4; k++) {
      const i = f * 4 + k;
      // The −z face runs right-to-left; flip it so both faces share direction.
      const u = f === 5 ? 1 - uv.getX(i) : uv.getX(i);
      const y = uv.getY(i);
      uv.setXY(i, ou + u * su, ov + y * sv);
      uv1[i * 2] = 0;
      uv1[i * 2 + 1] = vertical ? (v0 + y * hgt) / wallHeight : 0.5;
    }
  }
  uv.needsUpdate = true;
  geometry.setAttribute("uv1", new THREE.BufferAttribute(uv1, 2));
  return geometry;
}

/** Plain box with per-face UVs scaled to meters and a neutral `uv1`. */
export function meterBoxGeometry(size: [number, number, number]): THREE.BoxGeometry {
  const [w, h, d] = size;
  const geometry = new THREE.BoxGeometry(w, h, d);
  const uv = geometry.getAttribute("uv") as THREE.BufferAttribute;
  const dims: [number, number][] = [
    [d, h],
    [d, h],
    [w, d],
    [w, d],
    [w, h],
    [w, h],
  ];
  for (let f = 0; f < 6; f++) {
    for (let k = 0; k < 4; k++) {
      const i = f * 4 + k;
      uv.setXY(i, uv.getX(i) * dims[f][0], uv.getY(i) * dims[f][1]);
    }
  }
  uv.needsUpdate = true;
  const uv1 = new Float32Array(24 * 2).fill(0.5);
  geometry.setAttribute("uv1", new THREE.BufferAttribute(uv1, 2));
  return geometry;
}

/**
 * Plan polygon ([x, z] points, optional holes) → horizontal surface at y = 0
 * facing up, with UVs = (x, −z) in meters.
 */
export function planPolygonGeometry(outline: Vec2[], holes: Vec2[][] = []): THREE.BufferGeometry {
  // Shape lives in the XY plane; rotating −90° about X maps (x, y) → (x, 0, −y),
  // so feed it (x, −z) to land back on (x, 0, z).
  const toShape = (pts: Vec2[]) => pts.map(([x, z]) => new THREE.Vector2(x, -z));
  const shape = new THREE.Shape(toShape(outline));
  for (const h of holes) shape.holes.push(new THREE.Path(toShape(h)));
  const geometry = new THREE.ShapeGeometry(shape);
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

/**
 * The vertical sides of a slab whose top is `outline` at y = 0: one quad per
 * edge from y = 0 down to −depth, facing out of the polygon (either winding).
 * UVs in meters: u along the perimeter, v = height.
 */
export function planPolygonSides(outline: Vec2[], depth: number): THREE.BufferGeometry {
  const positions: number[] = [];
  const uvs: number[] = [];
  let area = 0;
  for (let i = 0; i < outline.length; i++) {
    const [x0, z0] = outline[i];
    const [x1, z1] = outline[(i + 1) % outline.length];
    area += x0 * z1 - x1 * z0;
  }
  let u = 0;
  for (let i = 0; i < outline.length; i++) {
    let a = outline[i];
    let b = outline[(i + 1) % outline.length];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (len < 1e-6) continue;
    // Wind each quad so its normal points out of the polygon (checked in
    // meshUtils.test.ts for both windings).
    if (area > 0) [a, b] = [b, a];
    const quad: [number, number, number, number, number][] = [
      [a[0], 0, a[1], u, depth],
      [b[0], -depth, b[1], u + len, 0],
      [b[0], 0, b[1], u + len, depth],
      [a[0], 0, a[1], u, depth],
      [a[0], -depth, a[1], u, 0],
      [b[0], -depth, b[1], u + len, 0],
    ];
    for (const [x, y, z, uu, vv] of quad) {
      positions.push(x, y, z);
      uvs.push(uu, vv);
    }
    u += len;
  }
  return trianglesToGeometry(positions, uvs);
}
