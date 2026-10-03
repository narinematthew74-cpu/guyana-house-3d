"use client";

import { useState } from "react";
import type { HouseModel } from "@/lib/houseModel";
import { AI_PLAN_LIMITS, type AiPlanReply, checkWidth, houseSummary, readPlanWithAi } from "@/lib/aiPlan";
import styles from "./FloorPlanImport.module.css";

/**
 * Import a floor plan from a picture (photo, scan, screenshot) with the AI:
 * choose image + type the house's width → read → review → apply.
 *
 * Nothing changes in the project until "Apply to house", which goes through the same validated
 * edit path as the SVG importer. The AI's result is a draft: doors, windows and rooms it was
 * unsure about must be checked against the drawing.
 */
export function AiPlanImport({
  currentHouse,
  onApply,
  onClose,
}: {
  currentHouse: HouseModel;
  /** Returns an error message, or null when the house was applied. */
  onApply: (house: HouseModel) => string | null;
  onClose: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [width, setWidth] = useState("");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState<AiPlanReply | null>(null);
  const [reviewed, setReviewed] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);

  const widthCheck = checkWidth(width);

  const choose = (f: File | undefined) => {
    setFileError(null);
    setReply(null);
    setReviewed(false);
    if (!f) return setFile(null);
    if (f.size > AI_PLAN_LIMITS.maxBytes) {
      setFile(null);
      setFileError(`That image is ${(f.size / 1024 / 1024).toFixed(1)} MB; the limit is ${AI_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.`);
      return;
    }
    setFile(f);
  };

  const read = async () => {
    if (!file || !widthCheck.ok) return;
    setBusy(true);
    setReply(null);
    setReviewed(false);
    setApplyError(null);
    setReply(await readPlanWithAi(file, widthCheck.value));
    setBusy(false);
  };

  const apply = () => {
    if (!reply?.house) return;
    const house: HouseModel = { ...reply.house, name: file ? `AI draft — ${file.name}` : reply.house.name };
    const err = onApply(house);
    if (err) setApplyError(err);
    else onClose();
  };

  const s = reply?.house ? houseSummary(reply.house) : null;

  return (
    <div className={styles.backdrop} role="dialog" aria-modal="true" aria-labelledby="aip-title" data-testid="aiplan-import">
      <div className={styles.dialog}>
        <header className={styles.head}>
          <h2 id="aip-title">Import plan with AI (photo, scan or screenshot)</h2>
          <button type="button" onClick={onClose} aria-label="Close" data-testid="aiplan-close">
            ✕
          </button>
        </header>

        <p className={styles.intro}>
          The AI finds the walls, doors, windows and rooms in a picture of a floor plan and proposes an editable 3D house. Give the house&apos;s overall
          width (outside wall to outside wall) so the size is right. Nothing changes until you review the result and apply it. The AI is new: check
          doors and windows especially.
        </p>
        <label className={styles.file}>
          <span>Plan image</span>
          <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => choose(e.target.files?.[0])} data-testid="aiplan-file" />
        </label>
        <label className={styles.file}>
          <span>Overall width</span>
          <input value={width} onChange={(e) => setWidth(e.target.value)} placeholder="e.g. 40ft or 12.2m" aria-label="Overall width" data-testid="aiplan-width" />
          <span className={styles.muted}>outside wall to outside wall</span>
        </label>
        {!widthCheck.ok && (
          <p className={styles.error} role="alert">
            {widthCheck.error}
          </p>
        )}
        {fileError && (
          <p className={styles.error} role="alert">
            {fileError}
          </p>
        )}
        <div>
          <button type="button" className={styles.primary} disabled={!file || !widthCheck.ok || busy} onClick={() => void read()} data-testid="aiplan-read">
            {busy ? "Reading the plan… (can take up to a minute)" : "Read plan"}
          </button>
        </div>

        {reply && (
          <div className={styles.summary} data-testid="aiplan-result">
            <p>
              <span className={reply.ok ? styles.ok : styles.bad} data-testid="aiplan-status">
                {reply.ok ? "DRAFT READY FOR REVIEW" : "NO HOUSE YET"}
              </span>{" "}
              {file?.name}
            </p>
            {s && (
              <p data-testid="aiplan-counts">
                {s.walls} walls ({s.exterior} exterior) · {s.doors} doors · {s.windows} windows · {s.rooms} rooms · about {s.widthM} m × {s.depthM} m
              </p>
            )}
            {reply.scale?.basis && <p className={styles.muted}>Scale: {reply.scale.basis}</p>}
            {(reply.problems?.length ?? 0) > 0 && (
              <div className={styles.error} role="alert" data-testid="aiplan-problems">
                {reply.problems!.map((p) => (
                  <p key={p}>{p}</p>
                ))}
              </div>
            )}
            {reply.overlay && (
              <figure style={{ margin: 0 }}>
                {/* eslint-disable-next-line @next/next/no-img-element -- a generated data: URL, not a page asset */}
                <img src={reply.overlay} alt="The plan, what the AI saw, and what it found" style={{ maxWidth: "100%", height: "auto", border: "1px solid var(--border)" }} />
                <figcaption className={styles.muted}>Left: your plan · middle: what the AI saw after cleaning · right: walls (red), doors (green), windows (blue), rooms (yellow).</figcaption>
              </figure>
            )}
            {(reply.warnings?.length ?? 0) > 0 && (
              <details data-testid="aiplan-warnings">
                <summary>Notes ({reply.warnings!.length})</summary>
                <ul>
                  {reply.warnings!.map((w, i) => (
                    <li key={`${i}-${w}`}>{w}</li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}

        {reply?.ok && (
          <footer className={styles.foot}>
            <label>
              <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} data-testid="aiplan-reviewed" /> I have compared the
              walls, doors, windows and rooms with the drawing.
            </label>
            <p className={styles.muted}>Applying replaces this project&apos;s current house (“{currentHouse.name}”). You can fix anything the AI got wrong in the editor.</p>
            {applyError && (
              <p className={styles.error} role="alert">
                {applyError}
              </p>
            )}
            <button type="button" className={styles.primary} disabled={!reviewed} onClick={apply} data-testid="aiplan-apply">
              Apply to house
            </button>
          </footer>
        )}
      </div>
    </div>
  );
}
