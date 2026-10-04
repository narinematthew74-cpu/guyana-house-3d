"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import {
  buildOpeningFills,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  labelPoint,
} from "@/lib/geometry";
import {
  FLOOR_THICKNESS,
  RAIL_HEIGHT,
  type FloorView,
  ceilingHoles,
  floorColumns,
  floorPlates,
  guardRails,
  houseFloors,
  stairShape,
} from "@/lib/storeys";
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
import { meterBoxGeometry, planPolygonGeometry, planPolygonSides, trianglesToGeometry, wallPieceGeometry } from "./meshUtils";

interface HouseSceneProps {
  model: HouseModel;
  materials: MaterialSelection;
  showRoof: boolean;
  showLabels: boolean;
  /** Called with the surfaces whose textures are still being generated. */
  onPendingChange?: (pending: Surface[]) => void;
  /** Interior look for the time of day: at night the glass glows warm and ceilings read as lit. */
  timeOfDay?: TimeOfDay;
  /**
   * Highest floor shown (index, ground = 0): floors above it — and the roof —
   * are hidden, a cutaway for looking into a lower floor. Default: all floors.
   */
  topVisibleFloor?: number;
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
export function HouseScene({ model, materials, showRoof, showLabels, onPendingChange, timeOfDay = "day", topVisibleFloor }: HouseSceneProps) {
  const gl = useThree((s) => s.gl);
  const floors = useMemo(() => houseFloors(model), [model]);
  const top = floors[floors.length - 1];
  const cut = Math.min(topVisibleFloor ?? top.index, top.index);
  const levels = useMemo(() => floors.map((f) => buildFloorParts(model, f)), [model, floors]);
  const roof = useMemo(() => buildRoof(top.model), [top]);
  const bounds = useMemo(() => exteriorBounds(model), [model]);
  const roofTrim = useMemo(() => buildRoofTrim(top.model), [top]);
  const stairs = useMemo(
    () => (model.stairs ?? []).map((s) => stairShape(model, s)).filter((s): s is NonNullable<typeof s> => s !== null),
    [model],
  );

  const roofGeometry = useMemo(() => trianglesToGeometry(roof.slopes, roof.slopeUVs), [roof]);
  const gableGeometry = useMemo(() => trianglesToGeometry(roof.gables, roof.gableUVs), [roof]);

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

  // Baked ambient occlusion (computed once per model), per floor.
  const ao = useMemo(
    () => ({
      floors: floors.map((f) => worldAOTexture(floorAO(f.model))),
      walls: wallAOTexture(wallAOProfile(model.defaults.wallHeight)),
    }),
    [model, floors],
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
      // tone down the (outdoor) environment reflection on it. One per floor (its own AO).
      floors: ao.floors.map((t, i) => new THREE.MeshPhysicalMaterial({ name: `floor-${i}`, envMapIntensity: 0.45, aoMap: t })),
      // Edges of upper floor slabs (open verandahs, stairwells): painted like the walls.
      slabEdges: new THREE.MeshPhysicalMaterial({ name: "slab-edges", side: THREE.DoubleSide }),
      roof: new THREE.MeshPhysicalMaterial({ name: "roof", side: THREE.DoubleSide }),
      slab: new THREE.MeshStandardMaterial({ name: "slab" }),
      // Powder-coated aluminium window frames.
      frame: new THREE.MeshStandardMaterial({ name: "frame", color: "#e4e4e0", roughness: 0.32, metalness: 0.55 }),
      // Semi-gloss white paint on boards, linings and architraves.
      trim: new THREE.MeshStandardMaterial({ name: "trim", color: "#f1efe8", roughness: 0.45 }),
      // Ridge cap uses the roof sheet's colour and finish.
      ridge: new THREE.MeshStandardMaterial({ name: "ridge", side: THREE.DoubleSide }),
      doorLeaf: new THREE.MeshStandardMaterial({ name: "door", color: "#5b3a22", roughness: 0.55 }),
      // Cast concrete steps and columns.
      concrete: new THREE.MeshStandardMaterial({ name: "stair-concrete", color: "#b9b4aa", roughness: 0.85 }),
      // Painted steel handrails and guard rails.
      rail: new THREE.MeshStandardMaterial({ name: "rail", color: "#2f3236", roughness: 0.4, metalness: 0.6 }),
    };
    for (const pm of [m.walls, m.wallEnds, m.gables, ...m.floors, m.roof, m.slabEdges]) installNormalAntiAliasing(pm);
    // Paint is never a perfectly even sheet: a gentle, large-scale (≈4 m)
    // brightness and roughness mottling, like real rendered and painted walls.
    for (const pm of [m.walls, m.wallEnds, m.gables, m.slabEdges]) installMacroVariation(pm, macro, 4, { amount: 0.045, bleach: 0, roughness: 0.12 });
    return m;
  }, [ao, macro]);

  // Glass and ceilings depend on the time of day (warm glow at night). They are
  // derived materials, created for each look rather than mutated after
  // creation, so React state stays the single source of truth. Switching
  // day/night only recompiles these small materials.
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
  const ceilings = useMemo(
    () =>
      ao.floors.map(
        (t, i) =>
          new THREE.MeshStandardMaterial({
            name: `ceiling-${i}`,
            color: "#f4f2ec",
            roughness: 0.95,
            // Ceilings reuse the up-facing floor geometry, so render the underside.
            side: THREE.BackSide,
            // Lit mostly by bounce light in reality; keep it from going murky.
            envMapIntensity: 0.4,
            emissive: new THREE.Color(interior.color).multiplyScalar(0.8),
            emissiveIntensity: interior.ceilingGlow,
            aoMap: t,
          }),
      ),
    [interior, ao],
  );
  useEffect(() => () => glass.dispose(), [glass]);
  useEffect(() => () => ceilings.forEach((c) => c.dispose()), [ceilings]);

  useEffect(() => {
    const anisotropy = Math.min(8, gl.capabilities.getMaxAnisotropy());
    const targets: [Surface, THREE.MeshStandardMaterial[]][] = [
      ["walls", [mats.walls, mats.wallEnds, mats.gables, mats.slabEdges]],
      ["floor", mats.floors],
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
      Object.values(mats).flat().forEach((m) => m.dispose());
      ao.floors.forEach((t) => t.dispose());
      ao.walls.dispose();
    },
    [mats, ao],
  );
  useEffect(() => () => levels.forEach(disposeFloorParts), [levels]);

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

      {levels.map((lv) => {
        const f = lv.floor;
        const shown = f.index <= cut;
        // A floor's ceiling is the underside of the floor above: hidden with that floor
        // (cutaway) or, on the top floor, with the roof.
        const ceilingShown = f.isTop ? showRoof && cut === top.index : f.index < cut;
        return (
          <group key={f.id} name={`floor:${f.id}`} position={[0, f.elevation, 0]} visible={shown}>
            <group name="floors">
              {lv.plates.map((pl) => (
                <mesh
                  key={pl.id}
                  name={`floor:${pl.id}`}
                  geometry={pl.top}
                  material={mats.floors[f.index]}
                  position={[0, 0.005, 0]}
                  receiveShadow
                />
              ))}
              {/* Upper floors are slabs: underside (the ceiling below) and exposed edges. */}
              {lv.plates.map((pl) =>
                pl.edges ? (
                  <mesh key={`${pl.id}:edges`} name={`slab-edge:${pl.id}`} geometry={pl.edges} material={mats.slabEdges} castShadow receiveShadow />
                ) : null,
              )}
              {f.index > 0 &&
                lv.plates.map((pl) => (
                  <mesh
                    key={`${pl.id}:under`}
                    name={`slab-under:${pl.id}`}
                    geometry={pl.top}
                    material={ceilings[f.index - 1]}
                    position={[0, -FLOOR_THICKNESS, 0]}
                    castShadow
                    receiveShadow
                  />
                ))}
            </group>

            <group name="walls">
              {lv.pieces.map((p, i) => (
                <mesh
                  key={p.id}
                  name={`wall:${p.id}`}
                  geometry={lv.wallGeometries[i]}
                  position={p.center}
                  rotation={[0, p.rotationY, 0]}
                  // BoxGeometry groups: +x, −x (end faces), +y, −y, +z, −z.
                  material={wallFaceMaterials}
                  castShadow
                  receiveShadow
                />
              ))}
            </group>

            <group name="columns">
              {lv.columns.map((c) => (
                <mesh
                  key={c.id}
                  name={`column:${c.id}`}
                  geometry={c.geometry}
                  material={mats.walls}
                  position={c.center}
                  castShadow
                  receiveShadow
                />
              ))}
            </group>

            <group name="openings">
              {lv.doorLeaves.map((d) => (
                <mesh
                  key={d.id}
                  name={`fill:${d.id}`}
                  position={d.center}
                  rotation={[0, d.rotationY, 0]}
                  material={mats.doorLeaf}
                  castShadow
                  receiveShadow
                >
                  <boxGeometry args={d.size} />
                </mesh>
              ))}
              <DetailMeshes items={lv.openingDetails} materialFor={detailMaterial} />
            </group>

            <group name="guard-rails">
              <DetailMeshes items={lv.rails} materialFor={() => mats.rail} />
            </group>

            <group name="ceilings" visible={ceilingShown}>
              {lv.ceilings.map((c) => (
                <mesh
                  key={c.id}
                  name={`ceiling:${c.id}`}
                  geometry={c.geometry}
                  material={ceilings[f.index]}
                  position={[0, f.ceilingHeight - 0.01, 0]}
                  receiveShadow
                />
              ))}
            </group>

            <group name="labels" visible={showLabels && f.index === cut}>
              {f.model.rooms.map((room) => {
                const [x, z] = labelPoint(room.polygon);
                return <RoomLabel key={room.id} text={room.name} position={[x, 0.1, z]} />;
              })}
            </group>
          </group>
        );
      })}

      <group name="stairs">
        {stairs.map((st) => {
          // A flight starts on its lower floor: shown whenever that floor is.
          const shown = levels.findIndex((l) => l.floor.id === st.stair.from) <= cut;
          return (
            <group key={st.stair.id} name={`stair:${st.stair.id}`} visible={shown}>
              <StairMeshes shape={st} concrete={mats.concrete} rail={mats.rail} />
            </group>
          );
        })}
      </group>

      {/* Roof, gable ends and trim on the top floor; hidden with the roof toggle or a cutaway. */}
      <group name="roof" position={[0, top.elevation, 0]} visible={showRoof && cut === top.index}>
        <mesh name="roof:slopes" geometry={roofGeometry} material={mats.roof} castShadow receiveShadow />
        <mesh name="roof:gables" geometry={gableGeometry} material={mats.gables} castShadow receiveShadow />
        <DetailMeshes items={roofTrim} materialFor={detailMaterial} />
      </group>
    </group>
  );
}

interface FloorParts {
  floor: FloorView;
  pieces: ReturnType<typeof buildWallPieces>;
  wallGeometries: THREE.BufferGeometry[];
  doorLeaves: ReturnType<typeof buildOpeningFills>;
  openingDetails: DetailBox[];
  plates: { id: string; top: THREE.BufferGeometry; edges: THREE.BufferGeometry | null }[];
  ceilings: { id: string; geometry: THREE.BufferGeometry }[];
  columns: { id: string; geometry: THREE.BufferGeometry; center: [number, number, number] }[];
  rails: DetailBox[];
}

/** Everything one floor needs, in that floor's frame (its level at y = 0). */
function buildFloorParts(house: HouseModel, f: FloorView): FloorParts {
  const pieces = buildWallPieces(f.model);
  const holesBelow = ceilingHoles(house, f.id);
  const upper = f.index > 0;
  return {
    floor: f,
    pieces,
    wallGeometries: pieces.map((p) => wallPieceGeometry(p, f.wallHeight)),
    doorLeaves: buildOpeningFills(f.model).filter((x) => x.kind === "door-leaf"),
    openingDetails: buildOpeningDetails(f.model).filter((d) => d.kind !== "step"),
    plates: floorPlates(house, f.id)
      .filter((pl) => !pl.noFloor)
      .map((pl) => ({
        id: pl.room.id,
        top: planPolygonGeometry(pl.room.polygon, pl.holes),
        // Exposed slab edges (room outline and stairwells), from the floor down to its underside.
        edges: upper ? mergeSides([pl.room.polygon, ...pl.holes]) : null,
      })),
    ceilings: f.model.rooms.map((r) => ({ id: r.id, geometry: planPolygonGeometry(r.polygon, holesBelow.get(r.id) ?? []) })),
    columns: floorColumns(house, f).map(({ column, height }) => ({
      id: column.id,
      geometry: meterBoxGeometry([column.size, height, column.size]),
      center: [column.position[0], height / 2, column.position[1]],
    })),
    rails: guardRails(house, f.id).flatMap((r, i) => railBoxes(`${f.id}:rail:${i}`, r.a, r.b)),
  };
}

function mergeSides(rings: Vec2[][]): THREE.BufferGeometry {
  const parts = rings.map((r) => planPolygonSides(r, FLOOR_THICKNESS));
  const positions: number[] = [];
  const uvs: number[] = [];
  for (const g of parts) {
    const pg = g.getAttribute("position");
    const ug = g.getAttribute("uv");
    for (let i = 0; i < pg.count; i++) {
      positions.push(pg.getX(i), pg.getY(i), pg.getZ(i));
      if (ug) uvs.push(ug.getX(i), ug.getY(i));
    }
    g.dispose();
  }
  return trianglesToGeometry(positions, uvs);
}

function disposeFloorParts(p: FloorParts) {
  p.wallGeometries.forEach((g) => g.dispose());
  p.plates.forEach((pl) => {
    pl.top.dispose();
    pl.edges?.dispose();
  });
  p.ceilings.forEach((c) => c.geometry.dispose());
  p.columns.forEach((c) => c.geometry.dispose());
}

const RAIL_BAR = 0.045; // m, square steel bar
const POST_SPACING = 1.2; // m

/** A guard rail along a floor edge: top rail, mid rail and posts (floor frame). */
function railBoxes(id: string, a: Vec2, b: Vec2): DetailBox[] {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const yaw = Math.atan2(-(b[1] - a[1]), b[0] - a[0]);
  const mid: Vec2 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const boxes: DetailBox[] = [
    { id: `${id}:top`, kind: "guard-rail", center: [mid[0], RAIL_HEIGHT, mid[1]], size: [len, RAIL_BAR, RAIL_BAR], rotation: [0, yaw, 0] },
    { id: `${id}:mid`, kind: "guard-rail", center: [mid[0], RAIL_HEIGHT / 2, mid[1]], size: [len, RAIL_BAR * 0.7, RAIL_BAR * 0.7], rotation: [0, yaw, 0] },
  ];
  const posts = Math.max(1, Math.ceil(len / POST_SPACING));
  for (let i = 0; i <= posts; i++) {
    const t = i / posts;
    boxes.push({
      id: `${id}:post:${i}`,
      kind: "guard-rail",
      center: [a[0] + (b[0] - a[0]) * t, RAIL_HEIGHT / 2, a[1] + (b[1] - a[1]) * t],
      size: [RAIL_BAR, RAIL_HEIGHT, RAIL_BAR],
      rotation: [0, yaw, 0],
    });
  }
  return boxes;
}

/** Solid concrete steps and steel handrails of one flight (house coordinates). */
function StairMeshes({ shape, concrete, rail }: { shape: NonNullable<ReturnType<typeof stairShape>>; concrete: THREE.Material; rail: THREE.Material }) {
  const steps = useMemo(() => shape.steps.map((s) => meterBoxGeometry(s.size)), [shape]);
  useEffect(() => () => steps.forEach((g) => g.dispose()), [steps]);
  const rails = useMemo(
    () =>
      shape.rails.map((r) => {
        const dx = r.b[0] - r.a[0];
        const dy = r.b[1] - r.a[1];
        const dz = r.b[2] - r.a[2];
        const horiz = Math.hypot(dx, dz);
        return {
          center: [(r.a[0] + r.b[0]) / 2, (r.a[1] + r.b[1]) / 2, (r.a[2] + r.b[2]) / 2] as [number, number, number],
          length: Math.hypot(horiz, dy),
          yaw: Math.atan2(-dz, dx),
          pitch: Math.atan2(dy, horiz),
          posts: [r.a, r.b],
        };
      }),
    [shape],
  );
  return (
    <>
      {shape.steps.map((s, i) => (
        <mesh key={i} geometry={steps[i]} material={concrete} position={s.center} rotation={[0, s.rotationY, 0]} castShadow receiveShadow />
      ))}
      {rails.map((r, i) => (
        <group key={i}>
          {/* rotation order YXZ: yaw first, then tilt about the rail's horizontal cross axis */}
          <mesh material={rail} position={r.center} rotation={[0, r.yaw, r.pitch, "YXZ"]} castShadow>
            <boxGeometry args={[r.length, RAIL_BAR, RAIL_BAR]} />
          </mesh>
          {r.posts.map((p, k) => (
            <mesh key={k} material={rail} position={[p[0], p[1] - RAIL_HEIGHT / 2, p[2]]} castShadow>
              <boxGeometry args={[RAIL_BAR, RAIL_HEIGHT, RAIL_BAR]} />
            </mesh>
          ))}
        </group>
      ))}
    </>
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
