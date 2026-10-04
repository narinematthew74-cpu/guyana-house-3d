"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import type { Vec2 } from "@/lib/houseModel";
import { resolveCollisions } from "@/lib/geometry";
import { type WalkState, type WalkWorld, walkMove } from "@/lib/storeys";

/** Standing adult eye height above the finished floor (m). */
export const EYE_HEIGHT = 1.62;
const PLAYER_RADIUS = 0.25; // shoulder half-width, keeps the camera off walls
const WALK_SPEED = 1.4; // m/s, a normal indoor walking pace
const RUN_MULTIPLIER = 2;
const ACCELERATION = 9; // 1/s: how quickly velocity eases to the target
const TURN_SPEED = 1.6; // rad/s for arrow keys
const LOOK_SENSITIVITY = 0.0046; // rad per pixel of mouse movement
const LOOK_SMOOTHING = 18; // 1/s: how quickly the view catches up with input
const MAX_PITCH = (80 * Math.PI) / 180;
const MAX_STEP = 0.05; // m per collision sub-step
const WALK_FOV = 70; // wider, closer to human peripheral vision indoors
const BOB_AMPLITUDE = 0.012; // m, subtle head bob while walking
const CLIMB_SMOOTHING = 14; // 1/s: how quickly eye height follows the steps (no jolt per tread)
const STRIDE = 0.75; // m per step
/**
 * Indoors the eye adapts to the lower light level, so walk mode eases the
 * tone-mapping exposure up (like a camera's auto-exposure) and orbit mode
 * returns it to the outdoor value.
 */
const ADAPTATION_RATE = 2.5; // 1/s

interface WalkControlsProps {
  start: { position: Vec2; yaw: number };
  /** Floors (walls, rails, columns) and stairs, in the site frame. */
  world: WalkWorld;
  /** Exposure the eye adapts to while walking (from the time-of-day preset, lib/lighting.ts). */
  indoorExposure?: number;
  /** Exposure restored when walk mode ends. */
  outdoorExposure?: number;
}

/**
 * First-person walk mode.
 *
 * - W/S or ↑/↓ move forward/back, A/D strafe, ←/→ turn, Shift runs.
 * - Mouse look like a game: the view captures the mouse (pointer lock) when
 *   walk mode starts or on a click, and then just moving the mouse turns the
 *   view — no button held. Esc frees the mouse. Where pointer lock isn't
 *   available, click-and-drag still looks around.
 *
 * Movement eases in and out (velocity is smoothed) and so does the view, so
 * the camera never jerks. Collision is resolved in 2D against the blockers of
 * the floor you are on: walls stop you and you slide along them, while
 * doorways (which only have a lintel overhead) let you through. Walking onto
 * a flight at either end takes you up or down it (lib/storeys.ts walkMove).
 */
export function WalkControls({ start, world, indoorExposure = 1.55, outdoorExposure }: WalkControlsProps) {
  // Refs, so switching day/night while walking adapts smoothly instead of resetting the walk.
  const indoor = useRef(indoorExposure);
  const outdoor = useRef(outdoorExposure);
  useEffect(() => {
    indoor.current = indoorExposure;
    outdoor.current = outdoorExposure;
  }, [indoorExposure, outdoorExposure]);
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const gl = useThree((s) => s.gl);
  const keys = useRef(new Set<string>());
  const target = useRef({ yaw: start.yaw, pitch: 0 });
  const view = useRef({ yaw: start.yaw, pitch: 0 });
  const walk = useRef<WalkState>({ pos: [start.position[0], start.position[1]], floor: world.floors[0]?.id ?? "ground", stair: null });
  const eyeBase = useRef(0); // floor (or stair) height under the eye, eased
  const eyeBaseTarget = useRef(0);
  const vel = useRef<Vec2>([0, 0]);
  const walked = useRef(0);

  // Place the camera at the spawn point whenever walk mode starts, and use a
  // wider field of view while walking.
  useEffect(() => {
    target.current = { yaw: start.yaw, pitch: 0 };
    view.current = { yaw: start.yaw, pitch: 0 };
    vel.current = [0, 0];
    const ground = world.floors[0];
    walk.current = {
      pos: resolveCollisions([start.position[0], start.position[1]], PLAYER_RADIUS, ground?.blockers ?? []),
      floor: ground?.id ?? "ground",
      stair: null,
    };
    eyeBase.current = ground?.elevation ?? 0;
    eyeBaseTarget.current = eyeBase.current;
    camera.position.set(walk.current.pos[0], eyeBase.current + EYE_HEIGHT, walk.current.pos[1]);
    camera.rotation.set(0, start.yaw, 0, "YXZ");
    const prevFov = camera.fov;
    camera.fov = WALK_FOV;
    camera.updateProjectionMatrix();
    const prevExposure = gl.toneMappingExposure;
    return () => {
      camera.fov = prevFov;
      camera.updateProjectionMatrix();
      gl.toneMappingExposure = outdoor.current ?? prevExposure;
    };
  }, [camera, gl, start, world]);

  useEffect(() => {
    const isFormField = (t: EventTarget | null) =>
      t instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName);
    const down = (e: KeyboardEvent) => {
      if (isFormField(e.target)) return;
      keys.current.add(e.code);
      if (e.code.startsWith("Arrow")) e.preventDefault();
    };
    const up = (e: KeyboardEvent) => keys.current.delete(e.code);
    const clear = () => keys.current.clear();
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", clear);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", clear);
    };
  }, []);

  useEffect(() => {
    const el = gl.domElement;
    let dragging = false;
    let last: [number, number] = [0, 0];
    const locked = () => document.pointerLockElement === el;
    const look = (dx: number, dy: number) => {
      target.current.yaw -= dx * LOOK_SENSITIVITY;
      target.current.pitch = clamp(target.current.pitch - dy * LOOK_SENSITIVITY, -MAX_PITCH, MAX_PITCH);
    };
    const onDown = (e: PointerEvent) => {
      if (locked()) return;
      // A click captures the mouse; until it is captured (or where it can't be), drag to look.
      requestLock(el);
      dragging = true;
      last = [e.clientX, e.clientY];
      el.setPointerCapture(e.pointerId);
    };
    const onMove = (e: PointerEvent) => {
      if (locked()) {
        // Ignore the occasional huge jump some browsers report right after locking.
        if (Math.abs(e.movementX) < 300 && Math.abs(e.movementY) < 300) look(e.movementX, e.movementY);
        return;
      }
      if (!dragging) return;
      look(e.clientX - last[0], e.clientY - last[1]);
      last = [e.clientX, e.clientY];
    };
    const onUp = (e: PointerEvent) => {
      dragging = false;
      if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId);
    };
    const onLockChange = () => {
      el.style.cursor = locked() ? "none" : "pointer";
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointercancel", onUp);
    document.addEventListener("pointerlockchange", onLockChange);
    onLockChange();
    return () => {
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("pointercancel", onUp);
      document.removeEventListener("pointerlockchange", onLockChange);
      if (locked()) document.exitPointerLock();
      el.style.cursor = "";
    };
  }, [gl]);

  useFrame((_, rawDelta) => {
    const dt = Math.min(rawDelta, 0.25); // avoid huge jumps after a stall
    const k = keys.current;
    const t = target.current;
    const v = view.current;

    if (k.has("ArrowLeft")) t.yaw += TURN_SPEED * dt;
    if (k.has("ArrowRight")) t.yaw -= TURN_SPEED * dt;

    // Ease the view toward the input (frame-rate independent).
    const look = 1 - Math.exp(-LOOK_SMOOTHING * dt);
    v.yaw += (t.yaw - v.yaw) * look;
    v.pitch += (t.pitch - v.pitch) * look;

    const forward = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
    const strafe = (k.has("KeyD") ? 1 : 0) - (k.has("KeyA") ? 1 : 0);
    const running = k.has("ShiftLeft") || k.has("ShiftRight");

    // Desired velocity in world space. Camera looks along (-sin yaw, -cos yaw).
    let want: Vec2 = [0, 0];
    if (forward !== 0 || strafe !== 0) {
      const speed = WALK_SPEED * (running ? RUN_MULTIPLIER : 1);
      const len = Math.hypot(forward, strafe);
      const sin = Math.sin(v.yaw);
      const cos = Math.cos(v.yaw);
      want = [
        ((-sin * forward + cos * strafe) / len) * speed,
        ((-cos * forward - sin * strafe) / len) * speed,
      ];
    }
    const ease = 1 - Math.exp(-ACCELERATION * dt);
    vel.current = [
      vel.current[0] + (want[0] - vel.current[0]) * ease,
      vel.current[1] + (want[1] - vel.current[1]) * ease,
    ];

    const dx = vel.current[0] * dt;
    const dz = vel.current[1] * dt;
    const dist = Math.hypot(dx, dz);
    let floorY = eyeBaseTarget.current;
    if (dist > 1e-5) {
      const before = walk.current.pos;
      // Sub-step so a slow frame can't tunnel through a thin interior wall.
      const steps = Math.max(1, Math.ceil(dist / MAX_STEP));
      for (let i = 0; i < steps; i++) {
        const p = walk.current.pos;
        const r = walkMove(world, walk.current, [p[0] + dx / steps, p[1] + dz / steps], PLAYER_RADIUS, resolveCollisions);
        walk.current = r.state;
        floorY = r.y;
      }
      // Keep only the velocity that actually happened, so pushing into a wall
      // doesn't build up speed and you slide smoothly along it instead.
      const pos = walk.current.pos;
      const moved: Vec2 = [pos[0] - before[0], pos[1] - before[1]];
      vel.current = [moved[0] / dt, moved[1] / dt];
      walked.current += Math.hypot(moved[0], moved[1]);
      eyeBaseTarget.current = floorY;
    }
    eyeBase.current += (floorY - eyeBase.current) * (1 - Math.exp(-CLIMB_SMOOTHING * dt));

    gl.toneMappingExposure += (indoor.current - gl.toneMappingExposure) * (1 - Math.exp(-ADAPTATION_RATE * dt));

    const speedNow = Math.hypot(vel.current[0], vel.current[1]);
    const bob = Math.sin((walked.current / STRIDE) * Math.PI) * BOB_AMPLITUDE * Math.min(1, speedNow / WALK_SPEED);
    camera.position.set(walk.current.pos[0], eyeBase.current + EYE_HEIGHT + bob, walk.current.pos[1]);
    camera.rotation.set(v.pitch, v.yaw, 0, "YXZ");
  });

  return null;
}

/** Capture the mouse for mouse-look (needs a click or key press to have just happened). */
export function requestLock(el: HTMLElement) {
  try {
    const r = el.requestPointerLock() as unknown;
    if (r instanceof Promise) r.catch(() => undefined); // declined or not allowed: drag-to-look still works
  } catch {
    // not supported: drag-to-look still works
  }
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}
