"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type ProjectModel, validateProjectModel } from "@/lib/projectModel";
import { parcelBadge } from "@/lib/parcels";
import { localSiteFor, projectOnParcel, projectWithImportedHouse } from "@/lib/projectEdits";
import type { HouseModel } from "@/lib/houseModel";
import type { Parcel } from "@/lib/gis/parcel";
import { cleanProjectName, createNewProject } from "@/lib/projectFactory";
import {
  type CameraPose,
  LocalProjectRepository,
  type ProjectRepository,
  type ProjectSummary,
  ViewStateStore,
  browserStore,
  newProjectId,
} from "@/lib/projectRepository";
import {
  ProjectLoadError,
  createProjectDocument,
  exportFileName,
  parseProjectText,
  serializeProjectDocument,
} from "@/lib/projectDocument";
import { withImportedFloorPlans } from "@/lib/drawingPackage";
import { HouseViewer } from "./HouseViewer";
import { FloorPlanImport } from "./FloorPlanImport";
import { AiPlanImport } from "./AiPlanImport";
import { AiDetectionReview } from './AiDetectionReview';
import { FeedbackContribution } from './FeedbackContribution';
import {persistentReview, type ReviewStore} from '@/lib/aiReview';
import { registerDesktopFlush } from '@/lib/desktopClient';
import { SymbolLibraryEditor } from './SymbolLibraryEditor';
import { MapView } from "./MapView";
import { ProjectMenu } from "./ProjectMenu";
import styles from "./ProjectWorkspace.module.css";

type View = "map" | "3d";
export type SaveStatus = "saved" | "unsaved" | "saving" | "error";

/** Wait this long after the last change before autosaving. */
const AUTOSAVE_MS = 800;

interface Issue {
  message: string;
  details: string[];
}

/**
 * Holds the open project (the single source of truth for site + house +
 * finishes + yard), autosaves it through the ProjectRepository, and switches
 * between the Guyana map and the 3D view. Both views stay mounted, so
 * switching never loses state; opening another project remounts them.
 */
export function ProjectWorkspace({
  template,
  services: shared,
}: {
  template: ProjectModel;
  /** Storage shared with the app shell; created here when absent. */
  services?: { repo: ProjectRepository; views: ViewStateStore; persistent: boolean; account?: {id:string;email:string}|null; desktop?: boolean };
}) {
  const own = useMemo(() => {
    if (shared) return null;
    const { store, persistent } = browserStore();
    return { repo: new LocalProjectRepository(store) as ProjectRepository, views: new ViewStateStore(store), persistent };
  }, [shared]);
  const services = shared ?? own!;
  const { repo, views } = services;

  const [project, setProject] = useState<ProjectModel | null>(null);
  const [camera, setCamera] = useState<CameraPose | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [status, setStatus] = useState<SaveStatus>("saved");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [issue, setIssue] = useState<Issue | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [view, setView] = useState<View>("3d");
  const [importingPlan, setImportingPlan] = useState(false);
  const [importingAiPlan, setImportingAiPlan] = useState(false);

  const dirty = useRef(false);
  const latest = useRef<ProjectModel | null>(null);
  useEffect(() => {
    latest.current = project;
  }, [project]);

  const refreshList = useCallback(async () => setProjects(await repo.list()), [repo]);

  const saveNow = useCallback(
    async (p: ProjectModel): Promise<boolean> => {
      setStatus("saving");
      try {
        await repo.save(p);
        if (latest.current === p) dirty.current = false;
        setStatus(dirty.current ? "unsaved" : "saved");
        setStatusMessage(null);
        await refreshList();
        // A save of an older snapshot cannot authorize discarding newer edits.
        return latest.current === p && !dirty.current;
      } catch (e) {
        setStatus("error");
        setStatusMessage(e instanceof Error ? e.message : "Saving failed.");
        return false;
      }
    },
    [repo, refreshList],
  );

  /** Show a project in the workspace (already loaded/created). */
  const show = useCallback(
    (p: ProjectModel, w: string[] = []) => {
      dirty.current = false;
      latest.current = p;
      setProject(p);
      setCamera(views.getCamera(p.id));
      setWarnings(w);
      setStatus("saved");
      setStatusMessage(null);
      views.setLastProjectId(p.id);
    },
    [views],
  );

  const startNew = useCallback(
    async (name?: string) => {
      if (latest.current && dirty.current && !(await saveNow(latest.current))) return;
      const previous = latest.current;
      try {
        const p = createNewProject(template, name);
        await repo.save(p);
        if (latest.current !== previous || dirty.current) return;
        show(p);
        await refreshList();
        setView("3d");
      } catch (e) {
        setIssue(describe(e, "A new project couldn't be saved. Your current project remains open."));
      }
    },
    [template, repo, show, refreshList, saveNow],
  );

  const open = useCallback(
    async (id: string) => {
      if (latest.current && dirty.current && !(await saveNow(latest.current))) return;
      const previous = latest.current;
      try {
        const loaded = await repo.load(id);
        if (latest.current !== previous || dirty.current) return;
        show(loaded.project, loaded.warnings);
        setIssue(null);
      } catch (e) {
        // Leave the stored data untouched and explain why it can't be opened.
        setIssue(describe(e, `Couldn't open that project.`));
      }
    },
    [repo, saveNow, show],
  );

  // First load: reopen the last project, or the newest, or start a new one.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const list = await repo.list();
      if (cancelled) return;
      setProjects(list);
      const last = views.getLastProjectId();
      const id = list.some((s) => s.id === last) ? last : list[0]?.id;
      if (id) {
        try {
          const loaded = await repo.load(id);
          if (!cancelled) show(loaded.project, loaded.warnings);
          return;
        } catch (e) {
          if (!cancelled) setIssue(describe(e, "Your last project couldn't be opened, so a new one was started. The saved copy was not changed."));
        }
      }
      if (!cancelled) {
        const p = createNewProject(template, template.name);
        await repo.save(p);
        if (cancelled) return;
        show(p);
        setProjects(await repo.list());
      }
    })().catch((e: unknown) => { if (!cancelled) setIssue(describe(e, "Your projects could not be opened. Try again from My Projects.")); });
    return () => {
      cancelled = true;
    };
  }, [repo, views, template, show]);

  // Autosave: debounce edits, then save the whole ProjectModel.
  useEffect(() => {
    if (!project || !dirty.current) return;
    const t = window.setTimeout(() => void saveNow(project), AUTOSAVE_MS);
    return () => window.clearTimeout(t);
  }, [project, saveNow]);

  // Don't lose the last edit when the page is closed or reloaded.
  useEffect(() => {
    if (!shared?.desktop) return;
    return registerDesktopFlush(async () => {
      if (latest.current && dirty.current) {
        await repo.save(latest.current);
        dirty.current = false;
      }
    });
  }, [shared?.desktop, repo]);

  useEffect(() => {
    const flush = () => {
      if (latest.current && dirty.current) void repo.save(latest.current); // localStorage writes synchronously
    };
    window.addEventListener("pagehide", flush);
    window.addEventListener("beforeunload", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      window.removeEventListener("beforeunload", flush);
      // Leaving the editor (another page of the app): save the last edit now.
      flush();
    };
  }, [repo]);

  /** Apply an edit — but never one that would make the project invalid (it would also be saved). */
  const change = useCallback((next: ProjectModel) => {
    const errors = validateProjectModel(next);
    if (errors.length) {
      setIssue({ message: "That change was not applied because it would make the project invalid.", details: errors });
      return;
    }
    dirty.current = true;
    latest.current = next;
    setStatus("unsaved");
    setProject(next);
  }, []);

  if (!project) {
    return (
      <div className={styles.loading} role="status">
        {issue ? issue.message : "Opening your project…"}
      </div>
    );
  }

  /** Put the house on a parcel; returns an error message if it can't be used. */
  const selectParcel = (parcel: Parcel, choice?: { frontEdge?: number; confirmed?: boolean }): string | null => {
    const r = projectOnParcel(project, parcel, localSiteFor(project, template.site, template.house.id), choice);
    if (!r.ok) return r.error;
    change(r.project);
    if (r.warnings.length) setWarnings(r.warnings);
    setView("3d");
    return null;
  };
  /** Replace the house with a reviewed import; returns an error message, or null when applied. */
  const saveReview = (store: ReviewStore) => {
    const current=latest.current;if(current?.id!==project.id)return;
    change({...current, aiReview: persistentReview(store)});
  };
  const applyCorrection = (house:HouseModel, review:ReviewStore):string|null => {
    const current=latest.current;if(current?.id!==project.id)return 'This correction belongs to a different project. Preview the current project before applying.';
    const next={...current,house,aiReview:persistentReview(review)};
    const errors=validateProjectModel(next);
    if(errors.length)return `The correction remains saved, but the house update needs attention: ${errors.slice(0,3).join('; ')}`;
    change(next);setView('3d');return null;
  };
  const applyImportedHouse = (house: HouseModel, files?: (string | null)[], review?: ReviewStore): string | null => {
    const current=latest.current;if(current?.id!==project.id)return 'This import belongs to a different project. Reopen the import in the current project.';
    const r = projectWithImportedHouse(current, house);
    if (!r.ok) return r.error;
    // Record the floor-plan sheets in the project's drawing package (metadata only).
    change({ ...r.project, aiDraft:undefined, aiReview: review ? persistentReview(review) : current.aiReview, drawings: withImportedFloorPlans(r.project.drawings, house, files) });
    setView("3d");
    return null;
  };
  const saveAiDraft = (draft:NonNullable<ProjectModel['aiDraft']>) => {
    const current=latest.current;if(current?.id!==project.id)return;
    change({...current,aiDraft:{...draft,review:persistentReview(draft.review)}});
  };
  const selectLocalSite = () => change({ ...project, site: localSiteFor(project, template.site, template.house.id) });

  const rename = (name: string) => {
    const clean = cleanProjectName(name);
    if (clean !== project.name) change({ ...project, name: clean });
  };

  const remove = async (id: string) => {
    await repo.delete(id);
    if (latest.current?.id === id) {
      // Explicit deletion must not be undone by the replacement's save barrier.
      dirty.current = false;
      latest.current = null;
    }
    views.forget(id);
    const list = await repo.list();
    setProjects(list);
    if (id === project.id) {
      if (list[0]) await open(list[0].id);
      else await startNew();
    }
  };

  const exportProject = () => {
    const text = serializeProjectDocument(createProjectDocument(project));
    const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = exportFileName(project.name);
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  /** Validate an imported file; returns an error message, or null when imported. */
  const importText = async (text: string, mode: "ask" | "replace" | "copy"): Promise<{ conflict?: ProjectSummary; error?: Issue }> => {
    let loaded;
    try {
      loaded = parseProjectText(text);
    } catch (e) {
      return { error: describe(e, "That file can't be imported.") };
    }
    const existing = projects.find((s) => s.id === loaded.project.id);
    if (existing && mode === "ask") return { conflict: existing };
    const p =
      existing && mode === "copy"
        ? { ...loaded.project, id: newProjectId(), name: cleanProjectName(`${loaded.project.name} (imported)`) }
        : loaded.project;
    if (latest.current && dirty.current && !(await saveNow(latest.current))) {
      return { error: { message: "The current project couldn't be saved. Keep it open and retry saving before importing another project.", details: [] } };
    }
    const previous = latest.current;
    try {
      await repo.save(p);
    } catch (e) {
      return { error: describe(e, "The project was valid but couldn't be saved.") };
    }
    if (latest.current !== previous || dirty.current) {
      return { error: { message: "The import was saved, but your current project has newer changes and remains open.", details: [] } };
    }
    show(p, loaded.warnings);
    setIssue(null);
    await refreshList();
    return {};
  };

  const parcel = project.site.parcel;
  return (
    <div className={styles.workspace}>
      <header className={styles.bar}>
        <div className={styles.tabs} role="tablist" aria-label="View">
          {(["map", "3d"] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              aria-controls={`view-${v}`}
              data-testid={`tab-${v}`}
              className={view === v ? styles.active : undefined}
              onClick={() => setView(v)}
            >
              {v === "map" ? "Map" : "3D view"}
            </button>
          ))}
        </div>
        <input
          key={`${project.id}:${project.name}`}
          className={styles.name}
          defaultValue={project.name}
          aria-label="Project name"
          data-testid="project-name"
          maxLength={120}
          onBlur={(e) => rename(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.currentTarget.blur();
            if (e.key === "Escape") {
              e.currentTarget.value = project.name;
              e.currentTarget.blur();
            }
          }}
        />
        <p className={styles.site} data-testid="workspace-site">
          {parcel ? (
            <>
              <span
                className={
                  parcel.status === "official"
                    ? styles.badgeOfficial
                    : parcel.status === "demo"
                      ? styles.badgeDemo
                      : parcel.status === "drawn"
                        ? `${styles.badgeOther} ${styles.badgeDrawn}`
                        : styles.badgeOther
                }
                data-testid="workspace-site-badge"
              >
                {parcelBadge(parcel.status)}
              </span>{" "}
              {parcel.id}
            </>
          ) : (
            "Local lot · no map location"
          )}
        </p>
        <p className={`${styles.status} ${status === "error" ? styles.statusError : ""}`} data-testid="save-status" aria-live="polite" title={statusMessage ?? undefined}>
          {!services.persistent
            ? "Not saved: this browser blocks storage"
            : status === "saved"
              ? "Saved"
              : status === "saving"
                ? "Saving…"
                : status === "unsaved"
                  ? "Unsaved changes"
                  : "Save failed"}
        </p>
        <button type="button" className={styles.menuButton} onClick={() => setImportingPlan(true)} data-testid="floorplan-open">
          Import floor plan
        </button>
        <button type="button" className={styles.menuButton} onClick={() => setImportingAiPlan(true)} data-testid="aiplan-open">
          Import plan with AI
        </button>
        <ProjectMenu
          desktop={shared?.desktop}
          current={project}
          projects={projects}
          onNew={() => void startNew()}
          onSave={() => void saveNow(project)}
          onOpen={(id) => void open(id)}
          onDelete={(id) => void remove(id)}
          onExport={exportProject}
          onImport={importText}
        />
      </header>

      {(issue || warnings.length > 0 || (status === "error" && statusMessage)) && (
        <div className={styles.notices}>
          {status === "error" && statusMessage && (
            <p className={styles.noticeError} role="alert">
              {statusMessage}
            </p>
          )}
          {issue && (
            <div className={styles.noticeError} role="alert" data-testid="load-issue">
              <b>{issue.message}</b>
              {issue.details.length > 0 && (
                <ul>
                  {issue.details.slice(0, 6).map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
              )}
              <button type="button" onClick={() => setIssue(null)}>
                Dismiss
              </button>
            </div>
          )}
          {warnings.length > 0 && (
            <div className={styles.noticeWarn} role="status" data-testid="load-warnings">
              {warnings.map((w) => (
                <p key={w}>{w}</p>
              ))}
              <button type="button" onClick={() => setWarnings([])}>
                Dismiss
              </button>
            </div>
          )}
        </div>
      )}

      {importingPlan && <FloorPlanImport currentHouse={project.house} onApply={applyImportedHouse} onClose={() => setImportingPlan(false)} />}
      {project.aiReview && <details><summary>Floor-plan corrections, AI feedback and training examples</summary><AiDetectionReview contextKey={project.id} store={project.aiReview} house={project.house} materials={project.finishes?.materials} library={project.symbolLibrary} onApplyCorrection={applyCorrection} onChange={saveReview}/><FeedbackContribution key={project.id} projectId={project.id} store={project.aiReview} accountId={shared?.account?.id} beforeSubmit={()=>repo.save(latest.current??project)}/></details>}
      <SymbolLibraryEditor library={project.symbolLibrary} onChange={symbolLibrary=>change({...project,symbolLibrary})}/>
      {importingAiPlan && <AiPlanImport key={project.id} currentHouse={project.house} existingReview={project.aiReview} initialDraft={project.aiDraft} onDraftChange={saveAiDraft} onApply={applyImportedHouse} onClose={() => setImportingAiPlan(false)} />}

      <div className={styles.views}>
        <div id="view-map" role="tabpanel" className={view === "map" ? styles.view : styles.hidden} aria-hidden={view !== "map"}>
          <MapView
            key={project.id}
            project={project}
            active={view === "map"}
            onUseParcel={selectParcel}
            onUseLocalSite={selectLocalSite}
            canUseLocalSite={Boolean(project.site.parcel)}
            onOpen3D={() => setView("3d")}
          />
        </div>
        <div id="view-3d" role="tabpanel" className={view === "3d" ? styles.view : styles.hidden} aria-hidden={view !== "3d"}>
          <HouseViewer
            key={project.id}
            project={project}
            onProjectChange={change}
            active={view === "3d"}
            initialCamera={camera}
            onCameraChange={(pose) => views.setCamera(project.id, pose)}
          />
        </div>
      </div>
    </div>
  );
}

function describe(e: unknown, fallback: string): Issue {
  if (e instanceof ProjectLoadError) return { message: `${fallback} ${e.message}`, details: e.details };
  return { message: `${fallback} ${e instanceof Error ? e.message : ""}`.trim(), details: [] };
}
