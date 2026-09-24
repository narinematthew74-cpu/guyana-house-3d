"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import type * as Leaflet from "leaflet";
import type { ProjectModel } from "@/lib/projectModel";
import { sitePlacement } from "@/lib/projectModel";
import { GUYANA_BOUNDS, type LatLon, compassPoint, siteToGeo } from "@/lib/geo";
import { type ParcelRecord, DemoParcelProvider, parcelBadge, parcelBoundaryGeo } from "@/lib/parcels";
import { footprintInSite } from "@/lib/placement";
import { type GeocodeResponse, type PlaceResult, QUICK_PLACES, normalizeQuery } from "@/lib/geocode";
import { mapConfig } from "@/lib/mapConfig";
import styles from "./MapView.module.css";

type LeafletModule = typeof Leaflet;
interface LeafletHandle {
  L: LeafletModule;
  map: Leaflet.Map;
  layers: Leaflet.LayerGroup;
  search: Leaflet.LayerGroup;
}

const parcelProvider = new DemoParcelProvider();
const DEMO_COLOR = "#c45c00";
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
  onUseParcel: (p: ParcelRecord) => void;
  onUseLocalSite: () => void;
  onOpen3D: () => void;
  canUseLocalSite: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const leaflet = useRef<LeafletHandle | null>(null);
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [parcels, setParcels] = useState<ParcelRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(project.site.parcel?.id ?? null);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [search, setSearch] = useState<GeocodeResponse | null>(null);

  const site = project.site;
  const currentParcelId = site.parcel?.id ?? null;
  const selected = parcels.find((p) => p.id === selectedId) ?? null;

  useEffect(() => {
    let cancelled = false;
    void parcelProvider.list().then((list) => {
      if (!cancelled) setParcels(list);
    });
    return () => {
      cancelled = true;
    };
  }, []);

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
        setReady(true);
      })
      .catch((e: unknown) => {
        if (!cancelled) setMapError(e instanceof Error ? e.message : "The map library failed to load.");
      });
    return () => {
      cancelled = true;
      map?.remove();
      leaflet.current = null;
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

    for (const p of parcels) {
      if (p.id === currentParcelId) continue; // drawn below as the current site
      const ring = parcelBoundaryGeo(p).map(toLL);
      const isSel = p.id === selectedId;
      const poly = L.polygon(ring, {
        color: DEMO_COLOR,
        weight: isSel ? 3 : 2,
        dashArray: "6 4",
        fillOpacity: isSel ? 0.25 : 0.12,
      }).addTo(layers);
      poly.bindTooltip(`${p.id} · ${parcelBadge(p.status)}`, { permanent: isSel, direction: "top", className: styles.tooltip });
      poly.on("click", () => setSelectedId(p.id));
      // A dot that stays visible when zoomed out too far to see the lot.
      const c = centroid(ring);
      L.circleMarker(c, { radius: 7, color: "#fff", weight: 2, fillColor: DEMO_COLOR, fillOpacity: 1 })
        .addTo(layers)
        .on("click", () => {
          setSelectedId(p.id);
          h.map.flyToBounds(L.latLngBounds(ring), { maxZoom: 20, padding: [60, 60] });
        });
    }

    if (site.location && site.orientation) {
      const loc = site.location;
      const orientation = site.orientation;
      const lot = site.lot.polygon.map((q) => toLL(siteToGeo(q, loc, orientation)));
      const lotLayer = L.polygon(lot, { color: SITE_COLOR, weight: 3, fillOpacity: 0.1 }).addTo(layers);
      const label = site.parcel ? `${site.parcel.id} · ${parcelBadge(site.parcel.status)} · your site` : "Your site";
      lotLayer.bindTooltip(label, { permanent: true, direction: "top", className: styles.tooltip });
      const footprint = footprintInSite(project.house, sitePlacement(site)).map((q) => toLL(siteToGeo(q, loc, orientation)));
      L.polygon(footprint, { color: "#ffffff", weight: 2, fillColor: "#1f6f5c", fillOpacity: 0.7 }).addTo(layers);
      L.circleMarker(centroid(lot), { radius: 7, color: "#1c1f23", weight: 2, fillColor: SITE_COLOR, fillOpacity: 1 }).addTo(layers);
    }
  }, [ready, parcels, selectedId, currentParcelId, site, project.house]);

  const flyToParcel = (p: ParcelRecord) => {
    setSelectedId(p.id);
    const h = leaflet.current;
    if (h) h.map.flyToBounds(h.L.latLngBounds(parcelBoundaryGeo(p).map(toLL)), { maxZoom: 20, padding: [60, 60] });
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

        <section>
          <h2 className={styles.heading}>Your site</h2>
          {site.parcel ? (
            <div className={styles.card}>
              <span className={site.parcel.status === "official" ? styles.badgeOfficial : styles.badgeDemo}>
                {parcelBadge(site.parcel.status)}
              </span>
              <p>
                <b>{site.parcel.label}</b>
              </p>
              <p className={styles.hint}>House footprint shown in green. Move or turn it in the 3D view.</p>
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
              The current project uses a local sample lot with no map location. Pick a parcel below to place the house on the map.
            </p>
          )}
        </section>

        <section>
          <h2 className={styles.heading}>Parcels</h2>
          <p className={styles.hint}>{parcelProvider.name}</p>
          {parcels.map((p) => (
            <div key={p.id} className={`${styles.card} ${p.id === selectedId ? styles.selected : ""}`} data-testid={`parcel-${p.id}`}>
              <span className={p.status === "official" ? styles.badgeOfficial : styles.badgeDemo}>{parcelBadge(p.status)}</span>
              <p>
                <b>{p.label}</b>
              </p>
              <p className={styles.hint}>
                {p.frontage?.toFixed(2)} × {p.depth?.toFixed(2)} m · front faces {compassPoint(p.orientation.frontBearing)} (
                {p.orientation.frontBearing}°)
              </p>
              <p className={styles.hint}>{p.notes}</p>
              <div className={styles.row}>
                <button type="button" onClick={() => flyToParcel(p)} data-testid={`parcel-show-${p.id}`}>
                  Show on map
                </button>
                {p.id === currentParcelId ? (
                  <span className={styles.hint}>Current site ✓</span>
                ) : (
                  <button type="button" className={styles.primary} onClick={() => onUseParcel(p)} data-testid={`parcel-use-${p.id}`}>
                    Use this lot → 3D
                  </button>
                )}
              </div>
            </div>
          ))}
          <p className={styles.hint} data-testid="official-data-note">
            No official Guyana parcel data is connected. Real lot boundaries (e.g. from GL&amp;SC or CH&amp;PA) need an
            authorised data source.
          </p>
        </section>
      </aside>

      <div className={styles.stage}>
        <div ref={containerRef} className={styles.map} data-testid="map" />
        {selected && selected.status !== "official" && (
          <div className={styles.banner} role="note" data-testid="demo-banner">
            <b>DEMO LOCATION</b> — {selected.id} is test data, not a surveyed or government-allocated parcel.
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
