"use client";

import { useState } from "react";
import type { ProjectModel, SiteModel } from "@/lib/projectModel";
import type { ParcelRecord } from "@/lib/parcels";
import { parcelBadge } from "@/lib/parcels";
import { siteFromParcel } from "@/lib/siteSetup";
import { HouseViewer } from "./HouseViewer";
import { MapView } from "./MapView";
import styles from "./ProjectWorkspace.module.css";

type View = "map" | "3d";

/**
 * Holds the project (the single source of truth for site + house) and
 * switches between the Guyana map and the 3D view. Both views stay mounted —
 * the hidden one is only made invisible (and the 3D render loop paused) —
 * so switching never loses camera, materials, yard choices or placement.
 */
export function ProjectWorkspace({ initialProject }: { initialProject: ProjectModel }) {
  const [project, setProject] = useState<ProjectModel>(initialProject);
  const [view, setView] = useState<View>("3d");

  const selectParcel = (parcel: ParcelRecord) => {
    setProject((p) => ({
      ...p,
      id: `${initialProject.id}-${parcel.id.toLowerCase()}`,
      name: `${initialProject.name} on ${parcel.id}`,
      site: siteFromParcel(parcel, p.house, initialProject.site),
    }));
    setView("3d");
  };
  const selectLocalSite = () => setProject((p) => ({ ...p, id: initialProject.id, name: initialProject.name, site: initialProject.site }));
  const setSite = (site: SiteModel) => setProject((p) => ({ ...p, site }));

  const parcel = project.site.parcel;
  return (
    <div className={styles.workspace}>
      <header className={styles.bar}>
        <div className={styles.tabs} role="tablist" aria-label="View">
          {(["map", "3d"] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              aria-controls={`view-${v}`}
              data-testid={`tab-${v}`}
              className={view === v ? styles.active : undefined}
              onClick={() => setView(v)}
            >
              {v === "map" ? "Map" : "3D view"}
            </button>
          ))}
        </div>
        <p className={styles.site} data-testid="workspace-site">
          {parcel ? (
            <>
              <span className={parcel.status === "official" ? styles.badgeOfficial : styles.badgeDemo}>{parcelBadge(parcel.status)}</span>{" "}
              {parcel.id}
            </>
          ) : (
            "Local sample lot · no map location"
          )}
        </p>
      </header>
      <div className={styles.views}>
        <div id="view-map" role="tabpanel" className={view === "map" ? styles.view : styles.hidden} aria-hidden={view !== "map"}>
          <MapView
            project={project}
            active={view === "map"}
            onUseParcel={selectParcel}
            onUseLocalSite={selectLocalSite}
            canUseLocalSite={project.site !== initialProject.site}
            onOpen3D={() => setView("3d")}
          />
        </div>
        <div id="view-3d" role="tabpanel" className={view === "3d" ? styles.view : styles.hidden} aria-hidden={view !== "3d"}>
          <HouseViewer project={project} onSiteChange={setSite} active={view === "3d"} />
        </div>
      </div>
    </div>
  );
}
