"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { HouseModel } from "@/lib/houseModel";
import {
  buildOpeningFills,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  polygonCentroid,
} from "@/lib/geometry";
import { type MaterialSelection, getPreset } from "@/lib/materials";

interface HouseSceneProps {
  model: HouseModel;
  materials: MaterialSelection;
  showRoof: boolean;
  showLabels: boolean;
}

/**
 * Renders a HouseModel. Geometry is derived from the model only; the material
 * selection updates three shared material instances in place, so switching a
 * preset never rebuilds or replaces any geometry.
 */
export function HouseScene({ model, materials, showRoof, showLabels }: HouseSceneProps) {
  const pieces = useMemo(() => buildWallPieces(model), [model]);
  const fills = useMemo(() => buildOpeningFills(model), [model]);
  const roof = useMemo(() => buildRoof(model), [model]);
  const bounds = useMemo(() => exteriorBounds(model), [model]);

  const roofGeometry = useMemo(() => trianglesToGeometry(roof.slopes), [roof]);
  const gableGeometry = useMemo(() => trianglesToGeometry(roof.gables), [roof]);
  const floorGeometries = useMemo(
    () => model.rooms.map((room) => ({ room, geometry: polygonToFloor(room.polygon) })),
    [model],
  );

  const ceilingGeometries = useMemo(
    () => model.rooms.map((room) => ({ id: room.id, geometry: polygonToFloor(room.polygon) })),
    [model],
  );

  // One material instance per surface, created once and mutated on change.
  const mats = useMemo(
    () => ({
      walls: new THREE.MeshStandardMaterial({ name: "walls" }),
      gables: new THREE.MeshStandardMaterial({ name: "gables", side: THREE.DoubleSide }),
      floor: new THREE.MeshStandardMaterial({ name: "floor" }),
      roof: new THREE.MeshStandardMaterial({ name: "roof", side: THREE.DoubleSide }),
    }),
    [],
  );

  useEffect(() => {
    applyPreset(mats.walls, getPreset("walls", materials.walls));
    applyPreset(mats.gables, getPreset("walls", materials.walls));
    applyPreset(mats.floor, getPreset("floor", materials.floor));
    applyPreset(mats.roof, getPreset("roof", materials.roof));
  }, [mats, materials]);

  useEffect(
    () => () => {
      Object.values(mats).forEach((m) => m.dispose());
    },
    [mats],
  );

  const pad = 0.4;
  const slab = {
    w: bounds.maxX - bounds.minX + pad * 2,
    d: bounds.maxZ - bounds.minZ + pad * 2,
    cx: (bounds.minX + bounds.maxX) / 2,
    cz: (bounds.minZ + bounds.maxZ) / 2,
  };

  return (
    <group name="house">
      {/* Concrete base slab under the footprint. */}
      <mesh position={[slab.cx, -0.1, slab.cz]} receiveShadow name="slab">
        <boxGeometry args={[slab.w, 0.2, slab.d]} />
        <meshStandardMaterial color="#8d8a83" roughness={0.95} />
      </mesh>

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
        {pieces.map((p) => (
          <mesh
            key={p.id}
            name={`wall:${p.id}`}
            position={p.center}
            rotation={[0, p.rotationY, 0]}
            material={mats.walls}
            castShadow
            receiveShadow
          >
            <boxGeometry args={p.size} />
          </mesh>
        ))}
      </group>

      <group name="openings">
        {fills.map((f) => (
          <mesh key={f.id} name={`fill:${f.id}`} position={f.center} rotation={[0, f.rotationY, 0]}>
            <boxGeometry args={f.size} />
            {f.kind === "glass" ? (
              <meshStandardMaterial
                color="#a9d4e8"
                transparent
                opacity={0.35}
                roughness={0.05}
                metalness={0.1}
              />
            ) : (
              <meshStandardMaterial color="#5b3a22" roughness={0.7} />
            )}
          </mesh>
        ))}
      </group>

      {/* Flat ceilings so walk mode isn't looking up into the dark roof void.
          They hide with the roof so the plan view stays open from above. */}
      <group name="ceilings" visible={showRoof}>
        {ceilingGeometries.map(({ id, geometry }) => (
          <mesh
            key={id}
            name={`ceiling:${id}`}
            geometry={geometry}
            position={[0, model.defaults.wallHeight - 0.01, 0]}
          >
            {/* Same up-facing geometry as the floor, so render its underside. */}
            <meshStandardMaterial color="#f4f2ec" roughness={0.95} side={THREE.BackSide} />
          </mesh>
        ))}
      </group>

      <group name="roof" visible={showRoof}>
        <mesh name="roof:slopes" geometry={roofGeometry} material={mats.roof} castShadow receiveShadow />
        <mesh name="roof:gables" geometry={gableGeometry} material={mats.gables} castShadow />
      </group>

      <group name="labels" visible={showLabels}>
        {model.rooms.map((room) => {
          const [x, z] = polygonCentroid(room.polygon);
          return <RoomLabel key={room.id} text={room.name} position={[x, 0.6, z]} />;
        })}
      </group>
    </group>
  );
}

function applyPreset(
  material: THREE.MeshStandardMaterial,
  preset: { color: string; roughness: number; metalness: number },
) {
  material.color.set(preset.color);
  material.roughness = preset.roughness;
  material.metalness = preset.metalness;
  material.needsUpdate = true;
}

function trianglesToGeometry(positions: number[]): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  return geometry;
}

/** Room polygon ([x, z] points) → horizontal plane at y = 0 facing up. */
function polygonToFloor(polygon: [number, number][]): THREE.BufferGeometry {
  // Shape lives in the XY plane; rotating -90° about X maps (x, y) → (x, 0, -y),
  // so feed it (x, -z) to land back on (x, 0, z).
  const shape = new THREE.Shape(polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
  const geometry = new THREE.ShapeGeometry(shape);
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

/**
 * Room name drawn to a canvas texture on a sprite. Pure three.js (no DOM
 * overlay, no font download) and drawn on top so it reads through the roof.
 */
function RoomLabel({ text, position }: { text: string; position: [number, number, number] }) {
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
    ctx.fillStyle = "rgba(20, 24, 28, 0.78)";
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
  }, [text]);

  useEffect(() => () => texture.dispose(), [texture]);

  const height = 0.45;
  return (
    <sprite position={position} scale={[height * aspect, height, 1]} renderOrder={10}>
      <spriteMaterial map={texture} depthTest={false} transparent />
    </sprite>
  );
}
