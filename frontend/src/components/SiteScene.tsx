"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import { type SiteModel, walkwayQuads } from "@/lib/projectModel";
import { exteriorBounds } from "@/lib/geometry";
import { SLAB_PAD, buildOpeningDetails } from "@/lib/details";
import { groundAO } from "@/lib/ao";
import { SITE_PRESETS } from "@/lib/materials";
import {
  applyBase,
  applyMaps,
  getSurfaceMaps,
  installMacroVariation,
  macroNoiseTexture,
  worldAOTexture,
} from "./surfaceMaterials";
import { DetailMeshes } from "./HouseScene";
import { meterBoxGeometry, planPolygonGeometry } from "./meshUtils";

const GROUND_EXTENT = 400; // m, fades into the haze
const MACRO_TILE = 60; // m, size of the large-scale grass colour variation
const GRASS_TILE = 3; // m, tile size of the grass texture (see textures.ts)
const EDGING = { width: 0.12, height: 0.06 };

/**
 * The yard: lawn out to the horizon, a concrete apron around the house, the
 * walkways, door steps and a low concrete edging along the lot boundary.
 * Everything is placed in the house's plan coordinate frame (see
 * projectModel.ts); the lot and ground get baked contact / eave occlusion.
 */
export function SiteScene({ site, house }: { site: SiteModel; house: HouseModel }) {
  const gl = useThree((s) => s.gl);
  const y0 = site.groundLevel;

  const layout = useMemo(() => {
    const b = exteriorBounds(house);
    const slab: Vec2[] = rect(b.minX - SLAB_PAD, b.minZ - SLAB_PAD, b.maxX + SLAB_PAD, b.maxZ + SLAB_PAD);
    const aw = site.apron.width;
    const apronOuter: Vec2[] = rect(
      b.minX - SLAB_PAD - aw,
      b.minZ - SLAB_PAD - aw,
      b.maxX + SLAB_PAD + aw,
      b.maxZ + SLAB_PAD + aw,
    );
    const lot = site.lot.polygon;
    const lx = lot.map((p) => p[0]);
    const lz = lot.map((p) => p[1]);
    const lotBox = { minX: Math.min(...lx), maxX: Math.max(...lx), minZ: Math.min(...lz), maxZ: Math.max(...lz) };
    const center: Vec2 = [(lotBox.minX + lotBox.maxX) / 2, (lotBox.minZ + lotBox.maxZ) / 2];
    const h = GROUND_EXTENT / 2;
    const aoArea = {
      minX: lotBox.minX - 3,
      minZ: lotBox.minZ - 3,
      maxX: lotBox.maxX + 3,
      maxZ: lotBox.maxZ + 3,
    };
    return {
      ground: planPolygonGeometry(rect(center[0] - h, center[1] - h, center[0] + h, center[1] + h)),
      apron: aw > 0 ? planPolygonGeometry(apronOuter, [slab]) : null,
      walkways: site.walkways.flatMap((w) => walkwayQuads(w.points, w.width)).map((q) => planPolygonGeometry(q)),
      edging: lot.map((p, i) => edgeBox(p, lot[(i + 1) % lot.length])),
      aoArea,
    };
  }, [house, site]);

  const steps = useMemo(
    () => buildOpeningDetails(house, y0).filter((d) => d.kind === "step"),
    [house, y0],
  );

  const ao = useMemo(() => worldAOTexture(groundAO(house, layout.aoArea)), [house, layout]);
  const macro = useMemo(() => macroNoiseTexture(), []);

  const mats = useMemo(() => {
    const grass = new THREE.MeshStandardMaterial({ name: "grass", aoMap: ao });
    installMacroVariation(grass, macro, GRASS_TILE / MACRO_TILE);
    return {
      grass,
      // Flat concrete shares the ground's baked occlusion.
      concrete: new THREE.MeshStandardMaterial({ name: "site-concrete", aoMap: ao }),
      // Boxes (steps, edging) have face-local UVs, so no world AO on them.
      concreteBox: new THREE.MeshStandardMaterial({ name: "site-concrete-box" }),
    };
  }, [ao, macro]);

  useEffect(() => {
    const anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    const g = SITE_PRESETS.grass;
    const c = SITE_PRESETS.concrete;
    applyBase(mats.grass, g);
    applyBase(mats.concrete, c);
    applyBase(mats.concreteBox, c);
    const t = window.setTimeout(() => {
      applyMaps(mats.grass, g, getSurfaceMaps(g, anisotropy));
      const cm = getSurfaceMaps(c, anisotropy);
      applyMaps(mats.concrete, c, cm);
      applyMaps(mats.concreteBox, c, cm);
    }, 120);
    return () => window.clearTimeout(t);
  }, [mats, gl]);

  useEffect(
    () => () => {
      Object.values(mats).forEach((m) => m.dispose());
      ao.dispose();
      macro.dispose();
    },
    [mats, ao, macro],
  );

  return (
    <group name="site">
      <mesh name="site:ground" geometry={layout.ground} material={mats.grass} position={[0, y0, 0]} receiveShadow />
      {layout.apron && (
        <mesh name="site:apron" geometry={layout.apron} material={mats.concrete} position={[0, y0 + 0.02, 0]} receiveShadow />
      )}
      {layout.walkways.map((g, i) => (
        <mesh key={i} name={`site:walkway:${i}`} geometry={g} material={mats.concrete} position={[0, y0 + 0.03, 0]} receiveShadow />
      ))}
      {layout.edging.map((e, i) => (
        <mesh
          key={`edge-${i}`}
          name={`site:edging:${i}`}
          geometry={e.geometry}
          material={mats.concreteBox}
          position={[e.center[0], y0 + EDGING.height / 2 - 0.01, e.center[1]]}
          rotation={[0, e.rotationY, 0]}
          castShadow
          receiveShadow
        />
      ))}
      <DetailMeshes items={steps} materialFor={() => mats.concreteBox} />
    </group>
  );
}

function rect(x0: number, z0: number, x1: number, z1: number): Vec2[] {
  return [
    [x0, z0],
    [x1, z0],
    [x1, z1],
    [x0, z1],
  ];
}

function edgeBox(a: Vec2, b: Vec2) {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  return {
    geometry: meterBoxGeometry([len + EDGING.width, EDGING.height, EDGING.width]),
    center: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] as Vec2,
    rotationY: Math.atan2(-(b[1] - a[1]), b[0] - a[0]),
  };
}
