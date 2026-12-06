"use client";
// The Clientward map: MapLibre GL with OpenFreeMap vector tiles (OpenStreetMap data, free, no key, commercial use
// allowed), restyled into Clientward's own cartography: warm ivory in the light theme, charcoal in the dark one.
// The colours are set on the vector layers themselves (no image filters), so roads, water and labels stay crisp.
// Businesses are GPU-drawn circles; nearby results merge into numbered clusters whose red tab counts the ones
// with no website listed. Loaded only in the browser (see app/(app)/map/page.tsx).
import maplibregl, { type ExpressionSpecification, type GeoJSONSource, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";

export type MapPoint = { key: string; lat: number; lon: number; color: string; cls: string; label: string; status: string; mine?: boolean; selected?: boolean };
export type Bounds = { south: number; west: number; north: number; east: number };
export type View = { lat: number; lon: number; zoom: number; seq: number; bounds?: Bounds | null };
export type Inset = { top: number; right: number; bottom: number; left: number };
type Theme = "light" | "dark";

const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
// The tile source credits OpenFreeMap, OpenMapTiles and OpenStreetMap itself; this adds the wording OpenStreetMap asks for.
const ATTRIBUTION = ['<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>'];
const CLASS_COLOR: Record<string, string> = { none: "#e0362c", social: "#e8890b", listed: "#2e9e6a", unknown: "#9aa1ab" };
const ACCENT = "#155dfc";
const SAVED = "#2e9e6a";
const REVEAL_MS = 760;   // the whole emergence, whatever the number of results
const FOCUS_MS = 700;    // geographic camera moves
const CLUSTER_UNTIL = 15;

// Base cartography, layer by layer (ids from the OpenFreeMap Positron style).
const CARTO: Record<Theme, { fill: Record<string, string>; line: Record<string, string>; bg: string; label: string; halo: string; road: string; water: string }> = {
  light: {
    bg: "#f2f1eb",
    fill: { park: "#e3e9da", landcover_wood: "#dbe3d1", landuse_residential: "#ecebe4", water: "#c4d5e1", building: "#e6e4dc", "aeroway-area": "#ebeae3",
      road_area_pier: "#f2f1eb", landcover_ice_shelf: "#f7f7f4", landcover_glacier: "#f7f7f4" },
    line: { waterway: "#b4c9d9", road_pier: "#f2f1eb", highway_path: "#faf9f5", highway_minor: "#ffffff", highway_major_casing: "#d8d5cb", highway_major_inner: "#ffffff",
      highway_major_subtle: "#e0ddd3", highway_motorway_casing: "#d1cdc0", highway_motorway_inner: "#fffdf6", highway_motorway_subtle: "#dbd7cc",
      highway_motorway_bridge_casing: "#d1cdc0", highway_motorway_bridge_inner: "#fffdf6", tunnel_motorway_casing: "#dcd9cf", tunnel_motorway_inner: "#f3f2ec",
      railway: "#d4d1c8", railway_transit: "#d4d1c8", railway_service: "#dcd9d0", railway_dashline: "#f7f6f1", railway_transit_dashline: "#f7f6f1",
      railway_service_dashline: "#f7f6f1", "aeroway-runway": "#ffffff", "aeroway-runway-casing": "#dcd9d0", "aeroway-taxiway": "#e2dfd6",
      boundary_2: "#b2afa5", boundary_3: "#c6c3b9", boundary_disputed: "#b2afa5" },
    label: "#2a2d33", halo: "#f5f4ef", road: "#7c8189", water: "#57758e",
  },
  dark: {
    bg: "#16181b",
    fill: { park: "#1a201c", landcover_wood: "#19201a", landuse_residential: "#1a1c1f", water: "#0e1a25", building: "#202227", "aeroway-area": "#1c1e22",
      road_area_pier: "#16181b", landcover_ice_shelf: "#1e2024", landcover_glacier: "#1e2024" },
    line: { waterway: "#16293a", road_pier: "#16181b", highway_path: "#222529", highway_minor: "#292c31", highway_major_casing: "#1c1e22", highway_major_inner: "#353940",
      highway_major_subtle: "#292c31", highway_motorway_casing: "#1c1e22", highway_motorway_inner: "#434850", highway_motorway_subtle: "#2c2f35",
      highway_motorway_bridge_casing: "#1c1e22", highway_motorway_bridge_inner: "#434850", tunnel_motorway_casing: "#1c1e22", tunnel_motorway_inner: "#25282d",
      railway: "#2c2f35", railway_transit: "#2c2f35", railway_service: "#2a2d32", railway_dashline: "#16181b", railway_transit_dashline: "#16181b",
      railway_service_dashline: "#16181b", "aeroway-runway": "#2c2f35", "aeroway-runway-casing": "#1c1e22", "aeroway-taxiway": "#26292e",
      boundary_2: "#4a4e56", boundary_3: "#3c4047", boundary_disputed: "#4a4e56" },
    label: "#c9cbd0", halo: "#16181b", road: "#8a8f98", water: "#6d8ba4",
  },
};

let base: Promise<StyleSpecification> | null = null;
const loadBase = () => (base ??= fetch(STYLE_URL).then((r) => {
  if (!r.ok) throw new Error(`map style ${r.status}`);
  return r.json();
}).catch((e) => { base = null; throw e; }));

function cartoPaint(layerId: string, type: string, theme: Theme): Record<string, string> {
  const c = CARTO[theme];
  if (type === "background") return { "background-color": c.bg };
  if (type === "fill" && c.fill[layerId]) return layerId === "building" ? { "fill-color": c.fill[layerId], "fill-outline-color": theme === "light" ? "#d9d6cd" : "#26292e" } : { "fill-color": c.fill[layerId] };
  if (type === "line" && c.line[layerId]) return { "line-color": c.line[layerId] };
  if (type === "symbol") return { "text-color": /water/.test(layerId) ? c.water : /highway/.test(layerId) ? c.road : c.label, "text-halo-color": c.halo };
  return {};
}

function themedStyle(s: StyleSpecification, theme: Theme): StyleSpecification {
  const copy: StyleSpecification = JSON.parse(JSON.stringify(s));
  copy.layers = copy.layers.filter((l) => !/shield/.test(l.id));
  for (const l of copy.layers) Object.assign(((l as any).paint ??= {}), cartoPaint(l.id, l.type, theme));
  return copy;
}

// ---- business layers -------------------------------------------------------------------------------------------
// Emergence factor: 0 → 1 per feature, delayed by its distance from the centre (d, 0..1). T is the animation clock.
const grow = (T: number): ExpressionSpecification => ["min", 1, ["max", 0, ["/", ["-", T, ["*", ["coalesce", ["get", "d"], 0], 0.45]], 0.55]]];
const RADIUS: ExpressionSpecification = ["match", ["get", "cls"], "none", 6.5, "social", 5.5, 4.2];
const CL_RADIUS: ExpressionSpecification = ["step", ["get", "point_count"], 15, 10, 17.5, 50, 21, 200, 25];

function overlay(theme: Theme) {
  const surface = theme === "light" ? "#ffffff" : "#24272c";
  const ink = theme === "light" ? "#17191d" : "#f1f0ea";
  const color: ExpressionSpecification = ["match", ["get", "cls"], "none", CLASS_COLOR.none, "social", CLASS_COLOR.social, "listed", CLASS_COLOR.listed, CLASS_COLOR.unknown];
  const ptOpacity: ExpressionSpecification = ["match", ["get", "cls"], "none", 1, "social", 1, 0.86];
  return {
    surface, ink, ptOpacity,
    pt: { "circle-color": color, "circle-stroke-color": surface, "circle-stroke-width": ["match", ["get", "cls"], "none", 2, "social", 2, 1.25], "circle-opacity": ptOpacity },
    cl: { "circle-color": surface, "circle-stroke-color": ["case", [">", ["get", "lead"], 0], ink, theme === "light" ? "#b9b6ad" : "#4a4e56"], "circle-stroke-width": 1.5 },
    clText: { "text-color": ink },
    mine: { "circle-color": color, "circle-stroke-color": ink, "circle-stroke-width": 2.75 },
    mineCl: { "circle-color": ink, "circle-stroke-color": surface, "circle-stroke-width": 2 },
    mineClText: { "text-color": surface },
  };
}

function addOverlay(m: maplibregl.Map, theme: Theme) {
  const o = overlay(theme);
  const empty = { type: "FeatureCollection", features: [] } as GeoJSON.FeatureCollection;
  m.addSource("area", { type: "geojson", data: empty });
  m.addSource("biz", { type: "geojson", data: empty, cluster: true, clusterRadius: 52, clusterMaxZoom: CLUSTER_UNTIL, clusterMinPoints: 4,
    clusterProperties: {
      none: ["+", ["case", ["==", ["get", "cls"], "none"], 1, 0]],
      lead: ["+", ["case", ["any", ["==", ["get", "cls"], "none"], ["==", ["get", "cls"], "social"]], 1, 0]],
      d: ["min", ["coalesce", ["get", "d"], 0]],
    } });
  m.addSource("mine", { type: "geojson", data: empty, cluster: true, clusterRadius: 14, clusterMaxZoom: CLUSTER_UNTIL, clusterMinPoints: 2 });
  m.addSource("fx", { type: "geojson", data: empty });
  m.addSource("sel", { type: "geojson", data: empty });
  m.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": ACCENT, "fill-opacity": 0.04, "fill-opacity-transition": { duration: 350 } } as any });
  m.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": ACCENT, "line-width": 1.5, "line-dasharray": [3, 2.5], "line-opacity": 0.85, "line-opacity-transition": { duration: 350 } } as any });
  m.addLayer({ id: "pt", type: "circle", source: "biz", filter: ["!", ["has", "point_count"]], paint: { ...o.pt, "circle-radius": RADIUS } as any });
  m.addLayer({ id: "cl", type: "circle", source: "biz", filter: ["has", "point_count"], paint: { ...o.cl, "circle-radius": CL_RADIUS } as any });
  m.addLayer({ id: "cl-n", type: "symbol", source: "biz", filter: ["has", "point_count"],
    layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": ["Noto Sans Bold"], "text-size": 12.5, "text-allow-overlap": true, "text-ignore-placement": true },
    paint: o.clText });
  m.addLayer({ id: "cl-b", type: "circle", source: "biz", filter: ["all", ["has", "point_count"], [">", ["get", "none"], 0]],
    paint: { "circle-color": CLASS_COLOR.none, "circle-radius": 8.5, "circle-translate": [14, -13], "circle-stroke-color": o.surface, "circle-stroke-width": 1.75 } });
  m.addLayer({ id: "cl-bn", type: "symbol", source: "biz", filter: ["all", ["has", "point_count"], [">", ["get", "none"], 0]],
    layout: { "text-field": ["to-string", ["get", "none"]], "text-font": ["Noto Sans Bold"], "text-size": 10, "text-offset": [1.4, -1.3], "text-allow-overlap": true, "text-ignore-placement": true },
    paint: { "text-color": "#ffffff" } });
  m.addLayer({ id: "mine-cl", type: "circle", source: "mine", filter: ["has", "point_count"], paint: { ...o.mineCl, "circle-radius": 12 } });
  m.addLayer({ id: "mine-cl-n", type: "symbol", source: "mine", filter: ["has", "point_count"],
    layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": ["Noto Sans Bold"], "text-size": 11.5, "text-allow-overlap": true, "text-ignore-placement": true },
    paint: o.mineClText });
  m.addLayer({ id: "mine-pt", type: "circle", source: "mine", filter: ["!", ["has", "point_count"]], paint: { ...o.mine, "circle-radius": 7.5 } as any });
  m.addLayer({ id: "pt-hit", type: "circle", source: "biz", filter: ["!", ["has", "point_count"]], paint: { "circle-radius": 12, "circle-color": "#000", "circle-opacity": 0 } });
  m.addLayer({ id: "mine-hit", type: "circle", source: "mine", filter: ["!", ["has", "point_count"]], paint: { "circle-radius": 13, "circle-color": "#000", "circle-opacity": 0 } });
  m.addLayer({ id: "fx-ring", type: "circle", source: "fx", paint: { "circle-color": "rgba(0,0,0,0)", "circle-radius": 12, "circle-stroke-color": SAVED, "circle-stroke-width": 2.5, "circle-stroke-opacity": 0 } });
  m.addLayer({ id: "sel-halo", type: "circle", source: "sel", paint: { "circle-color": ACCENT, "circle-opacity": 0.12, "circle-radius": 16, "circle-stroke-color": ACCENT, "circle-stroke-width": 2 } });
  m.addLayer({ id: "sel-pt", type: "circle", source: "sel", paint: { "circle-color": ["get", "color"], "circle-radius": 8, "circle-stroke-color": o.surface, "circle-stroke-width": 2.5 } });
}

function restyle(m: maplibregl.Map, theme: Theme) {
  for (const l of m.getStyle().layers) for (const [k, v] of Object.entries(cartoPaint(l.id, l.type, theme))) m.setPaintProperty(l.id, k, v);
  const o = overlay(theme);
  const set = (id: string, p: Record<string, unknown>) => { for (const [k, v] of Object.entries(p)) m.setPaintProperty(id, k, v); };
  set("pt", o.pt); set("cl", o.cl); set("cl-n", o.clText); set("mine-pt", o.mine); set("mine-cl", o.mineCl); set("mine-cl-n", o.mineClText);
  set("cl-b", { "circle-stroke-color": o.surface }); set("sel-pt", { "circle-stroke-color": o.surface });
}

const fc = (features: GeoJSON.Feature[]): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features });
const reduced = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const still = () => reduced() || document.hidden;  // no frames run in a background tab: jump straight to the end state
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const themeNow = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

export default function MapView({ points, view, searching, searchArea, revealSeq, inset, onSelect, onBounds }: {
  points: MapPoint[]; view: View; searching: boolean; searchArea: Bounds | null; revealSeq: number; inset: Inset;
  onSelect: (key: string | null) => void; onBounds: (b: Bounds) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const cb = useRef({ onSelect, onBounds });
  cb.current = { onSelect, onBounds };
  const insetRef = useRef(inset);
  insetRef.current = inset;
  const shown = useRef({ reveal: revealSeq, mine: null as Set<string> | null, sel: null as string | null });
  const anim = useRef(0);

  // Create the map once.
  useEffect(() => {
    let dead = false;
    let ro: ResizeObserver | null = null;
    let mo: MutationObserver | null = null;
    loadBase().then((s) => {
      if (dead || !box.current) return;
      const theme = themeNow();
      const m = new maplibregl.Map({
        container: box.current, style: themedStyle(s, theme), center: [view.lon, view.lat], zoom: view.zoom,
        attributionControl: false, dragRotate: false, pitchWithRotate: false, maxPitch: 0, fadeDuration: 150,
      });
      m.touchZoomRotate.disableRotation();
      m.keyboard.disableRotation();
      m.addControl(new maplibregl.AttributionControl({ customAttribution: ATTRIBUTION }), "bottom-right");
      m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
      map.current = m;
      const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "cw-tip", maxWidth: "280px" });
      const report = () => {
        const b = m.getBounds();
        cb.current.onBounds({ south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() });
      };
      m.on("load", () => {
        addOverlay(m, theme);
        report();
        setReady(true);
      });
      m.on("moveend", report);
      const pointer = (on: boolean) => { m.getCanvas().style.cursor = on ? "pointer" : ""; };
      for (const id of ["pt-hit", "mine-hit", "sel-pt"]) {
        m.on("mouseenter", id, (e) => {
          pointer(true);
          const f = e.features?.[0];
          if (!f) return;
          const p = f.properties as any;
          tip.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
            .setHTML(`<strong>${esc(p.label)}</strong><span class="s"><i style="background:${p.color}"></i>${esc(p.status)}</span>`).addTo(m);
        });
        m.on("mouseleave", id, () => { pointer(false); tip.remove(); });
        m.on("click", id, (e) => { const k = e.features?.[0]?.properties?.key; if (k) cb.current.onSelect(k); });
      }
      for (const [id, src, what] of [["cl", "biz", "businesses"], ["mine-cl", "mine", "of your prospects"]] as const) {
        m.on("mouseenter", id, (e) => {
          pointer(true);
          const f = e.features?.[0];
          if (!f) return;
          const p = f.properties as any;
          const none = id === "cl" ? `<span class="s"><i style="background:${CLASS_COLOR.none}"></i>${p.none} with no website listed</span>` : "";
          tip.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number]).setHTML(`<strong>${p.point_count} ${what}</strong>${none}<span class="s">Click to zoom in</span>`).addTo(m);
        });
        m.on("mouseleave", id, () => { pointer(false); tip.remove(); });
        m.on("click", id, async (e) => {
          const f = e.features?.[0];
          if (!f) return;
          const z = await (m.getSource(src) as GeoJSONSource).getClusterExpansionZoom(f.properties!.cluster_id);
          m.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom: z + 0.4, duration: still() ? 0 : 500, padding: insetRef.current });
        });
      }
      // A click on empty map closes the inspector.
      m.on("click", (e) => {
        if (!m.getLayer("pt")) return;
        const hit = m.queryRenderedFeatures(e.point, { layers: ["pt-hit", "cl", "mine-hit", "mine-cl", "sel-pt", "cl-b"] });
        if (hit.length === 0) cb.current.onSelect(null);
      });
      ro = new ResizeObserver(() => m.resize());
      ro.observe(box.current);
      mo = new MutationObserver(() => { if (m.getLayer("pt")) restyle(m, themeNow()); });
      mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }).catch(() => setFailed("The map could not be loaded. Check the internet connection and reload the page."));
    return () => { dead = true; ro?.disconnect(); mo?.disconnect(); cancelAnimationFrame(anim.current); map.current?.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Geographic focus: an eased camera move that keeps the floating panels clear; any drag or wheel interrupts it.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready || view.seq === 0) return;
    const duration = still() ? 0 : FOCUS_MS;
    const padding = { ...insetRef.current, top: insetRef.current.top + 20, bottom: insetRef.current.bottom + 20 };
    if (view.bounds) m.fitBounds([[view.bounds.west, view.bounds.south], [view.bounds.east, view.bounds.north]], { maxZoom: 15, duration, padding });
    else m.flyTo({ center: [view.lon, view.lat], zoom: view.zoom, duration, curve: 1.3, padding, essential: false });
  }, [view.seq, ready]); // eslint-disable-line react-hooks/exhaustive-deps

  // The exact area being searched, outlined only while the search runs.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const src = m.getSource("area") as GeoJSONSource;
    if (searching && searchArea) {
      const { south: s, west: w, north: n, east: e } = searchArea;
      src.setData(fc([{ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } }]));
      m.setPaintProperty("area-line", "line-opacity", 0.85);
      m.setPaintProperty("area-fill", "fill-opacity", 0.04);
      return;
    }
    m.setPaintProperty("area-line", "line-opacity", 0);
    m.setPaintProperty("area-fill", "fill-opacity", 0);
    const t = window.setTimeout(() => src.setData(fc([])), 400);
    return () => window.clearTimeout(t);
  }, [searching, searchArea, ready]);

  // Data: results, prospects, selection. Only the sources change; layers stay.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const size = m.getContainer().getBoundingClientRect();
    const cpt = m.project(m.getCenter()), maxD = Math.hypot(size.width, size.height) / 2 || 1;
    const feat = (p: MapPoint, extra: Record<string, unknown> = {}): GeoJSON.Feature => ({
      type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
      properties: { key: p.key, cls: p.cls, label: p.label, status: p.status + (p.mine ? " · prospect" : ""), color: p.color, ...extra },
    });
    const emerging = shown.current.reveal !== revealSeq && !still();
    const dist = (p: MapPoint) => { const q = m.project([p.lon, p.lat]); return Math.min(1, Math.hypot(q.x - cpt.x, q.y - cpt.y) / maxD); };
    const sel = points.find((p) => p.selected) || null;
    (m.getSource("biz") as GeoJSONSource).setData(fc(points.filter((p) => !p.mine && !p.selected).map((p) => feat(p, { d: emerging ? dist(p) : 0 }))));
    (m.getSource("mine") as GeoJSONSource).setData(fc(points.filter((p) => p.mine && !p.selected).map((p) => feat(p))));
    (m.getSource("sel") as GeoJSONSource).setData(fc(sel ? [feat(sel)] : []));

    // Emergence: markers and clusters grow out of their real positions, rippling from the centre, once per new result set.
    if (shown.current.reveal !== revealSeq) {
      shown.current.reveal = revealSeq;
      if (emerging) {
        cancelAnimationFrame(anim.current);
        const t0 = performance.now();
        const o = overlay(themeNow());
        const frame = (now: number) => {
          if (!m.getLayer("pt")) return;
          const T = Math.min(1.0001, (now - t0) / REVEAL_MS);
          const g = grow(T);
          m.setPaintProperty("pt", "circle-radius", ["*", RADIUS, ["+", 0.3, ["*", 0.7, g]]]);
          m.setPaintProperty("pt", "circle-opacity", ["*", o.ptOpacity, g]);
          m.setPaintProperty("pt", "circle-stroke-opacity", g);
          m.setPaintProperty("cl", "circle-radius", ["*", CL_RADIUS, ["+", 0.3, ["*", 0.7, g]]]);
          m.setPaintProperty("cl", "circle-opacity", g);
          m.setPaintProperty("cl", "circle-stroke-opacity", g);
          for (const id of ["cl-n", "cl-bn"]) m.setPaintProperty(id, "text-opacity", g);
          m.setPaintProperty("cl-b", "circle-opacity", g);
          m.setPaintProperty("cl-b", "circle-stroke-opacity", g);
          if (T < 1) { anim.current = requestAnimationFrame(frame); return; }
          m.setPaintProperty("pt", "circle-radius", RADIUS);
          m.setPaintProperty("pt", "circle-opacity", o.ptOpacity);
          m.setPaintProperty("cl", "circle-radius", CL_RADIUS);
          for (const [id, k] of [["pt", "circle-stroke-opacity"], ["cl", "circle-opacity"], ["cl", "circle-stroke-opacity"], ["cl-n", "text-opacity"],
            ["cl-bn", "text-opacity"], ["cl-b", "circle-opacity"], ["cl-b", "circle-stroke-opacity"]]) m.setPaintProperty(id, k, 1);
        };
        anim.current = requestAnimationFrame(frame);
      }
    }

    // Selection: a precise ring settles onto the marker (once), and the camera nudges it out from under the panels.
    if (sel && shown.current.sel !== sel.key) {
      if (!still()) {
        const t0 = performance.now();
        const ring = (now: number) => {
          if (!m.getLayer("sel-halo")) return;
          const p = Math.min(1, (now - t0) / 280), e = 1 - Math.pow(1 - p, 3);
          m.setPaintProperty("sel-halo", "circle-radius", 8 + 8 * e);
          m.setPaintProperty("sel-halo", "circle-stroke-opacity", e);
          if (p < 1) requestAnimationFrame(ring);
        };
        requestAnimationFrame(ring);
      }
      const q = m.project([sel.lon, sel.lat]), i = insetRef.current, pad = 36;
      if (q.x < i.left + pad || q.x > size.width - i.right - pad || q.y < i.top + pad || q.y > size.height - i.bottom - pad)
        m.easeTo({ center: [sel.lon, sel.lat], padding: i, duration: still() ? 0 : 450 });
    }
    shown.current.sel = sel?.key || null;

    // A business that has just become a prospect (confirmed by the server): a green ring closes onto it, once.
    const mineNow = new Set(points.filter((p) => p.mine).map((p) => p.key.replace(/^m:/, "")));
    const before = shown.current.mine;
    const fresh = before ? points.filter((p) => p.mine && !before.has(p.key.replace(/^m:/, ""))) : [];
    shown.current.mine = mineNow;
    if (fresh.length && !still()) {
      (m.getSource("fx") as GeoJSONSource).setData(fc(fresh.map((p) => feat(p))));
      const t0 = performance.now();
      const settle = (now: number) => {
        if (!m.getLayer("fx-ring")) return;
        const p = Math.min(1, (now - t0) / 900);
        const e = 1 - Math.pow(1 - Math.min(1, p / 0.45), 3);
        m.setPaintProperty("fx-ring", "circle-radius", 22 - 10 * e);
        m.setPaintProperty("fx-ring", "circle-stroke-opacity", p < 0.45 ? e : 1 - (p - 0.45) / 0.55);
        if (p < 1) requestAnimationFrame(settle);
        else (m.getSource("fx") as GeoJSONSource).setData(fc([]));
      };
      requestAnimationFrame(settle);
    }
  }, [points, revealSeq, ready]);

  return (
    <div className="mapbox" role="region" aria-label="Map" style={{ position: "relative" }}>
      <div ref={box} style={{ position: "absolute", inset: 0 }} />
      {failed && <div className="mapbox-loading" style={{ position: "absolute", inset: 0 }} role="alert">{failed}</div>}
    </div>
  );
}
