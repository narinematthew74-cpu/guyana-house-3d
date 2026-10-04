"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import {
  type ProjectModel,
  type SiteModel,
  siteFrontBearing,
  sitePlacement,
  validateProjectModel,
  GROUND_FINISHES,
  type GroundFinish,
} from "@/lib/projectModel";
import {
  type HousePlacement,
  houseToSite,
  houseYawToSite,
  placedBounds,
  placementRotationY,
  walkWorldToSite,
} from "@/lib/placement";
import { projectWithPlacement } from "@/lib/projectEdits";
import { type TerrainData, flatTerrain, terrainProviderFor } from "@/lib/terrain";
import { boundsCenter, spawnPoint } from "@/lib/geometry";
import { houseFloors, houseRoof, walkWorld } from "@/lib/storeys";
import { type Surface, groupedPresets } from "@/lib/materials";
import { effectiveMaterials, effectiveYard } from "@/lib/projectDocument";
import type { CameraPose } from "@/lib/projectRepository";
import type { Surroundings } from "@/lib/surroundings";
import { HouseScene } from "./HouseScene";
import { Lighting } from "./Lighting";
import { InteriorLights } from "./InteriorLights";
import { LIGHTING, TIMES_OF_DAY, type TimeOfDay } from "@/lib/lighting";
import { SITE_PAD, SiteScene } from "./SiteScene";
import { YARD_CHOICES, type YardOptions, applyYardOptions } from "@/lib/yardPresets";
import { SurroundingsScene } from "./SurroundingsScene";
import { WalkControls, requestLock } from "./WalkControls";
import { SiteOverlay } from "./SiteOverlay";
import { SitePanel } from "./SitePanel";
import { type HoverInfo, Highlight, Picker } from "./EditorPicking";
import { Inspector } from "./Inspector";
import { type DesignObjectRef, collectDesignObjects, sameRef } from "@/lib/designObjects";
import { houseLevels } from "@/lib/levels";
import styles from "./HouseViewer.module.css";

export type ViewMode = "orbit" | "walk";

const SURFACES: { id: Surface; label: string }[] = [
  { id: "walls", label: "Walls" },
  { id: "floor", label: "Floor" },
  { id: "roof", label: "Roof" },
];

interface HouseViewerProps {
  project: ProjectModel;
  /** Called with the updated project when the viewer edits it (placement, materials, yard, surroundings). */
  onProjectChange?: (project: ProjectModel) => void;
  /** False while another view (the map) is shown: rendering pauses, state stays. */
  active?: boolean;
  /** Saved camera (presentation state) to start from, if any. */
  initialCamera?: CameraPose | null;
  /** Called when the user finishes moving the orbit camera. */
  onCameraChange?: (pose: CameraPose) => void;
}

export function HouseViewer({ project, onProjectChange, active = true, initialCamera = null, onCameraChange }: HouseViewerProps) {
  const model = project.house;
  const placement = sitePlacement(project.site);
  const frontBearing = siteFrontBearing(project.site);
  const [mode, setMode] = useState<ViewMode>("orbit");
  const [showRoof, setShowRoof] = useState(true);
  // Cutaway: the highest floor shown (index; null = the whole house). View only, not saved.
  const [levelView, setLevelView] = useState<number | null>(null);
  const [showFences, setShowFences] = useState(true);
  // Hover → Edit: the object under the pointer, and the one open in the inspector.
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const [selected, setSelected] = useState<DesignObjectRef | null>(null);
  const [resetCount, setResetCount] = useState(0);
  // A view setting (like orbit/walk), not part of the saved project.
  const [timeOfDay, setTimeOfDay] = useState<TimeOfDay>("day");
  const lighting = LIGHTING[timeOfDay];
  const [pendingTextures, setPendingTextures] = useState<Surface[]>([]);
  // Finishes and yard choices live in the ProjectModel (so they are saved);
  // unknown saved ids render as the defaults (see projectDocument.ts).
  const materials = useMemo(() => effectiveMaterials(project), [project]);
  const yardOptions = useMemo(() => effectiveYard(project), [project]);
  // The yard presets write concrete SiteModel data (fences, gates, drain…).
  const site = useMemo(() => {
    const resolved = applyYardOptions(project.site, project.house, yardOptions);
    // With real surroundings loaded, the real roads replace the stand-in street.
    const withStreet = resolved.surroundings ? { ...resolved, street: null } : resolved;
    return project.site.terrain?.provider === "dem" ? clipDrainToPad(withStreet) : withStreet;
  }, [project, yardOptions]);
  const terrain = useTerrain(project.site, site.lot.polygon);
  const [showSurvey, setShowSurvey] = useState(true);
  const [showSurroundings, setShowSurroundings] = useState(true);
  const [placementNote, setPlacementNote] = useState<string | null>(null);
  const update = (next: ProjectModel) => onProjectChange?.(next);
  /** Apply a new house placement if the house still fits the lot. */
  const placeHouse = (next: HousePlacement) => {
    if (!onProjectChange) return;
    const r = projectWithPlacement(project, next);
    if (!r.ok) {
      setPlacementNote(r.error);
      return;
    }
    setPlacementNote(null);
    update(r.project);
  };
  const setYard = <K extends keyof YardOptions>(key: K, value: YardOptions[K]) =>
    update({ ...project, yard: { ...(project.yard ?? yardOptions), [key]: value } });
  const setMaterial = (surface: Surface, id: string) =>
    update({ ...project, finishes: { materials: { ...materials, ...(project.finishes?.materials ?? {}), [surface]: id } } });
  /** Ground treatment and apron are stored on the SiteModel itself. */
  const setGround = (finish: GroundFinish) => update({ ...project, site: { ...project.site, ground: { ...project.site.ground, finish } } });
  const setApron = (width: number) => update({ ...project, site: { ...project.site, apron: { ...project.site.apron, width } } });
  const apronValue = String(project.site.apron.width);
  const apronChoices = YARD_CHOICES.apron.some((c) => c.id === apronValue)
    ? YARD_CHOICES.apron
    : [...YARD_CHOICES.apron, { id: apronValue, label: `${project.site.apron.width} m (from file)` }];
  const savedGround = project.site.ground?.finish;
  const groundValue: GroundFinish = savedGround && GROUND_FINISHES.includes(savedGround) ? savedGround : "grass";
  const setSurroundings = (surroundings: Surroundings | null) => update({ ...project, site: { ...project.site, surroundings } });
  // A new token whenever anything that casts or receives shadows may have
  // changed (the resolved site, the house, terrain, toggles, time of day),
  // so the static shadow map refreshes. Keyed on the objects themselves
  // rather than a hand-picked list of settings, so nothing can be missed.
  const geometryVersion = useMemo(
    () => ({}),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the dependencies are the point: a new token when any changes
    [site, model, terrain, showRoof, showFences, showSurvey, showSurroundings, project.site.surroundings, timeOfDay],
  );

  const levels = useMemo(() => houseLevels(model), [model]);
  const floors = useMemo(() => houseFloors(model), [model]);
  const cutaway = levelView !== null && levelView < floors.length - 1 ? levelView : null;
  const allRooms = useMemo(() => floors.flatMap((f) => f.model.rooms.map((r) => ({ room: r, floor: f }))), [floors]);
  const allOpenings = useMemo(() => floors.flatMap((f) => f.model.openings), [floors]);
  const designObjects = useMemo(
    () => collectDesignObjects({ house: model, placement, site, showRoof, showFences }),
    [model, placement, site, showRoof, showFences],
  );
  const hoveredObject = hover ? designObjects.find((o) => sameRef(o.ref, hover.ref)) : undefined;
  const selectedObject = selected ? designObjects.find((o) => sameRef(o.ref, selected)) : undefined;

  const errors = useMemo(() => validateProjectModel(project), [project]);
  const world = useMemo(() => walkWorldToSite(walkWorld(model), placement), [model, placement]);
  const spawn = useMemo(() => {
    const s = spawnPoint(model);
    return { position: houseToSite(s.position, placement), yaw: houseYawToSite(s.yaw, placement) };
  }, [model, placement]);
  const orbitPose = useMemo(() => defaultOrbitPose(model, placement), [model, placement]);
  // The last orbit camera (presentation state), per site: a new parcel re-frames the view.
  const [lastPose, setLastPose] = useState<{ key: string; pose: OrbitPose } | null>(
    initialCamera ? { key: `${project.site.parcel?.id ?? "local"}:0`, pose: initialCamera } : null,
  );
  const onOrbitEnd = (pose: OrbitPose) => {
    setLastPose({ key: `${project.site.parcel?.id ?? "local"}:${resetCount}`, pose });
    onCameraChange?.(pose);
  };
  // Re-frame the orbit camera only when the site itself changes, not on every house nudge.
  const orbitKey = project.site.parcel?.id ?? "local";

  // Esc leaves walk mode — but while the mouse is captured, the first Esc only frees it
  // (the browser does that itself; it may or may not also deliver the key press).
  useEffect(() => {
    let freedAt = 0;
    const onLock = () => {
      if (!document.pointerLockElement) freedAt = performance.now();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== "Escape") return;
      const t = e.target;
      if (t instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
      if (document.pointerLockElement || performance.now() - freedAt < 250) return;
      setMode("orbit");
      setSelected(null);
    };
    document.addEventListener("pointerlockchange", onLock);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerlockchange", onLock);
      window.removeEventListener("keydown", onKey);
    };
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
            {floors.length > 1 ? `${floors.length} floors · ` : ""}
            {allRooms.length} rooms · {floors.reduce((n, f) => n + f.model.walls.length, 0)} walls ·{" "}
            {allOpenings.filter((o) => o.type === "door").length} doors ·{" "}
            {allOpenings.filter((o) => o.type === "window").length} windows
            {model.stairs?.length ? ` · ${model.stairs.length} stair${model.stairs.length > 1 ? "s" : ""}` : ""}
          </p>
        </header>

        <SitePanel
          site={project.site}
          house={model}
          lot={site.lot.polygon}
          terrain={terrain}
          editable={Boolean(onProjectChange)}
          onPlace={placeHouse}
          note={placementNote}
          showSurvey={showSurvey}
          onShowSurvey={setShowSurvey}
          showSurroundings={showSurroundings}
          onShowSurroundings={setShowSurroundings}
          onSurroundings={setSurroundings}
          onSiteChange={(next) => update({ ...project, site: next })}
        />

        <section>
          <h2 className={styles.heading}>Materials</h2>
          {SURFACES.map(({ id, label }) => (
            <label key={id} className={styles.field}>
              <span>{label}</span>
              <select
                value={materials[id]}
                data-testid={`material-${id}`}
                onChange={(e) => setMaterial(id, e.target.value)}
              >
                {groupedPresets(id).map(({ group, presets }) => (
                  <optgroup key={group} label={group}>
                    {presets.map((p) => (
                      <option key={p.id} value={p.id} title={p.source}>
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

        <section aria-label="Yard">
          <h2 className={styles.heading}>Yard</h2>
          {project.site.parcel ? (
            <p className={styles.hint} data-testid="yard-lot-fixed">
              Lot: fixed by parcel {project.site.parcel.id}.
            </p>
          ) : (
            <YardSelect label="Lot" id="yard-lot" value={yardOptions.lot} choices={YARD_CHOICES.lot} onChange={(v) => setYard("lot", v)} />
          )}
          <YardSelect label="Ground" id="yard-ground" value={groundValue} choices={YARD_CHOICES.ground} onChange={setGround} />

          <h3 className={styles.subheading}>Fencing</h3>
          <YardSelect label="Front fence" id="yard-front-fence" value={yardOptions.frontFence} choices={YARD_CHOICES.fence} onChange={(v) => setYard("frontFence", v)} />
          <YardSelect label="Side & back fence" id="yard-boundary-fence" value={yardOptions.boundaryFence} choices={YARD_CHOICES.fence} onChange={(v) => setYard("boundaryFence", v)} />
          <YardSelect label="Chain-link height" id="yard-fence-height" value={yardOptions.fenceHeight} choices={YARD_CHOICES.fenceHeight} onChange={(v) => setYard("fenceHeight", v)} />
          <YardSelect label="Driveway gate" id="yard-gate" value={yardOptions.gate} choices={YARD_CHOICES.gate} onChange={(v) => setYard("gate", v)} />
          <div className={styles.pair}>
            <YardSelect label="Wall paint" id="yard-wall-color" value={yardOptions.wallColor} choices={YARD_CHOICES.wallColor} onChange={(v) => setYard("wallColor", v)} />
            <YardSelect label="Steel paint" id="yard-steel-color" value={yardOptions.steelColor} choices={YARD_CHOICES.steelColor} onChange={(v) => setYard("steelColor", v)} />
          </div>
          <YardSelect label="Street drain" id="yard-drain" value={yardOptions.drain} choices={YARD_CHOICES.drain} onChange={(v) => setYard("drain", v)} />

          <h3 className={styles.subheading}>Concrete &amp; paths</h3>
          <YardSelect label="Apron round the house" id="yard-apron" value={apronValue} choices={apronChoices} onChange={(v) => setApron(Number(v))} />
          <YardSelect label="Yard slab" id="yard-slab" value={yardOptions.yardSlab} choices={YARD_CHOICES.yardSlab} onChange={(v) => setYard("yardSlab", v)} />
          <YardSelect
            label="Driveway"
            id="yard-driveway"
            value={yardOptions.driveway}
            choices={[{ id: "none", label: "No driveway" }, ...YARD_CHOICES.surface]}
            onChange={(v) => setYard("driveway", v)}
          />
          <YardSelect label="Paths" id="yard-paths" value={yardOptions.paths} choices={YARD_CHOICES.surface} onChange={(v) => setYard("paths", v)} />
          <YardSelect label="Path width" id="yard-path-width" value={yardOptions.pathWidth} choices={YARD_CHOICES.pathWidth} onChange={(v) => setYard("pathWidth", v)} />
          <YardSelect label="Side path" id="yard-side-path" value={yardOptions.sidePath} choices={YARD_CHOICES.sidePath} onChange={(v) => setYard("sidePath", v)} />
          {site.yardNotes?.length ? (
            <ul className={`${styles.hint} ${styles.notes}`} data-testid="yard-notes">
              {site.yardNotes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          ) : null}
        </section>

        <section>
          <h2 className={styles.heading}>Rooms</h2>
          <ul className={styles.rooms}>
            {allRooms.map(({ room, floor }) => (
              <li key={room.id}>
                {room.name}
                {floors.length > 1 ? <span className={styles.hint}> · {floor.name}</span> : null}
              </li>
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
              <b>Walk:</b> W/A/S/D or arrow keys to move, move the mouse to look, Shift to run. Esc frees
              the mouse (click the view to take it again); Esc again leaves walk mode.
              {floors.length > 1 ? " Walk onto a stair to go up or down." : ""}
            </p>
          )}
        </section>
      </aside>

      <div className={styles.stage} data-testid="stage" data-mode={mode}>
        <div className={styles.toolbar} role="toolbar" aria-label="View">
          <div className={styles.segmented} role="radiogroup" aria-label="View mode">
            {(["orbit", "walk"] as const).map((m) => (
              <button
                key={m}
                type="button"
                role="radio"
                aria-checked={mode === m}
                data-testid={`mode-${m}`}
                className={mode === m ? styles.active : undefined}
                onClick={() => {
                  setMode(m);
                  // Entering walk mode captures the mouse right away (this click counts as the
                  // user gesture), so moving the mouse looks around with no extra click.
                  if (m === "walk") {
                    const canvas = document.querySelector<HTMLCanvasElement>('[data-testid="stage"] canvas');
                    if (canvas) requestLock(canvas);
                  }
                }}
                title={m === "orbit" ? "Orbit: drag to rotate, right-drag to pan, scroll to zoom" : "Walk: W/A/S/D to move, move the mouse to look, Esc frees the mouse"}
              >
                {m === "orbit" ? "Orbit" : "Walk"}
              </button>
            ))}
          </div>
          <div className={styles.segmented} role="radiogroup" aria-label="Time of day">
            {TIMES_OF_DAY.map((t) => (
              <button
                key={t}
                type="button"
                role="radio"
                aria-checked={timeOfDay === t}
                data-testid={`tod-${t}`}
                className={timeOfDay === t ? styles.active : undefined}
                onClick={() => setTimeOfDay(t)}
              >
                {t === "day" ? "Day" : "Night"}
              </button>
            ))}
          </div>
          <button
            type="button"
            className={`${styles.toolButton} ${showRoof ? styles.active : ""}`}
            aria-pressed={showRoof}
            onClick={() => setShowRoof((v) => !v)}
            data-testid="toggle-roof"
            title={showRoof ? "Hide the roof for an open plan view with room labels (view only, not saved)" : "Show the roof (view only, not saved)"}
          >
            Roof
          </button>
          <button
            type="button"
            className={`${styles.toolButton} ${showFences ? styles.active : ""}`}
            aria-pressed={showFences}
            onClick={() => setShowFences((v) => !v)}
            data-testid="toggle-fences"
            title={showFences ? "Hide fences and gates (view only; they stay in the project)" : "Show fences and gates (view only)"}
          >
            Fences
          </button>
          <button type="button" className={styles.toolButton} onClick={() => { setMode("orbit"); setResetCount((c) => c + 1); }} data-testid="view-reset" title="Back to the starting camera view">
            Reset view
          </button>
          <label
            className={styles.levelSelect}
            title={floors.length > 1 ? "Show the whole house, or cut it away above a floor to look into it (view only, not saved)" : "Single-storey house"}
          >
            <span className="sr-only">Level</span>
            <select
              value={cutaway === null ? "all" : String(cutaway)}
              onChange={(e) => setLevelView(e.target.value === "all" ? null : Number(e.target.value))}
              disabled={floors.length < 2}
              data-testid="level-select"
            >
              {floors.length > 1 ? (
                <>
                  <option value="all">Whole house ({floors.length} floors)</option>
                  {levels.slice(0, -1).map((l, i) => (
                    <option key={l.id} value={String(i)}>
                      {l.name} (cut away above)
                    </option>
                  ))}
                </>
              ) : (
                <option value="all">{levels[0].name}</option>
              )}
            </select>
          </label>
          <span className={styles.toolbarHint} data-testid="toolbar-hint">
            {mode === "walk" ? "Walk: W/A/S/D · move the mouse to look · Esc frees the mouse" : "Point at anything and click to edit"}
          </span>
        </div>
        <Canvas
          frameloop={active ? "always" : "never"}
          shadows="percentage"
          dpr={[1, 1.5]}
          camera={{ fov: 50, near: 0.05, far: 1000, position: orbitPose.position }}
          gl={{ preserveDrawingBuffer: true, antialias: true }}
        >
          <Lighting model={model} lot={site.lot.polygon} placement={placement} frontBearing={frontBearing} timeOfDay={timeOfDay} />
          <StaticShadows version={geometryVersion} />
          <SiteScene site={site} house={model} placement={placement} terrain={terrain} showFences={showFences} />
          {showSurroundings && project.site.surroundings && (
            <SurroundingsScene surroundings={project.site.surroundings} groundLevel={site.groundLevel} terrain={terrain} />
          )}
          {showSurvey && (
            <SiteOverlay
              site={site}
              house={model}
              placement={placement}
              frontBearing={frontBearing}
              showLabels={mode === "orbit"}
            />
          )}

          <group
            name="house-placement"
            position={[placement.position[0], 0, placement.position[1]]}
            rotation={[0, placementRotationY(placement), 0]}
          >
            <HouseScene
              model={model}
              materials={materials}
              showRoof={showRoof}
              showLabels={mode === "orbit" && (!showRoof || cutaway !== null)}
              onPendingChange={setPendingTextures}
              timeOfDay={timeOfDay}
              topVisibleFloor={mode === "walk" ? undefined : (cutaway ?? undefined)}
            />
            {floors.map((f) =>
              mode !== "walk" && cutaway !== null && f.index > cutaway ? null : (
                <group key={f.id} position={[0, f.elevation, 0]}>
                  <InteriorLights model={f.model} interior={lighting.interior} />
                </group>
              ),
            )}
          </group>

          <Picker
            objects={designObjects}
            enabled={active && mode === "orbit"}
            hovered={hover?.ref ?? null}
            onHover={setHover}
            onSelect={(ref) => {
              setSelected(ref);
              setHover(null);
            }}
          />
          {mode === "orbit" && hoveredObject && !sameRef(hoveredObject.ref, selected) && <Highlight object={hoveredObject} color="#60a5fa" />}
          {mode === "orbit" && selectedObject && <Highlight object={selectedObject} color="#f59e0b" />}

          {mode === "orbit" ? (
            <OrbitRig key={`${orbitKey}:${resetCount}`} pose={lastPose?.key === `${orbitKey}:${resetCount}` ? lastPose.pose : orbitPose} onEnd={onOrbitEnd} />
          ) : (
            <WalkControls start={spawn} world={world} indoorExposure={lighting.indoorExposure} outdoorExposure={lighting.exposure} />
          )}
          {process.env.NODE_ENV !== "production" && <DebugHandle mode={mode} />}
        </Canvas>
        {mode === "walk" && <div className={styles.crosshair} aria-hidden />}
        {mode === "orbit" && hover && hoveredObject && !sameRef(hover.ref, selected) && (
          <div className={styles.hoverChip} style={{ left: hover.x + 14, top: hover.y + 14 }} data-hover-chip data-testid="hover-chip">
            <span>{hoveredObject.label}</span>
            <button
              type="button"
              onClick={() => {
                setSelected(hover.ref);
                setHover(null);
              }}
              data-testid="hover-edit"
            >
              Edit
            </button>
          </div>
        )}
        {mode === "orbit" && selected && (
          <Inspector
            key={`${selected.kind}:${selected.id}`}
            selected={selected}
            project={project}
            site={site}
            editable={Boolean(onProjectChange)}
            onChange={update}
            onClose={() => setSelected(null)}
          />
        )}
        {showSurroundings && project.site.surroundings && (
          <p className={styles.attribution} data-testid="surroundings-attribution">
            {project.site.surroundings.attribution} · heights approximate
          </p>
        )}
      </div>
    </div>
  );
}

interface OrbitPose {
  position: [number, number, number];
  target: [number, number, number];
}

function defaultOrbitPose(model: HouseModel, placement: HousePlacement): OrbitPose {
  const b = placedBounds(model, placement);
  const [cx, cz] = boundsCenter(b);
  const size = Math.max(b.maxX - b.minX, b.maxZ - b.minZ);
  const roof = houseRoof(model);
  return {
    target: [cx, roof.eaveHeight / 2, cz],
    position: [cx - size * 0.9, size * 0.85, cz - size * 1.1],
  };
}

/**
 * Restores the exterior camera pose every time orbit mode is entered (or the
 * rig is re-keyed for a new site). Later pose changes — e.g. nudging the
 * house — don't move the camera.
 */
function OrbitRig({ pose: latestPose, onEnd }: { pose: OrbitPose; onEnd?: (pose: OrbitPose) => void }) {
  const [pose] = useState(latestPose);
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as { target: THREE.Vector3 } | null;
  const round = (v: number) => Math.round(v * 1000) / 1000;
  const handleEnd = () => {
    if (!onEnd || !controls) return;
    onEnd({
      position: camera.position.toArray().map(round) as [number, number, number],
      target: controls.target.toArray().map(round) as [number, number, number],
    });
  };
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
      maxDistance={140}
      onEnd={handleEnd}
    />
  );
}

/** Dev-only hook so the browser console / e2e checks can inspect the scene. */
function DebugHandle({ mode }: { mode: ViewMode }) {
  const { camera, scene, gl, controls } = useThree();
  useEffect(() => {
    (window as unknown as Record<string, unknown>).__houseViewer = { camera, scene, gl, controls, mode };
  }, [camera, scene, gl, controls, mode]);
  return null;
}

/**
 * The scene is static apart from the camera, so the 4096² sun shadow map
 * only needs re-rendering when geometry changes (e.g. the roof toggle), not
 * every frame. It refreshes for the first few frames (while meshes mount)
 * and whenever `version` changes.
 */
function StaticShadows({ version }: { version: object }) {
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

function YardSelect<T extends string>({
  label,
  id,
  value,
  choices,
  onChange,
}: {
  label: string;
  id: string;
  value: T;
  choices: readonly { id: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <label className={styles.field} htmlFor={id}>
      <span>{label}</span>
      <select id={id} data-testid={id} value={value} onChange={(e) => onChange(e.target.value as T)}>
        {choices.map((c) => (
          <option key={c.id} value={c.id}>
            {c.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * Ground heights for the site from its terrain provider. Starts with the flat
 * placeholder synchronously so the first frame has ground.
 */
function useTerrain(site: SiteModel, lot: Vec2[]): TerrainData {
  const bounds = useMemo(() => {
    const xs = lot.map((p) => p[0]);
    const zs = lot.map((p) => p[1]);
    return { minX: Math.min(...xs) - 50, minZ: Math.min(...zs) - 50, maxX: Math.max(...xs) + 50, maxZ: Math.max(...zs) + 50 };
  }, [lot]);
  const [terrain, setTerrain] = useState<TerrainData>(() => flatTerrain({ site, bounds }));
  useEffect(() => {
    let cancelled = false;
    void terrainProviderFor(site.terrain)
      .getTerrain({ site, bounds })
      .then((t) => {
        if (!cancelled) setTerrain(t);
      });
    return () => {
      cancelled = true;
    };
  }, [site, bounds]);
  return terrain;
}

/**
 * With DEM terrain the yard sits on a level pad around the lot (SITE_PAD);
 * shorten the street drain to that pad so it doesn't cut through terrain.
 */
function clipDrainToPad(site: SiteModel): SiteModel {
  const d = site.drain;
  if (!d) return site;
  const xs = site.lot.polygon.map((p) => p[0]);
  const x0 = Math.min(...xs) - SITE_PAD + 0.5;
  const x1 = Math.max(...xs) + SITE_PAD - 0.5;
  const shift = x0 - d.line[0][0];
  const len = x1 - x0;
  return {
    ...site,
    drain: {
      ...d,
      line: [
        [x0, d.line[0][1]],
        [x1, d.line[1][1]],
      ],
      bridges: d.bridges.map((b) => ({ ...b, offset: b.offset - shift })).filter((b) => b.offset - b.width / 2 >= 0 && b.offset + b.width / 2 <= len),
    },
  };
}
