"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ProjectModel } from "@/lib/projectModel";
import { LocalProjectRepository, type ProjectRepository, ViewStateStore, browserStore } from "@/lib/projectRepository";
import { ProjectWorkspace } from "../ProjectWorkspace";
import { HomePage } from "./HomePage";
import { NewProjectPage } from "./NewProjectPage";
import { ProjectsPage } from "./ProjectsPage";
import { LibraryPage } from "./LibraryPage";
import { AssistantPage } from "./AssistantPage";
import { SettingsPage } from "./SettingsPage";
import styles from "./Shell.module.css";

export type Section = "home" | "new" | "projects" | "editor" | "library" | "assistant" | "settings";

export interface AppServices {
  repo: ProjectRepository;
  views: ViewStateStore;
  persistent: boolean;
}

const NAV: { id: Section; label: string; icon: string }[] = [
  { id: "home", label: "Home", icon: "⌂" },
  { id: "new", label: "New Project", icon: "＋" },
  { id: "projects", label: "My Projects", icon: "▤" },
  { id: "editor", label: "Editor", icon: "◧" },
  { id: "library", label: "Material Library", icon: "◩" },
  { id: "assistant", label: "AI Plan Assistant", icon: "✦" },
  { id: "settings", label: "Settings", icon: "⚙" },
];
const SECTIONS = NAV.map((n) => n.id);

function sectionFromHash(hash: string): Section {
  const s = hash.replace(/^#\/?/, "").split(/[/?]/)[0];
  return (SECTIONS as string[]).includes(s) ? (s as Section) : "home";
}

/**
 * The application shell: a slim sidebar and one section at a time. The
 * existing Map / 3D workspace is the Editor section, unchanged underneath;
 * the other sections are plain pages around it. The section lives in the
 * URL hash (#home, #projects, #editor …) so the back button and reloads
 * work without a router change.
 */
export function AppShell({ template }: { template: ProjectModel }) {
  const services = useMemo<AppServices>(() => {
    const { store, persistent } = browserStore();
    return { repo: new LocalProjectRepository(store), views: new ViewStateStore(store), persistent };
  }, []);
  const [section, setSection] = useState<Section>("home");
  const [newStartsWithUpload, setNewStartsWithUpload] = useState(false);

  useEffect(() => {
    const sync = () => setSection(sectionFromHash(window.location.hash));
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  const go = useCallback((s: Section) => {
    if (window.location.hash !== `#${s}`) window.location.hash = s;
    setSection(s);
  }, []);

  /** Open a project in the editor (the workspace reopens the last project). */
  const openProject = useCallback(
    (id: string) => {
      services.views.setLastProjectId(id);
      go("editor");
    },
    [services, go],
  );

  const editor = section === "editor";
  return (
    <div className={`${styles.shell} ${editor ? styles.compact : ""}`}>
      <nav className={styles.nav} aria-label="Main">
        <div className={styles.brand}>
          <span className={styles.brandMark} aria-hidden>
            GH
          </span>
          <span className={styles.brandText}>GuyanaHouse 3D</span>
        </div>
        {NAV.map((n) => (
          <button
            key={n.id}
            type="button"
            className={styles.navItem}
            aria-current={section === n.id ? "page" : undefined}
            title={n.label}
            onClick={() => {
              setNewStartsWithUpload(false);
              go(n.id);
            }}
            data-testid={`nav-${n.id}`}
          >
            <span className={styles.navIcon} aria-hidden>
              {n.icon}
            </span>
            <span className={styles.navLabel}>{n.label}</span>
          </button>
        ))}
        <div className={styles.navSpacer} />
      </nav>
      <main className={`${styles.main} ${editor ? styles.editor : ""}`}>
        {section === "home" && (
          <HomePage
            services={services}
            onNew={() => go("new")}
            onUpload={() => {
              setNewStartsWithUpload(true);
              go("new");
            }}
            onOpenProjects={() => go("projects")}
            onOpen={openProject}
            onNavigate={go}
          />
        )}
        {section === "new" && <NewProjectPage services={services} template={template} startWithUpload={newStartsWithUpload} onCreated={openProject} onCancel={() => go("home")} />}
        {section === "projects" && <ProjectsPage services={services} onOpen={openProject} onNew={() => go("new")} />}
        {/* Mounted only while shown: the 3D view doesn't render in the background. */}
        {editor && <ProjectWorkspace template={template} services={services} />}
        {section === "library" && <LibraryPage />}
        {section === "assistant" && (
          <AssistantPage
            onImport={() => {
              setNewStartsWithUpload(true);
              go("new");
            }}
          />
        )}
        {section === "settings" && <SettingsPage services={services} />}
      </main>
    </div>
  );
}
