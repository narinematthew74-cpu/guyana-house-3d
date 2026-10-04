"use client";

import { useEffect, useRef, useState } from "react";
import type { HouseModel } from "@/lib/houseModel";
import { type ProjectModel, validateProjectModel } from "@/lib/projectModel";
import { cleanProjectName, createNewProject } from "@/lib/projectFactory";
import { projectWithImportedHouse } from "@/lib/projectEdits";
import { DRAWING_FORMATS, DRAWING_SLOTS, withFloorPlanSheet } from "@/lib/drawingPackage";
import { PROJECT_TYPES, type ProjectType, storeyNote } from "@/lib/levels";
import { SAMPLE_HOUSES, sampleForProjectType } from "@/data/sampleHouses";
import { FloorPlanImport } from "../FloorPlanImport";
import { AiPlanImport } from "../AiPlanImport";
import type { AppServices } from "./AppShell";
import styles from "./Shell.module.css";

/**
 * New project: details, then the drawing package. Only an SVG ground-floor
 * plan can be read today (the deterministic importer, with its own review
 * step); every other sheet type is listed as not supported yet. Without a
 * plan the project starts from a sample house (bungalow, two-storey or raised).
 */
export function NewProjectPage({
  services,
  template,
  startWithUpload,
  onCreated,
  onCancel,
}: {
  services: AppServices;
  template: ProjectModel;
  startWithUpload: boolean;
  onCreated: (id: string) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState("");
  const [projectType, setProjectType] = useState<ProjectType>("single-storey");
  const [house, setHouse] = useState<HouseModel | null>(null);
  // Which sample to start from when no plan is added; follows the project type until chosen.
  const [sampleId, setSampleId] = useState<string | null>(null);
  const sample = SAMPLE_HOUSES.find((s) => s.id === sampleId) ?? sampleForProjectType(projectType);
  const [importing, setImporting] = useState(false);
  const [importingAi, setImportingAi] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const drawingsRef = useRef<HTMLElement>(null);

  // "Upload plans" from Home: jump straight to the drawing package.
  useEffect(() => {
    if (startWithUpload) drawingsRef.current?.scrollIntoView({ block: "start" });
  }, [startWithUpload]);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      let p: ProjectModel = { ...createNewProject(template, cleanProjectName(name)), brief: { projectType } };
      if (!house && sample.house.id !== template.house.id) {
        const r = projectWithImportedHouse(p, structuredClone(sample.house));
        if (!r.ok) throw new Error(r.error);
        p = r.project;
      }
      if (house) {
        const r = projectWithImportedHouse(p, house);
        if (!r.ok) throw new Error(r.error);
        p = {
          ...r.project,
          drawings: withFloorPlanSheet(null, {
            level: "ground",
            fileName: house.source?.fileName ?? null,
            contentHash: house.source?.contentHash ?? null,
            addedAt: house.source?.importedAt ?? new Date().toISOString(),
          }),
        };
      }
      const errors = validateProjectModel(p);
      if (errors.length) throw new Error(errors[0]);
      await services.repo.save(p);
      onCreated(p.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The project couldn't be created.");
      setBusy(false);
    }
  };

  const note = storeyNote(projectType);
  const groups = [...new Set(DRAWING_SLOTS.map((s) => s.group))];
  return (
    <div className={styles.page} data-testid="page-new">
      <h1 className={styles.pageTitle}>New project</h1>
      <p className={styles.lead}>Name the project, add your drawings if you have them, and open it in 3D.</p>

      <h2 className={styles.sectionTitle}>1 · Project details</h2>
      <label className={styles.field}>
        Project name
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="My dream home" maxLength={120} data-testid="new-name" />
      </label>
      <label className={styles.field}>
        Project type
        <select value={projectType} onChange={(e) => setProjectType(e.target.value as ProjectType)} data-testid="new-type">
          {PROJECT_TYPES.map((t) => (
            <option key={t.id} value={t.id}>
              {t.label}
            </option>
          ))}
        </select>
      </label>
      {note && <p className={styles.muted}>{note}</p>}

      <section ref={drawingsRef} aria-label="Drawing package">
        <h2 className={styles.sectionTitle}>2 · Drawing package (optional)</h2>
        <p className={styles.muted} style={{ marginBottom: 12 }}>
          Your plans are a set of drawings that belong together. Today the app can read an SVG ground-floor plan; the other sheets will be read by
          the AI Plan Assistant later. Accepted now:{" "}
          {DRAWING_FORMATS.map((f) => `${f.label}${f.supported ? "" : " (not yet)"}`).join(" · ")}.
        </p>
        {groups.map((g) => (
          <div key={g} className={styles.slotGroup}>
            <p className={styles.muted} style={{ fontWeight: 650, marginBottom: 6 }}>
              {g}
            </p>
            {DRAWING_SLOTS.filter((s) => s.group === g).map((s) => (
              <div key={s.id} className={`${styles.slot} ${s.supported ? "" : styles.disabled}`} data-testid={`slot-${s.id}`}>
                <div className={styles.rowMain}>
                  <b>{s.label}</b>
                  <span className={styles.muted}>
                    {s.supported
                      ? house
                        ? `${house.source?.fileName ?? "Imported plan"} · ${house.walls.length} walls, ${house.openings.length} openings, ${house.rooms.length} rooms`
                        : "SVG floor plan, or a photo/scan read by the AI · reviewed before it's used"
                      : s.note}
                  </span>
                </div>
                {s.supported ? (
                  <>
                    {house && (
                      <button type="button" className={styles.button} onClick={() => setHouse(null)}>
                        Remove
                      </button>
                    )}
                    <button type="button" className={styles.button} onClick={() => setImporting(true)} data-testid="new-add-floorplan">
                      {house ? "Replace…" : "Add SVG plan…"}
                    </button>
                    <button type="button" className={styles.button} onClick={() => setImportingAi(true)} data-testid="new-add-aiplan">
                      {house ? "Replace from picture (AI)…" : "Add plan picture (AI)…"}
                    </button>
                  </>
                ) : (
                  <span className={`${styles.tag} ${styles.tagLater}`}>Not yet</span>
                )}
              </div>
            ))}
          </div>
        ))}
        {!house && (
          <label className={styles.muted} data-testid="new-sample">
            No plan? Start from a sample house, which you can replace later:{" "}
            <select value={sample.id} onChange={(e) => setSampleId(e.target.value)} data-testid="new-sample-select">
              {SAMPLE_HOUSES.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </section>

      <h2 className={styles.sectionTitle}>3 · Create</h2>
      {error && (
        <p className={styles.error} role="alert" data-testid="new-error">
          Something went wrong: {error}
        </p>
      )}
      <div className={styles.actions}>
        <button type="button" className={styles.primary} disabled={busy} onClick={() => void create()} data-testid="new-create">
          {busy ? "Creating your project…" : "Create project and open in 3D"}
        </button>
        <button type="button" className={styles.button} disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>

      {importingAi && (
        <AiPlanImport
          currentHouse={template.house}
          onApply={(h) => {
            setHouse(h);
            setImportingAi(false);
            return null;
          }}
          onClose={() => setImportingAi(false)}
        />
      )}
      {importing && (
        <FloorPlanImport
          currentHouse={template.house}
          onApply={(h) => {
            setHouse(h);
            setImporting(false);
            return null;
          }}
          onClose={() => setImporting(false)}
        />
      )}
    </div>
  );
}
