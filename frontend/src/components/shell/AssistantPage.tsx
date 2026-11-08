"use client";

import styles from "./Shell.module.css";

const STEPS: { title: string; text: string; ready: boolean }[] = [
  { title: "Upload floor plans", text: "PNG, JPEG or WebP drawings for up to three floors. Enter the overall width to establish scale.", ready: true },
  { title: "Read walls and openings", text: "The model proposes walls, doors, windows and rooms. Check uncertain or missed details in the source drawing.", ready: true },
  { title: "Review the detections", text: "Inspect predictions, correct annotations and add missed objects. Annotation feedback is saved separately from the house.", ready: true },
  { title: "Preview the house", text: "Review the proposed 3D house before applying it. Check floor alignment and stair connections.", ready: true },
  { title: "Edit and customise", text: "Edit supported objects and materials in the 3D editor, then add the lot and yard.", ready: true },
];

/** The available image-import workflow and its current limits. */
export function AssistantPage({ onImport }: { onImport: () => void }) {
  return (
    <div className={styles.page} data-testid="page-assistant">
      <h1 className={styles.pageTitle}>AI Plan Assistant</h1>
      <p className={styles.lead}>
        Turn floor-plan drawings into a house you can explore in 3D. The AI proposes a starting layout; review dimensions and details before using it.
      </p>
      <h2 className={styles.sectionTitle}>How it works</h2>
      <ol className={styles.pipeline}>
        {STEPS.map((s, i) => (
          <li key={s.title}>
            <span className={`${styles.tag} ${s.ready ? "" : styles.tagLater}`}>{s.ready ? "Ready" : "Later"}</span>
            <span>
              <b>
                {i + 1}. {s.title}
              </b>
              <br />
              <span className={styles.muted}>{s.text}</span>
            </span>
          </li>
        ))}
      </ol>
      <h2 className={styles.sectionTitle}>Available today</h2>
      <div className={styles.card}>
        <h3>Import your floor plans</h3>
        <p className={styles.muted}>
          Use AI for plan images, or import SVG drawings whose layers name walls, doors and windows. PDFs can be exported as images. Roof, elevation and site sheets are not interpreted yet.
        </p>
        <div className={styles.actions}>
          <button type="button" className={styles.primary} onClick={onImport}>
            Start a project from floor plans
          </button>
        </div>
      </div>
    </div>
  );
}
