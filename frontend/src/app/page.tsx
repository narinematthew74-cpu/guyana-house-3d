import { ProjectWorkspace } from "@/components/ProjectWorkspace";
import { sampleProject } from "@/data/sampleProject";

// New projects start from the sample house (the only HouseModel so far).
// Projects are saved in the browser through the ProjectRepository.
export default function Home() {
  return <ProjectWorkspace template={sampleProject} />;
}
