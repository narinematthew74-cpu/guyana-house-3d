import { HouseViewer } from "@/components/HouseViewer";
import { sampleProject } from "@/data/sampleProject";

// The project (site + house) is hard-coded JSON for now. Later milestones will
// load it from the FastAPI backend (GET /api/projects/{id}).
export default function Home() {
  return <HouseViewer project={sampleProject} />;
}
