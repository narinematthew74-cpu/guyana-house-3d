import type { ProjectRepository, ProjectSummary } from './projectRepository';
import { createProjectDocument, parseProjectText, serializeProjectDocument } from './projectDocument';
import type { ProjectModel } from './projectModel';

export { desktopRequest, DesktopSettingsStore, desktopSettings, initializeDesktop, registerDesktopFlush, flushDesktop } from './desktopTransport';
import { desktopRequest, trackDesktopWrite } from './desktopTransport';

export class DesktopProjectRepository implements ProjectRepository {
  list(): Promise<ProjectSummary[]> { return desktopRequest('projects'); }
  async load(id: string) {
    const document = await desktopRequest<unknown>('project', {}, { id });
    return parseProjectText(JSON.stringify(document));
  }
  save(project: ProjectModel): Promise<ProjectSummary> {
    const body = serializeProjectDocument(createProjectDocument(project));
    return trackDesktopWrite(`project:${project.id}`, () => desktopRequest<ProjectSummary>('project', { method: 'PUT', body }));
  }
  async delete(id: string): Promise<void> { await trackDesktopWrite(`project:${id}`, () => desktopRequest('project', { method: 'DELETE' }, { id })); }
}

