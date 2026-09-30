"use client";

import { useEffect, useState } from "react";
import type { AppServices } from "./AppShell";
import styles from "./Shell.module.css";

/** Settings: where data lives, and what the app is. Accounts and cloud sync come later. */
export function SettingsPage({ services }: { services: AppServices }) {
  const [count, setCount] = useState<number | null>(null);
  useEffect(() => {
    let cancelled = false;
    void services.repo
      .list()
      .then((l) => {
        if (!cancelled) setCount(l.length);
      })
      .catch(() => {
        if (!cancelled) setCount(null);
      });
    return () => {
      cancelled = true;
    };
  }, [services]);
  return (
    <div className={styles.page} data-testid="page-settings">
      <h1 className={styles.pageTitle}>Settings</h1>
      <h2 className={styles.sectionTitle}>Your data</h2>
      <div className={styles.card}>
        <h3>Saved in this browser</h3>
        <p className={styles.muted}>
          {services.persistent
            ? `${count ?? "…"} project${count === 1 ? "" : "s"} saved in this browser's local storage. Nothing is uploaded. Export a project from My Projects to back it up.`
            : "This browser is blocking storage: projects last only until the tab is closed. Export them to keep a copy."}
        </p>
      </div>
      <h2 className={styles.sectionTitle}>Account & cloud</h2>
      <div className={styles.card}>
        <span className={`${styles.tag} ${styles.tagLater}`}>Coming later</span>
        <p className={styles.muted}>Accounts, cloud saving and sharing are not available yet.</p>
      </div>
      <h2 className={styles.sectionTitle}>About</h2>
      <div className={styles.card}>
        <p className={styles.muted}>
          GuyanaHouse 3D — design a Guyanese home in 3D. Map data © OpenStreetMap contributors. Lots you draw are not surveys; parcel data is not
          official unless marked so.
        </p>
      </div>
    </div>
  );
}
