"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import type { HouseModel } from "@/lib/houseModel";
import {
  type BoxPiece,
  buildOpeningFills,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  labelPoint,
} from "@/lib/geometry";
import { type MaterialSelection, type Surface, getPreset } from "@/lib/materials";
import { applyBase, applyMaps, getSurfaceMaps, installNormalAntiAliasing } from "./surfaceMaterials";

interface HouseSceneProps {
  model: HouseModel;
  materials: MaterialSelection;
  showRoof: boolean;
  showLabels: boolean;
  /** Called with the surfaces whose textures are still being generated. */
  onPendingChange?: (pending: Surface[]) => void;
}

/**
 * Renders a HouseModel. Geometry is derived from the model only; the material
 * selection updates a few shared material instances in place (colour,
 * textures, roughness …), so switching a preset never rebuilds or replaces
 * any geometry.
 */
export function HouseScene({ model, materials, showRoof, showLabels, onPendingChange }: HouseSceneProps) {
  const gl = useThree((s) => s.gl);
  const pieces = useMemo(() => buildWallPieces(model), [model]);
  const fills = useMemo(() => buildOpeningFills(model), [model]);
  const roof = useMemo(() => buildRoof(model), [model]);
  const bounds = useMemo(() => exteriorBounds(model), [model]);

  const roofGeometry = useMemo(() => trianglesToGeometry(roof.slopes, roof.slopeUVs), [roof]);
  const gableGeometry = useMemo(() => trianglesToGeometry(roof.gables, roof.gableUVs), [roof]);
  const wallGeometries = useMemo(() => pieces.map((p) => boxWithMeterUVs(p)), [pieces]);
  const floorGeometries = useMemo(
    () => model.rooms.map((room) => ({ room, geometry: polygonToFloor(room.polygon) })),
    [model],
  );

  // One material instance per surface, created once and mutated on change.
  const mats = useMemo(() => {
    const m = {
      walls: new THREE.MeshPhysicalMaterial({ name: "walls" }),
      gables: new THREE.MeshPhysicalMaterial({ name: "gables", side: THREE.DoubleSide }),
      // Indoors a polished floor mirrors walls and ceiling, not open sky, so
      // tone down the (outdoor) environment reflection on it.
      floor: new THREE.MeshPhysicalMaterial({ name: "floor", envMapIntensity: 0.45 }),
      roof: new THREE.MeshPhysicalMaterial({ name: "roof", side: THREE.DoubleSide }),
      ceiling: new THREE.MeshStandardMaterial({
        name: "ceiling",
        color: "#f4f2ec",
        roughness: 0.95,
        // Ceilings reuse the up-facing floor geometry, so render the underside.
        side: THREE.BackSide,
        // Lit mostly by bounce light in reality; keep it from going murky.
        envMapIntensity: 0.4,
        emissive: "#c9c4ba",
        emissiveIntensity: 0.4,
      }),
    };
    for (const pm of [m.walls, m.gables, m.floor, m.roof]) installNormalAntiAliasing(pm);
    return m;
  }, []);

  useEffect(() => {
    const anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    const targets: [Surface, THREE.MeshPhysicalMaterial[]][] = [
      ["walls", [mats.walls, mats.gables]],
      ["floor", [mats.floor]],
      ["roof", [mats.roof]],
    ];
    // Show the flat colour right away, then swap in textures once generated.
    // Generation takes a few hundred ms, so it runs after this frame paints.
    for (const [surface, list] of targets) {
      const preset = getPreset(surface, materials[surface]);
      for (const m of list) if (!m.map) applyBase(m, preset);
    }
    onPendingChange?.(targets.map(([s]) => s));
    let cancelled = false;
    const timers: number[] = [];
    targets.forEach(([surface, list], i) => {
      timers.push(
        window.setTimeout(() => {
          if (cancelled) return;
          const preset = getPreset(surface, materials[surface]);
          const maps = getSurfaceMaps(preset, anisotropy);
          for (const m of list) applyMaps(m, preset, maps);
          const remaining = targets.slice(i + 1).map(([s]) => s);
          onPendingChange?.(remaining);
        }, 16 * (i + 1)),
      );
    });
    return () => {
      cancelled = true;
      timers.forEach((t) => window.clearTimeout(t));
    };
  }, [mats, materials, gl, onPendingChange]);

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
      <mesh position={[slab.cx, -0.1, slab.cz]} castShadow receiveShadow name="slab">
        <boxGeometry args={[slab.w, 0.2, slab.d]} />
        <meshStandardMaterial color="#9a978f" roughness={0.92} />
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
        {pieces.map((p, i) => (
          <mesh
            key={p.id}
            name={`wall:${p.id}`}
            geometry={wallGeometries[i]}
            position={p.center}
            rotation={[0, p.rotationY, 0]}
            material={mats.walls}
            castShadow
            receiveShadow
          />
        ))}
      </group>

      <group name="openings">
        {fills.map((f) => (
          <mesh
            key={f.id}
            name={`fill:${f.id}`}
            position={f.center}
            rotation={[0, f.rotationY, 0]}
            castShadow={f.kind === "door-leaf"}
            receiveShadow
          >
            <boxGeometry args={f.size} />
            {f.kind === "glass" ? (
              <meshPhysicalMaterial
                color="#cfe3ea"
                transparent
                opacity={0.28}
                roughness={0.04}
                metalness={0}
                envMapIntensity={1.4}
              />
            ) : (
              <meshStandardMaterial color="#5b3a22" roughness={0.6} />
            )}
          </mesh>
        ))}
      </group>

      {/* Roof, gable ends and ceilings toggle together, so hiding the roof
          gives a clean open plan view and showing it closes the house. */}
      <group name="roof" visible={showRoof}>
        <mesh name="roof:slopes" geometry={roofGeometry} material={mats.roof} castShadow receiveShadow />
        <mesh name="roof:gables" geometry={gableGeometry} material={mats.gables} castShadow receiveShadow />
        <group name="ceilings">
          {floorGeometries.map(({ room, geometry }) => (
            <mesh
              key={room.id}
              name={`ceiling:${room.id}`}
              geometry={geometry}
              material={mats.ceiling}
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

function trianglesToGeometry(positions: number[], uvs: number[]): THREE.BufferGeometry {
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
 */
function boxWithMeterUVs(p: BoxPiece): THREE.BoxGeometry {
  const [len, hgt, thk] = p.size;
  const geometry = new THREE.BoxGeometry(len, hgt, thk);
  const uv = geometry.getAttribute("uv") as THREE.BufferAttribute;
  // Along-wall coordinate of the piece's start, measured in world space.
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
  for (let f = 0; f < 6; f++) {
    const [su, sv, ou, ov] = faces[f];
    for (let k = 0; k < 4; k++) {
      const i = f * 4 + k;
      // The −z face runs right-to-left; flip it so both faces share direction.
      const u = f === 5 ? 1 - uv.getX(i) : uv.getX(i);
      uv.setXY(i, ou + u * su, ov + uv.getY(i) * sv);
    }
  }
  uv.needsUpdate = true;
  return geometry;
}

/** Room polygon ([x, z] points) → horizontal plane at y = 0 facing up. */
function polygonToFloor(polygon: [number, number][]): THREE.BufferGeometry {
  // Shape lives in the XY plane; rotating -90° about X maps (x, y) → (x, 0, -y),
  // so feed it (x, -z) to land back on (x, 0, z). UVs are the shape
  // coordinates, i.e. already in meters.
  const shape = new THREE.Shape(polygon.map(([x, z]) => new THREE.Vector2(x, -z)));
  const geometry = new THREE.ShapeGeometry(shape);
  geometry.rotateX(-Math.PI / 2);
  return geometry;
}

/**
 * Room name drawn to a canvas texture on a sprite, anchored at the room's
 * label point on the floor. Labels are only shown in the open plan view
 * (roof hidden), where they are drawn on top so walls never hide them.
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
    ctx.fillStyle = "rgba(20, 24, 28, 0.8)";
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

  const height = 0.5;
  return (
    <sprite position={position} scale={[height * aspect, height, 1]} renderOrder={10}>
      <spriteMaterial map={texture} transparent depthTest={false} toneMapped={false} />
    </sprite>
  );
}
