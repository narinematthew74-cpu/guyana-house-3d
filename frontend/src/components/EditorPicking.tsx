"use client";

import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Line } from "@react-three/drei";
import { type DesignObject, type DesignObjectRef, type PickShape, pickDesignObject, sameRef } from "@/lib/designObjects";

export interface HoverInfo {
  ref: DesignObjectRef;
  label: string;
  /** Pointer position in the stage (px) when the hover started. */
  x: number;
  y: number;
}

/**
 * Hover and click-to-select for DesignObjects. Picking uses the objects'
 * own pick shapes (lib/designObjects), not the rendered meshes, so it works
 * the same for every object kind and never depends on how things are drawn.
 * A click is a press + release without dragging (so orbiting never selects).
 */
export function Picker({
  objects,
  enabled,
  hovered,
  onHover,
  onSelect,
}: {
  objects: DesignObject[];
  enabled: boolean;
  hovered: DesignObjectRef | null;
  onHover: (h: HoverInfo | null) => void;
  onSelect: (ref: DesignObjectRef | null) => void;
}) {
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera);
  const latest = useRef({ objects, hovered, onHover, onSelect });
  useEffect(() => {
    latest.current = { objects, hovered, onHover, onSelect };
  }, [objects, hovered, onHover, onSelect]);

  useEffect(() => {
    const el = gl.domElement;
    if (!enabled) {
      latest.current.onHover(null);
      return;
    }
    const raycaster = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    let frame = 0;
    let last: PointerEvent | null = null;
    let down: { x: number; y: number; t: number } | null = null;

    const pick = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      const o = raycaster.ray.origin;
      const d = raycaster.ray.direction;
      return { hit: pickDesignObject(latest.current.objects, [o.x, o.y, o.z], [d.x, d.y, d.z]), x: e.clientX - r.left, y: e.clientY - r.top };
    };
    const update = () => {
      frame = 0;
      if (!last) return;
      const { hit, x, y } = pick(last);
      const cur = latest.current.hovered;
      if (!hit) {
        if (cur) latest.current.onHover(null);
      } else if (!sameRef(cur, hit.object.ref)) {
        latest.current.onHover({ ref: hit.object.ref, label: hit.object.label, x, y });
      }
    };
    const onMove = (e: PointerEvent) => {
      if (e.buttons) return; // dragging the camera
      last = e;
      if (!frame) frame = requestAnimationFrame(update);
    };
    const onLeave = (e: PointerEvent) => {
      // Moving onto the hover chip (its Edit button) keeps the hover.
      const to = e.relatedTarget as Element | null;
      if (to?.closest?.("[data-hover-chip]")) return;
      last = null;
      latest.current.onHover(null);
    };
    const onDown = (e: PointerEvent) => {
      down = { x: e.clientX, y: e.clientY, t: performance.now() };
    };
    const onUp = (e: PointerEvent) => {
      if (!down || e.button !== 0) return;
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      const quick = performance.now() - down.t < 600;
      down = null;
      if (moved > 5 || !quick) return;
      const { hit } = pick(e);
      latest.current.onSelect(hit ? hit.object.ref : null);
    };
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerleave", onLeave);
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerup", onUp);
    return () => {
      if (frame) cancelAnimationFrame(frame);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerleave", onLeave);
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointerup", onUp);
    };
  }, [gl, camera, enabled]);

  return null;
}

/** Outline of an object's pick shapes: box edges, or the outline of an area. */
export function Highlight({ object, color }: { object: DesignObject; color: string }) {
  return (
    <group name={`highlight:${object.ref.kind}:${object.ref.id}`}>
      {object.shapes.map((s, i) => (
        <ShapeOutline key={i} shape={s} color={color} />
      ))}
    </group>
  );
}

function ShapeOutline({ shape, color }: { shape: PickShape; color: string }) {
  const edges = useMemo(() => {
    if (shape.type !== "box") return null;
    // Slightly larger than the box so the outline isn't hidden in the surface.
    return new THREE.EdgesGeometry(new THREE.BoxGeometry(shape.size[0] + 0.02, shape.size[1] + 0.02, shape.size[2] + 0.02));
  }, [shape]);
  useEffect(() => () => edges?.dispose(), [edges]);
  if (shape.type === "box") {
    return (
      <lineSegments geometry={edges!} position={shape.center} rotation={[0, shape.rotationY, 0]} renderOrder={10}>
        <lineBasicMaterial color={color} depthTest={false} transparent opacity={0.9} />
      </lineSegments>
    );
  }
  const y = shape.y + 0.03;
  const ring = [...shape.polygon, shape.polygon[0]].map(([x, z]) => [x, y, z] as [number, number, number]);
  return <Line points={ring} color={color} lineWidth={2.5} depthTest={false} renderOrder={10} />;
}
