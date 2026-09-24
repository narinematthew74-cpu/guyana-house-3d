"use client";

import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";

/**
 * Procedural high-dynamic-range sky: zenith-to-horizon gradient, forward
 * scattering glow around the sun, a sun disc and soft fair-weather cumulus.
 * Values go well above 1.0 (HDR); the renderer's tone mapping brings them
 * back into range for the visible sky, and the environment render keeps
 * them linear so image-based lighting gets real sky energy.
 *
 * `forEnvironment` drops the sun disc: the directional light is the sun, and
 * a disc in the environment map would light everything twice.
 */
export interface SkyOptions {
  sunDirection: THREE.Vector3;
  forEnvironment?: boolean;
  /** 0 = clear, 1 = overcast. */
  cloudCover?: number;
}

export const SKY_COLORS = {
  zenith: new THREE.Color("#3f78c4"),
  horizon: new THREE.Color("#d9e5ee"),
  ground: new THREE.Color("#5f5a4c"),
  sun: new THREE.Color("#fff1d8"),
};

const vertexShader = /* glsl */ `
varying vec3 vDir;
void main() {
  vDir = normalize(position);
  vec4 p = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  gl_Position = p.xyww; // draw at the far plane
}
`;

const fragmentShader = /* glsl */ `
uniform vec3 uSunDir;
uniform vec3 uZenith;
uniform vec3 uHorizon;
uniform vec3 uGround;
uniform vec3 uSunColor;
uniform float uSunDisc;
uniform float uGlow;
uniform float uCover;
uniform float uBrightness;
varying vec3 vDir;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 5; i++) { v += a * noise(p); p = p * 2.03 + vec2(1.7, 9.2); a *= 0.5; }
  return v;
}

void main() {
  vec3 d = normalize(vDir);
  float h = d.y;
  float cosSun = max(dot(d, normalize(uSunDir)), 0.0);

  // Rayleigh-ish gradient: deep blue overhead, pale hazy horizon.
  vec3 sky = mix(uHorizon, uZenith, pow(clamp(h, 0.0, 1.0), 0.42));
  // Mie forward scattering around the sun.
  sky += uSunColor * (pow(cosSun, 5.0) * 0.35 + pow(cosSun, 48.0) * 0.9) * uGlow;

  if (h > 0.0) {
    // Clouds projected onto a flat layer overhead.
    vec2 p = d.xz / (h + 0.12) * 1.1;
    float n = fbm(p + vec2(4.3, 1.9));
    float cover = smoothstep(1.0 - uCover, 1.25 - uCover, n);
    float fadeHorizon = smoothstep(0.02, 0.22, h);
    float lit = 0.8 + 0.5 * pow(cosSun, 3.0);
    vec3 base = uHorizon * 0.78;
    vec3 top = vec3(1.08, 1.06, 1.02) * lit;
    vec3 cloud = mix(base, top, smoothstep(0.35, 0.9, n));
    sky = mix(sky, cloud, cover * fadeHorizon * 0.92);
  } else {
    // Below the horizon: a hazy band fading into the ground colour.
    sky = mix(uHorizon * 0.92, uGround, smoothstep(0.0, 0.1, -h));
  }

  sky += uSunColor * uSunDisc * smoothstep(0.99955, 0.9998, cosSun);
  gl_FragColor = vec4(sky * uBrightness, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createSkyMaterial({ sunDirection, forEnvironment = false, cloudCover = 0.38 }: SkyOptions) {
  return new THREE.ShaderMaterial({
    name: forEnvironment ? "sky-env" : "sky",
    uniforms: {
      uSunDir: { value: sunDirection.clone().normalize() },
      uZenith: { value: SKY_COLORS.zenith.clone() },
      uHorizon: { value: SKY_COLORS.horizon.clone() },
      uGround: { value: SKY_COLORS.ground.clone() },
      uSunColor: { value: SKY_COLORS.sun.clone() },
      uSunDisc: { value: forEnvironment ? 0 : 40 },
      uGlow: { value: forEnvironment ? 1.2 : 1 },
      uCover: { value: cloudCover },
      uBrightness: { value: forEnvironment ? 1.0 : 1.0 },
    },
    vertexShader,
    fragmentShader,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
  });
}

/** Sky sphere. For the visible sky it follows the camera so it never clips. */
export function SkyDome({ sunDirection, forEnvironment = false, cloudCover }: SkyOptions) {
  const material = useMemo(
    () => createSkyMaterial({ sunDirection, forEnvironment, cloudCover }),
    [sunDirection, forEnvironment, cloudCover],
  );
  const geometry = useMemo(() => new THREE.SphereGeometry(1, 64, 32), []);
  const ref = useRef<THREE.Mesh>(null);
  useFrame(({ camera }) => {
    if (!forEnvironment && ref.current) ref.current.position.copy(camera.position);
  });
  useEffect(
    () => () => {
      material.dispose();
      geometry.dispose();
    },
    [material, geometry],
  );
  return (
    <mesh
      ref={ref}
      name={forEnvironment ? "sky-env" : "sky"}
      geometry={geometry}
      material={material}
      scale={forEnvironment ? 50 : 400}
      frustumCulled={false}
      renderOrder={-1}
    />
  );
}
