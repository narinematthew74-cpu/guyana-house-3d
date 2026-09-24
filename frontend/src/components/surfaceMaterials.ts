/**
 * Turns material presets into three.js textures and applies them to the
 * shared per-surface materials. Textures are generated procedurally
 * (lib/textures.ts) on first use and cached by preset id.
 */
import * as THREE from "three";
import { generateTextureSet } from "@/lib/textures";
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
export function applyBase(material: THREE.MeshPhysicalMaterial, preset: MaterialPreset) {
  material.color.set(preset.color);
  material.roughness = preset.roughness;
  material.metalness = preset.metalness;
  material.clearcoat = preset.clearcoat ?? 0;
  material.clearcoatRoughness = preset.clearcoatRoughness ?? 0;
}

/**
 * Applies generated maps. Colour, roughness and metalness then come from the
 * maps, so the scalar factors are set to 1 (they multiply the maps).
 */
export function applyMaps(material: THREE.MeshPhysicalMaterial, preset: MaterialPreset, maps: SurfaceMaps) {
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
  material.clearcoat = preset.clearcoat ?? 0;
  material.clearcoatRoughness = preset.clearcoatRoughness ?? 0;
  // Adding maps changes the shader; swapping one map for another does not.
  if (!hadMaps) material.needsUpdate = true;
}

/**
 * Normal-map anti-aliasing for fine repeating relief (roof ribs, tile joints).
 *
 * Seen from a distance, a 76 mm corrugation is only a few pixels wide and the
 * alternating rib slopes alias into moiré. We estimate how much the shading
 * normal varies within a pixel (screen-space derivatives plus the Toksvig
 * term from the mip-filtered normal length) and (a) widen the specular lobe
 * accordingly and (b) fade the normal toward the smooth surface normal where
 * the relief can't be resolved. Up close nothing changes.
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
  vec3 dndx = dFdx( normal );
  vec3 dndy = dFdy( normal );
  float screenVar = max( dot( dndx, dndx ), dot( dndy, dndy ) );
  float variance = clamp( toksvig * 2.0 + screenVar * 1.5, 0.0, 1.0 );
  roughnessFactor = min( 1.0, sqrt( roughnessFactor * roughnessFactor + variance ) );
  normal = normalize( mix( normal, nonPerturbedNormal, clamp( screenVar * 8.0, 0.0, 0.9 ) ) );
}
#endif`,
    );
  };
  material.customProgramCacheKey = () => "normal-aa";
}
