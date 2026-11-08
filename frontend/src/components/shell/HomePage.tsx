"use client";

import { parcelBadge } from "@/lib/parcels";
import type { AppServices, Section } from "./AppShell";
import { EmptyState, ErrorState, LoadingState } from "./States";
import { formatDate, useProjects } from "./useProjects";
import styles from "./Shell.module.css";

/** What exists today and what is planned — shown honestly on the home page. */
const FEATURES: { title: string; text: string; status: "now" | "later"; go?: Section }[] = [
  { title: "3D house viewer", text: "Orbit or walk through the house, by day or night.", status: "now", go: "editor" },
  { title: "Edit & customise", text: "Point at a wall, window, fence or path and edit it.", status: "now", go: "editor" },
  { title: "Your lot on the map", text: "Draw your lot over the map of Guyana and place the house on it.", status: "now", go: "editor" },
  { title: "Yard & site tools", text: "Fences, gates, drain, driveway, apron, slabs and ground.", status: "now", go: "editor" },
  { title: "Local materials", text: "Roofing, paints, floors and paving sold in Guyana.", status: "now", go: "library" },
  { title: "AI plan recognition", text: "Import floor-plan images, review detections and preview a multi-floor house.", status: "now", go: "assistant" },
];

export function HomePage({
  services,
  onNew,
  onUpload,
  onOpenProjects,
  onOpen,
  onNavigate,
}: {
  services: AppServices;
  onNew: () => void;
  onUpload: () => void;
  onOpenProjects: () => void;
  onOpen: (id: string) => void;
  onNavigate: (s: Section) => void;
}) {
  const { projects, error, reload } = useProjects(services);
  const recent = projects?.slice(0, 4) ?? [];
  return (
    <div className={styles.page} data-testid="page-home">
      <h1 className={styles.pageTitle}>GuyanaHouse 3D</h1>
      <p className={styles.lead}>Design a Guyanese home: start from your plans, see it in 3D on your lot, and make it your own.</p>
      <div className={styles.actions}>
        <button type="button" className={styles.primary} onClick={onNew} data-testid="home-new">
          New project
        </button>
        <button type="button" className={styles.button} onClick={onUpload} data-testid="home-upload">
          Upload plans
        </button>
        <button type="button" className={styles.button} onClick={onOpenProjects} data-testid="home-open">
          Open a project
        </button>
      </div>

      <h2 className={styles.sectionTitle}>Recent projects</h2>
      {error ? (
        <ErrorState message={error} onRetry={() => void reload()} />
      ) : projects === null ? (
        <LoadingState label="Loading your projects…" />
      ) : recent.length === 0 ? (
        <EmptyState
          title="No projects yet"
          action={
            <button type="button" className={styles.primary} onClick={onNew}>
              Create a new project
            </button>
          }
        >
          {services.desktop ? 'Projects are saved on this computer.' : services.account ? "Projects save privately to your account." : "Projects are saved in this browser."}
        </EmptyState>
      ) : (
        <div className={styles.list} data-testid="home-recent">
          {recent.map((p) => (
            <div key={p.id} className={styles.row}>
              <div className={styles.rowMain}>
                <b>{p.name}</b>
                <span className={styles.muted}>
                  Edited {formatDate(p.updatedAt)}
                  {p.parcelId ? ` · ${p.parcelId} (${parcelBadge(p.parcelStatus ?? undefined).toLowerCase()})` : " · local lot"}
                </span>
              </div>
              <button type="button" className={styles.button} onClick={() => onOpen(p.id)}>
                Open
              </button>
            </div>
          ))}
        </div>
      )}

      <h2 className={styles.sectionTitle}>What you can do</h2>
      <div className={styles.grid}>
        {FEATURES.map((f) => (
          <button
            key={f.title}
            type="button"
            className={styles.card}
            style={{ textAlign: "left", cursor: f.go ? "pointer" : "default", font: "inherit", color: "inherit" }}
            onClick={() => f.go && onNavigate(f.go)}
          >
            <span className={`${styles.tag} ${f.status === "later" ? styles.tagLater : ""}`}>{f.status === "now" ? "Available" : "Coming later"}</span>
            <h3>{f.title}</h3>
            <p className={styles.muted}>{f.text}</p>
          </button>
        ))}
      </div>
    </div>
  );
}
