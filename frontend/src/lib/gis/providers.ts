/**
 * Parcel providers: where parcel boundaries come from. The UI talks only to
 * this interface; each provider normalises its source into `Parcel`.
 *
 * Priority (highest first), per the product rules:
 *   official  — authoritative government data (not connected: none is
 *               publicly available — see docs/GIS_DATA_SOURCES.md)
 *   user      — a GeoJSON file the user imported (unverified)
 *   test      — made-up TEST parcels shipped with the app
 *   demo      — DEMO-001
 */
import { siteToGeo } from "../geo";
import { DEMO_001, type ParcelInfo, type ParcelRecord } from "../parcels";
import { type GeoFeature, GeoJSONError, parseGeoJSON } from "./geojson";
import { type Parcel, type ParcelStatus, measureParcel, normalizeParcelFeature, parcelInBounds } from "./parcel";
import testParcelsFile from "../../data/test-parcels.geo.json";

export interface BBox {
  south: number;
  west: number;
  north: number;
  east: number;
}

export interface ProviderInfo {
  id: string;
  name: string;
  status: ParcelStatus;
  /** Whether this provider's data is authoritative (only an official source may be). */
  authoritative: boolean;
  description: string;
}

export interface ProviderAvailability {
  available: boolean;
  /** Shown to the user when unavailable. */
  reason?: string;
}

export interface ParcelProvider {
  readonly info: ProviderInfo;
  availability(): Promise<ProviderAvailability>;
  /** Parcels whose bounding box intersects `bbox` (providers filter server-side where they can). */
  listInBounds(bbox: BBox): Promise<Parcel[]>;
  get(id: string): Promise<Parcel | null>;
}

/** A provider over an in-memory list (test data, demo data, a user's file). */
export class StaticParcelProvider implements ParcelProvider {
  constructor(
    readonly info: ProviderInfo,
    private readonly parcels: Parcel[],
  ) {}

  availability(): Promise<ProviderAvailability> {
    return Promise.resolve({ available: true });
  }

  listInBounds(bbox: BBox): Promise<Parcel[]> {
    return Promise.resolve(this.parcels.filter((p) => parcelInBounds(p, bbox)));
  }

  get(id: string): Promise<Parcel | null> {
    return Promise.resolve(this.parcels.find((p) => p.id === id) ?? null);
  }

  all(): Parcel[] {
    return [...this.parcels];
  }
}

/**
 * Official parcels, through our server route (which holds any credentials).
 * The route reports "not configured" until an authoritative source is set up.
 */
export class OfficialParcelProvider implements ParcelProvider {
  readonly info: ProviderInfo = {
    id: "official",
    name: "Official parcels (government)",
    status: "official",
    authoritative: true,
    description: "Authoritative parcel data from a Guyanese government source, once one is connected.",
  };

  constructor(private readonly fetcher: typeof fetch = (...a) => fetch(...a)) {}

  async availability(): Promise<ProviderAvailability> {
    try {
      const res = await this.fetcher("/api/parcels/official?status=1");
      const body = (await res.json()) as { available?: boolean; reason?: string };
      return { available: Boolean(body.available), reason: body.reason };
    } catch {
      return { available: false, reason: "The app's server could not be reached." };
    }
  }

  async listInBounds(b: BBox): Promise<Parcel[]> {
    const res = await this.fetcher(`/api/parcels/official?bbox=${b.west},${b.south},${b.east},${b.north}`);
    if (!res.ok) return [];
    const body = (await res.json()) as { parcels?: Parcel[] };
    return (body.parcels ?? []).filter((p) => p.status === "official");
  }

  async get(id: string): Promise<Parcel | null> {
    const res = await this.fetcher(`/api/parcels/official?id=${encodeURIComponent(id)}`);
    if (!res.ok) return null;
    const body = (await res.json()) as { parcels?: Parcel[] };
    return body.parcels?.[0] ?? null;
  }
}

/** Parse a GeoJSON document into parcels for a provider; invalid features are reported, never kept. */
export function parcelsFromGeoJSON(
  raw: unknown,
  opts: { status: ParcelStatus; idPrefix: string; provider: string; dataset: string; licence: string | null; attribution: string | null; retrievedAt: string | null; version?: string | null; authoritative?: boolean },
): { parcels: Parcel[]; rejected: { index?: number; id?: string | number; issues: string[] }[] } {
  const parsed = parseGeoJSON(raw);
  const features = parsed.features;
  const rejected: { index?: number; id?: string | number; issues: string[] }[] = [...parsed.rejected];
  const parcels: Parcel[] = [];
  features.forEach((f: GeoFeature, i) => {
    try {
      parcels.push(
        normalizeParcelFeature(
          f,
          {
            status: opts.status,
            idPrefix: opts.idPrefix,
            provenance: {
              provider: opts.provider,
              dataset: opts.dataset,
              retrievedAt: opts.retrievedAt,
              version: opts.version ?? null,
              licence: opts.licence,
              attribution: opts.attribution,
              authoritative: Boolean(opts.authoritative),
            },
          },
          i,
        ),
      );
    } catch (e) {
      rejected.push({ id: f.id, issues: [e instanceof GeoJSONError ? e.message : String(e)] });
    }
  });
  return { parcels, rejected };
}

/** The bundled TEST parcels (made up for this project). */
export function testParcelProvider(): StaticParcelProvider {
  const { parcels } = parcelsFromGeoJSON(testParcelsFile, {
    status: "test",
    idPrefix: "",
    provider: "test-geojson",
    dataset: "guyana-house-3d TEST parcels (made up)",
    licence: "Project test data",
    attribution: null,
    retrievedAt: null,
    version: "1",
  });
  return new StaticParcelProvider(
    { id: "test-geojson", name: "Test parcels (made up)", status: "test", authoritative: false, description: "Made-up GeoJSON parcels for testing irregular and multi-part lots." },
    parcels,
  );
}

/** DEMO-001 as a Parcel (its geometry derived from its site-frame definition). */
export function demoParcel(record: ParcelRecord = DEMO_001): Parcel {
  const ring = record.boundary.map((p) => {
    const g = siteToGeo(p, record.location, record.orientation);
    return [g.lon, g.lat] as [number, number];
  });
  const geometry = { type: "Polygon" as const, coordinates: [[...ring, ring[0]]] };
  return {
    id: record.id,
    label: record.label,
    status: "demo",
    crs: "EPSG:4326",
    geometry,
    calculated: measureParcel(geometry),
    supplied: { frontageM: record.frontage, depthM: record.depth },
    provenance: {
      provider: "demo",
      dataset: "DEMO-001 development lot",
      sourceId: record.id,
      retrievedAt: null,
      version: "1",
      licence: "Project test data",
      attribution: null,
      authoritative: false,
    },
    metadata: {},
    notes: record.notes,
  };
}

export function demoParcelProvider(): StaticParcelProvider {
  return new StaticParcelProvider(
    { id: "demo", name: "Demo parcel", status: "demo", authoritative: false, description: "DEMO-001, the 50 × 100 ft development lot." },
    [demoParcel()],
  );
}

/** A user's imported GeoJSON file. Never official, whatever the file says. */
export function userFileProvider(text: string, fileName: string, now = new Date().toISOString()): { provider: StaticParcelProvider; rejected: { index?: number; id?: string | number; issues: string[] }[] } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new GeoJSONError("The file is not valid JSON.");
  }
  const { parcels, rejected } = parcelsFromGeoJSON(raw, {
    status: "user",
    idPrefix: "USER-",
    provider: "user-file",
    dataset: fileName.slice(0, 120),
    licence: null,
    attribution: null,
    retrievedAt: now,
  });
  if (!parcels.length) throw new GeoJSONError("The file has no valid parcel polygons.", rejected.flatMap((r) => r.issues).slice(0, 8));
  return {
    provider: new StaticParcelProvider(
      { id: "user-file", name: `Your file: ${fileName.slice(0, 60)}`, status: "user", authoritative: false, description: "A GeoJSON file you imported. Not verified." },
      parcels,
    ),
    rejected,
  };
}

/** Order providers by the fallback hierarchy: official → user → test → demo. */
export const STATUS_PRIORITY: Record<ParcelStatus, number> = { official: 0, user: 1, drawn: 1, test: 2, demo: 3 };

export function sortByPriority<T extends { info: ProviderInfo } | { status: ParcelStatus }>(items: T[]): T[] {
  const status = (t: T) => ("info" in t ? t.info.status : t.status);
  return [...items].sort((a, b) => STATUS_PRIORITY[status(a)] - STATUS_PRIORITY[status(b)]);
}

/** Rebuild a Parcel from what a SiteModel stores (for re-choosing the frontage). */
export function parcelFromSiteInfo(info: ParcelInfo): Parcel | null {
  if (!info.geometry || !info.provenance) return null;
  return {
    id: info.id,
    label: info.label,
    status: info.status,
    crs: "EPSG:4326",
    geometry: info.geometry,
    calculated: info.calculated ?? measureParcel(info.geometry),
    supplied: info.supplied ?? {},
    provenance: info.provenance,
    metadata: {},
    ...(info.notes ? { notes: info.notes } : {}),
  };
}
