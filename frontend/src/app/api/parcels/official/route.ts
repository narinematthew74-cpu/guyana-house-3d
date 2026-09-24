/**
 * GET /api/parcels/official — the connection point for an authoritative
 * Guyanese parcel source (e.g. a future GL&SC / CH&PA service).
 *
 * No such source is publicly available today (docs/GIS_DATA_SOURCES.md), so
 * by default this reports "not connected". An operator who has a written
 * data agreement can set, server-side only:
 *   OFFICIAL_PARCELS_URL       GeoJSON endpoint; "{bbox}" is replaced by
 *                              west,south,east,north (WGS84)
 *   OFFICIAL_PARCELS_API_KEY   sent as a Bearer token (never to the browser)
 *   OFFICIAL_PARCELS_DATASET   dataset name for provenance
 *   OFFICIAL_PARCELS_LICENCE   licence text for provenance
 *   OFFICIAL_PARCELS_AUTHORITY the publishing authority (required to mark data official)
 * Responses are validated and normalised; invalid features are dropped and counted.
 */
import { parcelsFromGeoJSON } from "@/lib/gis/providers";

function config() {
  const url = process.env.OFFICIAL_PARCELS_URL?.trim();
  const authority = process.env.OFFICIAL_PARCELS_AUTHORITY?.trim();
  return url && authority ? { url, authority, key: process.env.OFFICIAL_PARCELS_API_KEY?.trim(), dataset: process.env.OFFICIAL_PARCELS_DATASET?.trim() || authority, licence: process.env.OFFICIAL_PARCELS_LICENCE?.trim() || null } : null;
}

const NOT_CONNECTED =
  "No official Guyana parcel source is connected. GL&SC and CH&PA do not publish parcel data publicly; connecting one needs a data agreement (see docs/GIS_DATA_SOURCES.md).";

export async function GET(request: Request) {
  const cfg = config();
  const q = new URL(request.url).searchParams;
  if (!cfg) return Response.json({ available: false, reason: NOT_CONNECTED, parcels: [] });
  if (q.has("status")) return Response.json({ available: true, dataset: cfg.dataset });

  const bbox = (q.get("bbox") ?? "").split(",").map(Number);
  if (bbox.length !== 4 || !bbox.every(Number.isFinite) || bbox[2] - bbox[0] > 0.05 || bbox[3] - bbox[1] > 0.05) {
    return Response.json({ error: "bbox=west,south,east,north is required and must be small (≤ ~5 km)." }, { status: 400 });
  }
  try {
    const res = await fetch(cfg.url.replace("{bbox}", bbox.join(",")), {
      headers: cfg.key ? { Authorization: `Bearer ${cfg.key}` } : {},
      signal: AbortSignal.timeout(20000),
    });
    if (!res.ok) throw new Error(`the parcel service answered ${res.status}`);
    const { parcels, rejected } = parcelsFromGeoJSON(await res.json(), {
      status: "official",
      idPrefix: "OFF-",
      provider: "official",
      dataset: cfg.dataset,
      licence: cfg.licence,
      attribution: cfg.authority,
      retrievedAt: new Date().toISOString(),
      authoritative: true,
    });
    return Response.json({ available: true, parcels, rejected: rejected.length });
  } catch (e) {
    return Response.json({ available: true, parcels: [], error: e instanceof Error ? e.message : "request failed" }, { status: 502 });
  }
}
