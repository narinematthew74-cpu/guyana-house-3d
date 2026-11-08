import { AppShell } from "@/components/shell/AppShell";
import { sampleProject } from "@/data/sampleProject";
import { DesktopBootstrap } from '@/components/DesktopBootstrap';

export const dynamic = 'force-dynamic';

// The app shell (Home, New Project, My Projects, Editor, Library, …). New
// projects start from the sample house unless a floor plan is imported.
// Projects are saved in the browser through the ProjectRepository.
export default function Home() {
  const desktop = process.env.GHAI_DESKTOP === '1';
  const shell = <AppShell template={sampleProject} desktop={desktop} />;
  return desktop ? <DesktopBootstrap>{shell}</DesktopBootstrap> : shell;
}
