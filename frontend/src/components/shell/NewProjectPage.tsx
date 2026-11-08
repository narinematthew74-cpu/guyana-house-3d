"use client";

import { useEffect, useRef, useState } from "react";
import type { HouseModel } from "@/lib/houseModel";
import {persistentReview, type ReviewStore} from '@/lib/aiReview';
import { type ProjectModel, validateProjectModel } from "@/lib/projectModel";
import { cleanProjectName, createNewProject } from "@/lib/projectFactory";
import { projectWithImportedHouse } from "@/lib/projectEdits";
import { DRAWING_FORMATS, DRAWING_SLOTS, withImportedFloorPlans } from "@/lib/drawingPackage";
import { PROJECT_TYPES, type ProjectType, storeyNote } from "@/lib/levels";
import { SAMPLE_HOUSES, sampleForProjectType } from "@/data/sampleHouses";
import { floorsReview, houseSummary } from "@/lib/aiPlan";
import type { DrawingSlot } from "@/lib/drawingPackage";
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
  const [aiReview,setAiReview] = useState<ReviewStore>();
  // The plan files the house was read from, ground floor first (AI import), for the drawing package.
  const [houseFiles, setHouseFiles] = useState<(string | null)[] | undefined>(undefined);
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
      let p: ProjectModel = { ...createNewProject(template, cleanProjectName(name)), brief: { projectType }, aiReview: aiReview ? persistentReview(aiReview) : undefined };
      if (!house && sample.house.id !== template.house.id) {
        const r = projectWithImportedHouse(p, structuredClone(sample.house));
        if (!r.ok) throw new Error(r.error);
        p = r.project;
      }
      if (house) {
        const r = projectWithImportedHouse(p, house);
        if (!r.ok) throw new Error(r.error);
        p = { ...r.project, aiReview: aiReview ? persistentReview(aiReview) : undefined, drawings: withImportedFloorPlans(null, house, houseFiles) };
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
  const stairReview = house?.upperFloors?.length ? floorsReview(house, house.upperFloors.length + 1).review : [];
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
          Your plans are a set of drawings that belong together. Floor plans can be read today: an SVG ground-floor plan, or pictures (photo,
          scan or screenshot) of the ground, first and second floor plans, which the AI reads together into one house. The other sheets come
          later. Accepted now:{" "}
          {DRAWING_FORMATS.map((f) => `${f.label}${f.supported ? "" : " (not yet)"}`).join(" · ")}.
        </p>
        {groups.map((g) => (
          <div key={g} className={styles.slotGroup}>
            <p className={styles.muted} style={{ fontWeight: 650, marginBottom: 6 }}>
              {g}
            </p>
            {DRAWING_SLOTS.filter((s) => s.group === g).map((s) =>
              s.supported && s.aiOnly ? (
                <UpperFloorSlot key={s.id} slot={s} house={house} files={houseFiles} onAdd={() => setImportingAi(true)} />
              ) : (
                <div key={s.id} className={`${styles.slot} ${s.supported ? "" : styles.disabled}`} data-testid={`slot-${s.id}`}>
                  <div className={styles.rowMain}>
                    <b>{s.label}</b>
                    <span className={styles.muted}>
                      {s.supported
                        ? house
                          ? `${houseFiles?.[0] ?? house.source?.fileName ?? "Imported plan"} · ${house.walls.length} walls, ${house.openings.length} openings, ${house.rooms.length} rooms`
                          : "SVG floor plan, or a photo/scan read by the AI · reviewed before it's used"
                        : s.note}
                    </span>
                  </div>
                  {s.supported ? (
                    <>
                      {house && (
                        <button
                          type="button"
                          className={styles.button}
                          onClick={() => {
                            setHouse(null);
                            setHouseFiles(undefined);
                          }}
                        >
                          Remove
                        </button>
                      )}
                      <button type="button" className={styles.button} onClick={() => setImporting(true)} data-testid="new-add-floorplan">
                        {house ? "Replace…" : "Add SVG plan…"}
                      </button>
                      <button type="button" className={styles.button} onClick={() => setImportingAi(true)} data-testid="new-add-aiplan">
                        {house ? "Replace from pictures (AI)…" : "Add plan pictures (AI)…"}
                      </button>
                    </>
                  ) : (
                    <span className={`${styles.tag} ${styles.tagLater}`}>Not yet</span>
                  )}
                </div>
              ),
            )}
            {g === "Floor plans" && house && stairReview.length > 0 && (
              <div className={styles.review} role="status" data-testid="new-stair-review">
                {stairReview.map((r) => (
                  <p key={r}>⚠ {r}</p>
                ))}
              </div>
            )}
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
          existingReview={aiReview}
          onReviewChange={setAiReview}
          onApply={(h, files, review) => {
            setAiReview(review);
            setHouse(h);
            setHouseFiles(files);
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
            setHouseFiles(undefined);
            setImporting(false);
            return null;
          }}
          onClose={() => setImporting(false)}
        />
      )}
    </div>
  );
}

/** An upper floor's slot: read from a picture by the AI together with the ground floor. */
function UpperFloorSlot({ slot, house, files, onAdd }: { slot: DrawingSlot; house: HouseModel | null; files?: (string | null)[]; onAdd: () => void }) {
  const index = (house?.upperFloors ?? []).findIndex((f) => f.id === slot.level);
  const floor = index >= 0 ? house!.upperFloors![index] : null;
  const sum = floor ? houseSummary(floor) : null;
  return (
    <div className={styles.slot} data-testid={`slot-${slot.id}`}>
      <div className={styles.rowMain}>
        <b>{slot.label}</b>
        <span className={styles.muted}>
          {floor && sum
            ? `${files?.[index + 1] ?? "Imported plan"} · ${sum.walls} walls, ${sum.doors + sum.windows} openings, ${sum.rooms} rooms · floor at ${floor.elevation} m`
            : "A photo/scan of this floor's plan, read by the AI together with the ground floor's"}
        </span>
      </div>
      <button type="button" className={styles.button} onClick={onAdd} data-testid={`new-add-${slot.id}`}>
        {floor ? "Replace plans (AI)…" : "Add with the ground floor (AI)…"}
      </button>
    </div>
  );
}
