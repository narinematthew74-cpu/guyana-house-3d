"use client";

import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { ContactShadows, Environment, Sky } from "@react-three/drei";
import type { HouseModel } from "@/lib/houseModel";
import { boundsCenter, buildRoof, exteriorBounds } from "@/lib/geometry";

/**
 * Tropical daylight: a high, slightly warm sun (Guyana sits ~6–7° N, so the
 * sun is high most of the day), sky-dome image-based lighting for ambient
 * light and reflections, soft filtered sun shadows fitted to the house, and
 * a contact shadow where the slab meets the ground.
 *
 * The environment map is rendered locally from the procedural sky, so there
 * is nothing to download and metal roofs / polished floors reflect the same
 * sky you see.
 */
export const GROUND_Y = -0.15;

// Mid-morning sun over the front-left of the house, ~50° above the horizon.
const SUN_DIRECTION = new THREE.Vector3(-0.5, 0.78, -0.45).normalize();

export function Lighting({ model }: { model: HouseModel }) {
  const rig = useMemo(() => {
    const b = exteriorBounds(model);
    const [cx, cz] = boundsCenter(b);
    const roof = buildRoof(model);
    const overhang = model.roof.overhang;
    const half = Math.max(b.maxX - b.minX, b.maxZ - b.minZ) / 2 + overhang + 4;
    const target = new THREE.Vector3(cx, roof.ridgeHeight / 2, cz);
    const distance = 40;
    return {
      target,
      sunPosition: target.clone().addScaledVector(SUN_DIRECTION, distance),
      half,
      far: distance * 2,
      span: [b.maxX - b.minX + 2 * overhang, b.maxZ - b.minZ + 2 * overhang] as const,
      center: [cx, cz] as const,
    };
  }, [model]);

  const sun = useRef<THREE.DirectionalLight>(null);
  // The light's target isn't part of the scene graph, so place it by hand.
  useLayoutEffect(() => {
    const light = sun.current;
    if (!light) return;
    light.target.position.copy(rig.target);
    light.target.updateMatrixWorld();
  }, [rig]);

  const sky = SUN_DIRECTION.clone().multiplyScalar(100).toArray();

  return (
    <>
      <color attach="background" args={["#bcd9ef"]} />
      <Sky sunPosition={sky} turbidity={5} rayleigh={1.1} mieCoefficient={0.004} mieDirectionalG={0.85} />

      {/* Image-based light from a sun-less sky gradient. The directional light
          below is the sun; putting the (extremely bright) sun disc into the
          environment as well would light everything twice and wash it out. */}
      <Environment resolution={128} frames={1} environmentIntensity={0.55}>
        <SkyDome />
      </Environment>

      <hemisphereLight args={["#dbeaf7", "#6a6456", 0.15]} />
      <directionalLight
        ref={sun}
        position={rig.sunPosition}
        color="#fff3e2"
        intensity={3.6}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-radius={3}
        shadow-bias={-0.0004}
        shadow-normalBias={0.03}
        shadow-camera-left={-rig.half}
        shadow-camera-right={rig.half}
        shadow-camera-top={rig.half}
        shadow-camera-bottom={-rig.half}
        shadow-camera-near={1}
        shadow-camera-far={rig.far}
      />

      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[rig.center[0], GROUND_Y, rig.center[1]]} receiveShadow>
        <planeGeometry args={[240, 240]} />
        <meshStandardMaterial color="#6f9a5a" roughness={1} />
      </mesh>

      {/* Soft ambient-occlusion style contact shadow around the slab. */}
      <ContactShadows
        position={[rig.center[0], GROUND_Y + 0.004, rig.center[1]]}
        width={rig.span[0] + 6}
        height={rig.span[1] + 6}
        scale={[rig.span[0] + 6, rig.span[1] + 6]}
        resolution={1024}
        far={1.2}
        blur={2.2}
        opacity={0.55}
        color="#1d2a17"
        frames={1}
      />
    </>
  );
}

/** Gradient sky sphere (zenith blue → hazy horizon → neutral warm ground bounce). */
function SkyDome() {
  const geometry = useMemo(() => {
    const g = new THREE.SphereGeometry(100, 48, 24);
    const pos = g.getAttribute("position");
    const colors = new Float32Array(pos.count * 3);
    const zenith = new THREE.Color("#7ea4cc");
    const horizon = new THREE.Color("#e3e9ec");
    const ground = new THREE.Color("#6a6456");
    const c = new THREE.Color();
    for (let i = 0; i < pos.count; i++) {
      const y = pos.getY(i) / 100;
      if (y >= 0) c.lerpColors(horizon, zenith, Math.pow(y, 0.6));
      else c.lerpColors(horizon, ground, Math.min(1, -y * 6));
      colors.set([c.r, c.g, c.b], i * 3);
    }
    g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    return g;
  }, []);
  return (
    <mesh geometry={geometry}>
      <meshBasicMaterial vertexColors side={THREE.BackSide} toneMapped={false} />
    </mesh>
  );
}
