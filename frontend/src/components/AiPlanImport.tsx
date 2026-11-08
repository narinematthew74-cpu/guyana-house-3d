"use client";

import { useState } from "react";
import dynamic from 'next/dynamic';
import type { HouseModel } from "@/lib/houseModel";
import { AI_PLAN_LIMITS, type AiPlanReply, checkWidth, floorName, floorsReview, readPlansWithAi } from "@/lib/aiPlan";
import styles from "./FloorPlanImport.module.css";
import { AiDetectionReview } from './AiDetectionReview';
import {type ReviewStore} from '@/lib/aiReview';
import {prepareCorrectionImport,previewCorrections,appliedCorrections} from '@/lib/aiCorrections';
import {reviewImage} from '@/lib/reviewAssets';
import type {ProjectModel} from '@/lib/projectModel';

/**
 * Import floor plans from pictures (photo, scan, screenshot) with the AI: the ground floor's plan,
 * and optionally the first and second floor's → read → review → apply. All the floors become ONE
 * house; a stair is only added where both drawings settle it, otherwise the review asks for it.
 *
 * Nothing changes in the project until "Apply to house", which goes through the same validated
 * edit path as the SVG importer. The AI's result is a draft: doors, windows and rooms it was
 * unsure about must be checked against the drawing.
 */
interface FloorInput {
  file: File | null;
  width: string;
  error: string | null;
}

const empty = (): FloorInput => ({ file: null, width: "", error: null });
const ResearchComparison=dynamic(()=>import('./ResearchComparison'),{ssr:false});

export function AiPlanImport({
  currentHouse,
  onApply,
  onClose,
  onReviewChange,
  existingReview,
  initialDraft,
  onDraftChange,
}: {
  currentHouse: HouseModel;
  /** Returns an error message, or null when the house was applied. `files`: the plan files, ground floor first. */
  onApply: (house: HouseModel, files?: (string | null)[], review?: ReviewStore) => string | null;
  onReviewChange?: (store: ReviewStore) => void;
  existingReview?: ReviewStore;
  initialDraft?:ProjectModel['aiDraft'];
  onDraftChange?:(draft:NonNullable<ProjectModel['aiDraft']>)=>void;
  onClose: () => void;
}) {
  const [floors, setFloors] = useState<FloorInput[]>([empty()]);
  const [busy, setBusy] = useState(false);
  const [research,setResearch]=useState(false);
  const [reply, setReply] = useState<AiPlanReply | null>(()=>initialDraft?{ok:!!initialDraft.house,house:initialDraft.house,reviewStore:initialDraft.review}:null);
  const [sent, setSent] = useState<FloorInput[]>([]);
  const [reviewed, setReviewed] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const publishDraft=(next:AiPlanReply)=>{if(next.reviewStore){if(onDraftChange)onDraftChange({house:next.house,review:next.reviewStore,files:next.reviewStore.sheets.map(s=>s.sourceDocument)});else onReviewChange?.(next.reviewStore);}};

  // Only floors with a picture are sent; a gap (second floor without a first) is not allowed.
  const chosen = floors.filter((f) => f.file);
  const gap = floors.some((f, i) => !f.file && floors.slice(i + 1).some((g) => g.file));
  const widthChecks = floors.map((f) => checkWidth(f.width));
  const groundWidthMissing = floors[0].file !== null && !floors[0].width.trim();
  const canRead = floors[0].file !== null && !gap && widthChecks.every((w) => w.ok) && !busy;

  const update = (i: number, patch: Partial<FloorInput>) => {
    setReply(null);
    setReviewed(false);
    setFloors((fs) => fs.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  };

  const choose = (i: number, f: File | undefined) => {
    if (!f) return update(i, { file: null, error: null });
    if (f.size > AI_PLAN_LIMITS.maxBytes) {
      return update(i, { file: null, error: `That image is ${(f.size / 1024 / 1024).toFixed(1)} MB; the limit is ${AI_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.` });
    }
    update(i, { file: f, error: null });
  };

  const read = async () => {
    if (!canRead) return;
    const previousReview=reply?.reviewStore??initialDraft?.review??existingReview;
    const previousHouse=reply?.house??initialDraft?.house??currentHouse;
    setBusy(true);
    setReply(null);
    setReviewed(false);
    setApplyError(null);
    const plans = chosen.map((f, i) => ({ file: f.file!, width: (widthChecks[i].ok && widthChecks[i].value) || "" }));
    setSent(chosen);
    const result = await readPlansWithAi(plans);
    if (result.reviewStore) {
      const incoming=result.reviewStore;
      try { await Promise.all(incoming.sheets.flatMap(s=>[reviewImage(s),reviewImage(s,true)])); }
      catch { result.warnings=[...(result.warnings??[]),'Drawing storage failed. Keep the original files and export this draft before closing.']; }
      const prepared=prepareCorrectionImport(incoming,result.house,previousReview,previousHouse);
      result.reviewStore=prepared.store;result.house=prepared.house;result.ok=!!prepared.house;
      if(prepared.keptCorrections){const frame=prepared.store.sheets[0].reconstruction;result.scale=frame?{metresPerPixel:frame.metresPerPixel,basis:frame.scaleBasis}:result.scale;result.warnings=[...(result.warnings??[]),'Saved corrections and scale were kept. To change scale, confirm it in the drawing editor.'];}
    }
    setReply(result);
    publishDraft(result);
    setBusy(false);
  };

  const apply = () => {
    if (!reply?.house) return;
    let corrected=reply.house,store=reply.reviewStore;
    if(store?.correction){
      const preview=previewCorrections(store,corrected);
      if(!preview.house){setApplyError(preview.issues.filter(i=>i.severity==='error').map(i=>i.message).join('; '));return;}
      corrected=preview.house;store=appliedCorrections(preview);
    }
    const names = sent.length?sent.map((f) => f.file?.name ?? null):initialDraft?.files??reply.reviewStore?.sheets.map(s=>s.sourceDocument)??[];
    const house: HouseModel = { ...corrected, name: names[0] ? `AI draft — ${names[0]}${names.length > 1 ? ` (+${names.length - 1} floor${names.length > 2 ? "s" : ""})` : ""}` : corrected.name };
    const err = onApply(house, names, store);
    if (err) setApplyError(err);
    else onClose();
  };

  const review = reply?.house ? floorsReview(reply.house, reply.reviewStore?.sheets.length??sent.length) : null;
  const overlays = reply?.floors?.length ? reply.floors.filter((f) => f.overlay) : reply?.overlay ? [{ name: floorName(0), overlay: reply.overlay }] : [];

  return (
    <>
    <div className={styles.backdrop} role="dialog" aria-modal="true" aria-labelledby="aip-title" data-testid="aiplan-import" hidden={research} style={research?{display:'none'}:undefined}>
      <div className={styles.dialog}>
        <header className={styles.head}>
          <h2 id="aip-title">Import plans with AI (photo, scan or screenshot)</h2>
          <button type="button" onClick={onClose} aria-label="Close" data-testid="aiplan-close">
            ✕
          </button>
        </header>

        <p className={styles.intro}>
          The AI finds the walls, doors, windows and rooms in a picture of a floor plan and proposes an editable 3D house. For a house with an upper
          floor, add each floor&apos;s plan: they become one house. Give each plan&apos;s overall width (outside wall to outside wall) so the size is
          right; an upper floor&apos;s can be left out when its picture has exactly the same page size as the ground floor&apos;s. Nothing changes until
          you review the result and apply it. The AI is new: check doors and windows especially. It does not recognise stairs yet, so expect to be
          asked to review the stair connection.
        </p>
        <p className={styles.muted}>Plan images are processed by the app&apos;s server. When signed in, source drawings save privately with your project. Uploads and review corrections are not automatically used to train the model.</p>

        {floors.map((f, i) => (
          <div key={i} className={styles.floorRow} data-testid={`aiplan-floor-${i}`}>
            <b>
              {floorName(i)}
              {i > 0 && <span className={styles.muted}> (optional)</span>}
            </b>
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => choose(i, e.target.files?.[0])}
              aria-label={`${floorName(i)} plan image`}
              data-testid={i === 0 ? "aiplan-file" : `aiplan-file-${i}`}
            />
            <span className={styles.muted}>Overall width</span>
            <input
              value={f.width}
              onChange={(e) => update(i, { width: e.target.value })}
              placeholder={i === 0 ? "e.g. 40ft or 12.2m" : "e.g. 40ft (or blank: same page as ground floor)"}
              aria-label={`${floorName(i)} overall width`}
              data-testid={i === 0 ? "aiplan-width" : `aiplan-width-${i}`}
            />
            {!widthChecks[i].ok && (
              <p className={styles.error} role="alert" style={{ gridColumn: "1 / -1" }}>
                {floorName(i)}: {widthChecks[i].ok ? "" : widthChecks[i].error}
              </p>
            )}
            {f.error && (
              <p className={styles.error} role="alert" style={{ gridColumn: "1 / -1" }}>
                {floorName(i)}: {f.error}
              </p>
            )}
          </div>
        ))}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {floors.length < AI_PLAN_LIMITS.maxFloors && (
            <button type="button" className={styles.link} onClick={() => setFloors((fs) => [...fs, empty()])} data-testid="aiplan-add-floor">
              + Add {floorName(floors.length).toLowerCase()} plan
            </button>
          )}
          {floors.length > 1 && (
            <button
              type="button"
              className={styles.link}
              onClick={() => {
                setReply(null);
                setFloors((fs) => fs.slice(0, -1));
              }}
            >
              Remove {floorName(floors.length - 1).toLowerCase()}
            </button>
          )}
        </div>
        {gap && (
          <p className={styles.error} role="alert">
            Add the floors in order: a plan for every floor below the highest one.
          </p>
        )}
        {groundWidthMissing && <p className={styles.muted}>Without the ground floor&apos;s width the real size is unknown and no house can be built.</p>}
        {process.env.NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON==='1'&&<button type="button" disabled={busy||chosen.length!==1||!floors[0].file} onClick={()=>setResearch(true)} data-testid="research-compare">Experimental comparison (read-only research preview)</button>}
        <div>
          <button type="button" className={styles.primary} disabled={!canRead} onClick={() => void read()} data-testid="aiplan-read">
            {busy ? `Reading ${chosen.length > 1 ? `${chosen.length} plans` : "the plan"}… (can take a minute per plan)` : chosen.length > 1 ? `Read ${chosen.length} plans` : "Read plan"}
          </button>
        </div>

        {reply && (
          <div className={styles.summary} data-testid="aiplan-result">
            <p>
              <span className={reply.ok ? styles.ok : styles.bad} data-testid="aiplan-status">
                {reply.ok ? "DRAFT READY FOR REVIEW" : "NO HOUSE YET"}
              </span>{" "}
              {sent.map((f) => f.file?.name).join(" + ")}
            </p>
            {review && (
              <ul data-testid="aiplan-counts" style={{ margin: 0, paddingLeft: 18 }}>
                {review.floors.map((f) => (
                  <li key={f.name}>
                    <b>{f.name}</b>
                    {f.summary
                      ? `${f.elevation ? ` (floor at ${f.elevation} m)` : ""}: ${f.summary.walls} walls (${f.summary.exterior} exterior) · ${f.summary.doors} doors · ${f.summary.windows} windows · ${f.summary.rooms} rooms${f.elevation ? "" : ` · about ${f.summary.widthM} m × ${f.summary.depthM} m`}`
                      : ": not placed"}
                  </li>
                ))}
                {sent.length > 1 && <li>{review.stairs ? `Stairs: ${review.stairs} joining the floors, from the drawings` : "Stairs: none confirmed"}</li>}
              </ul>
            )}
            {review && review.review.length > 0 && (
              <div className={styles.review} role="status" data-testid="aiplan-review">
                {review.review.map((r) => (
                  <p key={r}>⚠ {r}</p>
                ))}
              </div>
            )}
            {reply.scale?.basis && <p className={styles.muted}>Scale: {reply.scale.basis}</p>}
            {reply.reviewStore && <AiDetectionReview store={reply.reviewStore} house={reply.house??undefined} onApplyCorrection={(house,s)=>{const next={...reply,ok:true,house,reviewStore:s,problems:[]};setReply(next);publishDraft(next);return null;}} onChange={s=>{const next={...reply,reviewStore:s};setReply(next);publishDraft(next);}}/>}
            {(reply.problems?.length ?? 0) > 0 && (
              <div className={styles.error} role="alert" data-testid="aiplan-problems">
                {reply.problems!.map((p) => (
                  <p key={p}>{p}</p>
                ))}
              </div>
            )}
            {overlays.map((o) => (
              <figure key={o.name} style={{ margin: 0 }}>
                {/* eslint-disable-next-line @next/next/no-img-element -- a generated data: URL, not a page asset */}
                <img src={o.overlay!} alt={`${o.name}: the plan, what the AI saw, and what it found`} style={{ maxWidth: "100%", height: "auto", border: "1px solid var(--border)" }} />
                <figcaption className={styles.muted}>
                  {overlays.length > 1 && <b>{o.name}. </b>}Left: your plan · middle: what the AI saw after cleaning · right: walls (red), doors (green), windows
                  (blue), rooms (yellow).
                </figcaption>
              </figure>
            ))}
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
              walls, doors, windows and rooms with the drawing{review?.review.length ? ", and noted the items marked Review required" : ""}.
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
    {research&&floors[0].file&&<ResearchComparison file={floors[0].file} onClose={()=>setResearch(false)}/>}
    </>
  );
}
