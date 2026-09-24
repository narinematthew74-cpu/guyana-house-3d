"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { Surroundings } from "@/lib/surroundings";
import { walkwayQuads } from "@/lib/projectModel";
import { planPolygonGeometry } from "./meshUtils";

/**
 * Neighbouring buildings and roads from the project's `site.surroundings`
 * (already in site-frame metres). Deliberately abstract: plain massing
 * blocks and flat road strips, merged into two meshes (two draw calls) — it
 * shows what is around the lot, not what those buildings look like.
 */
export function SurroundingsScene({ surroundings, groundLevel }: { surroundings: Surroundings; groundLevel: number }) {
  const { buildings, roads } = useMemo(() => {
    const parts: THREE.BufferGeometry[] = [];
    for (const b of surroundings.buildings) {
      // Shape in XY with y = −z, extruded along +Z, then turned so +Z is up.
      const shape = new THREE.Shape(b.footprint.map(([x, z]) => new THREE.Vector2(x, -z)));
      const g = new THREE.ExtrudeGeometry(shape, { depth: b.height, bevelEnabled: false });
      g.rotateX(-Math.PI / 2);
      g.translate(0, groundLevel, 0);
      parts.push(g.index ? g.toNonIndexed() : g);
    }
    const roadParts: THREE.BufferGeometry[] = [];
    for (const r of surroundings.roads) {
      for (const q of walkwayQuads(r.points, r.width)) {
        const g = planPolygonGeometry(q);
        roadParts.push(g.index ? g.toNonIndexed() : g);
      }
    }
    const merge = (list: THREE.BufferGeometry[]) => {
      if (!list.length) return null;
      const m = mergeNonIndexed(list);
      list.forEach((g) => g.dispose());
      return m;
    };
    return { buildings: merge(parts), roads: merge(roadParts) };
  }, [surroundings, groundLevel]);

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
        <mesh name="surroundings:roads" geometry={roads} position={[0, groundLevel + 0.012, 0]} receiveShadow>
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
