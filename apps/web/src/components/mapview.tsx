"use client";
// Leaflet map with OpenStreetMap tiles. Loaded only in the browser (see app/(app)/map/page.tsx).
// Nearby points are grouped into numbered circles whose ring shows the share of red / orange / green / grey.
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

export type MapPoint = { key: string; lat: number; lon: number; color: string; cls: string; label: string; mine?: boolean; selected?: boolean };
export type Bounds = { south: number; west: number; north: number; east: number };
export type View = { lat: number; lon: number; zoom: number; seq: number; bounds?: Bounds | null };

const RING: Record<string, string> = { none: "#d92d20", social: "#f79009", listed: "#12b76a", unknown: "#98a2b3" };
const CLUSTER_PX = 64;     // points closer than this (in screen pixels) are grouped
const CLUSTER_UNTIL = 16;
const MIN_GROUP = 4;        // smaller groups are drawn as separate dots  // from this zoom on, every point is drawn on its own

function clusterIcon(members: MapPoint[]) {
  const n = members.length;
  const order = ["none", "social", "listed", "unknown"];
  let acc = 0;
  const stops = order.map((c) => {
    const share = (members.filter((m) => m.cls === c).length / n) * 100;
    const s = `${RING[c]} ${acc}% ${acc + share}%`;
    acc += share;
    return s;
  }).join(", ");
  const size = n < 10 ? 34 : n < 50 ? 40 : n < 200 ? 46 : 52;
  return L.divIcon({
    className: "cluster-icon",
    iconSize: [size, size],
    html: `<div class="cluster" style="width:${size}px;height:${size}px;background:conic-gradient(${stops})"><span>${n}</span></div>`,

  });
}

export default function MapView({ points, view, clean, onSelect, onBounds }: {
  points: MapPoint[]; view: View; clean: boolean;
  onSelect: (key: string) => void; onBounds: (b: Bounds) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const cb = useRef({ onSelect, onBounds });
  cb.current = { onSelect, onBounds };
  const pts = useRef(points);
  pts.current = points;

  const draw = () => {
    const m = map.current, g = layer.current;
    if (!m || !g) return;
    g.clearLayers();
    const list = [...pts.current].sort((a, b) => Number(!!a.selected) - Number(!!b.selected));
    const singles: MapPoint[] = [];
    if (m.getZoom() >= CLUSTER_UNTIL || list.length < 30) singles.push(...list);
    else {
      const cells = new Map<string, MapPoint[]>();
      for (const p of list) {
        if (p.selected || p.mine) { singles.push(p); continue; }
        const px = m.project([p.lat, p.lon], m.getZoom());
        const k = `${Math.floor(px.x / CLUSTER_PX)}:${Math.floor(px.y / CLUSTER_PX)}`;
        (cells.get(k) || cells.set(k, []).get(k)!).push(p);
      }
      for (const members of cells.values()) {
        if (members.length < MIN_GROUP) { singles.push(...members); continue; }
        const lat = members.reduce((s, p) => s + p.lat, 0) / members.length;
        const lon = members.reduce((s, p) => s + p.lon, 0) / members.length;
        const mk = L.marker([lat, lon], { icon: clusterIcon(members), keyboard: false });
        const red = members.filter((p) => p.cls === "none").length;
        mk.bindTooltip(`<strong>${members.length} shops</strong>, ${red} with no website listed<br><span class="tip-hint">Click to zoom in</span>`, { direction: "top", offset: [0, -14] });
        mk.on("click", () => m.fitBounds(L.latLngBounds(members.map((p) => [p.lat, p.lon] as [number, number])).pad(0.3),
          { maxZoom: CLUSTER_UNTIL + 1 }));
        mk.addTo(g);
      }
    }
    for (const p of singles) {
      const mk = L.circleMarker([p.lat, p.lon], {
        radius: p.selected ? 11 : p.mine ? 8 : 7, color: p.selected ? "#0b1220" : p.mine ? "#0b1220" : "#ffffff",
        weight: p.selected ? 3.5 : p.mine ? 2.5 : 2, fillColor: p.color, fillOpacity: 1,
      });
      mk.bindTooltip(`<strong>${p.label.replace(/</g, "&lt;")}</strong><br><span class="tip-hint">Click to see details</span>`,
        { direction: "top", offset: [0, -8] });
      mk.on("click", () => cb.current.onSelect(p.key));
      mk.addTo(g);
    }
  };

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { zoomControl: false, preferCanvas: true }).setView([view.lat, view.lon], view.zoom);
    L.control.zoom({ position: "bottomleft" }).addTo(m);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin", // OpenStreetMap refuses tiles without a Referer (tile usage policy)
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    const report = () => {
      const b = m.getBounds();
      cb.current.onBounds({ south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() });
    };
    m.on("moveend", report);
    m.on("zoomend", draw);
    report();
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(box.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || view.seq === 0) return;
    if (view.bounds) m.flyToBounds([[view.bounds.south, view.bounds.west], [view.bounds.north, view.bounds.east]], { duration: 0.8, maxZoom: 15 });
    else m.flyTo([view.lat, view.lon], view.zoom, { duration: 0.8 });
  }, [view.seq]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(draw, [points]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div ref={box} className={`mapbox${clean ? " map-clean" : ""}`} role="region" aria-label="Map" />;
}
