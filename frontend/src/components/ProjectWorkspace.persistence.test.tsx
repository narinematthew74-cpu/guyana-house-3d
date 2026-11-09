import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactElement } from 'react';
import type { ProjectModel } from '@/lib/projectModel';
import { LocalProjectRepository, MemoryStore, ViewStateStore } from '@/lib/projectRepository';
import { createProjectDocument, serializeProjectDocument } from '@/lib/projectDocument';
import { sampleProject } from '@/data/sampleProject';

// Exercise the workspace's actual callbacks without mounting WebGL or adding a DOM dependency.
const hooks = vi.hoisted(() => {
  const slots: { value?: unknown; deps?: unknown[]; cleanup?: () => void }[] = [];
  let cursor = 0;
  let effects: (() => void)[] = [];
  const changed = (a: unknown[] | undefined, b: unknown[] | undefined) => !a || !b || a.length !== b.length || a.some((v, i) => v !== b[i]);
  return {
    reset() { slots.length = 0; cursor = 0; effects = []; },
    begin() { cursor = 0; },
    flush() { const pending = effects; effects = []; pending.forEach(run => run()); },
    useState(initial: unknown) {
      const index = cursor++;
      if (!slots[index]) slots[index] = { value: typeof initial === 'function' ? initial() : initial };
      return [slots[index].value, (value: unknown) => { slots[index].value = typeof value === 'function' ? value(slots[index].value) : value; }];
    },
    useRef(initial: unknown) { const index = cursor++; return (slots[index] ??= { value: { current: initial } }).value; },
    useMemo(factory: () => unknown, deps: unknown[]) {
      const index = cursor++;
      if (!slots[index] || changed(slots[index].deps, deps)) slots[index] = { value: factory(), deps };
      return slots[index].value;
    },
    useEffect(effect: () => void | (() => void), deps?: unknown[]) {
      const index = cursor++;
      if (!slots[index] || changed(slots[index].deps, deps)) {
        const old = slots[index];
        slots[index] = { deps };
        effects.push(() => { old?.cleanup?.(); slots[index].cleanup = effect() || undefined; });
      }
    },
  };
});
vi.mock('react', async importOriginal => ({ ...await importOriginal<typeof import('react')>(), ...hooks, useCallback: (fn: unknown, deps: unknown[]) => hooks.useMemo(() => fn, deps) }));
vi.mock('./HouseViewer', () => ({ HouseViewer: () => null }));
vi.mock('./MapView', () => ({ MapView: () => null }));
vi.mock('./ProjectMenu', () => ({ ProjectMenu: () => null }));
vi.mock('./FloorPlanImport', () => ({ FloorPlanImport: () => null }));
vi.mock('./AiPlanImport', () => ({ AiPlanImport: () => null }));
vi.mock('./AiDetectionReview', () => ({ AiDetectionReview: () => null }));
vi.mock('./FeedbackContribution', () => ({ FeedbackContribution: () => null }));
vi.mock('./SymbolLibraryEditor', () => ({ SymbolLibraryEditor: () => null }));
import { ProjectWorkspace } from './ProjectWorkspace';
import { ProjectMenu } from './ProjectMenu';
import { HouseViewer } from './HouseViewer';
import { AiPlanImport } from './AiPlanImport';
import { AiDetectionReview } from './AiDetectionReview';

function find(tree: unknown, type: unknown): ReactElement<Record<string, unknown>> {
  if (Array.isArray(tree)) { for (const child of tree) { try { return find(child, type); } catch {} } }
  else if (tree && typeof tree === 'object' && 'props' in tree) {
    const element = tree as ReactElement<{ children?: unknown }>;
    if (element.type === type) return element as ReactElement<Record<string, unknown>>;
    return find(element.props.children, type);
  }
  throw new Error('Element not found');
}
function findId(tree: unknown, id: string): ReactElement<Record<string, unknown>> {
  if (Array.isArray(tree)) { for (const child of tree) { try { return findId(child, id); } catch {} } }
  else if (tree && typeof tree === 'object' && 'props' in tree) {
    const element = tree as ReactElement<Record<string, unknown>>;
    if (element.props['data-testid'] === id) return element;
    return findId(element.props.children, id);
  }
  throw new Error('Element not found');
}

describe('workspace preserves unsaved projects before replacement', () => {
  let repo: LocalProjectRepository;
  let save: ReturnType<typeof vi.spyOn>;
  let tree: ReactElement;
  let projectA: ProjectModel;
  let projectB: ProjectModel;
  let render: () => void;
  const settle = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
  const menu = () => find(tree, ProjectMenu).props as unknown as Parameters<typeof ProjectMenu>[0];
  const current = () => menu().current;
  const edit = () => {
    const next = { ...current(), name: 'Unsaved correction' };
    (find(tree, HouseViewer).props.onProjectChange as (p: ProjectModel) => void)(next);
    render();
    return next;
  };
  beforeEach(async () => {
    hooks.reset(); vi.useFakeTimers();
    vi.stubGlobal('window', { setTimeout, clearTimeout, addEventListener: vi.fn(), removeEventListener: vi.fn() });
    const store = new MemoryStore();
    repo = new LocalProjectRepository(store);
    projectA = { ...structuredClone(sampleProject), id: 'project-a', name: 'Project A' };
    projectB = { ...structuredClone(sampleProject), id: 'project-b', name: 'Project B' };
    await repo.save(projectA); await repo.save(projectB);
    const views = new ViewStateStore(store); views.setLastProjectId(projectA.id);
    const services = { repo, views, persistent: true };
    render = () => { hooks.begin(); tree = ProjectWorkspace({ template: sampleProject, services }); hooks.flush(); };
    render(); await settle(); render();
    save = vi.spyOn(repo, 'save');
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it('keeps the dirty project and error visible when opening another project cannot save', async () => {
    const next = edit(); save.mockRejectedValue(new Error('Disk full'));
    const load = vi.spyOn(repo, 'load');
    menu().onOpen(projectB.id); await settle(); render();
    expect(current()).toEqual(next);
    expect(load).not.toHaveBeenCalled();
    expect(JSON.stringify(tree)).toContain('Disk full');
    save.mockRestore();
    menu().onOpen(projectB.id); await settle(); render();
    expect(current().id).toBe(projectB.id);
    expect((await repo.load(projectA.id)).project.name).toBe(next.name);
  });

  it('does not create a new project while saving the dirty project fails', async () => {
    const next = edit(); save.mockRejectedValue(new Error('Disk full'));
    menu().onNew(); await settle(); render();
    expect(current()).toEqual(next);
    expect(save).toHaveBeenCalledExactlyOnceWith(next);
    expect(await repo.list()).toHaveLength(2);
  });

  it('does not import a replacement while saving the dirty project fails', async () => {
    const next = edit(); save.mockRejectedValue(new Error('Disk full'));
    const imported = { ...projectB, id: 'imported' };
    const result = await menu().onImport(serializeProjectDocument(createProjectDocument(imported)), 'replace');
    render();
    expect(current()).toEqual(next);
    expect(result.error?.message).toContain('current project');
    expect(save).toHaveBeenCalledExactlyOnceWith(next);
  });

  it('does not discard newer edits made while a save is still pending', async () => {
    edit();
    let finish!: () => void;
    save.mockImplementationOnce(async () => { await new Promise<void>(resolve => { finish = resolve; }); return (await repo.list())[0]; });
    menu().onOpen(projectB.id);
    const newer = { ...edit(), name: 'Newer correction' };
    (find(tree, HouseViewer).props.onProjectChange as (p: ProjectModel) => void)(newer); render();
    finish(); await settle(); render();
    expect(current()).toEqual(newer);
  });

  it('does not resurrect a deleted current project by flushing its dirty state', async () => {
    edit();
    menu().onDelete(projectA.id); await settle(); render();
    expect(current().id).toBe(projectB.id);
    expect(await repo.list()).toHaveLength(1);
    await expect(repo.load(projectA.id)).rejects.toThrow('no saved project');
    expect(save).not.toHaveBeenCalled();
  });

  it('rejects late draft and apply callbacks from an import belonging to a previous project', async () => {
    (findId(tree, 'aiplan-open').props.onClick as () => void)(); render();
    const modal=find(tree, AiPlanImport),callbacks=modal.props as unknown as Parameters<typeof AiPlanImport>[0];
    menu().onOpen(projectB.id); await settle(); render();
    const nextModalKey=find(tree,AiPlanImport).key;
    const before=structuredClone(current());
    callbacks.onDraftChange!({house:projectA.house,review:{schemaVersion:1,sheets:[],examples:[]},files:['late-A.png']});render();
    expect(current()).toEqual(before);
    expect(callbacks.onApply({...projectA.house,name:'Late house A'})).toContain('different project');render();
    expect(current()).toEqual(before);
    expect(modal.key).toBe(projectA.id);expect(nextModalKey).toBe(projectB.id);
  });

  it('keeps newer same-project changes when an import publishes its draft later', () => {
    (findId(tree, 'aiplan-open').props.onClick as () => void)(); render();
    const callbacks=find(tree,AiPlanImport).props as unknown as Parameters<typeof AiPlanImport>[0];
    const edited=edit();
    callbacks.onDraftChange!({house:projectA.house,review:{schemaVersion:1,sheets:[],examples:[]},files:['new-draft.png']});render();
    expect(current().name).toBe(edited.name);expect(current().aiDraft?.files).toEqual(['new-draft.png']);
  });

  it('rejects old review callbacks after opening another project', async () => {
    const review={schemaVersion:1 as const,sheets:[],examples:[]};
    (find(tree,HouseViewer).props.onProjectChange as (p:ProjectModel)=>void)({...current(),aiReview:review});render();
    const callbacks=find(tree,AiDetectionReview).props as unknown as Parameters<typeof AiDetectionReview>[0];
    menu().onOpen(projectB.id);await settle();render();const before=structuredClone(current());
    callbacks.onChange(review);render();expect(current()).toEqual(before);
    expect(callbacks.onApplyCorrection!(projectA.house,review)).toContain('different project');render();expect(current()).toEqual(before);
  });
});
