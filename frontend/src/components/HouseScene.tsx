"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import type { HouseModel } from "@/lib/houseModel";
import {
  buildOpeningFills,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  labelPoint,
} from "@/lib/geometry";
import { type DetailBox, SLAB_PAD, buildOpeningDetails, buildRoofTrim } from "@/lib/details";
import { floorAO, wallAOProfile } from "@/lib/ao";
import { type MaterialSelection, SITE_PRESETS, type Surface, getPreset } from "@/lib/materials";
import { LIGHTING, type TimeOfDay } from "@/lib/lighting";
import {
  applyBase,
  applyMaps,
  installMacroVariation,
  installNormalAntiAliasing,
  macroNoiseTexture,
  resolveSurfaceMaps,
  wallAOTexture,
  worldAOTexture,
} from "./surfaceMaterials";
import { meterBoxGeometry, planPolygonGeometry, trianglesToGeometry, wallPieceGeometry } from "./meshUtils";

interface HouseSceneProps {
  model: HouseModel;
  materials: MaterialSelection;
  showRoof: boolean;
  showLabels: boolean;
  /** Called with the surfaces whose textures are still being generated. */
  onPendingChange?: (pending: Surface[]) => void;
  /** Interior look for the time of day: at night the glass glows warm and ceilings read as lit. */
  timeOfDay?: TimeOfDay;
}

/**
 * Renders a HouseModel. Geometry is derived from the model only; the material
 * selection updates a few shared material instances in place (colour,
 * textures, roughness …), so switching a preset never rebuilds or replaces
 * any geometry.
 *
 * Realism comes from three things layered on the plain massing:
 *  - architectural detail derived from the model (window frames, sills,
 *    architraves, fascia and barge boards, ridge cap) — lib/details.ts
 *  - baked ambient occlusion for floors, ceilings and walls — lib/ao.ts
 *  - procedural PBR textures at real-world scale — lib/textures.ts
 */
export function HouseScene({ model, materials, showRoof, showLabels, onPendingChange, timeOfDay = "day" }: HouseSceneProps) {
  const gl = useThree((s) => s.gl);
  const pieces = useMemo(() => buildWallPieces(model), [model]);
  const doorLeaves = useMemo(() => buildOpeningFills(model).filter((f) => f.kind === "door-leaf"), [model]);
  const roof = useMemo(() => buildRoof(model), [model]);
  const bounds = useMemo(() => exteriorBounds(model), [model]);
  const openingDetails = useMemo(
    () => buildOpeningDetails(model).filter((d) => d.kind !== "step"),
    [model],
  );
  const roofTrim = useMemo(() => buildRoofTrim(model), [model]);

  const roofGeometry = useMemo(() => trianglesToGeometry(roof.slopes, roof.slopeUVs), [roof]);
  const gableGeometry = useMemo(() => trianglesToGeometry(roof.gables, roof.gableUVs), [roof]);
  const wallGeometries = useMemo(
    () => pieces.map((p) => wallPieceGeometry(p, model.defaults.wallHeight)),
    [pieces, model],
  );
  const floorGeometries = useMemo(
    () => model.rooms.map((room) => ({ room, geometry: planPolygonGeometry(room.polygon) })),
    [model],
  );

  const pad = SLAB_PAD;
  const slab = useMemo(() => {
    const size: [number, number, number] = [
      bounds.maxX - bounds.minX + pad * 2,
      0.2,
      bounds.maxZ - bounds.minZ + pad * 2,
    ];
    return {
      geometry: meterBoxGeometry(size),
      center: [(bounds.minX + bounds.maxX) / 2, -0.1, (bounds.minZ + bounds.maxZ) / 2] as [number, number, number],
    };
  }, [bounds, pad]);

  // Baked ambient occlusion (computed once per model).
  const ao = useMemo(
    () => ({
      floor: worldAOTexture(floorAO(model)),
      walls: wallAOTexture(wallAOProfile(model.defaults.wallHeight)),
    }),
    [model],
  );
  const macro = useMemo(() => macroNoiseTexture(), []);
  useEffect(() => () => macro.dispose(), [macro]);

  // One material instance per surface, created once and mutated on change.
  const mats = useMemo(() => {
    const m = {
      walls: new THREE.MeshPhysicalMaterial({ name: "walls", aoMap: ao.walls }),
      // End faces of wall pieces (window/door reveals and hidden joints).
      // Pushed back slightly in depth so where a piece's end face meets the
      // wall surface edge-on, the surface wins and no hairline shows.
      wallEnds: new THREE.MeshPhysicalMaterial({
        name: "wall-ends",
        aoMap: ao.walls,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 2,
      }),
      gables: new THREE.MeshPhysicalMaterial({ name: "gables", side: THREE.DoubleSide }),
      // Indoors a polished floor mirrors walls and ceiling, not open sky, so
      // tone down the (outdoor) environment reflection on it.
      floor: new THREE.MeshPhysicalMaterial({ name: "floor", envMapIntensity: 0.45, aoMap: ao.floor }),
      roof: new THREE.MeshPhysicalMaterial({ name: "roof", side: THREE.DoubleSide }),
      slab: new THREE.MeshStandardMaterial({ name: "slab" }),
      // Powder-coated aluminium window frames.
      frame: new THREE.MeshStandardMaterial({ name: "frame", color: "#e4e4e0", roughness: 0.32, metalness: 0.55 }),
      // Semi-gloss white paint on boards, linings and architraves.
      trim: new THREE.MeshStandardMaterial({ name: "trim", color: "#f1efe8", roughness: 0.45 }),
      // Ridge cap uses the roof sheet's colour and finish.
      ridge: new THREE.MeshStandardMaterial({ name: "ridge", side: THREE.DoubleSide }),
      doorLeaf: new THREE.MeshStandardMaterial({ name: "door", color: "#5b3a22", roughness: 0.55 }),
    };
    for (const pm of [m.walls, m.wallEnds, m.gables, m.floor, m.roof]) installNormalAntiAliasing(pm);
    // Paint is never a perfectly even sheet: a gentle, large-scale (≈4 m)
    // brightness and roughness mottling, like real rendered and painted walls.
    for (const pm of [m.walls, m.wallEnds, m.gables]) installMacroVariation(pm, macro, 4, { amount: 0.045, bleach: 0, roughness: 0.12 });
    return m;
  }, [ao, macro]);

  // Glass and ceilings depend on the time of day (warm glow at night). They are
  // derived materials, created for each look rather than mutated after
  // creation, so React state stays the single source of truth. Switching
  // day/night only recompiles these two small materials.
  const interior = LIGHTING[timeOfDay].interior;
  const glass = useMemo(
    () =>
      // Clear float glass: mostly reflection, a little tint; lit from inside at night.
      new THREE.MeshPhysicalMaterial({
        name: "glass",
        color: "#9fb6bf",
        roughness: 0.03,
        metalness: 0,
        transparent: true,
        opacity: 0.32,
        envMapIntensity: 1.6,
        specularIntensity: 1,
        side: THREE.DoubleSide,
        depthWrite: false,
        emissive: interior.color,
        emissiveIntensity: interior.windowGlow,
      }),
    [interior],
  );
  const ceiling = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        name: "ceiling",
        color: "#f4f2ec",
        roughness: 0.95,
        // Ceilings reuse the up-facing floor geometry, so render the underside.
        side: THREE.BackSide,
        // Lit mostly by bounce light in reality; keep it from going murky.
        envMapIntensity: 0.4,
        emissive: new THREE.Color(interior.color).multiplyScalar(0.8),
        emissiveIntensity: interior.ceilingGlow,
        aoMap: ao.floor,
      }),
    [interior, ao],
  );
  useEffect(() => () => glass.dispose(), [glass]);
  useEffect(() => () => ceiling.dispose(), [ceiling]);

  useEffect(() => {
    const anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    const targets: [Surface, THREE.MeshStandardMaterial[]][] = [
      ["walls", [mats.walls, mats.wallEnds, mats.gables]],
      ["floor", [mats.floor]],
      ["roof", [mats.roof]],
    ];
    // The ridge cap follows the roof colour without its ribbed textures.
    applyBase(mats.ridge, getPreset("roof", materials.roof));
    // Show the flat colour right away, then swap in textures once generated.
    // Generation takes a few hundred ms, so it runs after this frame paints.
    for (const [surface, list] of targets) {
      const preset = getPreset(surface, materials[surface]);
      for (const m of list) if (!m.map) applyBase(m, preset);
    }
    const pending = new Set<Surface>(targets.map(([s]) => s));
    onPendingChange?.([...pending]);
    let cancelled = false;
    const timers: number[] = [];
    targets.forEach(([surface, list], i) => {
      timers.push(
        window.setTimeout(() => {
          if (cancelled) return;
          const preset = getPreset(surface, materials[surface]);
          void resolveSurfaceMaps(preset, anisotropy).then((maps) => {
            if (cancelled) return;
            for (const m of list) applyMaps(m, preset, maps);
            pending.delete(surface);
            onPendingChange?.([...pending]);
          });
        }, 16 * (i + 1)),
      );
    });
    return () => {
      cancelled = true;
      timers.forEach((t) => window.clearTimeout(t));
    };
  }, [mats, materials, gl, onPendingChange]);

  // Slab: outdoor concrete (same finish as the yard's apron and paths).
  useEffect(() => {
    const preset = SITE_PRESETS.concrete;
    applyBase(mats.slab, preset);
    let cancelled = false;
    const t = window.setTimeout(() => {
      void resolveSurfaceMaps(preset, Math.min(8, gl.capabilities.getMaxAnisotropy())).then((maps) => {
        if (!cancelled) applyMaps(mats.slab, preset, maps);
      });
    }, 80);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [mats, gl]);

  useEffect(
    () => () => {
      Object.values(mats).forEach((m) => m.dispose());
      ao.floor.dispose();
      ao.walls.dispose();
    },
    [mats, ao],
  );

  const wallFaceMaterials = useMemo(
    () => [mats.wallEnds, mats.wallEnds, mats.walls, mats.walls, mats.walls, mats.walls],
    [mats],
  );

  const detailMaterial = (d: DetailBox): THREE.Material => {
    switch (d.kind) {
      case "window-frame":
        return mats.frame;
      case "window-glass":
        return glass;
      case "window-sill":
        return mats.walls;
      case "ridge-cap":
        return mats.ridge;
      default:
        return mats.trim;
    }
  };

  return (
    <group name="house">
      {/* Concrete base slab under the footprint. */}
      <mesh
        name="slab"
        geometry={slab.geometry}
        material={mats.slab}
        position={slab.center}
        castShadow
        receiveShadow
      />

      <group name="floors">
        {floorGeometries.map(({ room, geometry }) => (
          <mesh
            key={room.id}
            name={`floor:${room.id}`}
            geometry={geometry}
            material={mats.floor}
            position={[0, 0.005, 0]}
            receiveShadow
          />
        ))}
      </group>

      <group name="walls">
        {pieces.map((p, i) => (
          <mesh
            key={p.id}
            name={`wall:${p.id}`}
            geometry={wallGeometries[i]}
            position={p.center}
            rotation={[0, p.rotationY, 0]}
            // BoxGeometry groups: +x, −x (end faces), +y, −y, +z, −z.
            material={wallFaceMaterials}
            castShadow
            receiveShadow
          />
        ))}
      </group>

      <group name="openings">
        {doorLeaves.map((f) => (
          <mesh
            key={f.id}
            name={`fill:${f.id}`}
            position={f.center}
            rotation={[0, f.rotationY, 0]}
            material={mats.doorLeaf}
            castShadow
            receiveShadow
          >
            <boxGeometry args={f.size} />
          </mesh>
        ))}
        <DetailMeshes items={openingDetails} materialFor={detailMaterial} />
      </group>

      {/* Roof, gable ends, trim and ceilings toggle together, so hiding the
          roof gives a clean open plan view and showing it closes the house. */}
      <group name="roof" visible={showRoof}>
        <mesh name="roof:slopes" geometry={roofGeometry} material={mats.roof} castShadow receiveShadow />
        <mesh name="roof:gables" geometry={gableGeometry} material={mats.gables} castShadow receiveShadow />
        <DetailMeshes items={roofTrim} materialFor={detailMaterial} />
        <group name="ceilings">
          {floorGeometries.map(({ room, geometry }) => (
            <mesh
              key={room.id}
              name={`ceiling:${room.id}`}
              geometry={geometry}
              material={ceiling}
              position={[0, model.defaults.wallHeight - 0.01, 0]}
              receiveShadow
            />
          ))}
        </group>
      </group>

      <group name="labels" visible={showLabels}>
        {model.rooms.map((room) => {
          const [x, z] = labelPoint(room.polygon);
          return <RoomLabel key={room.id} text={room.name} position={[x, 0.1, z]} />;
        })}
      </group>
    </group>
  );
}

/** Renders detail boxes; geometry is built once per item list. */
export function DetailMeshes({
  items,
  materialFor,
}: {
  items: DetailBox[];
  materialFor: (d: DetailBox) => THREE.Material;
}) {
  const geometries = useMemo(() => items.map((d) => meterBoxGeometry(d.size)), [items]);
  useEffect(() => () => geometries.forEach((g) => g.dispose()), [geometries]);
  return (
    <>
      {items.map((d, i) => (
        <mesh
          key={d.id}
          name={`detail:${d.id}`}
          geometry={geometries[i]}
          material={materialFor(d)}
          position={d.center}
          rotation={[d.rotation[0], d.rotation[1], d.rotation[2], "YXZ"]}
          castShadow={d.kind !== "window-glass"}
          receiveShadow
        />
      ))}
    </>
  );
}

/**
 * Room name drawn to a canvas texture on a sprite, anchored at the room's
 * label point on the floor. Labels are only shown in the open plan view
 * (roof hidden), where they are drawn on top so walls never hide them.
 */
export function RoomLabel({
  text,
  position,
  height = 0.5,
  background = "rgba(20, 24, 28, 0.8)",
}: {
  text: string;
  position: [number, number, number];
  /** Label height in metres. */
  height?: number;
  background?: string;
}) {
  const { texture, aspect } = useMemo(() => {
    const font = "600 44px system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif";
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d")!;
    ctx.font = font;
    const padX = 28;
    const w = Math.ceil(ctx.measureText(text).width) + padX * 2;
    const h = 72;
    canvas.width = w;
    canvas.height = h;
    ctx.font = font;
    ctx.fillStyle = background;
    ctx.beginPath();
    ctx.roundRect(0, 0, w, h, h / 2);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, w / 2, h / 2 + 2);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    return { texture: tex, aspect: w / h };
  }, [text, background]);

  useEffect(() => () => texture.dispose(), [texture]);

  return (
    <sprite position={position} scale={[height * aspect, height, 1]} renderOrder={10}>
      <spriteMaterial map={texture} transparent depthTest={false} toneMapped={false} />
    </sprite>
  );
}
