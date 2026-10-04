"use client";

import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Environment } from "@react-three/drei";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import { type Bounds, boundsCenter } from "@/lib/geometry";
import { houseRoof } from "@/lib/storeys";
import { enuDirectionToSite } from "@/lib/geo";
import { type HousePlacement, IDENTITY_PLACEMENT, placedBounds } from "@/lib/placement";
import { SkyDome } from "./SkyDome";
import { type EnuDirection, LIGHTING, type TimeOfDay } from "@/lib/lighting";

/**
 * Scene lighting for a time of day (presets in lib/lighting.ts).
 *
 * - Key light: one shadow-casting directional light — a low warm sun by day,
 *   a cool soft moon by night — with soft PCF shadows fitted to the lot.
 * - Fill: a hemisphere light (sky above, ground bounce below) plus
 *   image-based light from the same procedural sky (SkyDome, rendered once
 *   into a cube map; nothing is downloaded).
 * - ACES filmic tone mapping at a sub-1 exposure for contrast without
 *   blown-out whites, and exponential fog in the horizon colour so the
 *   house stands out against a calmer background.
 * - Interior room lights (and door lamps at night) come from <InteriorLights> (placed in
 *   the house frame by HouseViewer).
 */
/** The day key light in East/North/Up: azimuth 48.5° (NE), elevation 28°. Illustrative, not a solar simulation. */
export const SUN_ENU = LIGHTING.day.key.direction;
/** The sun in a site whose front faces north (bearing 0). */
export const SUN_DIRECTION = sunDirectionFor(0);

export function sunDirectionFor(frontBearing: number, enu: EnuDirection = SUN_ENU): THREE.Vector3 {
  return new THREE.Vector3(...enuDirectionToSite(enu, frontBearing)).normalize();
}

export function Lighting({
  model,
  lot,
  placement = IDENTITY_PLACEMENT,
  frontBearing = 0,
  timeOfDay = "day",
}: {
  model: HouseModel;
  lot?: Vec2[];
  placement?: HousePlacement;
  frontBearing?: number;
  timeOfDay?: TimeOfDay;
}) {
  const preset = LIGHTING[timeOfDay];
  const sunDirection = useMemo(() => sunDirectionFor(frontBearing, preset.key.direction), [frontBearing, preset]);
  const rig = useMemo(() => {
    const hb = placedBounds(model, placement);
    // Shadow frustum: the whole lot (fences cast shadows too), or the house
    // plus room for its shadow when there's no lot.
    const b = lot && lot.length >= 3 ? lotBounds(lot, hb) : hb;
    const [cx, cz] = boundsCenter(b);
    const roof = houseRoof(model);
    const half = Math.max(b.maxX - b.minX, b.maxZ - b.minZ) / 2 + model.roof.overhang + (lot ? 2 : 5);
    const target = new THREE.Vector3(cx, roof.ridgeHeight / 3, cz);
    const distance = 45;
    return {
      target,
      sunPosition: target.clone().addScaledVector(sunDirection, distance),
      half,
      far: distance * 2,
    };
  }, [model, lot, placement, sunDirection]);

  const sun = useRef<THREE.DirectionalLight>(null);
  // The light's target isn't part of the scene graph, so place it by hand.
  useLayoutEffect(() => {
    const light = sun.current;
    if (!light) return;
    light.target.position.copy(rig.target);
    light.target.updateMatrixWorld();
  }, [rig]);

  return (
    <>
      <ToneMapping exposure={preset.exposure} />
      <fogExp2 key={`fog-${timeOfDay}`} attach="fog" args={[new THREE.Color(preset.fog.color).getHex(), preset.fog.density]} />
      <SkyDome sunDirection={sunDirection} style={preset.sky} />

      {/* Image-based light from the same sky (without the disc: the directional
          light below is the sun or moon). Rendered once per time of day. */}
      <Environment key={`${frontBearing}-${timeOfDay}`} resolution={256} frames={1} environmentIntensity={preset.environmentIntensity}>
        <SkyDome sunDirection={sunDirection} style={preset.sky} forEnvironment />
      </Environment>

      <hemisphereLight args={[preset.fill.sky, preset.fill.ground, preset.fill.intensity]} />
      <directionalLight
        ref={sun}
        position={rig.sunPosition}
        color={preset.key.color}
        intensity={preset.key.intensity}
        castShadow
        shadow-mapSize={[4096, 4096]}
        shadow-radius={preset.key.shadowRadius}
        shadow-blurSamples={16}
        shadow-bias={-0.0003}
        shadow-normalBias={0.025}
        shadow-camera-left={-rig.half}
        shadow-camera-right={rig.half}
        shadow-camera-top={rig.half}
        shadow-camera-bottom={-rig.half}
        shadow-camera-near={1}
        shadow-camera-far={rig.far}
      />
    </>
  );
}

/** ACES filmic tone mapping at the time-of-day exposure. */
function ToneMapping({ exposure }: { exposure: number }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    gl.toneMapping = THREE.ACESFilmicToneMapping;
    gl.toneMappingExposure = exposure;
  }, [gl, exposure]);
  return null;
}

function lotBounds(lot: Vec2[], house: Bounds): Bounds {
  const xs = [...lot.map((p) => p[0]), house.minX, house.maxX];
  const zs = [...lot.map((p) => p[1]), house.minZ, house.maxZ];
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
}
