"use client";

import { useEffect, useRef, useState } from "react";
import type { ProjectModel } from "@/lib/projectModel";
import type { ProjectSummary } from "@/lib/projectRepository";
import { MAX_PROJECT_BYTES } from "@/lib/projectDocument";
import styles from "./ProjectWorkspace.module.css";

type ImportResult = { conflict?: ProjectSummary; error?: { message: string; details: string[] } };

/**
 * The "Projects" drop-down: new, save, export, import, and the list of saved
 * projects to open or delete. It only calls back into the workspace — it
 * never touches storage itself.
 */
export function ProjectMenu({
  current,
  projects,
  onNew,
  onSave,
  onOpen,
  onDelete,
  onExport,
  onImport,
  desktop = false,
}: {
  current: ProjectModel;
  desktop?: boolean;
  projects: ProjectSummary[];
  onNew: () => void;
  onSave: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  onExport: () => void;
  onImport: (text: string, mode: "ask" | "replace" | "copy") => Promise<ImportResult>;
}) {
  const [open, setOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [pending, setPending] = useState<{ text: string; conflict: ProjectSummary } | null>(null);
  const [importError, setImportError] = useState<ImportResult["error"] | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const root = useRef<HTMLDivElement>(null);

  // Close when clicking elsewhere.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", onDown);
    return () => window.removeEventListener("pointerdown", onDown);
  }, [open]);

  const readFile = async (file: File) => {
    setImportError(null);
    setPending(null);
    if (file.size > MAX_PROJECT_BYTES) {
      setImportError({ message: "That file is too large to be a project file.", details: [] });
      return;
    }
    const text = await file.text();
    const r = await onImport(text, "ask");
    if (r.error) setImportError(r.error);
    else if (r.conflict) setPending({ text, conflict: r.conflict });
    else setOpen(false);
  };

  const resolve = async (mode: "replace" | "copy") => {
    if (!pending) return;
    const r = await onImport(pending.text, mode);
    setPending(null);
    if (r.error) setImportError(r.error);
    else setOpen(false);
  };

  return (
    <div className={styles.menuRoot} ref={root}>
      <button type="button" className={styles.menuButton} aria-expanded={open} onClick={() => setOpen((o) => !o)} data-testid="projects-menu">
        Projects ▾
      </button>
      {open && (
        <div className={styles.menu} role="dialog" aria-label="Projects">
          <div className={styles.menuActions}>
            <button type="button" onClick={() => { setOpen(false); onNew(); }} data-testid="project-new">
              New project
            </button>
            <button type="button" onClick={onSave} data-testid="project-save">
              Save now
            </button>
            <button type="button" onClick={onExport} data-testid="project-export">
              Export file
            </button>
            <button type="button" onClick={() => fileInput.current?.click()} data-testid="project-import">
              Import file…
            </button>
            <input
              ref={fileInput}
              type="file"
              accept=".json,application/json"
              hidden
              data-testid="project-import-input"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void readFile(f);
              }}
            />
          </div>

          {pending && (
            <div className={styles.menuPrompt} data-testid="import-conflict">
              <p>
                A project with this ID already exists (“{pending.conflict.name}”).
              </p>
              <div className={styles.menuActions}>
                <button type="button" onClick={() => void resolve("replace")} data-testid="import-replace">
                  Replace it
                </button>
                <button type="button" onClick={() => void resolve("copy")} data-testid="import-copy">
                  Keep both
                </button>
                <button type="button" onClick={() => setPending(null)}>
                  Cancel
                </button>
              </div>
            </div>
          )}
          {importError && (
            <div className={styles.menuError} role="alert" data-testid="import-error">
              <b>{importError.message}</b>
              {importError.details.length > 0 && (
                <ul>
                  {importError.details.slice(0, 5).map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <p className={styles.menuHeading}>{desktop ? 'Saved on this computer' : 'Saved in this browser'}</p>
          <ul className={styles.menuList} data-testid="project-list">
            {projects.map((s) => (
              <li key={s.id} className={s.id === current.id ? styles.menuCurrent : undefined}>
                <div>
                  <span className={styles.menuName}>{s.name}</span>
                  <span className={styles.menuMeta}>
                    {s.parcelId ? `${s.parcelId}${s.parcelStatus === "demo" ? " (demo)" : ""} · ` : ""}
                    {formatTime(s.updatedAt)}
                  </span>
                </div>
                {confirmDelete === s.id ? (
                  <span className={styles.menuRowActions}>
                    <button type="button" className={styles.danger} onClick={() => { setConfirmDelete(null); onDelete(s.id); }} data-testid={`project-delete-confirm-${s.id}`}>
                      Delete
                    </button>
                    <button type="button" onClick={() => setConfirmDelete(null)}>
                      Keep
                    </button>
                  </span>
                ) : (
                  <span className={styles.menuRowActions}>
                    {s.id !== current.id && (
                      <button type="button" onClick={() => { setOpen(false); onOpen(s.id); }} data-testid={`project-open-${s.id}`}>
                        Open
                      </button>
                    )}
                    <button type="button" onClick={() => setConfirmDelete(s.id)} data-testid={`project-delete-${s.id}`} aria-label={`Delete ${s.name}`}>
                      Delete
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
          <p className={styles.menuHint}>{desktop ? 'Previous saves are available in Settings. Export a project to move it to another computer.' : 'Projects are stored in this browser only. Export a file to keep a backup or move a project to another computer.'}</p>
        </div>
      )}
    </div>
  );
}

function formatTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
