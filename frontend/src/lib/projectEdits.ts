/**
 * Project edits the UI makes, as pure functions (so they can be tested
 * without React): put the house on a parcel, move/rotate it. Each returns
 * the new project or a readable reason it was refused. The workspace still
 * runs every edit through `validateProjectModel` before applying it.
 */
import { exteriorBounds } from "./geometry";
import type { Parcel } from "./gis/parcel";
import { DEMO_001 } from "./parcels";
import { type HouseModel, validateHouseModel } from "./houseModel";
import { type HousePlacement, placementIssue } from "./placement";
import { type ProjectModel, type SiteModel, defaultSite, validateProjectModel } from "./projectModel";
import { findPlacement, siteFromGeoParcel, siteFromParcel } from "./siteSetup";

export type EditResult = { ok: true; project: ProjectModel; warnings: string[] } | { ok: false; error: string };

/** Outer size of the house's exterior walls (wall faces, not centre-lines), for messages. */
export function houseSize(house: ProjectModel["house"]): string {
  const b = exteriorBounds(house);
  return `${(b.maxX - b.minX).toFixed(1)} × ${(b.maxZ - b.minZ).toFixed(1)} m`;
}

/**
 * The site a project gets "without a map location": the template's site for
 * the template house, otherwise a default lot sized around the project's own
 * house (e.g. an imported one) — so walkways and lot always match the house.
 */
export function localSiteFor(project: ProjectModel, templateSite: SiteModel, templateHouseId: string): SiteModel {
  return project.house.id === templateHouseId ? structuredClone(templateSite) : defaultSite(project.house);
}

/**
 * Put the project's house on a parcel (DEMO-001 keeps its Milestone 5
 * site-frame definition). `choice.frontEdge` says which boundary edge faces
 * the street when the user chose it (e.g. a lot drawn on the map).
 */
export function projectOnParcel(
  project: ProjectModel,
  parcel: Parcel,
  templateSite: SiteModel,
  choice: { frontEdge?: number; confirmed?: boolean } = {},
): EditResult {
  // The yard's ground treatment and apron are the user's choices: keep them on the new lot.
  const base: SiteModel = { ...templateSite, ground: project.site.ground ?? templateSite.ground, apron: project.site.apron ?? templateSite.apron };
  if (parcel.status === "demo" && parcel.id === DEMO_001.id) {
    return { ok: true, project: { ...project, site: siteFromParcel(DEMO_001, project.house, base) }, warnings: [] };
  }
  const r = siteFromGeoParcel(parcel, project.house, base, choice);
  if (!r.houseFits) {
    const what = parcel.status === "drawn" ? "the lot you drew" : `${parcel.id}'s boundary`;
    return { ok: false, error: `The house (${houseSize(project.house)}) doesn't fit inside ${what}. Make the lot bigger or check the street side.` };
  }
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

/**
 * Replace the project's house with an imported (reviewed) one. Nothing else
 * about the project changes except what depends on the house:
 *  - on a parcel: the house is placed where it fits (refused if it fits nowhere);
 *  - on the local site: the lot is re-sized around the new house (as for a new project);
 *  - front walkways are re-derived from the new house's front doors.
 * The result is fully validated; on any problem the project is returned
 * unchanged (ok: false), so a bad import can never reach the saved project.
 */
export function projectWithImportedHouse(project: ProjectModel, house: HouseModel): EditResult {
  const houseErrors = validateHouseModel(house);
  if (houseErrors.length) return { ok: false, error: `The imported house is not valid: ${houseErrors[0]}` };
  const fresh = defaultSite(house);
  const site = project.site;
  let next: SiteModel;
  if (site.parcel) {
    const placement = findPlacement(house, site.lot);
    if (!placement) {
      return { ok: false, error: `The imported house (${houseSize(house)}) doesn't fit inside ${site.parcel.id}'s boundary. Check the scale, or use the local site.` };
    }
    next = { ...site, walkways: fresh.walkways, housePlacement: placement };
  } else {
    next = { ...site, lot: fresh.lot, walkways: fresh.walkways };
    delete next.housePlacement;
  }
  const candidate: ProjectModel = { ...project, house, site: next };
  const errors = validateProjectModel(candidate);
  if (errors.length) return { ok: false, error: `The imported house can't be used in this project: ${errors[0]}` };
  return { ok: true, project: candidate, warnings: [] };
}
