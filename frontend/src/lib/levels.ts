/**
 * Building levels. Today's HouseModel is a single storey, so every house
 * has exactly one level ("ground"). The UI (level selector, drawing package
 * slots, DesignObject level tags) is built around this list so that
 * multi-storey houses can add levels here without restructuring the UI.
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

/** The levels a house has. A single-storey HouseModel has only the ground floor. */
export function houseLevels(house: HouseModel): Level[] {
  return [{ id: "ground", name: LEVEL_NAMES.ground, elevation: 0, height: house.defaults.wallHeight }];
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
  return "Only the ground floor is modelled for now; upper floors will be supported later.";
}
