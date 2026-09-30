"use client";

import { useEffect, useRef, useState } from "react";
import type * as Leaflet from "leaflet";
import type { LatLon } from "@/lib/geo";
import type { Parcel } from "@/lib/gis/parcel";
import {
  FT,
  LOT_SIZE_PRESETS,
  type RectangleLotSpec,
  bearingTo,
  compassName,
  cornersArea,
  drawnLotIssues,
  drawnParcel,
  edgeLengths,
  rectangleCorners,
  rectangleIssues,
  streetHandle,
} from "@/lib/gis/drawnLot";
import styles from "./MapView.module.css";

export type DrawMode = "off" | "rectangle" | "trace";

type LeafletModule = typeof Leaflet;
const DRAW_COLOR = "#ff7a00";
const STREET_COLOR = "#e11d48";
/** Below this zoom a click is too coarse to place a lot: zoom in first. */
const DRAW_MIN_ZOOM = 16;
const DEFAULT_RECT = { frontageM: LOT_SIZE_PRESETS[0].frontageM, depthM: LOT_SIZE_PRESETS[0].depthM, frontBearing: 0 };

/**
 * "Mark your lot": draw a rectangle (click to place, drag to move, drag the
 * street handle to turn) or trace the corners of an irregular lot, pick the
 * street side, and confirm. Everything is plain Leaflet layers in its own
 * layer group; the result is a Parcel with status "drawn".
 */
export function LotDrawer({
  L,
  map,
  onModeChange,
  onConfirm,
}: {
  L: LeafletModule | null;
  map: Leaflet.Map | null;
  onModeChange: (mode: DrawMode) => void;
  /** Returns an error message when the lot can't be used (e.g. the house doesn't fit). */
  onConfirm: (parcel: Parcel, choice: { frontEdge: number; confirmed: true }) => string | null;
}) {
  const [mode, setMode] = useState<DrawMode>("off");
  const [center, setCenter] = useState<LatLon | null>(null);
  const [size, setSize] = useState(DEFAULT_RECT);
  const [unit, setUnit] = useState<"ft" | "m">("ft");
  const [corners, setCorners] = useState<LatLon[]>([]);
  const [closed, setClosed] = useState(false);
  const [frontEdge, setFrontEdge] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number>(() => map?.getZoom() ?? 0);

  // The latest state, for Leaflet event handlers registered once.
  const state = useRef({ mode, size, corners, closed });
  useEffect(() => {
    state.current = { mode, size, corners, closed };
  }, [mode, size, corners, closed]);

  useEffect(() => onModeChange(mode), [mode, onModeChange]);

  const spec: RectangleLotSpec | null = center ? { center, ...size } : null;
  const shape: LatLon[] = mode === "rectangle" ? (spec ? rectangleCorners(spec) : []) : corners;
  const street = mode === "rectangle" ? 0 : frontEdge;
  const issues = mode === "rectangle" ? (spec ? rectangleIssues(spec) : []) : closed ? drawnLotIssues(corners) : [];
  const ready = mode === "rectangle" ? Boolean(spec) && issues.length === 0 : closed && issues.length === 0;

  // Track the zoom (for the "zoom in first" hint).
  useEffect(() => {
    if (!map) return;
    const z = () => setZoom(map.getZoom());
    map.on("zoomend", z);
    z();
    return () => {
      map.off("zoomend", z);
    };
  }, [map]);

  // Map clicks place the rectangle or add a corner.
  useEffect(() => {
    if (!map) return;
    const onClick = (e: Leaflet.LeafletMouseEvent) => {
      const s = state.current;
      const at: LatLon = { lat: e.latlng.lat, lon: e.latlng.lng };
      if (s.mode === "rectangle") {
        setError(null);
        setCenter(at);
        if (map.getZoom() < DRAW_MIN_ZOOM) map.flyTo(e.latlng, 19);
      } else if (s.mode === "trace" && !s.closed) {
        setError(null);
        // Clicking near the first corner closes the shape.
        if (s.corners.length >= 3) {
          const first = map.latLngToContainerPoint([s.corners[0].lat, s.corners[0].lon]);
          if (first.distanceTo(e.containerPoint) < 12) {
            setClosed(true);
            return;
          }
        }
        setCorners((c) => [...c, at]);
      }
    };
    map.on("click", onClick);
    return () => {
      map.off("click", onClick);
    };
  }, [map]);

  // Crosshair cursor while drawing.
  useEffect(() => {
    const el = map?.getContainer();
    if (!el) return;
    el.style.cursor = mode === "off" ? "" : "crosshair";
    return () => {
      el.style.cursor = "";
    };
  }, [map, mode]);

  // Layers: rebuilt when the shape changes, except while a handle is dragged
  // (the dragged marker must survive; the drag updates the shapes directly).
  const layer = useRef<Leaflet.LayerGroup | null>(null);
  const dragging = useRef(false);
  const live = useRef<{ poly?: Leaflet.Polygon | Leaflet.Polyline; front?: Leaflet.Polyline; handle?: Leaflet.Marker; stem?: Leaflet.Polyline }>({});
  useEffect(() => {
    if (!L || !map) return;
    const group = L.layerGroup().addTo(map);
    layer.current = group;
    return () => {
      group.remove();
      layer.current = null;
    };
  }, [L, map]);

  useEffect(() => {
    const group = layer.current;
    if (!L || !map || !group || dragging.current) return;
    group.clearLayers();
    live.current = {};
    if (mode === "off") return;
    const ll = (p: LatLon): [number, number] => [p.lat, p.lon];

    const spec: RectangleLotSpec | null = center ? { center, ...size } : null;
    if (mode === "rectangle" && spec) {
      const pts = rectangleCorners(spec).map(ll);
      const poly = L.polygon(pts, { color: DRAW_COLOR, weight: 2, fillOpacity: 0.18, interactive: false }).addTo(group);
      const front = L.polyline([pts[0], pts[1]], { color: STREET_COLOR, weight: 6, interactive: false }).addTo(group);
      front.bindTooltip("Street", { permanent: true, direction: "center", className: styles.tooltip });
      const h = streetHandle(spec);
      const mid: [number, number] = [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2];
      const stem = L.polyline([mid, ll(h)], { color: STREET_COLOR, weight: 2, dashArray: "4 4", interactive: false }).addTo(group);
      const icon = (text: string, title: string) =>
        L.divIcon({ className: styles.handle, html: `<span title="${title}">${text}</span>`, iconSize: [26, 26], iconAnchor: [13, 13] });
      const centre = L.marker(ll(spec.center), { draggable: true, icon: icon("✥", "Drag to move the lot"), keyboard: false }).addTo(group);
      const turn = L.marker(ll(h), { draggable: true, icon: icon("↻", "Drag to turn the lot (street side)"), keyboard: false }).addTo(group);
      live.current = { poly, front, handle: turn, stem };

      const redraw = (s: RectangleLotSpec, moveHandle: boolean) => {
        const p = rectangleCorners(s).map(ll);
        poly.setLatLngs(p);
        front.setLatLngs([p[0], p[1]]);
        const hh = ll(streetHandle(s));
        if (moveHandle) turn.setLatLng(hh);
        stem.setLatLngs([[(p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2], hh]);
      };
      const current = { ...spec };
      centre.on("dragstart", () => (dragging.current = true));
      centre.on("drag", () => {
        const c = centre.getLatLng();
        current.center = { lat: c.lat, lon: c.lng };
        redraw(current, true);
      });
      centre.on("dragend", () => {
        dragging.current = false;
        setCenter(current.center);
      });
      turn.on("dragstart", () => (dragging.current = true));
      turn.on("drag", () => {
        const t = turn.getLatLng();
        current.frontBearing = Math.round(bearingTo(current.center, { lat: t.lat, lon: t.lng }));
        redraw(current, false);
      });
      turn.on("dragend", () => {
        dragging.current = false;
        setSize((s) => ({ ...s, frontBearing: current.frontBearing }));
      });
      return;
    }

    if (mode === "trace" && corners.length) {
      const pts = corners.map(ll);
      if (closed) {
        L.polygon(pts, { color: DRAW_COLOR, weight: 2, fillOpacity: 0.18, interactive: false }).addTo(group);
        // Each edge can be clicked to make it the street side.
        pts.forEach((a, i) => {
          const b = pts[(i + 1) % pts.length];
          const isStreet = i === frontEdge;
          const edge = L.polyline([a, b], { color: isStreet ? STREET_COLOR : DRAW_COLOR, weight: isStreet ? 6 : 10, opacity: isStreet ? 1 : 0.01 }).addTo(group);
          if (isStreet) edge.bindTooltip("Street", { permanent: true, direction: "center", className: styles.tooltip });
          else edge.bindTooltip("Click: street is on this side", { direction: "top", className: styles.tooltip });
          edge.on("click", (e) => {
            L.DomEvent.stopPropagation(e);
            setFrontEdge(i);
          });
        });
      } else {
        L.polyline(pts, { color: DRAW_COLOR, weight: 2, dashArray: "6 4", interactive: false }).addTo(group);
      }
      pts.forEach((p, i) =>
        L.circleMarker(p, { radius: i === 0 && !closed && pts.length >= 3 ? 8 : 5, color: "#fff", weight: 2, fillColor: DRAW_COLOR, fillOpacity: 1, interactive: false }).addTo(group),
      );
    }
  }, [L, map, mode, center, size, corners, closed, frontEdge]);

  const start = (m: DrawMode) => {
    setError(null);
    setCorners([]);
    setClosed(false);
    setFrontEdge(0);
    setCenter(null);
    setMode(m);
    // At street level, a rectangle can start at the centre of the view.
    if (m === "rectangle" && map && map.getZoom() >= DRAW_MIN_ZOOM) {
      const c = map.getCenter();
      setCenter({ lat: c.lat, lon: c.lng });
    }
  };
  const cancel = () => {
    setMode("off");
    setCenter(null);
    setCorners([]);
    setClosed(false);
    setError(null);
  };
  // Esc cancels drawing (not while typing in a field).
  useEffect(() => {
    if (mode === "off") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const t = e.target;
      if (t instanceof HTMLElement && ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName)) return;
      setMode("off");
      setCenter(null);
      setCorners([]);
      setClosed(false);
      setError(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mode]);

  const confirm = () => {
    if (!ready) return;
    try {
      const parcel = drawnParcel(shape, { kind: mode === "rectangle" ? "rectangle" : "traced" });
      const err = onConfirm(parcel, { frontEdge: street, confirmed: true });
      setError(err);
      if (!err) cancel();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That lot can't be used.");
    }
  };

  const toUnit = (m: number) => (unit === "ft" ? m / FT : m);
  const fromUnit = (v: number) => (unit === "ft" ? v * FT : v);
  const setDim = (key: "frontageM" | "depthM", value: string) => {
    const v = Number(value);
    if (!Number.isFinite(v)) return;
    setSize((s) => ({ ...s, [key]: fromUnit(v) }));
  };
  const turnBy = (deg: number) => {
    const b = (((size.frontBearing + deg) % 360) + 360) % 360;
    setSize((s) => ({ ...s, frontBearing: b }));
  };
  const area = shape.length >= 3 ? cornersArea(shape) : 0;
  const lengths = mode === "trace" && closed ? edgeLengths(corners) : [];

  return (
    <section aria-label="Mark your lot" data-testid="lot-drawer">
      <h2 className={styles.heading}>Mark your lot</h2>
      {mode === "off" && (
        <>
          <p className={styles.hint}>Find the place, zoom in to street level, then draw the lot yourself. Esc cancels while drawing.</p>
          <div className={styles.row}>
            <button type="button" className={styles.primary} onClick={() => start("rectangle")} data-testid="draw-rectangle">
              Draw a rectangle
            </button>
            <button type="button" onClick={() => start("trace")} data-testid="draw-trace">
              Trace corners
            </button>
          </div>
        </>
      )}

      {mode !== "off" && zoom < DRAW_MIN_ZOOM && (
        <p className={styles.warn} data-testid="draw-zoom-hint">
          Zoom in closer (street level) to place the lot accurately.
        </p>
      )}

      {mode === "rectangle" && (
        <div className={styles.card} data-testid="draw-rectangle-panel">
          <p className={styles.hint}>
            {spec ? "Drag ✥ to move the lot and ↻ to turn it. The red edge is the street side." : "Click the map where the lot is."}
          </p>
          <div className={styles.chips} aria-label="Lot size">
            {LOT_SIZE_PRESETS.map((p) => (
              <button key={p.id} type="button" onClick={() => setSize((s) => ({ ...s, frontageM: p.frontageM, depthM: p.depthM }))} data-testid={`lot-size-${p.id}`}>
                {p.label}
              </button>
            ))}
          </div>
          <div className={styles.dims}>
            <label>
              Frontage
              <input type="number" min={1} step={unit === "ft" ? 1 : 0.1} value={round1(toUnit(size.frontageM))} onChange={(e) => setDim("frontageM", e.target.value)} data-testid="lot-frontage" />
            </label>
            <label>
              Depth
              <input type="number" min={1} step={unit === "ft" ? 1 : 0.1} value={round1(toUnit(size.depthM))} onChange={(e) => setDim("depthM", e.target.value)} data-testid="lot-depth" />
            </label>
            <label>
              Unit
              <select value={unit} onChange={(e) => setUnit(e.target.value as "ft" | "m")} data-testid="lot-unit">
                <option value="ft">ft</option>
                <option value="m">m</option>
              </select>
            </label>
          </div>
          <div className={styles.row}>
            <span className={styles.hint} data-testid="lot-bearing">
              Street side faces {Math.round(size.frontBearing)}° ({compassName(size.frontBearing)})
            </span>
          </div>
          <div className={styles.row}>
            <button type="button" onClick={() => turnBy(-15)} title="Turn 15° anticlockwise">
              ⟲ 15°
            </button>
            <button type="button" onClick={() => turnBy(-1)} title="Turn 1° anticlockwise">
              ⟲ 1°
            </button>
            <button type="button" onClick={() => turnBy(1)} title="Turn 1° clockwise">
              ⟳ 1°
            </button>
            <button type="button" onClick={() => turnBy(15)} title="Turn 15° clockwise" data-testid="lot-turn-15">
              ⟳ 15°
            </button>
          </div>
        </div>
      )}

      {mode === "trace" && (
        <div className={styles.card} data-testid="draw-trace-panel">
          <p className={styles.hint}>
            {closed
              ? "Click the edge that faces the street (shown red), or choose it below."
              : `Click each corner of the lot in order${corners.length >= 3 ? "; click the first corner or Finish to close it" : ""}. ${corners.length} corner${corners.length === 1 ? "" : "s"} so far.`}
          </p>
          {!closed && (
            <div className={styles.row}>
              <button type="button" disabled={!corners.length} onClick={() => setCorners((c) => c.slice(0, -1))} data-testid="trace-undo">
                Undo corner
              </button>
              <button type="button" disabled={corners.length < 3} onClick={() => setClosed(true)} data-testid="trace-finish">
                Finish shape
              </button>
            </div>
          )}
          {closed && (
            <label className={styles.field}>
              Street side
              <select value={frontEdge} onChange={(e) => setFrontEdge(Number(e.target.value))} data-testid="trace-street-edge">
                {lengths.map((l, i) => (
                  <option key={i} value={i}>
                    Edge {i + 1} ({l.toFixed(1)} m)
                  </option>
                ))}
              </select>
            </label>
          )}
          {closed && (
            <button type="button" onClick={() => start("trace")} data-testid="trace-restart">
              Start over
            </button>
          )}
        </div>
      )}

      {mode !== "off" && (
        <>
          {area > 0 && (
            <p className={styles.hint} data-testid="lot-area">
              Area {area.toFixed(1)} m² ({Math.round(area / (FT * FT)).toLocaleString("en")} ft²) · calculated from what you drew; not a survey.
            </p>
          )}
          {issues.map((i) => (
            <p key={i} className={styles.warn} data-testid="lot-issue">
              {i}
            </p>
          ))}
          {error && (
            <p className={styles.warn} role="alert" data-testid="lot-error">
              {error}
            </p>
          )}
          <div className={styles.row}>
            <button type="button" className={styles.primary} disabled={!ready} onClick={confirm} data-testid="lot-confirm">
              Confirm lot
            </button>
            <button type="button" onClick={cancel} data-testid="lot-cancel">
              Cancel
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function round1(v: number) {
  return Math.round(v * 10) / 10;
}
