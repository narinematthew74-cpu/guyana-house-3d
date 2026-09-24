import { HouseViewer } from "@/components/HouseViewer";
import sampleHouse from "@/data/sample-house.json";
import type { HouseModel } from "@/lib/houseModel";

// Milestone 1: the house is hard-coded JSON. Later milestones will load it
// from the FastAPI backend (GET /api/houses/{id}).
const model = sampleHouse as unknown as HouseModel;

export default function Home() {
  return <HouseViewer model={model} />;
}
