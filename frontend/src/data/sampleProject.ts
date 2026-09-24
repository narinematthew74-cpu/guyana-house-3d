import type { HouseModel } from "@/lib/houseModel";
import type { ProjectModel, SiteModel } from "@/lib/projectModel";
import sampleHouse from "./sample-house.json";
import sampleProjectFile from "./sample-project.json";

/**
 * The sample project: the site/project file references its house by id, and
 * the house stays in its own HouseModel file (unchanged format).
 */
export const sampleProject: ProjectModel = {
  schemaVersion: 1,
  id: sampleProjectFile.id,
  name: sampleProjectFile.name,
  site: sampleProjectFile.site as unknown as SiteModel,
  house: sampleHouse as unknown as HouseModel,
};
