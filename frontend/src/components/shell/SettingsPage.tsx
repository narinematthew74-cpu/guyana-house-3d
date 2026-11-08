"use client";

import { useEffect, useState } from "react";
import type { AppServices } from "./AppShell";
import styles from "./Shell.module.css";
import { AccountPanel } from "./AccountPanel";
import { DesktopDataSettings } from '../DesktopDataSettings';

/** Local storage, account access and browser-backup recovery. */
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
        <h3>{services.desktop ? 'Saved on this computer' : services.account ? "Saved to your account" : "Saved in this browser"}</h3>
        {services.desktop ? <DesktopDataSettings /> : <p className={styles.muted}>
          {services.account ? `${count ?? "…"} projects saved to your account. Browser backups are available below.` : services.persistent
            ? `${count ?? "…"} project${count === 1 ? "" : "s"} saved in this browser's local storage. AI imports send drawings to the app's server for processing. Export a project from My Projects to back it up.`
            : "This browser is blocking storage: projects last only until the tab is closed. Export them to keep a copy."}
        </p>}
      </div>
      {!services.desktop && <><h2 className={styles.sectionTitle}>Account & cloud</h2><AccountPanel services={services} /></>}
      <h2 className={styles.sectionTitle}>About</h2>
      <div className={styles.card}>
        <p className={styles.muted}>
          GuyanaHouse 3D — design a Guyanese home in 3D. Map data © OpenStreetMap contributors. Lots you draw are not surveys; parcel data is not
          official unless marked so.
        </p>
        <p className={styles.muted}>The floor-plan model uses ResPlan derived vector data by Abouagour et al. (CC BY 4.0). Its public-data scores do not establish accuracy on Guyanese drawings.</p>
      </div>
    </div>
  );
}
