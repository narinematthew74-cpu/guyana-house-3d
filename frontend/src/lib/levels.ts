/**
 * Building levels: the ground floor plus the HouseModel's upper floors
 * (`upperFloors`, lowest first). The UI (level selector, drawing package
 * slots, DesignObject level tags) is built around this list.
 */
import type { HouseModel } from "./houseModel";

export type LevelId = "ground" | "first" | "second" | "additional";

export interface Level {
  id: LevelId;
  name: string;
  /** Finished floor height above the ground-floor level (m). */
  elevation: number;
  /** Storey height (floor to ceiling / wall top, m). */
  height: number;
}

export const LEVEL_NAMES: Record<LevelId, string> = {
  ground: "Ground floor",
  first: "First floor",
  second: "Second floor",
  additional: "Additional floor",
};

export const LEVEL_IDS: readonly LevelId[] = ["ground", "first", "second", "additional"];

/** The levels a house has, ground first. A single-storey HouseModel has only the ground floor. */
export function houseLevels(house: HouseModel): Level[] {
  const upper = house.upperFloors ?? [];
  const slot = (i: number): LevelId => (i === 0 ? "first" : i === 1 ? "second" : "additional");
  return [
    { id: "ground", name: LEVEL_NAMES.ground, elevation: 0, height: upper.length ? upper[0].elevation : house.defaults.wallHeight },
    ...upper.map((f, i) => ({
      id: slot(i),
      name: f.name || LEVEL_NAMES[slot(i)],
      elevation: f.elevation,
      height: upper[i + 1] ? upper[i + 1].elevation - f.elevation : (f.wallHeight ?? house.defaults.wallHeight),
    })),
  ];
}

export type ProjectType = "single-storey" | "two-storey" | "three-storey" | "multi-storey" | "other";

export const PROJECT_TYPES: { id: ProjectType; label: string; storeys: number | null }[] = [
  { id: "single-storey", label: "Single-storey house", storeys: 1 },
  { id: "two-storey", label: "Two-storey house", storeys: 2 },
  { id: "three-storey", label: "Three-storey house", storeys: 3 },
  { id: "multi-storey", label: "Multi-storey building", storeys: null },
  { id: "other", label: "Other", storeys: null },
];

/** A note when the project type has more storeys than the app can model yet. */
export function storeyNote(type: ProjectType | undefined | null): string | null {
  if (!type || type === "single-storey" || type === "other") return null;
  return "Add a picture of each floor's plan (ground floor first) and the AI builds one house with all the floors. Stairs are only added where both drawings show them clearly; otherwise you'll be asked to review the connection.";
}
