"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import type * as Leaflet from "leaflet";
import type { ProjectModel } from "@/lib/projectModel";
import { sitePlacement } from "@/lib/projectModel";
import { GUYANA_BOUNDS, type LatLon, siteToGeo } from "@/lib/geo";
import { parcelBadge } from "@/lib/parcels";
import { type Parcel, type ParcelStatus, statusBadge, suppliedLabel } from "@/lib/gis/parcel";
import {
  type BBox,
  OfficialParcelProvider,
  type ParcelProvider,
  type ProviderAvailability,
  type StaticParcelProvider,
  demoParcelProvider,
  sortByPriority,
  testParcelProvider,
  userFileProvider,
} from "@/lib/gis/providers";
import { outerRings } from "@/lib/gis/parcel";
import { MAX_GEOJSON_BYTES } from "@/lib/gis/geojson";
import { footprintInSite } from "@/lib/placement";
import { type GeocodeResponse, type PlaceResult, QUICK_PLACES, normalizeQuery } from "@/lib/geocode";
import { mapConfig } from "@/lib/mapConfig";
import { type DrawMode, LotDrawer } from "./LotDrawer";
import styles from "./MapView.module.css";

type LeafletModule = typeof Leaflet;
interface LeafletHandle {
  L: LeafletModule;
  map: Leaflet.Map;
  layers: Leaflet.LayerGroup;
  search: Leaflet.LayerGroup;
}

const officialProvider = new OfficialParcelProvider();
const localProviders: StaticParcelProvider[] = [testParcelProvider(), demoParcelProvider()];
const STATUS_COLOR: Record<ParcelStatus, string> = { official: "#156534", user: "#2563eb", drawn: "#be185d", test: "#7c3aed", demo: "#c45c00" };
/** Official data is only requested for small areas (server-side filtering). */
const OFFICIAL_MIN_ZOOM = 15;
const SITE_COLOR = "#ffd23f";

/**
 * The Guyana map: find a place, pick a parcel, see where the house sits.
 *
 * Leaflet renders a 2D tile map; nothing geographic enters the 3D scene
 * from here — choosing a parcel builds a SiteModel (site-frame metres) and
 * the 3D view renders that. Parcels are clearly labelled: only demo data
 * exists (see docs/MAP_DATA.md).
 */
export function MapView({
  project,
  active,
  onUseParcel,
  onUseLocalSite,
  onOpen3D,
  canUseLocalSite,
}: {
  project: ProjectModel;
  active: boolean;
  /** Returns an error message when the parcel can't be used (e.g. the house doesn't fit). */
  onUseParcel: (p: Parcel, choice?: { frontEdge?: number; confirmed?: boolean }) => string | null;
  onUseLocalSite: () => void;
  onOpen3D: () => void;
  canUseLocalSite: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const leaflet = useRef<LeafletHandle | null>(null);
  const [ready, setReady] = useState(false);
  // The same Leaflet objects as `leaflet.current`, as state for the drawing tool.
  const [drawHost, setDrawHost] = useState<{ L: LeafletModule; map: Leaflet.Map } | null>(null);
  const [drawMode, setDrawMode] = useState<DrawMode>("off");
  const [mapError, setMapError] = useState<string | null>(null);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [userProvider, setUserProvider] = useState<StaticParcelProvider | null>(null);
  const [official, setOfficial] = useState<ProviderAvailability | null>(null);
  const [viewBox, setViewBox] = useState<{ bbox: BBox; zoom: number } | null>(null);
  const [useError, setUseError] = useState<string | null>(null);
  const [fileMessage, setFileMessage] = useState<{ ok: boolean; text: string; details?: string[] } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [selectedId, setSelectedId] = useState<string | null>(project.site.parcel?.id ?? null);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [search, setSearch] = useState<GeocodeResponse | null>(null);

  const site = project.site;
  const currentParcelId = site.parcel?.id ?? null;
  const selected = parcels.find((p) => p.id === selectedId) ?? null;

  // Is an official source connected? (Asked once; the answer is shown in the panel.)
  useEffect(() => {
    let cancelled = false;
    void officialProvider.availability().then((a) => {
      if (!cancelled) setOfficial(a);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  // Parcels in the current view, from every provider (official only when zoomed in and connected).
  useEffect(() => {
    if (!viewBox) return;
    let cancelled = false;
    const providers: ParcelProvider[] = [...(userProvider ? [userProvider] : []), ...localProviders];
    if (official?.available && viewBox.zoom >= OFFICIAL_MIN_ZOOM) providers.unshift(officialProvider);
    void Promise.all(sortByPriority(providers).map((p) => p.listInBounds(viewBox.bbox).catch(() => [] as Parcel[]))).then((lists) => {
      if (!cancelled) setParcels(lists.flat());
    });
    return () => {
      cancelled = true;
    };
  }, [viewBox, userProvider, official]);

  // Create the Leaflet map once (Leaflet needs `window`, so it is loaded here).
  useEffect(() => {
    let cancelled = false;
    let map: Leaflet.Map | null = null;
    import("leaflet")
      .then((mod) => {
        const el = containerRef.current;
        if (cancelled || !el) return;
        const L = ((mod as unknown as { default?: LeafletModule }).default ?? mod) as LeafletModule;
        const cfg = mapConfig();
        map = L.map(el, { minZoom: 5, maxZoom: 21, zoomSnap: 0.5 });
        L.tileLayer(cfg.tileUrl, { attribution: cfg.attribution, maxNativeZoom: cfg.maxNativeZoom, maxZoom: 21 }).addTo(map);
        L.control.scale({ metric: true, imperial: true, position: "bottomleft" }).addTo(map);
        const b = GUYANA_BOUNDS;
        map.fitBounds([
          [b.south, b.west],
          [b.north, b.east],
        ]);
        leaflet.current = { L, map, layers: L.layerGroup().addTo(map), search: L.layerGroup().addTo(map) };
        const m = map;
        const track = () => {
          const b = m.getBounds();
          setViewBox({ bbox: { south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() }, zoom: m.getZoom() });
        };
        m.on("moveend", track);
        track();
        setDrawHost({ L, map: m });
        setReady(true);
      })
      .catch((e: unknown) => {
        if (!cancelled) setMapError(e instanceof Error ? e.message : "The map library failed to load.");
      });
    return () => {
      cancelled = true;
      // Stop any pan/zoom animation first: removing a map mid-animation makes
      // Leaflet throw (e.g. when leaving the editor while the map is moving).
      map?.stop();
      map?.off();
      map?.remove();
      leaflet.current = null;
      setDrawHost(null);
    };
  }, []);

  // Leaflet measures its container: re-measure whenever the map is shown again.
  useEffect(() => {
    if (active && ready) leaflet.current?.map.invalidateSize();
  }, [active, ready]);

  // Start zoomed in on the project's site when it has a location.
  const zoomedToSite = useRef(false);
  useEffect(() => {
    const h = leaflet.current;
    if (!ready || !h || zoomedToSite.current || !site.location || !site.orientation) return;
    zoomedToSite.current = true;
    const loc = site.location;
    const orientation = site.orientation;
    h.map.fitBounds(h.L.latLngBounds(site.lot.polygon.map((p) => toLL(siteToGeo(p, loc, orientation)))), { maxZoom: 20, padding: [40, 40] });
  }, [ready, site]);

  // Draw parcels and the current site (lot + house footprint).
  useEffect(() => {
    const h = leaflet.current;
    if (!ready || !h) return;
    const { L, layers } = h;
    layers.clearLayers();

    // While drawing, map clicks belong to the drawing tool.
    const interactive = drawMode === "off";
    for (const p of parcels) {
      if (p.id === currentParcelId) continue; // drawn below as the current site
      const color = STATUS_COLOR[p.status];
      const isSel = p.id === selectedId;
      const rings = outerRings(p.geometry).map((r) => r.map(([lon, lat]) => [lat, lon] as [number, number]));
      const poly = L.polygon(rings, {
        color,
        weight: isSel ? 3 : 2,
        dashArray: p.status === "official" ? undefined : "6 4",
        fillOpacity: isSel ? 0.25 : 0.12,
        interactive,
      }).addTo(layers);
      poly.bindTooltip(`${p.id} · ${statusBadge(p.status)}`, { permanent: isSel, direction: "top", className: styles.tooltip });
      poly.on("click", () => setSelectedId(p.id));
      // A dot that stays visible when zoomed out too far to see the lot.
      const c = p.calculated.centroid;
      L.circleMarker([c.lat, c.lon], { radius: 7, color: "#fff", weight: 2, fillColor: color, fillOpacity: 1, interactive })
        .addTo(layers)
        .on("click", () => flyToParcel(p));
    }

    if (site.location && site.orientation) {
      const loc = site.location;
      const orientation = site.orientation;
      const lot = site.lot.polygon.map((q) => toLL(siteToGeo(q, loc, orientation)));
      const lotLayer = L.polygon(lot, { color: SITE_COLOR, weight: 3, fillOpacity: 0.1, interactive }).addTo(layers);
      for (const part of site.lot.otherParts ?? []) {
        L.polygon(part.map((q) => toLL(siteToGeo(q, loc, orientation))), { color: SITE_COLOR, weight: 2, dashArray: "4 4", fillOpacity: 0.05 }).addTo(layers);
      }
      const label = site.parcel ? `${site.parcel.id} · ${parcelBadge(site.parcel.status)} · your site` : "Your site";
      lotLayer.bindTooltip(label, { permanent: true, direction: "top", className: styles.tooltip });
      const footprint = footprintInSite(project.house, sitePlacement(site)).map((q) => toLL(siteToGeo(q, loc, orientation)));
      L.polygon(footprint, { color: "#ffffff", weight: 2, fillColor: "#1f6f5c", fillOpacity: 0.7, interactive: false }).addTo(layers);
      L.circleMarker(centroid(lot), { radius: 7, color: "#1c1f23", weight: 2, fillColor: SITE_COLOR, fillOpacity: 1, interactive: false }).addTo(layers);
    }
  }, [ready, parcels, selectedId, currentParcelId, site, project.house, drawMode]);

  function flyToParcel(p: Parcel) {
    setSelectedId(p.id);
    const h = leaflet.current;
    if (!h) return;
    const b = p.calculated.bbox;
    h.map.flyToBounds([[b.south, b.west], [b.north, b.east]], { maxZoom: 20, padding: [60, 60] });
  }

  const chooseParcel = (p: Parcel) => setUseError(onUseParcel(p));

  const importFile = async (file: File) => {
    setFileMessage(null);
    if (file.size > MAX_GEOJSON_BYTES) {
      setFileMessage({ ok: false, text: "That file is too large for a parcel file." });
      return;
    }
    try {
      const { provider, rejected } = userFileProvider(await file.text(), file.name);
      setUserProvider(provider);
      const n = provider.all().length;
      setFileMessage({
        ok: true,
        text: `Loaded ${n} parcel${n === 1 ? "" : "s"} from ${file.name} — shown as USER FILE (UNVERIFIED).${rejected.length ? ` ${rejected.length} feature(s) were rejected.` : ""}`,
        details: rejected.flatMap((r) => r.issues).slice(0, 5),
      });
      flyToParcel(provider.all()[0]);
    } catch (e) {
      setFileMessage({ ok: false, text: e instanceof Error ? e.message : "That file couldn't be read.", details: (e as { issues?: string[] }).issues?.slice(0, 5) });
    }
  };

  const flyTo = (at: LatLon, zoom = 13) => leaflet.current?.map.flyTo(toLL(at), zoom);

  const showResult = (r: PlaceResult) => {
    const h = leaflet.current;
    if (!h) return;
    h.search.clearLayers();
    h.L.circleMarker(toLL(r), { radius: 8, color: "#fff", weight: 2, fillColor: "#2563eb", fillOpacity: 1 }).addTo(h.search);
    if (r.bbox) {
      const [s, n, w, e] = r.bbox;
      h.map.flyToBounds([[s, w], [n, e]], { maxZoom: 17 });
    } else {
      h.map.flyTo(toLL(r), 16);
    }
  };

  const onSearch = async (e: FormEvent) => {
    e.preventDefault();
    const q = normalizeQuery(query);
    if (!q || searching) return;
    setSearching(true);
    try {
      const res = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`);
      const body = (await res.json().catch(() => null)) as GeocodeResponse | null;
      setSearch(body ?? { results: [], attribution: "", error: "Search is unavailable here." });
    } catch {
      setSearch({ results: [], attribution: "", error: "Search is unavailable (no connection to the search service)." });
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className={styles.shell}>
      <aside className={styles.panel} aria-label="Map controls">
        <section>
          <h2 className={styles.heading}>Find a place in Guyana</h2>
          <form className={styles.search} onSubmit={onSearch} role="search">
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Village, street or area"
              aria-label="Search places in Guyana"
              data-testid="map-search-input"
            />
            <button type="submit" disabled={searching || !normalizeQuery(query)} data-testid="map-search-submit">
              {searching ? "…" : "Search"}
            </button>
          </form>
          {search && (
            <div className={styles.results} data-testid="map-search-results">
              {search.error && <p className={styles.warn}>{search.error}</p>}
              {!search.error && search.results.length === 0 && <p className={styles.hint}>No places found in Guyana.</p>}
              <ul>
                {search.results.map((r) => (
                  <li key={`${r.lat},${r.lon},${r.name}`}>
                    <button type="button" onClick={() => showResult(r)}>
                      {r.name}
                    </button>
                  </li>
                ))}
              </ul>
              {search.attribution && <p className={styles.hint}>{search.attribution}</p>}
            </div>
          )}
          <div className={styles.chips} aria-label="Jump to a town">
            {QUICK_PLACES.map((p) => (
              <button key={p.name} type="button" onClick={() => flyTo(p.at)}>
                {p.name}
              </button>
            ))}
          </div>
        </section>

        {/* Keyed by project: a half-drawn lot never carries over to another project. */}
        <LotDrawer key={project.id} L={drawHost?.L ?? null} map={drawHost?.map ?? null} onModeChange={setDrawMode} onConfirm={(p, choice) => onUseParcel(p, choice)} />

        <section>
          <h2 className={styles.heading}>Your site</h2>
          {site.parcel ? (
            <div className={styles.card}>
              <span
                className={site.parcel.status === "official" ? styles.badgeOfficial : styles.badge}
                style={site.parcel.status === "official" ? undefined : { background: STATUS_COLOR[site.parcel.status] }}
                data-testid="map-site-badge"
              >
                {parcelBadge(site.parcel.status)}
              </span>
              <p>
                <b>{site.parcel.label}</b>
              </p>
              <p className={styles.hint}>
                {site.parcel.status === "drawn" ? "Drawn by you — not surveyed. " : ""}House footprint shown in green. Move or turn it in the 3D view.
              </p>
              <div className={styles.row}>
                <button type="button" className={styles.primary} onClick={onOpen3D} data-testid="map-open-3d">
                  Open 3D view
                </button>
                {canUseLocalSite && (
                  <button type="button" onClick={onUseLocalSite} data-testid="map-use-local">
                    Back to sample lot
                  </button>
                )}
              </div>
            </div>
          ) : (
            <p className={styles.hint} data-testid="map-site-status">
              The current project uses a local sample lot with no map location. Draw your lot above, or pick a parcel below, to place the house on the map.
            </p>
          )}
        </section>

        <section>
          <h2 className={styles.heading}>Parcel data</h2>
          <ul className={styles.sources} data-testid="parcel-sources">
            <li data-testid="source-official">
              <span className={styles.dot} style={{ background: STATUS_COLOR.official }} /> Official (government):{" "}
              {official === null ? "checking…" : official.available ? (viewBox && viewBox.zoom < OFFICIAL_MIN_ZOOM ? "zoom in to load" : "connected") : "not connected"}
            </li>
            <li>
              <span className={styles.dot} style={{ background: STATUS_COLOR.user }} /> Your file: {userProvider ? userProvider.info.name.replace("Your file: ", "") : "none imported"}
            </li>
            <li>
              <span className={styles.dot} style={{ background: STATUS_COLOR.drawn }} /> Drawn by you (not surveyed)
            </li>
            <li>
              <span className={styles.dot} style={{ background: STATUS_COLOR.test }} /> Test parcels (made up)
            </li>
            <li>
              <span className={styles.dot} style={{ background: STATUS_COLOR.demo }} /> Demo lot DEMO-001
            </li>
          </ul>
          {official && !official.available && (
            <p className={styles.hint} data-testid="official-data-note">
              {official.reason ?? "No official Guyana parcel data is connected."}
            </p>
          )}
          <div className={styles.row}>
            <button type="button" onClick={() => fileInput.current?.click()} data-testid="parcel-import">
              Import GeoJSON parcel…
            </button>
            <input
              ref={fileInput}
              type="file"
              accept=".geojson,.json,application/geo+json,application/json"
              hidden
              data-testid="parcel-import-input"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void importFile(f);
              }}
            />
          </div>
          {fileMessage && (
            <div className={fileMessage.ok ? styles.hint : styles.warn} role="status" data-testid="parcel-import-message">
              {fileMessage.text}
              {fileMessage.details && fileMessage.details.length > 0 && (
                <ul className={styles.issues}>
                  {fileMessage.details.map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {useError && (
            <p className={styles.warn} role="alert" data-testid="parcel-use-error">
              {useError}
            </p>
          )}

          <h2 className={styles.heading} style={{ marginTop: 14 }}>
            Parcels in view ({parcels.length})
          </h2>
          {parcels.length === 0 && <p className={styles.hint}>No parcels in this part of the map. Zoom to Georgetown to see the test and demo lots.</p>}
          {parcels.map((p) => (
            <ParcelCard
              key={p.id}
              parcel={p}
              selected={p.id === selectedId}
              current={p.id === currentParcelId}
              onShow={() => flyToParcel(p)}
              onUse={() => chooseParcel(p)}
            />
          ))}
        </section>
      </aside>

      <div className={styles.stage}>
        <div ref={containerRef} className={styles.map} data-testid="map" />
        {selected && selected.status !== "official" && (
          <div className={styles.banner} role="note" data-testid="demo-banner" style={{ background: STATUS_COLOR[selected.status] }}>
            <b>{statusBadge(selected.status)}</b> — {selected.id}{" "}
            {selected.status === "user" ? "comes from a file you imported and is not verified." : "is test data, not a surveyed or government-allocated parcel."}
          </div>
        )}
        {mapError && (
          <div className={styles.errorBanner} role="alert">
            Map unavailable: {mapError}
          </div>
        )}
      </div>
    </div>
  );
}

function toLL(p: LatLon): [number, number] {
  return [p.lat, p.lon];
}

function centroid(ring: [number, number][]): [number, number] {
  return [ring.reduce((s, p) => s + p[0], 0) / ring.length, ring.reduce((s, p) => s + p[1], 0) / ring.length];
}

/** One parcel in the list: badge, calculated vs supplied values, provenance, actions. */
function ParcelCard({ parcel: p, selected, current, onShow, onUse }: { parcel: Parcel; selected: boolean; current: boolean; onShow: () => void; onUse: () => void }) {
  const c = p.calculated;
  const sup = p.supplied;
  const supplied = [sup.parcelNumber && `No. ${sup.parcelNumber}`, sup.areaM2 && `${sup.areaM2} m²`, sup.frontageM && `frontage ${sup.frontageM.toFixed(2)} m`, sup.depthM && `depth ${sup.depthM.toFixed(2)} m`].filter(Boolean);
  return (
    <div className={`${styles.card} ${selected ? styles.selected : ""}`} data-testid={`parcel-${p.id}`}>
      <span className={styles.badge} style={{ background: STATUS_COLOR[p.status] }}>
        {statusBadge(p.status)}
      </span>
      <p>
        <b>{p.label}</b>
      </p>
      <p className={styles.hint}>
        Area {c.areaM2.toFixed(1)} m² · approx. {c.approxWidthM.toFixed(1)} × {c.approxDepthM.toFixed(1)} m <i>(calculated from the boundary)</i>
        {c.parts > 1 && ` · ${c.parts} parts`}
      </p>
      {supplied.length > 0 && (
        <p className={styles.hint}>
          {suppliedLabel(p.status)}: {supplied.join(" · ")}
        </p>
      )}
      <p className={styles.hint}>
        Source: {p.provenance.dataset}
        {p.provenance.sourceId ? ` · id ${p.provenance.sourceId}` : ""}
        {p.provenance.version ? ` · v${p.provenance.version}` : ""}
        {p.provenance.retrievedAt ? ` · ${p.provenance.retrievedAt.slice(0, 10)}` : ""} · {p.provenance.authoritative ? "authoritative" : "not authoritative"}
      </p>
      {p.notes && <p className={styles.hint}>{p.notes}</p>}
      <div className={styles.row}>
        <button type="button" onClick={onShow} data-testid={`parcel-show-${p.id}`}>
          Show on map
        </button>
        {current ? (
          <span className={styles.hint}>Current site ✓</span>
        ) : (
          <button type="button" className={styles.primary} onClick={onUse} data-testid={`parcel-use-${p.id}`}>
            Use this lot → 3D
          </button>
        )}
      </div>
    </div>
  );
}
