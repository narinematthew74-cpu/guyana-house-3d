/**
 * Putting a house on a parcel: builds the SiteModel for a parcel from the
 * project's existing site settings (ground, apron, house-attached paths),
 * without touching the HouseModel.
 */
import type { HouseModel } from "./houseModel";
import type { ParcelRecord } from "./parcels";
import { defaultPlacement } from "./placement";
import type { SiteModel } from "./projectModel";

export function siteFromParcel(parcel: ParcelRecord, house: HouseModel, base: SiteModel): SiteModel {
  const { location, orientation, boundary, ...info } = parcel;
  return {
    ground: base.ground,
    apron: base.apron,
    groundLevel: base.groundLevel,
    // Walkways are house-attached (plan frame), so they move with the house.
    walkways: base.walkways,
    lot: { polygon: boundary.map(([x, z]) => [x, z]) },
    pavements: [],
    fences: [],
    gates: [],
    drain: null,
    street: { width: 6 },
    location: { ...location, origin: { ...location.origin } },
    orientation: { ...orientation },
    terrain: { provider: "flat" },
    parcel: { ...info, source: { ...info.source } },
    housePlacement: defaultPlacement(house, boundary),
  };
}
