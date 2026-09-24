"use client";

import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useThree } from "@react-three/fiber";
import { Environment } from "@react-three/drei";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import { type Bounds, boundsCenter, buildRoof } from "@/lib/geometry";
import { enuDirectionToSite } from "@/lib/geo";
import { type HousePlacement, IDENTITY_PLACEMENT, placedBounds } from "@/lib/placement";
import { SKY_COLORS, SkyDome } from "./SkyDome";

/**
 * Tropical daylight.
 *
 * - Sun: a warm directional light ~46° up in the north-east (for a lot facing
 *   north that is over the front-right of the house, so from the default view
 *   the front is sunlit and the left end is in shade)
 *   (Guyana is ~6–7° N, so the sun is high most of the day), with soft
 *   filtered shadows fitted tightly around the house for crisp but soft edges.
 * - Sky: a procedural HDR sky dome (SkyDome) used both as the visible sky and,
 *   rendered once into a half-float cube map, as the environment for
 *   image-based ambient light and reflections. Nothing is downloaded.
 * - AgX tone mapping (filmic highlight roll-off, natural saturation) and a
 *   light atmospheric haze so distant ground fades into the horizon.
 */
/**
 * The sun, defined geographically (East, North, Up): azimuth ≈ 48.5° (NE),
 * elevation ≈ 46°. A fixed, illustrative daylight direction — not a solar
 * simulation. It is turned into the site frame by the site's bearing.
 */
export const SUN_ENU = { east: 0.52, north: 0.46, up: 0.72 };
/** The sun in a site whose front faces north (bearing 0) — the pre-Milestone-5 default. */
export const SUN_DIRECTION = sunDirectionFor(0);

export function sunDirectionFor(frontBearing: number): THREE.Vector3 {
  return new THREE.Vector3(...enuDirectionToSite(SUN_ENU, frontBearing)).normalize();
}
/** Outdoor exposure; walk mode raises it indoors like eye adaptation. */
export const BASE_EXPOSURE = 1.25;

export function Lighting({
  model,
  lot,
  placement = IDENTITY_PLACEMENT,
  frontBearing = 0,
}: {
  model: HouseModel;
  lot?: Vec2[];
  placement?: HousePlacement;
  frontBearing?: number;
}) {
  const sunDirection = useMemo(() => sunDirectionFor(frontBearing), [frontBearing]);
  const rig = useMemo(() => {
    const hb = placedBounds(model, placement);
    // Shadow frustum: the whole lot (fences cast shadows too), or the house
    // plus room for its shadow when there's no lot.
    const b = lot && lot.length >= 3 ? lotBounds(lot, hb) : hb;
    const [cx, cz] = boundsCenter(b);
    const roof = buildRoof(model);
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
      <ToneMapping />
      <fogExp2 attach="fog" args={[SKY_COLORS.horizon.getHex(), 0.0065]} />
      <SkyDome sunDirection={sunDirection} />

      {/* Image-based light from the same sky (without the sun disc: the
          directional light below is the sun). Rendered once. */}
      <Environment key={frontBearing} resolution={256} frames={1} environmentIntensity={0.55}>
        <SkyDome sunDirection={sunDirection} forEnvironment />
      </Environment>

      <directionalLight
        ref={sun}
        position={rig.sunPosition}
        color={SKY_COLORS.sun}
        intensity={5.5}
        castShadow
        shadow-mapSize={[4096, 4096]}
        shadow-radius={4}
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

/** AgX tone mapping with the outdoor base exposure. */
function ToneMapping() {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    gl.toneMapping = THREE.AgXToneMapping;
    gl.toneMappingExposure = BASE_EXPOSURE;
  }, [gl]);
  return null;
}

function lotBounds(lot: Vec2[], house: Bounds): Bounds {
  const xs = [...lot.map((p) => p[0]), house.minX, house.maxX];
  const zs = [...lot.map((p) => p[1]), house.minZ, house.maxZ];
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
}
