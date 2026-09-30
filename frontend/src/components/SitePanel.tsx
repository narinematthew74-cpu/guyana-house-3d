"use client";

import { useState } from "react";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import type { SiteModel } from "@/lib/projectModel";
import { sitePlacement } from "@/lib/projectModel";
import {
  type HousePlacement,
  IDENTITY_PLACEMENT,
  defaultPlacement,
  lotClearances,
  rotatePlacementAboutCenter,
  translatePlacement,
} from "@/lib/placement";
import { compassPoint } from "@/lib/geo";
import { parcelBadge } from "@/lib/parcels";
import type { TerrainData } from "@/lib/terrain";
import { suppliedLabel } from "@/lib/gis/parcel";
import { parcelFromSiteInfo } from "@/lib/gis/providers";
import { findPlacement, siteFromGeoParcel } from "@/lib/siteSetup";
import { loadDemTerrain } from "@/lib/gis/demLoader";
import { type Surroundings, fetchSurroundings, heightSummary, surroundingsOutOfDate } from "@/lib/surroundings";
import styles from "./HouseViewer.module.css";

const STEP = 0.5; // m per nudge
const TURN = 15; // degrees per small turn

/**
 * The "Site" section of the viewer panel: where the lot is, which way it
 * faces, what the terrain is (and isn't), and controls to move and turn the
 * house on the lot, with its measured distance to each lot line.
 */
export function SitePanel({
  site,
  house,
  lot,
  terrain,
  editable,
  onPlace,
  note,
  showSurvey,
  onShowSurvey,
  showSurroundings,
  onShowSurroundings,
  onSurroundings,
  onSiteChange,
}: {
  site: SiteModel;
  house: HouseModel;
  /** The resolved lot polygon (site frame). */
  lot: Vec2[];
  terrain: TerrainData;
  editable: boolean;
  onPlace: (p: HousePlacement) => void;
  note: string | null;
  showSurvey: boolean;
  onShowSurvey: (v: boolean) => void;
  showSurroundings: boolean;
  onShowSurroundings: (v: boolean) => void;
  onSurroundings: (s: Surroundings | null) => void;
  /** Replace the whole (base) site: frontage choice, terrain, floor height. */
  onSiteChange: (site: SiteModel) => void;
}) {
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const sur = site.surroundings ?? null;
  const located = site.location && site.orientation;
  const loadSurroundings = async () => {
    if (!site.location || !site.orientation || loading) return;
    setLoading(true);
    setLoadError(null);
    try {
      onSurroundings(await fetchSurroundings({ location: site.location, orientation: site.orientation, lot: site.lot.polygon }));
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : "Couldn't load surroundings.");
    } finally {
      setLoading(false);
    }
  };
  const heights = sur ? heightSummary(sur) : null;
  const placement = sitePlacement(site);
  const clearances = lotClearances(house, placement, lot);
  const official = site.parcel?.status === "official";
  // Where "Reset" puts the house. Computed only on click: the placement
  // search is not free and must not run on every render.
  const home = () =>
    site.parcel
      ? site.parcel.geometry
        ? (findPlacement(house, site.lot) ?? placement)
        : defaultPlacement(house, site.lot.polygon)
      : IDENTITY_PLACEMENT;
  // "Toward street" is −z; from the street looking in, +x is on the left.
  const moves: { label: string; title: string; dx: number; dz: number; id: string }[] = [
    { id: "street", label: "↑ Street", title: "Move toward the street", dx: 0, dz: -STEP },
    { id: "back", label: "↓ Back", title: "Move toward the back of the lot", dx: 0, dz: STEP },
    { id: "left", label: "← Left", title: "Move left (as seen from the street)", dx: STEP, dz: 0 },
    { id: "right", label: "Right →", title: "Move right (as seen from the street)", dx: -STEP, dz: 0 },
  ];

  return (
    <section aria-label="Site" data-testid="site-panel">
      <h2 className={styles.heading}>Site</h2>
      {site.parcel ? (
        <p className={styles.siteLine}>
          <span
            className={official ? styles.badgeOfficial : site.parcel.status === "demo" ? styles.badgeDemo : site.parcel.status === "drawn" ? `${styles.badgeOther} ${styles.badgeDrawn}` : styles.badgeOther}
            data-testid="parcel-badge"
          >
            {parcelBadge(site.parcel.status)}
          </span>{" "}
          <b>{site.parcel.id}</b>
        </p>
      ) : (
        <p className={styles.siteLine} data-testid="parcel-badge">
          Local site — not placed on the map
        </p>
      )}
      {site.parcel && !official && (
        <p className={styles.hint}>
          {site.parcel.status === "user"
            ? "From a file you imported — not verified, not an official boundary."
            : site.parcel.status === "drawn"
              ? "Drawn by you on the map — not surveyed, not an official boundary."
              : "Test data only: not a surveyed or government-allocated lot."}
        </p>
      )}
      {site.parcel?.geometry && <ParcelDetails site={site} house={house} editable={editable} onSiteChange={onSiteChange} />}
      <dl className={styles.facts}>
        <dt>Location</dt>
        <dd data-testid="site-location">
          {site.location
            ? `${site.location.origin.lat.toFixed(6)}, ${site.location.origin.lon.toFixed(6)}`
            : "None"}
        </dd>
        <dt>Front faces</dt>
        <dd data-testid="site-orientation">
          {site.orientation
            ? `${compassPoint(site.orientation.frontBearing)} (${site.orientation.frontBearing}°) · ${site.orientation.source}`
            : "N (assumed)"}
        </dd>
      </dl>
      <TerrainControls site={site} house={house} terrain={terrain} editable={editable} onSiteChange={onSiteChange} />

      {editable && (
        <>
          <h3 className={styles.subheading}>House position</h3>
          <div className={styles.moveGrid} role="group" aria-label="Move the house">
            {moves.map((m) => (
              <button
                key={m.id}
                type="button"
                title={m.title}
                data-testid={`house-move-${m.id}`}
                onClick={() => onPlace(translatePlacement(placement, m.dx, m.dz))}
              >
                {m.label}
              </button>
            ))}
            <button type="button" title={`Turn ${TURN}° anticlockwise`} data-testid="house-turn-left" onClick={() => onPlace(rotatePlacementAboutCenter(house, placement, -TURN))}>
              ⟲ {TURN}°
            </button>
            <button type="button" title={`Turn ${TURN}° clockwise`} data-testid="house-turn-right" onClick={() => onPlace(rotatePlacementAboutCenter(house, placement, TURN))}>
              ⟳ {TURN}°
            </button>
            <button type="button" title="Turn 90° clockwise" data-testid="house-turn-90" onClick={() => onPlace(rotatePlacementAboutCenter(house, placement, 90))}>
              ⟳ 90°
            </button>
            <button type="button" title="Put the house back where it started" data-testid="house-reset" onClick={() => onPlace(home())}>
              Reset
            </button>
          </div>
          <p className={styles.hint} data-testid="house-placement">
            Rotation {placement.rotation}° · offset {placement.position[0].toFixed(2)}, {placement.position[1].toFixed(2)} m
          </p>
          {note && (
            <p className={styles.warn} role="status" data-testid="placement-note">
              {note}
            </p>
          )}
        </>
      )}

      <h3 className={styles.subheading}>Distance to lot lines</h3>
      <ul className={styles.clearances} data-testid="clearances">
        {clearances.map((c) => (
          <li key={c.edge} className={c.distance < 0 ? styles.over : undefined}>
            <span>{c.label}</span>
            <span>{c.distance >= 0 ? `${c.distance.toFixed(2)} m` : "over the line"}</span>
          </li>
        ))}
      </ul>
      <p className={styles.hint}>Measured from the outside of the walls. No building regulations are checked.</p>
      <label className={styles.check}>
        <input type="checkbox" checked={showSurvey} onChange={(e) => onShowSurvey(e.target.checked)} data-testid="toggle-survey" />
        Show lot lines &amp; dimensions
      </label>

      <h3 className={styles.subheading}>Surroundings</h3>
      {!located ? (
        <p className={styles.hint} data-testid="surroundings-status">
          Pick a location on the map to load neighbouring buildings and roads.
        </p>
      ) : sur ? (
        <>
          <p className={styles.hint} data-testid="surroundings-status">
            {sur.buildings.length} buildings and {sur.roads.length} roads within {sur.radius} m, from OpenStreetMap (
            {sur.retrievedAt.slice(0, 10)}). Heights: {heights!["height-tag"] + heights!["levels-tag"]} from OSM tags,{" "}
            {heights!.estimate} estimated at 6 m. Road widths are typical values.
            {sur.hiddenInLot > 0 && ` ${sur.hiddenInLot} mapped building(s) inside the lot are hidden.`}
          </p>
          {surroundingsOutOfDate(sur, site.location, site.orientation) && (
            <p className={styles.warn}>These surroundings were loaded for a different location — reload them.</p>
          )}
          <label className={styles.check}>
            <input type="checkbox" checked={showSurroundings} onChange={(e) => onShowSurroundings(e.target.checked)} data-testid="toggle-surroundings" />
            Show surroundings
          </label>
          <div className={styles.moveGrid} style={{ gridTemplateColumns: "1fr 1fr", marginTop: 6 }}>
            <button type="button" onClick={loadSurroundings} disabled={loading || !editable} data-testid="surroundings-reload">
              {loading ? "Loading…" : "Reload"}
            </button>
            <button type="button" onClick={() => onSurroundings(null)} disabled={!editable} data-testid="surroundings-remove">
              Remove
            </button>
          </div>
        </>
      ) : (
        <>
          <p className={styles.hint} data-testid="surroundings-status">
            Show nearby buildings and roads from OpenStreetMap as simple blocks (heights are approximate).
          </p>
          <div className={styles.moveGrid} style={{ gridTemplateColumns: "1fr" }}>
            <button type="button" onClick={loadSurroundings} disabled={loading || !editable} data-testid="surroundings-load">
              {loading ? "Loading…" : "Load surroundings"}
            </button>
          </div>
        </>
      )}
      {loadError && (
        <p className={styles.warn} role="status" data-testid="surroundings-error">
          {loadError}
        </p>
      )}
    </section>
  );
}

/** Provenance, calculated vs supplied measurements, and the street-frontage choice for a GIS parcel. */
function ParcelDetails({ site, house, editable, onSiteChange }: { site: SiteModel; house: HouseModel; editable: boolean; onSiteChange: (s: SiteModel) => void }) {
  const [note, setNote] = useState<string | null>(null);
  const info = site.parcel!;
  const prov = info.provenance;
  const calc = info.calculated;
  const sup = info.supplied ?? {};
  const edgeCount = site.lot.polygon.length;
  const setFront = (step: number) => {
    const parcel = parcelFromSiteInfo(info);
    if (!parcel) return;
    const next = ((info.frontEdge ?? 0) + step + edgeCount) % edgeCount;
    const r = siteFromGeoParcel(parcel, house, site, { frontEdge: next, confirmed: true });
    if (!r.houseFits) {
      setNote("The house doesn't fit with that frontage — kept the current one.");
      return;
    }
    setNote(null);
    onSiteChange(r.site);
  };
  return (
    <div className={styles.parcelBox} data-testid="parcel-details">
      <dl className={styles.facts}>
        <dt>Source</dt>
        <dd data-testid="parcel-source">
          {prov?.dataset ?? info.source.name}
          {prov?.authoritative ? " (authoritative)" : " (not authoritative)"}
        </dd>
        {prov?.sourceId && (
          <>
            <dt>Source ID</dt>
            <dd>{prov.sourceId}</dd>
          </>
        )}
        {prov?.retrievedAt && (
          <>
            <dt>{info.status === "drawn" ? "Drawn" : "Loaded"}</dt>
            <dd>{prov.retrievedAt.slice(0, 10)}</dd>
          </>
        )}
        {info.status !== "drawn" && (
          <>
            <dt>Licence</dt>
            <dd>{prov?.licence ?? "Not stated"}</dd>
          </>
        )}
        {calc && (
          <>
            <dt>Area</dt>
            <dd data-testid="parcel-area">
              {calc.areaM2.toFixed(1)} m² <i>(calculated)</i>
            </dd>
            <dt>Approx. size</dt>
            <dd>
              {calc.approxWidthM.toFixed(1)} × {calc.approxDepthM.toFixed(1)} m <i>(calculated — not legal dimensions)</i>
            </dd>
          </>
        )}
        {(sup.areaM2 || sup.frontageM || sup.depthM || sup.parcelNumber) && (
          <>
            <dt>{suppliedLabel(info.status)}</dt>
            <dd data-testid="parcel-supplied">
              {[
                sup.parcelNumber && `No. ${sup.parcelNumber}`,
                sup.areaM2 && `${sup.areaM2} m²`,
                sup.frontageM && `frontage ${sup.frontageM} m`,
                sup.depthM && `depth ${sup.depthM} m`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </dd>
          </>
        )}
      </dl>
      {editable && (
        <>
          <p className={styles.hint}>
            Street frontage: edge {(info.frontEdge ?? 0) + 1} of {edgeCount}
            {site.orientation?.source === "user" ? " (chosen by you)" : " (a guess — check it faces the street)"}
          </p>
          <div className={styles.moveGrid} style={{ gridTemplateColumns: "1fr 1fr" }}>
            <button type="button" onClick={() => setFront(-1)} data-testid="frontage-prev">
              ◀ Previous edge
            </button>
            <button type="button" onClick={() => setFront(1)} data-testid="frontage-next">
              Next edge ▶
            </button>
            {site.orientation?.source !== "user" && site.orientation && (
              <button
                type="button"
                style={{ gridColumn: "1 / -1" }}
                onClick={() => onSiteChange({ ...site, orientation: { ...site.orientation!, source: "user" } })}
                data-testid="frontage-confirm"
              >
                ✓ This edge faces the street
              </button>
            )}
          </div>
          {note && <p className={styles.warn}>{note}</p>}
        </>
      )}
    </div>
  );
}

/** Terrain mode (flat / DEM) and the house floor height above the ground. */
function TerrainControls({
  site,
  house,
  terrain,
  editable,
  onSiteChange,
}: {
  site: SiteModel;
  house: HouseModel;
  terrain: TerrainData;
  editable: boolean;
  onSiteChange: (s: SiteModel) => void;
}) {
  const [resolution, setResolution] = useState(4);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const located = Boolean(site.location && site.orientation);
  const dem = site.terrain?.provider === "dem" ? site.terrain : null;
  const stale =
    dem && site.location && site.orientation
      ? Math.abs(dem.basis.origin.lat - site.location.origin.lat) > 1e-9 ||
        Math.abs(dem.basis.origin.lon - site.location.origin.lon) > 1e-9 ||
        Math.abs(dem.basis.frontBearing - site.orientation.frontBearing) > 1e-9
      : false;
  const floor = -site.groundLevel;
  const load = async () => {
    setBusy(true);
    setError(null);
    try {
      onSiteChange({ ...site, terrain: await loadDemTerrain(site, house, resolution) });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't load elevation data.");
    } finally {
      setBusy(false);
    }
  };
  const setFloor = (h: number) => onSiteChange({ ...site, groundLevel: -Math.round(Math.min(1.5, Math.max(0, h)) * 100) / 100 });
  return (
    <div data-testid="terrain-controls">
      <h3 className={styles.subheading}>Terrain</h3>
      {dem ? (
        <p className={styles.hint} data-testid="terrain-status">
          <b>DEM elevation</b> ({dem.provenance.dataset}), {dem.resolution} m grid, loaded {dem.provenance.retrievedAt.slice(0, 10)}. Ground around
          the site: {terrain.elevationRange?.min.toFixed(1)}–{terrain.elevationRange?.max.toFixed(1)} m above sea level (approx.). {dem.provenance.accuracy}{" "}
          The lot is shown as a level graded pad.
        </p>
      ) : (
        <p className={styles.hint} data-testid="terrain-status">
          <b>Flat</b> — no elevation data loaded (a placeholder, not measured).
          {!located && " Pick a location on the map to load elevation."}
        </p>
      )}
      {stale && <p className={styles.warn}>This elevation was loaded for a different location or frontage — reload it.</p>}
      {editable && located && (
        <div className={styles.moveGrid} style={{ gridTemplateColumns: "1fr 1fr" }}>
          <select value={resolution} onChange={(e) => setResolution(Number(e.target.value))} aria-label="Elevation grid spacing" data-testid="terrain-resolution">
            <option value={2}>2 m grid</option>
            <option value={4}>4 m grid</option>
            <option value={8}>8 m grid</option>
          </select>
          <button type="button" onClick={load} disabled={busy} data-testid="terrain-load">
            {busy ? "Loading…" : dem ? "Reload DEM" : "Load elevation"}
          </button>
          {dem && (
            <button type="button" onClick={() => onSiteChange({ ...site, terrain: { provider: "flat" } })} data-testid="terrain-flat">
              Use flat ground
            </button>
          )}
        </div>
      )}
      {error && (
        <p className={styles.warn} role="status" data-testid="terrain-error">
          {error}
        </p>
      )}
      <p className={styles.hint} data-testid="floor-height">
        House floor {floor.toFixed(2)} m above the ground
        {dem && terrain.referenceElevation !== undefined ? ` (≈ ${(terrain.referenceElevation + floor).toFixed(1)} m above sea level, DEM-approx.)` : ""}.
      </p>
      {editable && (
        <div className={styles.moveGrid} style={{ gridTemplateColumns: "1fr 1fr" }}>
          <button type="button" onClick={() => setFloor(floor - 0.05)} data-testid="floor-down">
            Floor − 5 cm
          </button>
          <button type="button" onClick={() => setFloor(floor + 0.05)} data-testid="floor-up">
            Floor + 5 cm
          </button>
        </div>
      )}
    </div>
  );
}
