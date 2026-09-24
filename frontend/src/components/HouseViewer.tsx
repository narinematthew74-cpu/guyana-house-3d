"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import type { HouseModel } from "@/lib/houseModel";
import { type ProjectModel, validateProjectModel } from "@/lib/projectModel";
import {
  boundsCenter,
  buildBlockers,
  buildRoof,
  buildWallPieces,
  exteriorBounds,
  spawnPoint,
} from "@/lib/geometry";
import {
  DEFAULT_SELECTION,
  type MaterialSelection,
  type Surface,
  groupedPresets,
} from "@/lib/materials";
import { HouseScene } from "./HouseScene";
import { Lighting } from "./Lighting";
import { SiteScene } from "./SiteScene";
import { WalkControls } from "./WalkControls";
import styles from "./HouseViewer.module.css";

export type ViewMode = "orbit" | "walk";

const SURFACES: { id: Surface; label: string }[] = [
  { id: "walls", label: "Walls" },
  { id: "floor", label: "Floor" },
  { id: "roof", label: "Roof" },
];

export function HouseViewer({ project }: { project: ProjectModel }) {
  const model = project.house;
  const [mode, setMode] = useState<ViewMode>("orbit");
  const [materials, setMaterials] = useState<MaterialSelection>(DEFAULT_SELECTION);
  const [showRoof, setShowRoof] = useState(true);
  const [pendingTextures, setPendingTextures] = useState<Surface[]>([]);

  const errors = useMemo(() => validateProjectModel(project), [project]);
  const blockers = useMemo(() => buildBlockers(buildWallPieces(model)), [model]);
  const spawn = useMemo(() => spawnPoint(model), [model]);
  const orbitPose = useMemo(() => defaultOrbitPose(model), [model]);

  // Esc leaves walk mode.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code === "Escape") setMode("orbit");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (errors.length > 0) {
    return (
      <div className={styles.error} role="alert">
        <h2>Project is invalid</h2>
        <ul>
          {errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className={styles.shell}>
      <aside className={styles.panel} aria-label="Viewer controls">
        <header>
          <h1 className={styles.title}>{project.name}</h1>
          <p className={styles.meta}>
            {model.rooms.length} rooms · {model.walls.length} walls ·{" "}
            {model.openings.filter((o) => o.type === "door").length} doors ·{" "}
            {model.openings.filter((o) => o.type === "window").length} windows
          </p>
        </header>

        <section>
          <h2 className={styles.heading}>View</h2>
          <div className={styles.segmented} role="radiogroup" aria-label="View mode">
            {(["orbit", "walk"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                data-testid={`mode-${m}`}
                className={mode === m ? styles.active : undefined}
                onClick={() => setMode(m)}
              >
                {m === "orbit" ? "Orbit" : "Walk"}
              </button>
            ))}
          </div>
          <label className={styles.check}>
            <input
              type="checkbox"
              checked={showRoof}
              onChange={(e) => setShowRoof(e.target.checked)}
              data-testid="toggle-roof"
            />
            Show roof
          </label>
          <p className={styles.hint}>
            {showRoof
              ? "Hide the roof for an open plan view with room labels."
              : "Plan view: roof, gable ends and ceilings are hidden."}
          </p>
        </section>

        <section>
          <h2 className={styles.heading}>Materials</h2>
          {SURFACES.map(({ id, label }) => (
            <label key={id} className={styles.field}>
              <span>{label}</span>
              <select
                value={materials[id]}
                data-testid={`material-${id}`}
                onChange={(e) => setMaterials((m) => ({ ...m, [id]: e.target.value }))}
              >
                {groupedPresets(id).map(({ group, presets }) => (
                  <optgroup key={group} label={group}>
                    {presets.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.label}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
          ))}
          <p className={styles.hint} data-testid="texture-status" aria-live="polite">
            {pendingTextures.length > 0 ? `Generating ${pendingTextures.join(", ")} texture…` : "\u00a0"}
          </p>
        </section>

        <section>
          <h2 className={styles.heading}>Rooms</h2>
          <ul className={styles.rooms}>
            {model.rooms.map((r) => (
              <li key={r.id}>{r.name}</li>
            ))}
          </ul>
        </section>

        <section className={styles.help}>
          {mode === "orbit" ? (
            <p>
              <b>Orbit:</b> drag to rotate, right-drag to pan, scroll to zoom.
            </p>
          ) : (
            <p>
              <b>Walk:</b> W/A/S/D or arrow keys to move, drag to look, Shift to run, Esc to
              exit.
            </p>
          )}
        </section>
      </aside>

      <div className={styles.stage} data-testid="stage" data-mode={mode}>
        <Canvas
          shadows="percentage"
          dpr={[1, 1.5]}
          camera={{ fov: 50, near: 0.05, far: 1000, position: orbitPose.position }}
          gl={{ preserveDrawingBuffer: true, antialias: true }}
        >
          <Lighting model={model} />
          <StaticShadows version={showRoof ? 1 : 0} />
          <SiteScene site={project.site} house={model} />

          <HouseScene
            model={model}
            materials={materials}
            showRoof={showRoof}
            showLabels={mode === "orbit" && !showRoof}
            onPendingChange={setPendingTextures}
          />

          {mode === "orbit" ? (
            <OrbitRig pose={orbitPose} />
          ) : (
            <WalkControls start={spawn} blockers={blockers} />
          )}
          {process.env.NODE_ENV !== "production" && <DebugHandle mode={mode} />}
        </Canvas>
        {mode === "walk" && <div className={styles.crosshair} aria-hidden />}
      </div>
    </div>
  );
}

interface OrbitPose {
  position: [number, number, number];
  target: [number, number, number];
}

function defaultOrbitPose(model: HouseModel): OrbitPose {
  const b = exteriorBounds(model);
  const [cx, cz] = boundsCenter(b);
  const size = Math.max(b.maxX - b.minX, b.maxZ - b.minZ);
  const roof = buildRoof(model);
  return {
    target: [cx, roof.eaveHeight / 2, cz],
    position: [cx - size * 0.9, size * 0.85, cz - size * 1.1],
  };
}

/** Restores the exterior camera pose every time orbit mode is entered. */
function OrbitRig({ pose }: { pose: OrbitPose }) {
  const camera = useThree((s) => s.camera);
  useLayoutEffect(() => {
    camera.position.set(...pose.position);
    camera.lookAt(...pose.target);
  }, [camera, pose]);
  return (
    <OrbitControls
      makeDefault
      target={pose.target}
      enableDamping
      maxPolarAngle={Math.PI / 2 - 0.05}
      minDistance={2}
      maxDistance={60}
    />
  );
}

/** Dev-only hook so the browser console / e2e checks can inspect the scene. */
function DebugHandle({ mode }: { mode: ViewMode }) {
  const { camera, scene, gl } = useThree();
  useEffect(() => {
    (window as unknown as Record<string, unknown>).__houseViewer = { camera, scene, gl, mode };
  }, [camera, scene, gl, mode]);
  return null;
}

/**
 * The scene is static apart from the camera, so the 4096² sun shadow map
 * only needs re-rendering when geometry changes (e.g. the roof toggle), not
 * every frame. It refreshes for the first few frames (while meshes mount)
 * and whenever `version` changes.
 */
function StaticShadows({ version }: { version: number }) {
  const gl = useThree((s) => s.gl);
  const warmup = useRef(0);
  useEffect(() => {
    gl.shadowMap.autoUpdate = false;
    gl.shadowMap.needsUpdate = true;
    warmup.current = 0;
  }, [gl, version]);
  useFrame(() => {
    if (warmup.current < 30) {
      warmup.current++;
      gl.shadowMap.needsUpdate = true;
    }
  });
  return null;
}
