/**
 * Creating projects. A new project starts from the app's template house and
 * a plain local site (no map location, no parcel) — nothing is presented as
 * a real or government parcel until the user picks one on the map.
 */
import type { ProjectModel } from "./projectModel";
import { DEFAULT_SELECTION } from "./materials";
import { DEFAULT_YARD_OPTIONS } from "./yardPresets";
import { newProjectId } from "./projectRepository";

export const DEFAULT_PROJECT_NAME = "Untitled project";

export function createNewProject(template: ProjectModel, name = DEFAULT_PROJECT_NAME, id = newProjectId()): ProjectModel {
  const site = structuredClone(template.site);
  // A new project is local: strip any geography/parcel the template might carry.
  delete site.location;
  delete site.orientation;
  delete site.parcel;
  delete site.surroundings;
  delete site.housePlacement;
  return {
    schemaVersion: 1,
    id,
    name: cleanProjectName(name),
    site,
    house: structuredClone(template.house),
    finishes: { materials: { ...DEFAULT_SELECTION } },
    yard: { ...DEFAULT_YARD_OPTIONS },
  };
}

/** Trim and bound a project name; empty names fall back to the default. */
export function cleanProjectName(name: string): string {
  const t = name.replace(/\s+/g, " ").trim().slice(0, 120);
  return t || DEFAULT_PROJECT_NAME;
}
