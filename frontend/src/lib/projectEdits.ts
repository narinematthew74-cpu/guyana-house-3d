/**
 * Project edits the UI makes, as pure functions (so they can be tested
 * without React): put the house on a parcel, move/rotate it. Each returns
 * the new project or a readable reason it was refused. The workspace still
 * runs every edit through `validateProjectModel` before applying it.
 */
import { exteriorBounds } from "./geometry";
import type { Parcel } from "./gis/parcel";
import { DEMO_001 } from "./parcels";
import { type HousePlacement, placementIssue } from "./placement";
import type { ProjectModel, SiteModel } from "./projectModel";
import { siteFromGeoParcel, siteFromParcel } from "./siteSetup";

export type EditResult = { ok: true; project: ProjectModel; warnings: string[] } | { ok: false; error: string };

/** Outer size of the house's exterior walls (wall faces, not centre-lines), for messages. */
export function houseSize(house: ProjectModel["house"]): string {
  const b = exteriorBounds(house);
  return `${(b.maxX - b.minX).toFixed(1)} × ${(b.maxZ - b.minZ).toFixed(1)} m`;
}

/** Put the project's house on a parcel (DEMO-001 keeps its Milestone 5 site-frame definition). */
export function projectOnParcel(project: ProjectModel, parcel: Parcel, templateSite: SiteModel): EditResult {
  if (parcel.status === "demo" && parcel.id === DEMO_001.id) {
    return { ok: true, project: { ...project, site: siteFromParcel(DEMO_001, project.house, templateSite) }, warnings: [] };
  }
  const r = siteFromGeoParcel(parcel, project.house, templateSite);
  if (!r.houseFits) return { ok: false, error: `The house (${houseSize(project.house)}) doesn't fit inside ${parcel.id}'s boundary.` };
  return { ok: true, project: { ...project, site: r.site }, warnings: r.warnings };
}

/** Move/rotate the house, refusing a placement that is not safely on the lot (canonical check). */
export function projectWithPlacement(project: ProjectModel, next: HousePlacement): EditResult {
  const issue = placementIssue(project.house, next, project.site.lot);
  if (issue === "overlaps-hole") return { ok: false, error: "Not moved: the house would overlap an excluded area (hole) in the lot." };
  if (issue === "on-boundary") return { ok: false, error: "Not moved: the house would touch the lot boundary." };
  if (issue) return { ok: false, error: "Not moved: the house would cross the lot boundary." };
  return { ok: true, project: { ...project, site: { ...project.site, housePlacement: next } }, warnings: [] };
}
