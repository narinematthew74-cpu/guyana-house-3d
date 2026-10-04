import type { HouseModel } from "@/lib/houseModel";
import type { ProjectType } from "@/lib/levels";
import bungalow from "./sample-house.json";
import twoStorey from "./sample-two-storey.json";
import raised from "./sample-raised-house.json";

/**
 * Built-in sample houses a new project can start from when no plan is added:
 * the single-storey bungalow, a two-storey house with an inside stair, and a
 * raised house on columns (open bottom house) with an outside stair.
 */
export interface SampleHouse {
  id: string;
  label: string;
  house: HouseModel;
}

export const SAMPLE_HOUSES: SampleHouse[] = [
  { id: "bungalow", label: "Bungalow (single storey)", house: bungalow as unknown as HouseModel },
  { id: "two-storey", label: "Two-storey house (inside stair)", house: twoStorey as unknown as HouseModel },
  { id: "raised", label: "Raised house on columns (bottom house, outside stair)", house: raised as unknown as HouseModel },
];

/** The sample that fits a project type best. */
export function sampleForProjectType(type: ProjectType): SampleHouse {
  return SAMPLE_HOUSES.find((s) => s.id === (type === "single-storey" || type === "other" ? "bungalow" : "two-storey"))!;
}
