"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import { type SiteModel, type SiteSurface, walkwayQuads } from "@/lib/projectModel";
import { exteriorBounds } from "@/lib/geometry";
import { SLAB_PAD, buildOpeningDetails } from "@/lib/details";
import { groundAO } from "@/lib/ao";
import { type HousePlacement, houseToSite, placementRotationY } from "@/lib/placement";
import { type TerrainData, heightAt, terrainMeshData } from "@/lib/terrain";
import { MATERIAL_PRESETS, type MaterialPreset, SITE_PRESETS, SITE_SURFACE_PRESETS } from "@/lib/materials";
import { type YardBox, type YardMaterial, type YardPanel, buildYard } from "@/lib/yard";
import { bbox, streetEdgeZ } from "@/lib/yardPresets";
import { generateChainLink } from "@/lib/textures";
import {
  applyBase,
  applyMaps,
  installMacroVariation,
  macroNoiseTexture,
  resolveSurfaceMaps,
  worldAOTexture,
} from "./surfaceMaterials";
import { DetailMeshes } from "./HouseScene";
import { meterBoxGeometry, planPolygonGeometry, trianglesToGeometry } from "./meshUtils";

const GROUND_EXTENT = 400; // m, fades into the haze
/** With DEM terrain: the level graded pad extends this far around the lot (m). */
export const SITE_PAD = 6;
const MACRO_TILE = 60; // m, size of the large-scale grass colour variation
const EDGING = { width: 0.12, height: 0.06 };

/**
 * The yard, drawn from the SiteModel: lawn out to the horizon, the street
 * and its drain with culvert bridges, fences and gates, the concrete apron,
 * driveway and paths, and door steps. `site` is a resolved yard layout in the
 * site frame (= world); house-attached parts (apron, steps) are placed with
 * `placement`. The ground's height comes from the terrain provider.
 */
export function SiteScene({
  site,
  house,
  placement,
  terrain,
}: {
  site: SiteModel;
  house: HouseModel;
  placement: HousePlacement;
  terrain: TerrainData;
}) {
  const gl = useThree((s) => s.gl);
  const y0 = site.groundLevel;
  const yard = useMemo(() => buildYard(site), [site]);
  const yardBoxes = useMemo(() => [...yard.boxes, ...(yard.drain?.boxes ?? [])], [yard]);

  const layout = useMemo(() => {
    const b = exteriorBounds(house);
    const toSite = (poly: Vec2[]) => poly.map((p) => houseToSite(p, placement));
    const slab: Vec2[] = toSite(rect(b.minX - SLAB_PAD, b.minZ - SLAB_PAD, b.maxX + SLAB_PAD, b.maxZ + SLAB_PAD));
    const aw = site.apron.width;
    const apronOuter: Vec2[] = toSite(
      rect(b.minX - SLAB_PAD - aw, b.minZ - SLAB_PAD - aw, b.maxX + SLAB_PAD + aw, b.maxZ + SLAB_PAD + aw),
    );
    const lot = site.lot.polygon;
    const lotBox = bbox(lot);
    const center: Vec2 = [(lotBox.minX + lotBox.maxX) / 2, (lotBox.minZ + lotBox.maxZ) / 2];
    const h = GROUND_EXTENT / 2;
    const holes = yard.drain ? [yard.drain.hole] : [];
    const streetTop = streetEdgeZ(site);
    const streetWidth = site.street?.width ?? 0;
    const surfaces: { finish: SiteSurface; geometry: THREE.BufferGeometry; lift: number }[] = [
      ...site.walkways.flatMap((w) =>
        walkwayQuads(w.points, w.width).map((q) => ({ finish: w.finish, geometry: planPolygonGeometry(q), lift: 0.03 })),
      ),
      ...(site.pavements ?? []).map((p) => ({ finish: p.finish, geometry: planPolygonGeometry(p.polygon), lift: 0.035 })),
    ];
    // With DEM terrain the lot and its surrounds are a level graded pad; the
    // terrain mesh covers the rest (see terrainMeshData).
    const dem = terrain.kind === "dem";
    const pad = { minX: lotBox.minX - SITE_PAD, minZ: lotBox.minZ - SITE_PAD, maxX: lotBox.maxX + SITE_PAD, maxZ: lotBox.maxZ + SITE_PAD };
    const streetX0 = dem ? pad.minX : center[0] - h;
    const streetX1 = dem ? pad.maxX : center[0] + h;
    return {
      dem,
      pad,
      ground: dem
        ? planPolygonGeometry(rect(pad.minX, pad.minZ, pad.maxX, pad.maxZ), holes)
        : planPolygonGeometry(rect(center[0] - h, center[1] - h, center[0] + h, center[1] + h), holes),
      outerGround: dem ? planPolygonGeometry(rect(center[0] - h, center[1] - h, center[0] + h, center[1] + h)) : null,
      apron: aw > 0 ? planPolygonGeometry(apronOuter, [slab]) : null,
      street:
        streetWidth > 0
          ? planPolygonGeometry(rect(streetX0, streetTop - streetWidth, streetX1, streetTop))
          : null,
      surfaces,
      // A low concrete edging marks the lot line when there's no fence.
      edging: (site.fences ?? []).length ? [] : lot.map((p, i) => edgeBox(p, lot[(i + 1) % lot.length])),
      trench: yard.drain?.trench ? trianglesToGeometry(yard.drain.trench.positions, yard.drain.trench.uvs) : null,
      aoArea: { minX: lotBox.minX - 3, minZ: lotBox.minZ - 3, maxX: lotBox.maxX + 3, maxZ: lotBox.maxZ + 3 },
    };
  }, [house, site, yard, placement, terrain.kind]);

  const steps = useMemo(() => buildOpeningDetails(house, y0).filter((d) => d.kind === "step"), [house, y0]);
  const ao = useMemo(() => worldAOTexture(groundAO(house, layout.aoArea, 10, placement)), [house, layout, placement]);
  // The flat placeholder terrain puts the ground at the site's ground level.
  const groundY = useMemo(() => {
    if (terrain.kind === "dem") return y0; // the graded site pad
    const lotBox = bbox(site.lot.polygon);
    return heightAt(terrain, [(lotBox.minX + lotBox.maxX) / 2, (lotBox.minZ + lotBox.maxZ) / 2]);
  }, [terrain, site, y0]);
  const terrainGeometry = useMemo(() => {
    if (terrain.kind !== "dem") return null;
    const m = terrainMeshData(terrain, layout.pad, y0);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(m.positions, 3));
    g.setAttribute("uv", new THREE.BufferAttribute(m.uvs, 2));
    g.setIndex(new THREE.BufferAttribute(m.indices, 1));
    g.computeVertexNormals();
    return g;
  }, [terrain, layout.pad, y0]);
  const outerY = useMemo(() => (terrain.kind === "dem" ? Math.min(y0, ...Array.from(terrain.heights)) - 0.3 : y0), [terrain, y0]);
  useEffect(() => () => terrainGeometry?.dispose(), [terrainGeometry]);
  const macro = useMemo(() => macroNoiseTexture(), []);

  // Textured materials: lawn, concrete, asphalt and one per paving finish.
  const mats = useMemo(() => {
    // Double-sided so the sloped banks of an earth drain render from any side.
    const grass = new THREE.MeshStandardMaterial({ name: "grass", aoMap: ao, side: THREE.DoubleSide });
    installMacroVariation(grass, macro, MACRO_TILE, { amount: 0.22, bleach: 0.45, roughness: 0.1 });
    const surface = new Map<SiteSurface, THREE.MeshStandardMaterial>();
    for (const id of Object.keys(SITE_SURFACE_PRESETS) as SiteSurface[]) {
      surface.set(id, new THREE.MeshStandardMaterial({ name: `site-${id}`, aoMap: ao }));
    }
    return {
      grass,
      surface,
      // Apron shares the concrete look and the ground's baked occlusion.
      concrete: new THREE.MeshStandardMaterial({ name: "site-concrete", aoMap: ao }),
      // Boxes (steps, edging, drain, bridges) have face-local UVs: no world AO.
      concreteBox: new THREE.MeshStandardMaterial({ name: "site-concrete-box" }),
      asphalt: new THREE.MeshStandardMaterial({ name: "asphalt" }),
      water: new THREE.MeshStandardMaterial({ name: "drain-water", color: "#34402f", roughness: 0.08, metalness: 0, envMapIntensity: 0.9 }),
      zinc: new THREE.MeshStandardMaterial({ name: "zinc-fence", side: THREE.DoubleSide }),
    };
  }, [ao, macro]);

  useEffect(() => {
    const anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    const jobs: [THREE.MeshStandardMaterial, MaterialPreset][] = [
      [mats.grass, SITE_PRESETS.grass],
      [mats.concrete, SITE_PRESETS.concrete],
      [mats.concreteBox, SITE_PRESETS.concrete],
      [mats.asphalt, SITE_PRESETS.asphalt],
      [mats.zinc, MATERIAL_PRESETS.roof.find((p) => p.id === "galv-corrugated-weathered")!],
      ...[...mats.surface].map(([id, m]) => [m, SITE_SURFACE_PRESETS[id]] as [THREE.MeshStandardMaterial, MaterialPreset]),
    ];
    for (const [m, p] of jobs) applyBase(m, p);
    let cancelled = false;
    const t = window.setTimeout(() => {
      for (const [m, p] of jobs) {
        void resolveSurfaceMaps(p, anisotropy).then((maps) => {
          if (!cancelled) applyMaps(m, p, maps);
        });
      }
    }, 120);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [mats, gl]);

  useEffect(
    () => () => {
      mats.grass.dispose();
      mats.concrete.dispose();
      mats.concreteBox.dispose();
      mats.asphalt.dispose();
      mats.water.dispose();
      mats.zinc.dispose();
      mats.surface.forEach((m) => m.dispose());
      ao.dispose();
      macro.dispose();
    },
    [mats, ao, macro],
  );

  return (
    <group name="site">
      <mesh name="site:ground" geometry={layout.ground} material={mats.grass} position={[0, groundY, 0]} receiveShadow />
      {layout.outerGround && (
        <mesh name="site:outer-ground" geometry={layout.outerGround} material={mats.grass} position={[0, outerY, 0]} receiveShadow />
      )}
      {terrainGeometry && <mesh name="site:terrain" geometry={terrainGeometry} material={mats.grass} receiveShadow castShadow={false} />}
      {layout.street && (
        <mesh name="site:street" geometry={layout.street} material={mats.asphalt} position={[0, y0 + 0.01, 0]} receiveShadow />
      )}
      {layout.apron && (
        <mesh name="site:apron" geometry={layout.apron} material={mats.concrete} position={[0, y0 + 0.02, 0]} receiveShadow />
      )}
      {layout.surfaces.map((s, i) => (
        <mesh
          key={i}
          name={`site:surface:${s.finish}:${i}`}
          geometry={s.geometry}
          material={mats.surface.get(s.finish) ?? mats.concrete}
          position={[0, y0 + s.lift, 0]}
          receiveShadow
        />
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
      {layout.trench && <mesh name="site:trench" geometry={layout.trench} material={mats.grass} receiveShadow />}
      {yard.drain && (
        <mesh
          name="site:drain-water"
          material={mats.water}
          position={yard.drain.water.center}
          rotation={[-Math.PI / 2, yard.drain.water.rotationY, 0, "YXZ"]}
        >
          <planeGeometry args={yard.drain.water.size} />
        </mesh>
      )}
      <YardBoxes boxes={yardBoxes} concrete={mats.concreteBox} />
      <YardPanels panels={yard.panels} zinc={mats.zinc} />
      <group
        name="site:house-steps"
        position={[placement.position[0], 0, placement.position[1]]}
        rotation={[0, placementRotationY(placement), 0]}
      >
        <DetailMeshes items={steps} materialFor={() => mats.concreteBox} />
      </group>
    </group>
  );
}

// ---------------------------------------------------------------------------
// Fences, gates, drain parts
// ---------------------------------------------------------------------------

const PLAIN: Record<Exclude<YardMaterial, "concrete">, { roughness: number; metalness: number; color?: string }> = {
  galv: { roughness: 0.38, metalness: 0.8, color: "#babec1" },
  steel: { roughness: 0.42, metalness: 0.35 },
  plaster: { roughness: 0.9, metalness: 0 },
  cap: { roughness: 0.85, metalness: 0 },
  timber: { roughness: 0.85, metalness: 0 },
  sheet: { roughness: 0.4, metalness: 0.35 },
};

/**
 * Draws yard boxes. Small repeated parts (bars, posts, palings) are
 * instanced per material+colour, so a long grill fence is a handful of draw
 * calls; walls, pillars and slabs are individual meshes with meter UVs.
 */
function YardBoxes({ boxes, concrete }: { boxes: YardBox[]; concrete: THREE.Material }) {
  const gl = useThree((s) => s.gl);
  const built = useMemo(() => {
    const materials = new Map<string, THREE.MeshStandardMaterial>();
    const materialFor = (b: YardBox): THREE.Material => {
      if (b.material === "concrete") return concrete;
      const key = `${b.material}:${b.color ?? ""}`;
      let m = materials.get(key);
      if (!m) {
        const spec = PLAIN[b.material];
        m = new THREE.MeshStandardMaterial({
          name: `yard-${key}`,
          color: spec.color ?? b.color ?? "#999999",
          roughness: spec.roughness,
          metalness: spec.metalness,
        });
        materials.set(key, m);
      }
      return m;
    };

    const unit = new THREE.BoxGeometry(1, 1, 1);
    const groups = new Map<string, YardBox[]>();
    const singles: { geometry: THREE.BufferGeometry; material: THREE.Material; box: YardBox }[] = [];
    for (const b of boxes) {
      if (b.instanced) {
        const key = `${b.material}:${b.color ?? ""}`;
        (groups.get(key) ?? groups.set(key, []).get(key)!).push(b);
      } else {
        singles.push({ geometry: meterBoxGeometry(b.size), material: materialFor(b), box: b });
      }
    }
    const instanced = [...groups.values()].map((list) => {
      const mesh = new THREE.InstancedMesh(unit, materialFor(list[0]), list.length);
      const m = new THREE.Matrix4();
      const q = new THREE.Quaternion();
      const up = new THREE.Vector3(0, 1, 0);
      list.forEach((b, i) => {
        q.setFromAxisAngle(up, b.rotationY);
        m.compose(new THREE.Vector3(...b.center), q, new THREE.Vector3(...b.size));
        mesh.setMatrixAt(i, m);
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.name = `yard:instanced:${list[0].material}`;
      mesh.computeBoundingSphere();
      return mesh;
    });
    return { materials, unit, singles, instanced };
  }, [boxes, concrete]);

  // Plastered walls get the paint texture, tinted with the wall colour.
  useEffect(() => {
    const paint = MATERIAL_PRESETS.walls.find((p) => p.id === "acrylic-white")!;
    let cancelled = false;
    void resolveSurfaceMaps(paint, Math.min(8, gl.capabilities.getMaxAnisotropy())).then((maps) => {
      if (cancelled) return;
      built.materials.forEach((m, key) => {
        if (!key.startsWith("plaster:")) return;
        applyMaps(m, { ...paint, color: m.color.getStyle() }, { ...maps, tint: `#${m.color.getHexString()}` });
      });
    });
    return () => {
      cancelled = true;
    };
  }, [built, gl]);

  useEffect(
    () => () => {
      built.materials.forEach((m) => m.dispose());
      built.unit.dispose();
      built.singles.forEach((s) => s.geometry.dispose());
      built.instanced.forEach((i) => i.dispose());
    },
    [built],
  );

  return (
    <group name="yard">
      {built.instanced.map((mesh) => (
        <primitive key={mesh.uuid} object={mesh} />
      ))}
      {built.singles.map((s, i) => (
        <mesh
          key={i}
          name={`yard:${s.box.material}`}
          geometry={s.geometry}
          material={s.material}
          position={s.box.center}
          rotation={[0, s.box.rotationY, 0]}
          castShadow
          receiveShadow
        />
      ))}
    </group>
  );
}

/** Chain-link mesh and zinc sheets: vertical planes along the fence line. */
function YardPanels({ panels, zinc }: { panels: YardPanel[]; zinc: THREE.Material }) {
  const gl = useThree((s) => s.gl);
  const chain = useMemo(() => {
    const set = generateChainLink(256);
    const tex = new THREE.DataTexture(set.color, set.width, set.height, THREE.RGBAFormat, THREE.UnsignedByteType);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(1 / set.tileMeters[0], 1 / set.tileMeters[1]);
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    tex.needsUpdate = true;
    return new THREE.MeshStandardMaterial({
      name: "chain-link",
      map: tex,
      alphaTest: 0.35,
      // Smooth, stable edges on the thin wires where MSAA is available.
      alphaToCoverage: true,
      side: THREE.DoubleSide,
      roughness: 0.4,
      metalness: 0.75,
    });
  }, [gl]);

  const geometries = useMemo(
    () =>
      panels.map((p) => {
        const dx = p.end[0] - p.start[0];
        const dz = p.end[1] - p.start[1];
        const len = Math.hypot(dx, dz);
        const nx = -dz / len;
        const nz = dx / len;
        const o = p.offset;
        const a: [number, number, number] = [p.start[0] + nx * o, p.bottom, p.start[1] + nz * o];
        const b: [number, number, number] = [p.end[0] + nx * o, p.bottom, p.end[1] + nz * o];
        const c: [number, number, number] = [p.end[0] + nx * o, p.top, p.end[1] + nz * o];
        const d: [number, number, number] = [p.start[0] + nx * o, p.top, p.start[1] + nz * o];
        const h = p.top - p.bottom;
        // UVs in meters: u along the fence, v up.
        return trianglesToGeometry([...a, ...b, ...c, ...a, ...c, ...d], [0, 0, len, 0, len, h, 0, 0, len, h, 0, h]);
      }),
    [panels],
  );

  useEffect(
    () => () => {
      chain.map?.dispose();
      chain.dispose();
    },
    [chain],
  );
  useEffect(() => () => geometries.forEach((g) => g.dispose()), [geometries]);

  return (
    <group name="yard-panels">
      {panels.map((p, i) => (
        <mesh
          key={i}
          name={`yard:${p.material}`}
          geometry={geometries[i]}
          material={p.material === "chain-mesh" ? chain : zinc}
          castShadow
          receiveShadow
        />
      ))}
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
