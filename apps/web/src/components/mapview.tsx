"use client";
// Leaflet map with OpenStreetMap tiles. Loaded only in the browser (see app/(app)/map/page.tsx).
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

export type MapPoint = { key: string; lat: number; lon: number; color: string; label: string; mine?: boolean; selected?: boolean };
export type Bounds = { south: number; west: number; north: number; east: number };

export default function MapView({ points, view, onSelect, onBounds }: {
  points: MapPoint[]; view: { lat: number; lon: number; zoom: number; seq: number };
  onSelect: (key: string) => void; onBounds: (b: Bounds) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const cb = useRef({ onSelect, onBounds });
  cb.current = { onSelect, onBounds };

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { zoomControl: true, preferCanvas: true }).setView([view.lat, view.lon], view.zoom);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    const report = () => {
      const b = m.getBounds();
      cb.current.onBounds({ south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() });
    };
    m.on("moveend", report);
    report();
    map.current = m;
    return () => { m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (map.current && view.seq > 0) map.current.flyTo([view.lat, view.lon], view.zoom, { duration: 0.8 });
  }, [view.seq]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const g = layer.current;
    if (!g) return;
    g.clearLayers();
    // Draw selected last so it sits on top.
    for (const p of [...points].sort((a, b) => Number(!!a.selected) - Number(!!b.selected))) {
      const mk = L.circleMarker([p.lat, p.lon], {
        radius: p.selected ? 10 : p.mine ? 8 : 6, color: p.selected ? "#111827" : p.mine ? "#1d2939" : "#ffffff",
        weight: p.selected ? 3 : p.mine ? 2.5 : 1.5, fillColor: p.color, fillOpacity: 0.95,
      });
      mk.bindTooltip(p.label, { direction: "top", offset: [0, -6] });
      mk.on("click", () => cb.current.onSelect(p.key));
      mk.addTo(g);
    }
  }, [points]);

  return <div ref={box} className="mapbox" role="region" aria-label="Map" />;
}
