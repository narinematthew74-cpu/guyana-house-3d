/**
 * Day and night lighting as data. Every value the renderer uses for a time of
 * day lives in one preset here (Lighting.tsx, SkyDome.tsx, HouseScene.tsx and
 * WalkControls.tsx read it), so the two looks can be tuned in one place and
 * checked by tests.
 *
 * Both looks are "cinematic" by design — lower key light, deeper sky, less
 * flat fill — rather than physically exact: the house should read clearly
 * against a darker, calmer background. The key-light direction is fixed and
 * illustrative, not a solar or lunar simulation (docs/COORDINATES.md, "Sun").
 */

export type TimeOfDay = "day" | "night";

export const TIMES_OF_DAY: TimeOfDay[] = ["day", "night"];

/** A direction in local East / North / Up (normalised by the consumer). */
export interface EnuDirection {
  east: number;
  north: number;
  up: number;
}

export interface LightingPreset {
  /** Key light: the sun by day, the moon by night. */
  key: { direction: EnuDirection; color: string; intensity: number; shadowRadius: number };
  /** Hemisphere fill (sky above, ground bounce below). */
  fill: { sky: string; ground: string; intensity: number };
  /** Image-based light from the sky dome (scene.environmentIntensity). */
  environmentIntensity: number;
  /** Tone-mapping exposure outdoors; walk mode adapts towards `indoorExposure`. */
  exposure: number;
  indoorExposure: number;
  fog: { color: string; density: number };
  sky: {
    zenith: string;
    horizon: string;
    ground: string;
    /** Glow colour around the key light (Mie scattering) and the disc. */
    glowColor: string;
    glow: number;
    /** Disc brightness (HDR) and angular size (cos of the radius). */
    disc: number;
    discSize: number;
    cloudCover: number;
    /** Sunlit cloud tops (day) or faint moonlit clouds (night). */
    cloudColor: string;
    /** 0 = none. */
    stars: number;
  };
  /**
   * Light inside the house: by day only a soft ceiling bounce (no lamps);
   * by night warm room lamps, window glow and door lights.
   */
  interior: {
    color: string;
    /** Candela-ish intensity per room light (scaled by room size). */
    roomIntensity: number;
    /** Glass glow (emissive) seen from outside. */
    windowGlow: number;
    /** Wall lights beside exterior doors. */
    doorIntensity: number;
    /** Ceilings a little brighter, as if lit from the room lights. */
    ceilingGlow: number;
  };
}

const DEG = Math.PI / 180;
/** ENU unit vector from azimuth (clockwise from north) and elevation, in degrees. */
export function enuFromAngles(azimuthDeg: number, elevationDeg: number): EnuDirection {
  const c = Math.cos(elevationDeg * DEG);
  return { east: c * Math.sin(azimuthDeg * DEG), north: c * Math.cos(azimuthDeg * DEG), up: Math.sin(elevationDeg * DEG) };
}

export const LIGHTING: Record<TimeOfDay, LightingPreset> = {
  /**
   * Low, warm "golden hour" sun from the north-east (same bearing as before,
   * 28° up instead of 46°): long soft shadows and warm highlights against a
   * deep blue sky with a warm horizon haze. Fill is kept low so shaded
   * sides have depth; exposure is below 1 so whites don't blow out.
   */
  day: {
    key: { direction: enuFromAngles(48.5, 28), color: "#ffd6a6", intensity: 5.0, shadowRadius: 5 },
    // Low fill = deeper, cooler shadows: the main source of depth by day.
    fill: { sky: "#9fbde6", ground: "#6f6554", intensity: 0.3 },
    environmentIntensity: 0.3,
    exposure: 0.93,
    indoorExposure: 2.4,
    fog: { color: "#cfd0c8", density: 0.0055 },
    sky: {
      zenith: "#2159aa",
      horizon: "#dad8ce",
      ground: "#3f3a2e",
      glowColor: "#ffc98f",
      glow: 1.1,
      disc: 30,
      discSize: 0.99955,
      cloudCover: 0.34,
      cloudColor: "#fff0dc",
      stars: 0,
    },
    // No lamps by day (point lights cost a lot per pixel); interiors are lit by
    // the sky fill and a soft ceiling bounce, as before.
    interior: { color: "#f2ede4", roomIntensity: 0, windowGlow: 0, doorIntensity: 0, ceilingGlow: 0.35 },
  },
  /**
   * Clear tropical night: deep navy sky with stars and a soft moon in the
   * north-west, cool dim moonlight with soft shadows, and the house lit warm
   * from inside so it is the brightest, warmest thing in view.
   */
  night: {
    key: { direction: enuFromAngles(315, 40), color: "#9db4ea", intensity: 1.0, shadowRadius: 8 },
    fill: { sky: "#2a3f6b", ground: "#0c0e12", intensity: 0.3 },
    environmentIntensity: 0.7,
    exposure: 1.05,
    indoorExposure: 1.05,
    fog: { color: "#0a1326", density: 0.011 },
    sky: {
      zenith: "#02050f",
      horizon: "#16243f",
      ground: "#07080b",
      glowColor: "#8ea6d8",
      glow: 0.18,
      disc: 6,
      discSize: 0.99985,
      cloudCover: 0.22,
      cloudColor: "#1c2740",
      stars: 1,
    },
    interior: { color: "#ffc98c", roomIntensity: 6, windowGlow: 1.5, doorIntensity: 2.4, ceilingGlow: 0.18 },
  },
};

/**
 * Room lights and door lights at night are capped so large imported houses
 * stay fast: every point light adds shading work to every lit pixel.
 */
export const MAX_ROOM_LIGHTS = 6;
export const MAX_DOOR_LIGHTS = 2;
