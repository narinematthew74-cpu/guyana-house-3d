/**
 * Turns material presets into three.js textures and applies them to the
 * shared per-surface materials. Textures are generated procedurally
 * (lib/textures.ts) on first use and cached by preset id.
 */
import * as THREE from "three";
import { fbm, generateTextureSet } from "@/lib/textures";
import type { AOMap } from "@/lib/ao";
import type { MaterialPreset } from "@/lib/materials";

export interface SurfaceMaps {
  color: THREE.DataTexture;
  normal: THREE.DataTexture;
  orm: THREE.DataTexture;
}

const cache = new Map<string, SurfaceMaps>();

/** Texture resolution per finish: fine stipple doesn't need 1024². */
function resolutionFor(preset: MaterialPreset): number {
  if (preset.finish.kind === "paint" && preset.finish.texture === "smooth") return 512;
  return 1024;
}

export function getSurfaceMaps(preset: MaterialPreset, anisotropy: number): SurfaceMaps {
  const hit = cache.get(preset.id);
  if (hit) return hit;
  const set = generateTextureSet(preset.finish, preset, resolutionFor(preset));
  const make = (data: Uint8Array, srgb: boolean) => {
    const tex = new THREE.DataTexture(data, set.width, set.height, THREE.RGBAFormat, THREE.UnsignedByteType);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    // UVs are in meters, so one tile spans `tileMeters`.
    tex.repeat.set(1 / set.tileMeters[0], 1 / set.tileMeters[1]);
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.anisotropy = anisotropy;
    tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    tex.needsUpdate = true;
    return tex;
  };
  const maps = { color: make(set.color, true), normal: make(set.normal, false), orm: make(set.orm, false) };
  cache.set(preset.id, maps);
  return maps;
}

/** Applies the preset's flat parameters immediately (no textures). */
export function applyBase(material: THREE.MeshStandardMaterial, preset: MaterialPreset) {
  material.color.set(preset.color);
  material.roughness = preset.roughness;
  material.metalness = preset.metalness;
  setClearcoat(material, preset);
}

function setClearcoat(material: THREE.MeshStandardMaterial, preset: MaterialPreset) {
  if (material instanceof THREE.MeshPhysicalMaterial) {
    material.clearcoat = preset.clearcoat ?? 0;
    material.clearcoatRoughness = preset.clearcoatRoughness ?? 0;
  }
}

/**
 * Applies generated maps. Colour, roughness and metalness then come from the
 * maps, so the scalar factors are set to 1 (they multiply the maps).
 */
export function applyMaps(material: THREE.MeshStandardMaterial, preset: MaterialPreset, maps: SurfaceMaps) {
  const hadMaps = material.map !== null;
  material.map = maps.color;
  material.normalMap = maps.normal;
  material.roughnessMap = maps.orm;
  material.metalnessMap = maps.orm;
  material.color.set("#ffffff");
  material.roughness = 1;
  material.metalness = 1;
  const s = preset.normalScale ?? 1;
  material.normalScale.set(s, s);
  setClearcoat(material, preset);
  // Adding maps changes the shader; swapping one map for another does not.
  if (!hadMaps) material.needsUpdate = true;
}

/**
 * Normal-map anti-aliasing for fine repeating relief (roof ribs, tile joints).
 *
 * Seen from a distance, a 76 mm corrugation is only a few pixels wide and the
 * alternating rib slopes alias into moiré. We measure how many normal-map
 * texels fall inside one pixel (from the UV derivatives, which are smooth)
 * and, as that grows, (a) fade the shading normal toward the smooth surface
 * normal and (b) widen the specular lobe (plus the Toksvig term from the
 * mip-filtered normal length), so the relief turns into an even sheen
 * instead of shimmering patterns. Up close nothing changes.
 */
export function installNormalAntiAliasing(material: THREE.MeshPhysicalMaterial) {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <normal_fragment_maps>",
      /* glsl */ `#include <normal_fragment_maps>
#ifdef USE_NORMALMAP_TANGENTSPACE
{
  float mapLen = length( texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0 );
  float toksvig = clamp( ( 1.0 - mapLen ) / max( mapLen, 1e-3 ), 0.0, 1.0 );
  vec2 duv = max( abs( dFdx( vNormalMapUv ) ), abs( dFdy( vNormalMapUv ) ) );
  float texelsPerPixel = max( duv.x, duv.y ) * float( textureSize( normalMap, 0 ).x );
  float fade = smoothstep( 3.0, 14.0, texelsPerPixel );
  normal = normalize( mix( normal, nonPerturbedNormal, fade ) );
  float variance = clamp( toksvig * 3.0 + fade * 0.2, 0.0, 1.0 );
  roughnessFactor = min( 1.0, sqrt( roughnessFactor * roughnessFactor + variance ) );
}
#endif`,
    );
  };
  material.customProgramCacheKey = () => "normal-aa-2";
}

/** Baked AO over a world-space rectangle, for geometry whose UVs are (x, −z) in meters. */
export function worldAOTexture(ao: AOMap): THREE.DataTexture {
  const tex = new THREE.DataTexture(ao.data, ao.width, ao.height, THREE.RGBAFormat, THREE.UnsignedByteType);
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.generateMipmaps = true;
  tex.colorSpace = THREE.NoColorSpace;
  // uv = (x, −z)  →  ((x − minX) / sizeX, (z − minZ) / sizeZ)
  tex.repeat.set(1 / ao.sizeX, -1 / ao.sizeZ);
  tex.offset.set(-ao.minX / ao.sizeX, -ao.minZ / ao.sizeZ);
  tex.channel = 0;
  tex.needsUpdate = true;
  return tex;
}

/** Vertical wall AO profile, sampled with the `uv1` channel (v = height / wallHeight). */
export function wallAOTexture(profile: { data: Uint8Array; height: number }): THREE.DataTexture {
  const tex = new THREE.DataTexture(profile.data, 1, profile.height, THREE.RGBAFormat, THREE.UnsignedByteType);
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.colorSpace = THREE.NoColorSpace;
  tex.channel = 1;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Large-scale colour variation for tiled ground textures, so a 3 m grass
 * tile doesn't visibly repeat across a 20 m yard. `scale` converts the
 * material's map UVs (in tiles) to macro-texture UVs.
 */
export function installMacroVariation(material: THREE.MeshStandardMaterial, macro: THREE.Texture, scale: number) {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uMacro = { value: macro };
    shader.uniforms.uMacroScale = { value: scale };
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform sampler2D uMacro;\nuniform float uMacroScale;")
      .replace(
        "#include <map_fragment>",
        /* glsl */ `#include <map_fragment>
#ifdef USE_MAP
{
  vec4 m = texture2D( uMacro, vMapUv * uMacroScale );
  diffuseColor.rgb *= mix( 0.8, 1.14, m.r );
  // Sun-bleached, drier patches.
  diffuseColor.rgb = mix( diffuseColor.rgb, diffuseColor.rgb * vec3( 1.16, 1.04, 0.72 ), smoothstep( 0.55, 0.9, m.g ) * 0.55 );
}
#endif`,
      );
  };
  material.customProgramCacheKey = () => "macro-variation";
}

/** Two-channel periodic noise used by installMacroVariation. */
export function macroNoiseTexture(size = 256): THREE.DataTexture {
  const a = fbm(size, size, 4, 4, 5, 0.55, 901);
  const b = fbm(size, size, 3, 3, 4, 0.5, 902);
  const data = new Uint8Array(size * size * 4);
  for (let i = 0; i < size * size; i++) {
    data[i * 4] = Math.round(a[i] * 255);
    data[i * 4 + 1] = Math.round(b[i] * 255);
    data[i * 4 + 2] = 0;
    data[i * 4 + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat, THREE.UnsignedByteType);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.generateMipmaps = true;
  tex.colorSpace = THREE.NoColorSpace;
  tex.needsUpdate = true;
  return tex;
}
