"use client";

import { useState } from "react";
import { parcelBadge } from "@/lib/parcels";
import { createProjectDocument, exportFileName, serializeProjectDocument } from "@/lib/projectDocument";
import type { AppServices } from "./AppShell";
import { EmptyState, ErrorState, LoadingState } from "./States";
import { formatDate, useProjects } from "./useProjects";
import styles from "./Shell.module.css";

/** All saved projects: open, export or delete. */
export function ProjectsPage({ services, onOpen, onNew }: { services: AppServices; onOpen: (id: string) => void; onNew: () => void }) {
  const { projects, error, reload } = useProjects(services);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const remove = async (id: string) => {
    setActionError(null);
    try {
      await services.repo.delete(id);
      services.views.forget(id);
      setConfirm(null);
      await reload();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "That project couldn't be deleted.");
    }
  };

  const exportProject = async (id: string) => {
    setActionError(null);
    try {
      const { project } = await services.repo.load(id);
      const url = URL.createObjectURL(new Blob([serializeProjectDocument(createProjectDocument(project))], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = exportFileName(project.name);
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "That project couldn't be exported.");
    }
  };

  return (
    <div className={styles.page} data-testid="page-projects">
      <h1 className={styles.pageTitle}>My projects</h1>
      <p className={styles.lead}>
        {services.desktop ? 'Projects are saved on this computer, with previous saves available in Settings' : services.account ? "Projects are saved privately in your account, with backups in this browser" : `Projects are saved in this browser${services.persistent ? "" : " — but this browser is blocking storage, so they will be lost when you close it"}`}. Export a project to keep a copy
        or move it to another computer.
      </p>
      <div className={styles.actions} style={{ marginBottom: 16 }}>
        <button type="button" className={styles.primary} onClick={onNew}>
          New project
        </button>
      </div>
      {actionError && (
        <p className={styles.error} role="alert">
          {actionError}
        </p>
      )}
      {error ? (
        <ErrorState message={error} onRetry={() => void reload()} />
      ) : projects === null ? (
        <LoadingState label="Loading your projects…" />
      ) : projects.length === 0 ? (
        <EmptyState
          title="No projects yet"
          action={
            <button type="button" className={styles.primary} onClick={onNew}>
              Create a new project
            </button>
          }
        />
      ) : (
        <div className={styles.list} data-testid="projects-list">
          {projects.map((p) => (
            <div key={p.id} className={styles.row} data-testid={`project-row-${p.id}`}>
              <div className={styles.rowMain}>
                <b>{p.name}</b>
                <span className={styles.muted}>
                  Created {formatDate(p.createdAt)} · edited {formatDate(p.updatedAt)}
                  {p.parcelId ? ` · ${p.parcelId} · ${parcelBadge(p.parcelStatus ?? undefined)}` : " · local lot"}
                </span>
              </div>
              {confirm === p.id ? (
                <>
                  <span className={styles.muted}>Delete for good?</span>
                  <button type="button" className={`${styles.button} ${styles.danger}`} onClick={() => void remove(p.id)} data-testid="project-delete-confirm">
                    Delete
                  </button>
                  <button type="button" className={styles.button} onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                </>
              ) : (
                <>
                  <button type="button" className={styles.primary} onClick={() => onOpen(p.id)} data-testid="project-open">
                    Open
                  </button>
                  <button type="button" className={styles.button} onClick={() => void exportProject(p.id)}>
                    Export
                  </button>
                  <button type="button" className={`${styles.button} ${styles.danger}`} onClick={() => setConfirm(p.id)}>
                    Delete
                  </button>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
