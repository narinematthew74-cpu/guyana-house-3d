import { AppShell } from "@/components/shell/AppShell";
import { sampleProject } from "@/data/sampleProject";

// The app shell (Home, New Project, My Projects, Editor, Library, …). New
// projects start from the sample house unless a floor plan is imported.
// Projects are saved in the browser through the ProjectRepository.
export default function Home() {
  return <AppShell template={sampleProject} />;
}
