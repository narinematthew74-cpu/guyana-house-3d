"use client";

import styles from "./Shell.module.css";

const STEPS: { title: string; text: string; ready: boolean }[] = [
  { title: "Upload a drawing package", text: "Floor plans for each level, elevations, sections, roof, site, fence and drainage plans.", ready: false },
  { title: "Read the drawings", text: "Recognise walls, openings, rooms, levels, stairs and the site from PDF or image plans.", ready: false },
  { title: "Review what was found", text: "You check and correct the result before anything is built.", ready: false },
  { title: "Build the 3D house and yard", text: "The reviewed result becomes the project's HouseModel and SiteModel.", ready: true },
  { title: "Edit anything", text: "Point at an object in 3D and edit it.", ready: true },
];

/** The future AI Plan Assistant — an honest placeholder. Nothing here pretends to work. */
export function AssistantPage({ onImport }: { onImport: () => void }) {
  return (
    <div className={styles.page} data-testid="page-assistant">
      <h1 className={styles.pageTitle}>AI Plan Assistant</h1>
      <p className={styles.lead}>
        AI analysis will be available here. It isn&apos;t built yet: no drawing is sent anywhere and nothing is recognised automatically.
      </p>
      <h2 className={styles.sectionTitle}>How it will work</h2>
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
        <h3>SVG floor-plan import</h3>
        <p className={styles.muted}>
          A deterministic importer reads SVG plans whose layers name the walls, doors and windows. You review the result before it replaces the house.
        </p>
        <div className={styles.actions}>
          <button type="button" className={styles.primary} onClick={onImport}>
            Start a project from an SVG plan
          </button>
        </div>
      </div>
    </div>
  );
}
