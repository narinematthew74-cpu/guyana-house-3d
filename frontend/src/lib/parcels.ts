/**
 * Parcels: where a site's lot boundary comes from.
 *
 * Today there is exactly one source — a single development test parcel,
 * DEMO-001. It is NOT a surveyed lot and NOT government allocated; its
 * coordinates are arbitrary test values. No official Guyana parcel dataset
 * is wired in (see docs/MAP_DATA.md for why), and nothing in this module may
 * present a parcel as official unless it came from an authoritative source.
 *
 * A future provider (e.g. an agreed GL&SC / CH&PA data feed) implements the
 * same `ParcelProvider` interface and returns parcels with
 * `status: "official"` plus full source metadata.
 */
import type { Vec2 } from "./houseModel";
import { type LatLon, type SiteLocation, type SiteOrientation, siteToGeo } from "./geo";

export type ParcelStatus = "demo" | "official";

export interface ParcelSource {
  /** Who published the boundary, e.g. "Development test data". */
  name: string;
  url?: string;
  licence?: string;
  /** ISO date the data was retrieved (required for official parcels). */
  retrievedAt?: string;
}

/** A parcel as stored on a SiteModel (`site.parcel`). */
export interface ParcelInfo {
  id: string;
  status: ParcelStatus;
  label: string;
  source: ParcelSource;
  /** Frontage (street side) and depth in metres, when the lot is rectangular. */
  frontage?: number;
  depth?: number;
  notes?: string;
}

/** A parcel as delivered by a provider: info + where it is + its boundary. */
export interface ParcelRecord extends ParcelInfo {
  location: SiteLocation;
  orientation: SiteOrientation;
  /** Boundary in the parcel's site frame (metres, street frontage along −z). */
  boundary: Vec2[];
}

export interface ParcelProvider {
  id: string;
  /** Shown in the UI next to every parcel from this provider. */
  name: string;
  /** Demo providers must never produce official parcels. */
  demo: boolean;
  list(): Promise<ParcelRecord[]>;
  get(id: string): Promise<ParcelRecord | null>;
}

const FT = 0.3048;

/**
 * DEMO-001: a 50 × 100 ft rectangle (the common house-lot size) at arbitrary
 * test coordinates in Georgetown. It may overlap real property on the map —
 * it is only a stand-in for exercising the map → 3D pipeline.
 */
export const DEMO_001: ParcelRecord = {
  id: "DEMO-001",
  status: "demo",
  label: "DEMO-001 · 50 × 100 ft test lot",
  source: { name: "Development test data (not a survey, not government data)" },
  frontage: 50 * FT,
  depth: 100 * FT,
  notes: "Arbitrary coordinates for development. Not a real, surveyed or allocated parcel.",
  location: {
    crs: "EPSG:4326",
    // Front-right corner of the lot (seen from the street), central Georgetown.
    origin: { lat: 6.8045, lon: -58.1553 },
    elevation: null,
  },
  // The street frontage faces north-north-east (arbitrary, for testing orientation).
  orientation: { frontBearing: 20, source: "demo" },
  boundary: [
    [0, 0],
    [50 * FT, 0],
    [50 * FT, 100 * FT],
    [0, 100 * FT],
  ],
};

export class DemoParcelProvider implements ParcelProvider {
  readonly id = "demo";
  readonly name = "Demo parcels (development only)";
  readonly demo = true;
  private parcels = [DEMO_001];

  list(): Promise<ParcelRecord[]> {
    return Promise.resolve(this.parcels);
  }

  get(id: string): Promise<ParcelRecord | null> {
    return Promise.resolve(this.parcels.find((p) => p.id === id) ?? null);
  }
}

/** The parcel's boundary as WGS84 points (for drawing on the map). */
export function parcelBoundaryGeo(p: Pick<ParcelRecord, "boundary" | "location" | "orientation">): LatLon[] {
  return p.boundary.map((q) => siteToGeo(q, p.location, p.orientation));
}

/** The display badge for a parcel status. Only "official" parcels may say so. */
export function parcelBadge(status: ParcelStatus | undefined): string {
  return status === "official" ? "OFFICIAL PARCEL" : "DEMO LOCATION";
}

export function validateParcelInfo(p: ParcelInfo): string[] {
  const errors: string[] = [];
  if (!p.id) errors.push("parcel.id is required");
  if (p.status !== "demo" && p.status !== "official") errors.push(`parcel.status must be "demo" or "official"`);
  if (!p.source?.name) errors.push("parcel.source.name is required");
  if (p.status === "official" && (!p.source?.url || !p.source?.retrievedAt)) {
    errors.push("an official parcel needs source.url and source.retrievedAt from the authoritative dataset");
  }
  return errors;
}
