"use client";

import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { LIGHTING, type LightingPreset } from "@/lib/lighting";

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
  /** Direction of the key light (sun or moon), site frame. */
  sunDirection: THREE.Vector3;
  forEnvironment?: boolean;
  /** Colours and strengths for the time of day (lib/lighting.ts). Defaults to day. */
  style?: LightingPreset["sky"];
}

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
uniform float uDiscSize;
uniform vec3 uCloudColor;
uniform float uStars;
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
    vec3 top = uCloudColor * lit;
    vec3 cloud = mix(base, top, smoothstep(0.35, 0.9, n));
    sky = mix(sky, cloud, cover * fadeHorizon * 0.92);
    // Stars: sparse points on a direction grid, hidden by cloud and near the horizon.
    if (uStars > 0.0) {
      vec3 g = d * 160.0;
      vec3 cell = floor(g);
      float r = fract(sin(dot(cell, vec3(12.9898, 78.233, 37.719))) * 43758.5453);
      vec3 f = fract(g) - 0.5;
      float star = step(0.994, r) * smoothstep(0.3, 0.0, length(f));
      float brightness = 0.35 + 0.65 * fract(r * 91.7);
      sky += vec3(0.85, 0.9, 1.0) * star * brightness * uStars * smoothstep(0.05, 0.35, h) * (1.0 - cover) * 3.0;
    }
  } else {
    // Below the horizon: a hazy band fading into the ground colour.
    sky = mix(uHorizon * 0.92, uGround, smoothstep(0.0, 0.1, -h));
  }

  sky += uSunColor * uSunDisc * smoothstep(uDiscSize, uDiscSize + (1.0 - uDiscSize) * 0.55, cosSun);
  gl_FragColor = vec4(sky * uBrightness, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}
`;

export function createSkyMaterial({ sunDirection, forEnvironment = false, style = LIGHTING.day.sky }: SkyOptions) {
  const c = (hex: string) => new THREE.Color(hex);
  return new THREE.ShaderMaterial({
    name: forEnvironment ? "sky-env" : "sky",
    uniforms: {
      uSunDir: { value: sunDirection.clone().normalize() },
      uZenith: { value: c(style.zenith) },
      uHorizon: { value: c(style.horizon) },
      uGround: { value: c(style.ground) },
      uSunColor: { value: c(style.glowColor) },
      // The environment copy has no disc or stars: the directional light is the sun/moon.
      uSunDisc: { value: forEnvironment ? 0 : style.disc },
      uDiscSize: { value: style.discSize },
      uGlow: { value: forEnvironment ? style.glow * 1.2 : style.glow },
      uCover: { value: style.cloudCover },
      uCloudColor: { value: c(style.cloudColor) },
      uStars: { value: forEnvironment ? 0 : style.stars },
      uBrightness: { value: 1.0 },
    },
    vertexShader,
    fragmentShader,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
  });
}

/** Sky sphere. For the visible sky it follows the camera so it never clips. */
export function SkyDome({ sunDirection, forEnvironment = false, style }: SkyOptions) {
  const material = useMemo(() => createSkyMaterial({ sunDirection, forEnvironment, style }), [sunDirection, forEnvironment, style]);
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
