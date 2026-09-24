"use client";

import { useEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import type { Blocker } from "@/lib/geometry";
import type { Vec2 } from "@/lib/houseModel";
import { resolveCollisions } from "@/lib/geometry";

export const EYE_HEIGHT = 1.6;
const PLAYER_RADIUS = 0.25;
const WALK_SPEED = 2.2; // m/s
const RUN_MULTIPLIER = 2;
const TURN_SPEED = 1.8; // rad/s for arrow keys
const LOOK_SENSITIVITY = 0.004; // rad per pixel dragged
const MAX_PITCH = (80 * Math.PI) / 180;
const MAX_STEP = 0.05; // m per collision sub-step

interface WalkControlsProps {
  start: { position: Vec2; yaw: number };
  blockers: Blocker[];
}

/**
 * First-person walk mode.
 *
 * - W/S or ↑/↓ move forward/back, A/D strafe, ←/→ turn, Shift runs.
 * - Click-and-drag on the view to look around (no pointer lock needed).
 *
 * Movement is resolved in 2D against wall blockers, so walls stop you but
 * doorways (which only have a lintel overhead) let you through.
 */
export function WalkControls({ start, blockers }: WalkControlsProps) {
  const camera = useThree((s) => s.camera);
  const gl = useThree((s) => s.gl);
  const keys = useRef(new Set<string>());
  const view = useRef({ yaw: start.yaw, pitch: 0 });
  const pos = useRef<Vec2>([start.position[0], start.position[1]]);

  // Place the camera at the spawn point whenever walk mode starts.
  useEffect(() => {
    view.current = { yaw: start.yaw, pitch: 0 };
    pos.current = resolveCollisions([start.position[0], start.position[1]], PLAYER_RADIUS, blockers);
    camera.position.set(pos.current[0], EYE_HEIGHT, pos.current[1]);
    camera.rotation.set(0, start.yaw, 0, "YXZ");
  }, [camera, start, blockers]);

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
    const onDown = (e: PointerEvent) => {
      dragging = true;
      last = [e.clientX, e.clientY];
      el.setPointerCapture(e.pointerId);
    };
    const onMove = (e: PointerEvent) => {
      if (!dragging) return;
      const dx = e.clientX - last[0];
      const dy = e.clientY - last[1];
      last = [e.clientX, e.clientY];
      view.current.yaw -= dx * LOOK_SENSITIVITY;
      view.current.pitch = clamp(view.current.pitch - dy * LOOK_SENSITIVITY, -MAX_PITCH, MAX_PITCH);
    };
    const onUp = (e: PointerEvent) => {
      dragging = false;
      if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId);
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointercancel", onUp);
    el.style.cursor = "grab";
    return () => {
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("pointercancel", onUp);
      el.style.cursor = "";
    };
  }, [gl]);

  useFrame((_, rawDelta) => {
    const delta = Math.min(rawDelta, 0.25); // avoid huge jumps after a stall
    const k = keys.current;
    const v = view.current;

    if (k.has("ArrowLeft")) v.yaw += TURN_SPEED * delta;
    if (k.has("ArrowRight")) v.yaw -= TURN_SPEED * delta;

    const forward = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0);
    const strafe = (k.has("KeyD") ? 1 : 0) - (k.has("KeyA") ? 1 : 0);

    if (forward !== 0 || strafe !== 0) {
      const speed = WALK_SPEED * (k.has("ShiftLeft") || k.has("ShiftRight") ? RUN_MULTIPLIER : 1);
      const len = Math.hypot(forward, strafe);
      const sin = Math.sin(v.yaw);
      const cos = Math.cos(v.yaw);
      // Camera looks along (-sin yaw, -cos yaw); right is (cos yaw, -sin yaw).
      const dx = ((-sin * forward + cos * strafe) / len) * speed * delta;
      const dz = ((-cos * forward - sin * strafe) / len) * speed * delta;
      // Sub-step so a slow frame can't tunnel through a thin interior wall.
      const steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / MAX_STEP));
      for (let i = 0; i < steps; i++) {
        pos.current = resolveCollisions(
          [pos.current[0] + dx / steps, pos.current[1] + dz / steps],
          PLAYER_RADIUS,
          blockers,
        );
      }
    }

    camera.position.set(pos.current[0], EYE_HEIGHT, pos.current[1]);
    camera.rotation.set(v.pitch, v.yaw, 0, "YXZ");
  });

  return null;
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, v));
}
