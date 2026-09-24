/**
 * Material presets per surface. A preset only describes appearance, so
 * switching presets never touches geometry.
 */

export type Surface = "walls" | "floor" | "roof";

export interface MaterialPreset {
  id: string;
  label: string;
  color: string;
  roughness: number;
  metalness: number;
}

export const MATERIAL_PRESETS: Record<Surface, MaterialPreset[]> = {
  walls: [
    { id: "white-paint", label: "White paint", color: "#f1ede4", roughness: 0.9, metalness: 0 },
    { id: "pastel-blue", label: "Pastel blue", color: "#9fc7df", roughness: 0.85, metalness: 0 },
    { id: "sunny-yellow", label: "Sunny yellow", color: "#efcf6f", roughness: 0.85, metalness: 0 },
    { id: "wallaba", label: "Wallaba wood", color: "#8a5a34", roughness: 0.75, metalness: 0 },
    { id: "brick", label: "Red brick", color: "#9a4b35", roughness: 0.95, metalness: 0 },
  ],
  floor: [
    { id: "purpleheart", label: "Purpleheart", color: "#6e3040", roughness: 0.55, metalness: 0 },
    { id: "greenheart", label: "Greenheart", color: "#5d5a3b", roughness: 0.6, metalness: 0 },
    { id: "ceramic-tile", label: "Ceramic tile", color: "#dcd6c8", roughness: 0.3, metalness: 0 },
    { id: "polished-concrete", label: "Polished concrete", color: "#9b9a95", roughness: 0.45, metalness: 0 },
  ],
  roof: [
    { id: "zinc", label: "Galvanised zinc", color: "#b9bec3", roughness: 0.35, metalness: 0.75 },
    { id: "red-zinc", label: "Red zinc", color: "#a02e27", roughness: 0.45, metalness: 0.4 },
    { id: "green-zinc", label: "Green zinc", color: "#3e6d4c", roughness: 0.45, metalness: 0.4 },
    { id: "clay-tile", label: "Clay tile", color: "#b5582f", roughness: 0.85, metalness: 0 },
  ],
};

export type MaterialSelection = Record<Surface, string>;

export const DEFAULT_SELECTION: MaterialSelection = {
  walls: "white-paint",
  floor: "purpleheart",
  roof: "zinc",
};

export function getPreset(surface: Surface, id: string): MaterialPreset {
  const presets = MATERIAL_PRESETS[surface];
  return presets.find((p) => p.id === id) ?? presets[0];
}
