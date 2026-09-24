"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { Surroundings } from "@/lib/surroundings";
import type { Vec2 } from "@/lib/houseModel";
import { type TerrainData, heightAt } from "@/lib/terrain";

/**
 * Neighbouring buildings and roads from the project's `site.surroundings`
 * (already in site-frame metres). Deliberately abstract: plain massing
 * blocks and flat road strips, merged into two meshes (two draw calls) — it
 * shows what is around the lot, not what those buildings look like.
 */
export function SurroundingsScene({
  surroundings,
  groundLevel,
  terrain,
}: {
  surroundings: Surroundings;
  groundLevel: number;
  /** DEM terrain, if loaded: buildings sit on it and roads follow it. */
  terrain?: TerrainData | null;
}) {
  const dem = terrain?.kind === "dem";
  const { buildings, roads } = useMemo(() => {
    const parts: THREE.BufferGeometry[] = [];
    for (const b of surroundings.buildings) {
      // Shape in XY with y = −z, extruded along +Z, then turned so +Z is up.
      const shape = new THREE.Shape(b.footprint.map(([x, z]) => new THREE.Vector2(x, -z)));
      // On DEM terrain, sink the base 0.3 m below the lowest corner so it never floats.
      const base = dem ? Math.min(...b.footprint.map((p) => heightAt(terrain!, p))) - 0.3 : groundLevel;
      const g = new THREE.ExtrudeGeometry(shape, { depth: b.height + (dem ? 0.3 : 0), bevelEnabled: false });
      g.rotateX(-Math.PI / 2);
      g.translate(0, base, 0);
      parts.push(g.index ? g.toNonIndexed() : g);
    }
    const roadParts: THREE.BufferGeometry[] = [];
    const y = (p: Vec2) => (dem ? heightAt(terrain!, p) : groundLevel) + 0.012;
    for (const r of surroundings.roads) roadParts.push(roadStrip(r.points, r.width, y, dem ? 4 : Infinity));
    const merge = (list: THREE.BufferGeometry[]) => {
      if (!list.length) return null;
      const m = mergeNonIndexed(list);
      list.forEach((g) => g.dispose());
      return m;
    };
    return { buildings: merge(parts), roads: merge(roadParts) };
  }, [surroundings, groundLevel, terrain, dem]);

  useEffect(
    () => () => {
      buildings?.dispose();
      roads?.dispose();
    },
    [buildings, roads],
  );

  return (
    <group name="surroundings">
      {buildings && (
        <mesh name="surroundings:buildings" geometry={buildings} castShadow receiveShadow>
          <meshStandardMaterial color="#d8d2c6" roughness={0.9} metalness={0} />
        </mesh>
      )}
      {roads && (
        <mesh name="surroundings:roads" geometry={roads} receiveShadow>
          <meshStandardMaterial color="#4a4d50" roughness={0.95} metalness={0} polygonOffset polygonOffsetFactor={-1} />
        </mesh>
      )}
    </group>
  );
}

/** Concatenate non-indexed geometries' position/normal/uv into one geometry. */
function mergeNonIndexed(list: THREE.BufferGeometry[]): THREE.BufferGeometry {
  const names = ["position", "normal", "uv"] as const;
  const out = new THREE.BufferGeometry();
  for (const name of names) {
    const size = name === "uv" ? 2 : 3;
    const total = list.reduce((n, g) => n + (g.getAttribute("position")?.count ?? 0), 0);
    const data = new Float32Array(total * size);
    let offset = 0;
    for (const g of list) {
      const count = g.getAttribute("position").count;
      const attr = g.getAttribute(name);
      if (attr) data.set((attr.array as Float32Array).subarray(0, count * size), offset);
      offset += count * size;
    }
    out.setAttribute(name, new THREE.BufferAttribute(data, size));
  }
  if (!list.every((g) => g.getAttribute("normal"))) out.computeVertexNormals();
  out.computeBoundingSphere();
  return out;
}

/**
 * A flat road strip along a centreline, split into pieces no longer than
 * `maxStep` metres so it can follow terrain; `y` gives the height at a point.
 */
function roadStrip(points: Vec2[], width: number, y: (p: Vec2) => number, maxStep: number): THREE.BufferGeometry {
  const pos: number[] = [];
  const nrm: number[] = [];
  const uv: number[] = [];
  const half = width / 2;
  for (let i = 0; i + 1 < points.length; i++) {
    const [x0, z0] = points[i];
    const [x1, z1] = points[i + 1];
    const len = Math.hypot(x1 - x0, z1 - z0);
    if (len < 1e-6) continue;
    const nx = (-(z1 - z0) / len) * half;
    const nz = ((x1 - x0) / len) * half;
    const steps = Math.max(1, Math.ceil(len / maxStep));
    for (let s = 0; s < steps; s++) {
      const a: Vec2 = [x0 + ((x1 - x0) * s) / steps, z0 + ((z1 - z0) * s) / steps];
      const b: Vec2 = [x0 + ((x1 - x0) * (s + 1)) / steps, z0 + ((z1 - z0) * (s + 1)) / steps];
      const q: Vec2[] = [
        [a[0] + nx, a[1] + nz],
        [a[0] - nx, a[1] - nz],
        [b[0] - nx, b[1] - nz],
        [b[0] + nx, b[1] + nz],
      ];
      const v = q.map((p) => [p[0], y(p), p[1]]);
      // Two triangles, wound so they face up whichever way the road runs.
      for (const [i0, i1, i2] of upward(v)) {
        for (const k of [i0, i1, i2]) {
          pos.push(...v[k]);
          nrm.push(0, 1, 0);
          uv.push(v[k][0], -v[k][2]);
        }
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(nrm, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  return g;
}

function upward(v: number[][]): [number, number, number][] {
  const tris: [number, number, number][] = [
    [0, 1, 2],
    [0, 2, 3],
  ];
  return tris.map(([a, b, c]) => {
    const ux = v[b][0] - v[a][0];
    const uz = v[b][2] - v[a][2];
    const wx = v[c][0] - v[a][0];
    const wz = v[c][2] - v[a][2];
    // y of (u × w) = uz·wx − ux·wz; positive = faces up.
    return uz * wx - ux * wz > 0 ? [a, b, c] : [a, c, b];
  });
}
