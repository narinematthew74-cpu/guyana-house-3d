/**
 * Turns material presets into three.js textures and applies them to the
 * shared per-surface materials. Textures are generated procedurally
 * (lib/textures.ts) on first use and cached by preset id.
 */
import * as THREE from "three";
import { fbm, generateTextureSet } from "@/lib/textures";
import type { AOMap } from "@/lib/ao";
import type { MaterialPreset, PhotoTexture } from "@/lib/materials";

export interface SurfaceMaps {
  color: THREE.Texture;
  normal: THREE.Texture;
  /** Roughness in G, metalness in B (ORM / Poly Haven "arm" layout). */
  orm: THREE.Texture;
  /** Colour multiplier for the map (photo textures can be tinted). */
  tint?: string;
  /** True when the maps come from a downloaded photo texture. */
  photo?: boolean;
}

const cache = new Map<string, SurfaceMaps>();

/** Texture resolution per finish: fine stipple doesn't need 1024². */
function resolutionFor(preset: MaterialPreset): number {
  if (preset.finish.kind === "paint" && preset.finish.texture === "smooth") return 512;
  return 1024;
}

/**
 * Maps for a preset: the downloaded photo texture when the preset has one and
 * it's present (see "Get Photo Textures.cmd"), otherwise procedural.
 */
export async function resolveSurfaceMaps(preset: MaterialPreset, anisotropy: number): Promise<SurfaceMaps> {
  if (preset.photo) {
    const photo = await loadPhotoMaps(preset.photo, anisotropy);
    if (photo) return photo;
  }
  return getSurfaceMaps(preset, anisotropy);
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
  material.color.set(maps.tint ?? "#ffffff");
  material.roughness = 1;
  material.metalness = 1;
  const s = preset.normalScale ?? 1;
  material.normalScale.set(s, s);
  setClearcoat(material, preset);
  (material.userData.updateMacroScale as (() => void) | undefined)?.();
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
 * tile doesn't visibly repeat across a 20 m yard. `macroTile` is the size
 * of one macro-variation tile in meters.
 */
export function installMacroVariation(
  material: THREE.MeshStandardMaterial,
  macro: THREE.Texture,
  macroTile: number,
  /**
   * Brightness swing (0.17 ≈ ±17 %), how much sun-bleached tint (grass
   * only), roughness swing, an overall colour multiplier (sRGB hex) and
   * `wear`: 0–1 coverage of bare, trodden earth patches in `wearColor`.
   * `antiTile` (0–0.5) blends in a second, rotated and rescaled lookup of
   * the colour map so a small tile's pattern doesn't repeat visibly.
   */
  {
    amount = 0.17,
    bleach = 0.55,
    roughness = 0,
    tint = "#ffffff",
    wear = 0,
    wearColor = "#84735c",
    antiTile = 0,
  }: { amount?: number; bleach?: number; roughness?: number; tint?: string; wear?: number; wearColor?: string; antiTile?: number } = {},
) {
  const f = (v: number) => v.toFixed(3);
  const lin = (hex: string) => new THREE.Color(hex); // THREE.Color stores linear values
  const t = lin(tint);
  const wc = lin(wearColor);
  const v3 = (c: THREE.Color) => `vec3( ${f(c.r)}, ${f(c.g)}, ${f(c.b)} )`;
  // The scale depends on the map's tile size (procedural vs photo), so keep
  // the uniform object and update it whenever maps are applied.
  const scaleUniform = { value: 1 / macroTile };
  material.userData.updateMacroScale = () => {
    const rep = material.map?.repeat.x ?? 1;
    scaleUniform.value = 1 / (rep * macroTile);
  };
  // Chain with any hook already installed (e.g. normal anti-aliasing on walls).
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey.bind(material);
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    shader.uniforms.uMacro = { value: macro };
    shader.uniforms.uMacroScale = scaleUniform;
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform sampler2D uMacro;\nuniform float uMacroScale;")
      .replace(
        "#include <map_fragment>",
        /* glsl */ `#include <map_fragment>
#ifdef USE_MAP
vec4 macroSample = texture2D( uMacro, vMapUv * uMacroScale );
${
  antiTile > 0
    ? `{
  // Second lookup, turned ~37° and scaled by 0.61, blended by a slow noise:
  // the two repeats don't line up, so the tile pattern breaks up.
  vec2 uv2 = mat2( 0.799, -0.602, 0.602, 0.799 ) * vMapUv * 0.61 + vec2( 0.31, 0.77 );
  vec3 second = texture2D( map, uv2 ).rgb;
  float k = ${f(antiTile)} * ( 0.6 + 0.8 * macroSample.r );
  diffuseColor.rgb = diffuseColor.rgb / max( sampledDiffuseColor.rgb, vec3( 0.02 ) ) * mix( sampledDiffuseColor.rgb, second, k );
}`
    : ""
}
{
  diffuseColor.rgb *= mix( 1.0 - ${f(amount)}, 1.0 + ${f(amount * 0.8)}, macroSample.r );
  // Sun-bleached, drier patches.
  diffuseColor.rgb = mix( diffuseColor.rgb, diffuseColor.rgb * vec3( 1.16, 1.04, 0.72 ), smoothstep( 0.55, 0.9, macroSample.g ) * ${f(bleach)} );
  diffuseColor.rgb *= ${v3(t)};
}
float macroWear = 0.0;
${
  wear > 0
    ? `{
  // Bare earth where a second, smaller-scale lookup of the noise peaks; the
  // detail map's brightness keeps some texture in it.
  vec4 w2 = texture2D( uMacro, vMapUv * uMacroScale * 9.0 + vec2( 0.37, 0.61 ) );
  float n = w2.r * 0.7 + macroSample.g * 0.3;
  float t = ${f(0.66 - wear * 0.08)};
  macroWear = smoothstep( t, t + 0.1, n );
  float detail = dot( diffuseColor.rgb, vec3( 0.3, 0.59, 0.11 ) );
  vec3 earth = ${v3(wc)} * ( 0.72 + 2.2 * detail ) * ( 0.9 + 0.2 * w2.g );
  // Thin grass at the edges of the patches.
  diffuseColor.rgb = mix( diffuseColor.rgb, earth, macroWear * 0.92 );
}`
    : ""
}
#endif`,
      )
      .replace(
        "#include <roughnessmap_fragment>",
        /* glsl */ `#include <roughnessmap_fragment>
#ifdef USE_MAP
roughnessFactor = clamp( roughnessFactor + ( macroSample.g - 0.5 ) * ${f(roughness)} + macroWear * 0.04, 0.04, 1.0 );
#endif`,
      );
  };
  material.customProgramCacheKey = () => `${previousKey()}|macro-${f(amount)}-${f(bleach)}-${f(roughness)}-${tint}-${f(wear)}-${wearColor}-${f(antiTile)}`;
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

// ---------------------------------------------------------------------------
// Photo textures (optional, downloaded onto the user's PC)
// ---------------------------------------------------------------------------

interface PhotoManifestEntry {
  files: { diff: string; nor_gl?: string; arm?: string; rough?: string };
  /** Real-world size in millimetres, when the library provides it. */
  dimensions?: number[] | null;
}

interface PhotoManifest {
  assets: Record<string, PhotoManifestEntry>;
}

let manifestPromise: Promise<PhotoManifest | null> | null = null;
const photoCache = new Map<string, Promise<SurfaceMaps | null>>();

/** The manifest written by tools/get-photo-textures.ps1, or null if absent. */
export function loadPhotoManifest(): Promise<PhotoManifest | null> {
  if (!manifestPromise) {
    // Relative URL so it works both under Next.js (/textures/…) and when the
    // viewer is published as a static page with the textures beside it.
    manifestPromise = fetch("textures/manifest.json")
      .then((r) => (r.ok ? (r.json() as Promise<PhotoManifest>) : null))
      .catch(() => null);
  }
  return manifestPromise;
}

export function loadPhotoMaps(photo: PhotoTexture, anisotropy: number): Promise<SurfaceMaps | null> {
  const key = `${photo.id}:${photo.tileMeters}:${photo.rotate90 ? 1 : 0}:${photo.tint ?? ""}`;
  let p = photoCache.get(key);
  if (!p) {
    p = (async () => {
      const manifest = await loadPhotoManifest();
      const entry = manifest?.assets?.[photo.id];
      if (!entry?.files?.diff) return null;
      const loader = new THREE.TextureLoader();
      const dims = entry.dimensions && entry.dimensions.length >= 2 ? entry.dimensions : null;
      const tileU = dims ? dims[0] / 1000 : photo.tileMeters;
      const tileV = dims ? dims[1] / 1000 : photo.tileMeters;
      const prep = (tex: THREE.Texture, srgb: boolean) => {
        tex.wrapS = THREE.RepeatWrapping;
        tex.wrapT = THREE.RepeatWrapping;
        tex.repeat.set(1 / tileU, 1 / tileV);
        if (photo.rotate90) {
          tex.center.set(0.5, 0.5);
          tex.rotation = Math.PI / 2;
        }
        tex.anisotropy = anisotropy;
        tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.needsUpdate = true;
        return tex;
      };
      try {
        const [color, normal, orm] = await Promise.all([
          loader.loadAsync(entry.files.diff),
          entry.files.nor_gl ? loader.loadAsync(entry.files.nor_gl) : Promise.resolve(null),
          entry.files.arm
            ? loader.loadAsync(entry.files.arm)
            : entry.files.rough
              ? loader.loadAsync(entry.files.rough)
              : Promise.resolve(null),
        ]);
        const flat = flatNormalTexture();
        return {
          color: prep(color, true),
          normal: normal ? prep(normal, false) : flat,
          orm: orm ? prep(orm, false) : defaultOrmTexture(),
          tint: photo.tint,
          photo: true,
        };
      } catch {
        return null; // a missing or broken file falls back to procedural
      }
    })();
    photoCache.set(key, p);
  }
  return p;
}

function flatNormalTexture(): THREE.DataTexture {
  const t = new THREE.DataTexture(new Uint8Array([128, 128, 255, 255]), 1, 1);
  t.needsUpdate = true;
  return t;
}

function defaultOrmTexture(): THREE.DataTexture {
  // Roughness 0.8, metalness 0.
  const t = new THREE.DataTexture(new Uint8Array([255, 204, 0, 255]), 1, 1);
  t.needsUpdate = true;
  return t;
}
