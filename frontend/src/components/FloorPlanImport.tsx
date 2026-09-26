"use client";

import { useMemo, useState } from "react";
import type { HouseModel, Vec2 } from "@/lib/houseModel";
import { labelPoint } from "@/lib/geometry";
import { type FloorPlanImportResult, importSvgFloorPlan } from "@/lib/floorplan/importSvg";
import { FLOOR_PLAN_LIMITS } from "@/lib/floorplan/limits";
import { calibrate } from "@/lib/floorplan/scale";
import styles from "./FloorPlanImport.module.css";

const UNIT_METRES = { m: 1, mm: 0.001, ft: 0.3048 } as const;

/**
 * Import a floor plan from an SVG file: choose → parse → review → (calibrate) → apply.
 *
 * The file is parsed by our own importer into plain data; it is never put into
 * the page as SVG, so nothing in it can run or load. Nothing changes in the
 * project until "Apply to house" — and that goes through the workspace's
 * validated edit path (projectWithImportedHouse), which refuses bad results.
 */
export function FloorPlanImport({
  currentHouse,
  onApply,
  onClose,
}: {
  currentHouse: HouseModel;
  /** Returns an error message, or null when the house was applied. */
  onApply: (house: HouseModel) => string | null;
  onClose: () => void;
}) {
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [readError, setReadError] = useState<string | null>(null);
  const [manual, setManual] = useState<number | null>(null);
  const [candidate, setCandidate] = useState(0);
  const [realLength, setRealLength] = useState("");
  const [unit, setUnit] = useState<keyof typeof UNIT_METRES>("m");
  const [calibrating, setCalibrating] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);

  const result: FloorPlanImportResult | null = useMemo(
    () =>
      file
        ? importSvgFloorPlan(file.text, {
            fileName: file.name,
            metresPerUnit: manual,
            // Heights and roof aren't in a plan: use the current house's (listed as assumptions).
            assumptions: { wallHeight: currentHouse.defaults.wallHeight, roof: currentHouse.roof },
          })
        : null,
    [file, manual, currentHouse],
  );

  const choose = async (f: File | undefined) => {
    setReadError(null);
    setManual(null);
    setReviewed(false);
    setApplyError(null);
    setCalibrating(false);
    if (!f) return;
    if (f.size > FLOOR_PLAN_LIMITS.maxBytes) {
      setFile(null);
      setReadError(`That file is ${(f.size / 1024 / 1024).toFixed(1)} MB; the limit is ${FLOOR_PLAN_LIMITS.maxBytes / 1024 / 1024} MB.`);
      return;
    }
    setFile({ name: f.name, text: await f.text() });
  };

  const applyScale = () => {
    const c = result?.calibration[candidate];
    const real = Number(realLength.replace(",", ".")) * UNIT_METRES[unit];
    const mpu = c ? calibrate(c.drawingLength, real) : null;
    if (mpu) {
      setManual(mpu);
      setCalibrating(false);
      setReviewed(false);
    }
  };

  const apply = () => {
    if (!result?.house) return;
    const err = onApply(result.house);
    if (err) setApplyError(err);
    else onClose();
  };

  const counts = result?.house
    ? {
        walls: result.house.walls.length,
        doors: result.house.openings.filter((o) => o.type === "door").length,
        windows: result.house.openings.filter((o) => o.type === "window").length,
        rooms: result.house.rooms.length,
      }
    : null;
  const showCalibration = result && (result.status === "needs-scale" || calibrating) && result.calibration.length > 0;

  return (
    <div className={styles.backdrop} role="dialog" aria-modal="true" aria-labelledby="fpi-title" data-testid="floorplan-import">
      <div className={styles.dialog}>
        <header className={styles.head}>
          <h2 id="fpi-title">Import floor plan (SVG)</h2>
          <button type="button" onClick={onClose} aria-label="Close" data-testid="floorplan-close">
            ✕
          </button>
        </header>

        <p className={styles.intro}>
          Reads walls, doors, windows, rooms and dimensions from an SVG drawing whose layers or groups name them (for example
          groups called <code>walls</code>, <code>doors</code>, <code>windows</code>, <code>dimensions</code>). Nothing changes until you
          review the result and apply it.
        </p>
        <label className={styles.file}>
          <span>Choose an SVG file</span>
          <input type="file" accept=".svg,image/svg+xml" onChange={(e) => void choose(e.target.files?.[0])} data-testid="floorplan-file" />
        </label>
        {readError && (
          <p className={styles.error} role="alert">
            {readError}
          </p>
        )}

        {result && (
          <div className={styles.body}>
            <div className={styles.summary} data-testid="floorplan-summary">
              <p>
                <span className={result.status === "ready" ? styles.ok : result.status === "needs-scale" ? styles.warnBadge : styles.bad} data-testid="floorplan-status">
                  {result.status === "ready" ? "READY FOR REVIEW" : result.status === "needs-scale" ? "SCALE NEEDED" : "NOT IMPORTED"}
                </span>{" "}
                <b>{result.source.fileName}</b> · {result.source.elements} elements
              </p>
              {result.scale && (
                <p data-testid="floorplan-scale">
                  <b>Scale:</b>{" "}
                  {result.scale.metresPerUnit ? `1 drawing unit = ${fmtScale(result.scale.metresPerUnit)} (${result.scale.status})` : `unknown (${result.scale.status})`}
                  <br />
                  <span className={styles.muted}>{result.scale.basis}</span>
                  {result.status === "ready" && result.calibration.length > 0 && !calibrating && (
                    <>
                      {" "}
                      <button type="button" className={styles.link} onClick={() => setCalibrating(true)}>
                        Calibrate…
                      </button>
                    </>
                  )}
                </p>
              )}
              {counts && (
                <p data-testid="floorplan-counts">
                  {counts.walls} walls ({result.house!.walls.filter((w) => w.exterior).length} exterior) · {counts.doors} doors · {counts.windows} windows ·{" "}
                  {counts.rooms} rooms · {result.dimensions.filter((d) => d.measured).length} dimensions
                </p>
              )}

              {showCalibration && (
                <div className={styles.calibrate} data-testid="floorplan-calibrate">
                  <b>Calibrate the scale</b>
                  <p className={styles.muted}>Pick a line whose real length you know, and enter that length.</p>
                  <select value={candidate} onChange={(e) => setCandidate(Number(e.target.value))} aria-label="Line to calibrate">
                    {result.calibration.map((c, i) => (
                      <option key={`${c.label}-${i}`} value={i}>
                        {c.label} — {Math.round(c.drawingLength * 100) / 100} units
                      </option>
                    ))}
                  </select>
                  <span className={styles.row}>
                    <input inputMode="decimal" value={realLength} onChange={(e) => setRealLength(e.target.value)} placeholder="Real length" aria-label="Real length" />
                    <select value={unit} onChange={(e) => setUnit(e.target.value as keyof typeof UNIT_METRES)} aria-label="Unit">
                      <option value="m">m</option>
                      <option value="mm">mm</option>
                      <option value="ft">ft</option>
                    </select>
                    <button type="button" onClick={applyScale} data-testid="floorplan-apply-scale">
                      Use this scale
                    </button>
                  </span>
                </div>
              )}

              {result.house?.source && (
                <details open>
                  <summary>Assumed (not in the drawing)</summary>
                  <ul>
                    {result.house.source.assumptions.map((a) => (
                      <li key={a}>{a}</li>
                    ))}
                  </ul>
                </details>
              )}
              {result.features && result.features.rooms.length > 0 && (
                <details>
                  <summary>Rooms</summary>
                  <ul>
                    {result.features.rooms.map((r) => (
                      <li key={r.id}>
                        {r.name} {!r.named && <span className={styles.muted}>(no label found)</span>}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {result.dimensions.length > 0 && (
                <details>
                  <summary>Dimensions ({result.dimensions.length})</summary>
                  <ul>
                    {result.dimensions.map((d) => (
                      <li key={d.id}>
                        “{d.text}” {d.measured ? `= ${d.measured.metres.toFixed(3)} m` : <span className={styles.muted}>(not a supported format)</span>}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {result.errors.length > 0 && (
                <div className={styles.error} role="alert" data-testid="floorplan-errors">
                  {result.errors.map((e) => (
                    <p key={e}>{e}</p>
                  ))}
                </div>
              )}
              {(result.warnings.length > 0 || result.unsupported.length > 0) && (
                <details open={result.status !== "ready"} data-testid="floorplan-warnings">
                  <summary>
                    Notes ({result.warnings.length + result.unsupported.length})
                  </summary>
                  <ul>
                    {result.unsupported.map((u) => (
                      <li key={u.element}>
                        Skipped {u.count} &lt;{u.element}&gt;: {u.reason}
                      </li>
                    ))}
                    {result.warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
            <PlanPreview result={result} candidate={showCalibration ? candidate : null} />
          </div>
        )}

        {result?.status === "ready" && (
          <footer className={styles.foot}>
            <label>
              <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} data-testid="floorplan-reviewed" /> I have checked the
              walls, doors, windows and rooms against the drawing.
            </label>
            <p className={styles.muted}>Applying replaces this project&apos;s current house (“{currentHouse.name}”). The yard is re-fitted around the new house.</p>
            {applyError && (
              <p className={styles.error} role="alert">
                {applyError}
              </p>
            )}
            <button type="button" className={styles.primary} disabled={!reviewed} onClick={apply} data-testid="floorplan-apply">
              Apply to house
            </button>
          </footer>
        )}
      </div>
    </div>
  );
}

function fmtScale(mpu: number): string {
  if (mpu >= 1) return `${+mpu.toFixed(3)} m`;
  if (mpu >= 0.01) return `${+(mpu * 100).toFixed(3)} cm`;
  return `${+(mpu * 1000).toFixed(4)} mm`;
}

/**
 * A preview drawn by React from the importer's data (never the uploaded SVG).
 * Ready: the HouseModel in metres (walls, openings, rooms, dimensions).
 * Otherwise: the normalized drawing, with wall-layer lines highlighted.
 */
function PlanPreview({ result, candidate }: { result: FloorPlanImportResult; candidate: number | null }) {
  const h = result.house;
  if (h && result.frame) {
    const { metresPerUnit, origin } = result.frame;
    const toHouse = (p: Vec2): Vec2 => [p[0] * metresPerUnit - origin[0], p[1] * metresPerUnit - origin[1]];
    const pts = h.walls.flatMap((w) => [w.start, w.end]);
    const minX = Math.min(...pts.map((p) => p[0])) - 1;
    const minZ = Math.min(...pts.map((p) => p[1])) - 1;
    const w = Math.max(...pts.map((p) => p[0])) - minX + 1;
    const d = Math.max(...pts.map((p) => p[1])) - minZ + 1;
    const walls = new Map(h.walls.map((x) => [x.id, x]));
    return (
      <svg className={styles.preview} viewBox={`${minX} ${minZ} ${w} ${d}`} role="img" aria-label="Imported plan preview" data-testid="floorplan-preview">
        {h.rooms.map((r) => {
          const [lx, lz] = labelPoint(r.polygon);
          return (
            <g key={r.id}>
              <polygon points={r.polygon.map((p) => p.join(",")).join(" ")} className={styles.room} />
              <text x={lx} y={lz} className={styles.roomLabel} fontSize={Math.min(w, d) / 30}>
                {r.name}
              </text>
            </g>
          );
        })}
        {h.walls.map((x) => (
          <line key={x.id} x1={x.start[0]} y1={x.start[1]} x2={x.end[0]} y2={x.end[1]} strokeWidth={x.thickness ?? h.defaults.wallThickness} className={x.exterior ? styles.wallExt : styles.wall} />
        ))}
        {h.openings.map((o) => {
          const wall = walls.get(o.wallId)!;
          const len = Math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1]);
          const dx = (wall.end[0] - wall.start[0]) / len;
          const dz = (wall.end[1] - wall.start[1]) / len;
          const a: Vec2 = [wall.start[0] + dx * (o.offset - o.width / 2), wall.start[1] + dz * (o.offset - o.width / 2)];
          const b: Vec2 = [wall.start[0] + dx * (o.offset + o.width / 2), wall.start[1] + dz * (o.offset + o.width / 2)];
          const t = (wall.thickness ?? h.defaults.wallThickness) * 1.15;
          return <line key={o.id} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} strokeWidth={t} className={o.type === "door" ? styles.door : styles.window} />;
        })}
        {result.dimensions
          .filter((x) => x.measured)
          .map((x) => {
            const s = toHouse(x.start);
            const e = toHouse(x.end);
            return <line key={x.id} x1={s[0]} y1={s[1]} x2={e[0]} y2={e[1]} className={styles.dim} />;
          })}
      </svg>
    );
  }
  const plan = result.plan;
  if (!plan?.bounds) return null;
  const b = plan.bounds;
  const pad = Math.max(b.maxX - b.minX, b.maxY - b.minY) * 0.04 || 1;
  const cand = candidate !== null ? result.calibration[candidate] : null;
  const unitStroke = Math.max(b.maxX - b.minX, b.maxY - b.minY) / 400;
  return (
    <svg
      className={styles.preview}
      viewBox={`${b.minX - pad} ${b.minY - pad} ${b.maxX - b.minX + 2 * pad} ${b.maxY - b.minY + 2 * pad}`}
      role="img"
      aria-label="Drawing preview"
      data-testid="floorplan-preview"
    >
      {plan.paths.map((p) => (
        <polyline
          key={p.id}
          points={[...p.points, ...(p.closed ? [p.points[0]] : [])].map((q) => q.join(",")).join(" ")}
          className={p.role === "wall" ? styles.rawWall : styles.raw}
          strokeWidth={unitStroke}
        />
      ))}
      {cand && <text x={b.minX} y={b.minY - pad / 3} fontSize={pad * 0.8} className={styles.roomLabel}>{cand.label}</text>}
    </svg>
  );
}
