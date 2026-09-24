"use client";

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
}) {
  const placement = sitePlacement(site);
  const clearances = lotClearances(house, placement, lot);
  const official = site.parcel?.status === "official";
  const home = site.parcel ? defaultPlacement(house, site.lot.polygon) : IDENTITY_PLACEMENT;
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
          <span className={official ? styles.badgeOfficial : styles.badgeDemo} data-testid="parcel-badge">
            {parcelBadge(site.parcel.status)}
          </span>{" "}
          <b>{site.parcel.id}</b>
        </p>
      ) : (
        <p className={styles.siteLine} data-testid="parcel-badge">
          Local site — not placed on the map
        </p>
      )}
      {site.parcel && !official && <p className={styles.hint}>Test data only: not a surveyed or government-allocated lot.</p>}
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
        <dt>Terrain</dt>
        <dd data-testid="site-terrain">{terrain.placeholder ? "Flat placeholder (no elevation data)" : terrain.source}</dd>
      </dl>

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
            <button type="button" title="Put the house back where it started" data-testid="house-reset" onClick={() => onPlace(home)}>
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
    </section>
  );
}
