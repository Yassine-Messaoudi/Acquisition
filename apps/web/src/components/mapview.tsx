"use client";
// Leaflet map with OpenStreetMap tiles. Loaded only in the browser (see app/(app)/map/page.tsx).
// Markers are SVG so they can animate (CSS classes mk, mk-in, mk-pulse, mk-saved in globals.css).
// Nearby points are grouped into numbered circles whose ring shows the share of red / orange / green / grey.
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

export type MapPoint = { key: string; lat: number; lon: number; color: string; cls: string; label: string; status: string; mine?: boolean; selected?: boolean };
export type Bounds = { south: number; west: number; north: number; east: number };
export type View = { lat: number; lon: number; zoom: number; seq: number; bounds?: Bounds | null };

const RING: Record<string, string> = { none: "#d92d20", social: "#e8890b", listed: "#12a160", unknown: "#98a2b3" };
const SELECTED = "#315de8";
const SAVED = "#0e9f6e";
const CLUSTER_PX = 72;      // points closer than this (in screen pixels) are grouped
const CLUSTER_UNTIL = 16;   // from this zoom on, every point is drawn on its own
const MIN_GROUP = 4;        // smaller groups are drawn as separate dots
const MINE_PX = 14;         // saved prospects closer than this would hide one another
const REVEAL_MS = 520;      // the whole emergence lasts at most this long, whatever the number of results
const FOCUS_S = 0.6;

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
const reduced = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function clusterIcon(members: MapPoint[], delay: number | null) {
  const n = members.length;
  let acc = 0;
  const stops = ["none", "social", "listed", "unknown"].map((c) => {
    const share = (members.filter((m) => m.cls === c).length / n) * 100;
    const s = `${RING[c]} ${acc}% ${acc + share}%`;
    acc += share;
    return s;
  }).join(", ");
  const size = n < 10 ? 30 : n < 50 ? 34 : n < 200 ? 40 : 46;
  const red = members.filter((m) => m.cls === "none").length;
  const leads = red + members.filter((m) => m.cls === "social").length;
  const style = `width:${size}px;height:${size}px;background:conic-gradient(${stops})${delay === null ? "" : `;animation-delay:${delay}ms`}`;
  // Groups with no lead at all (every business already has a website, or is unchecked) step back visually.
  const cls = `cluster${leads === 0 ? " calm" : ""}${delay === null ? "" : " in"}`;
  return L.divIcon({
    className: "cluster-icon",
    iconSize: [size, size],
    html: `<div class="${cls}" style="${style}"><span>${n}</span>${red ? `<b title="no website">${red}</b>` : ""}</div>`,
  });
}

export default function MapView({ points, view, clean, searching, searchArea, revealSeq, onSelect, onBounds }: {
  points: MapPoint[]; view: View; clean: boolean; searching: boolean; searchArea: Bounds | null; revealSeq: number;
  onSelect: (key: string) => void; onBounds: (b: Bounds) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const fx = useRef<L.LayerGroup | null>(null);
  const renderer = useRef<L.SVG | null>(null);
  const area = useRef<L.Rectangle | null>(null);
  const cb = useRef({ onSelect, onBounds });
  cb.current = { onSelect, onBounds };
  const pts = useRef(points);
  pts.current = points;
  const reveal = useRef({ seq: revealSeq, shown: 0 });
  reveal.current.seq = revealSeq;
  const mineBefore = useRef<Set<string> | null>(null);
  const selectedBefore = useRef<string | null>(null);

  const draw = () => {
    const m = map.current, g = layer.current, r = renderer.current, f = fx.current;
    if (!m || !g || !r || !f) return;
    g.clearLayers();
    // Emergence: only once per new set of results, rippling outward from the centre of the view.
    const emerging = reveal.current.seq !== reveal.current.shown && !reduced();
    reveal.current.shown = reveal.current.seq;
    const c = m.latLngToContainerPoint(m.getCenter());
    const size = m.getSize();
    const maxDist = Math.hypot(size.x, size.y) / 2 || 1;
    const delayFor = (lat: number, lon: number) => {
      const p = m.latLngToContainerPoint([lat, lon]);
      return Math.round(Math.min(1, Math.hypot(p.x - c.x, p.y - c.y) / maxDist) * (REVEAL_MS - 200));
    };

    // Drawn back to front: businesses with a website, unchecked, social only, no website (leads), prospects, the selection.
    const rank = (p: MapPoint) => p.selected ? 9 : p.mine ? 8 : ({ listed: 0, unknown: 1, social: 2, none: 3 }[p.cls] ?? 1);
    const list = [...pts.current].sort((a, b) => rank(a) - rank(b));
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
        const mk = L.marker([lat, lon], { icon: clusterIcon(members, emerging ? delayFor(lat, lon) : null), keyboard: false });
        const red = members.filter((p) => p.cls === "none").length;
        mk.bindTooltip(`<strong>${members.length} businesses</strong><br><span class="tip-cls"><i style="background:${RING.none}"></i>${red} with no website listed</span><br><span class="tip-hint">Click to zoom in</span>`,
          { direction: "top", offset: [0, -16] });
        mk.on("click", () => m.flyToBounds(L.latLngBounds(members.map((p) => [p.lat, p.lon] as [number, number])).pad(0.3),
          { maxZoom: CLUSTER_UNTIL + 1, duration: reduced() ? 0 : FOCUS_S }));
        mk.addTo(g);
      }
    }

    // Saved prospects are never folded into result groups, but several in the same street stack into what looks
    // like one dot when zoomed out: below CLUSTER_UNTIL, prospects closer than MINE_PX share one numbered marker.
    if (m.getZoom() < CLUSTER_UNTIL) {
      const piles: MapPoint[][] = [];
      for (const p of singles.filter((s) => s.mine && !s.selected)) {
        const at = m.latLngToContainerPoint([p.lat, p.lon]);
        const pile = piles.find((g) => at.distanceTo(m.latLngToContainerPoint([g[0].lat, g[0].lon])) < MINE_PX);
        if (pile) pile.push(p); else piles.push([p]);
      }
      for (const pile of piles.filter((g) => g.length > 1)) {
        for (const p of pile) singles.splice(singles.indexOf(p), 1);
        const lat = pile.reduce((s, p) => s + p.lat, 0) / pile.length;
        const lon = pile.reduce((s, p) => s + p.lon, 0) / pile.length;
        const size = pile.length < 10 ? 24 : 28;
        const mk = L.marker([lat, lon], {
          keyboard: false, zIndexOffset: 500,
          icon: L.divIcon({ className: "cluster-icon", iconSize: [size, size],
            html: `<div class="cluster mine${emerging ? " in" : ""}" style="width:${size}px;height:${size}px"><span>${pile.length}</span></div>` }),
        });
        const names = pile.slice(0, 6).map((p) => esc(p.label)).join("<br>") + (pile.length > 6 ? `<br>and ${pile.length - 6} more` : "");
        mk.bindTooltip(`<strong>${pile.length} of your prospects</strong><br>${names}<br><span class="tip-hint">Click to zoom in</span>`, { direction: "top", offset: [0, -12] });
        mk.on("click", () => m.flyToBounds(L.latLngBounds(pile.map((p) => [p.lat, p.lon] as [number, number])).pad(0.3),
          { maxZoom: CLUSTER_UNTIL + 1, duration: reduced() ? 0 : FOCUS_S }));
        mk.addTo(g);
      }
    }

    const firstDraw = mineBefore.current === null;
    const before = mineBefore.current || new Set<string>();
    for (const p of singles) {
      // Leads (no website, social page only) are the larger, shadowed dots; businesses that already have a
      // website, or are unchecked, are small and slightly see-through so they do not drown the leads.
      const lead = p.cls === "none" || p.cls === "social";
      const radius = p.selected ? 9 : p.mine ? 7.5 : p.cls === "none" ? 7 : lead ? 6 : 4.5;
      const mk = L.circleMarker([p.lat, p.lon], {
        renderer: r, radius, fillColor: p.color, fillOpacity: lead || p.mine || p.selected ? 1 : 0.8,
        color: p.selected ? SELECTED : p.mine ? "#111318" : "#ffffff", weight: p.selected ? 3 : p.mine ? 2.5 : lead ? 2 : 1.25,
        className: `mk${lead || p.mine ? " lead" : ""}${p.mine && !p.selected ? " mine" : ""}${emerging ? " mk-in" : ""}`,
      });
      mk.bindTooltip(`<strong>${esc(p.label)}</strong><br><span class="tip-cls"><i style="background:${p.color}"></i>${esc(p.status)}${p.mine ? " · prospect" : ""}</span>`,
        { direction: "top", offset: [0, -8] });
      mk.on("click", () => cb.current.onSelect(p.key));
      mk.addTo(g);
      if (emerging) { const el = mk.getElement() as SVGElement | undefined; if (el) el.style.animationDelay = `${delayFor(p.lat, p.lon)}ms`; }
      if (reduced()) continue;
      // A business that has just become a prospect (confirmed by the server): a green ring settles onto it, once.
      if (p.mine && !firstDraw && !emerging && !before.has(p.key)) {
        const ring = L.circleMarker([p.lat, p.lon], { renderer: r, radius: radius + 4, fill: false, color: SAVED, weight: 2, className: "mk-saved", interactive: false });
        ring.addTo(f);
        window.setTimeout(() => ring.remove(), 900);
      }
      // A newly selected business pulses outward once; afterwards its ring marks it, not a running animation.
      if (p.selected && selectedBefore.current !== p.key) {
        const pulse = L.circleMarker([p.lat, p.lon], { renderer: r, radius, fillColor: SELECTED, fillOpacity: 0.25, color: SELECTED, weight: 1.5, className: "mk-pulse", interactive: false });
        pulse.addTo(f);
        window.setTimeout(() => pulse.remove(), 1000);
      }
    }
    mineBefore.current = new Set(pts.current.filter((p) => p.mine).map((p) => p.key));
    selectedBefore.current = pts.current.find((p) => p.selected)?.key || null;
  };

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { zoomControl: false, fadeAnimation: false }).setView([view.lat, view.lon], view.zoom);
    L.control.zoom({ position: "bottomleft" }).addTo(m);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin", // OpenStreetMap refuses tiles without a Referer (tile usage policy)
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors',
    }).addTo(m);
    renderer.current = L.svg({ padding: 0.5 });
    fx.current = L.layerGroup().addTo(m);
    layer.current = L.layerGroup().addTo(m);
    const report = () => {
      const b = m.getBounds();
      cb.current.onBounds({ south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast() });
    };
    m.on("moveend", report);
    m.on("zoomend", draw);
    report();
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize({ pan: false }));
    ro.observe(box.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Geographic focus: an eased camera move; a drag or a wheel turn by the user interrupts it (Leaflet stops the flight).
  useEffect(() => {
    const m = map.current;
    if (!m || view.seq === 0) return;
    // Reduced motion, or a page in the background (animation frames paused, a flight would never land): jump.
    if (reduced() || document.hidden) {
      if (view.bounds) m.fitBounds([[view.bounds.south, view.bounds.west], [view.bounds.north, view.bounds.east]], { maxZoom: 15, animate: false });
      else m.setView([view.lat, view.lon], view.zoom, { animate: false });
      return;
    }
    const opts = { duration: FOCUS_S, easeLinearity: 0.2 };
    // Long flights scale the marker layer enormously mid-way: let markers fade out and come back when the camera lands.
    const c = m.getContainer();
    c.classList.add("flying");
    m.once("moveend", () => c.classList.remove("flying"));
    if (view.bounds) m.flyToBounds([[view.bounds.south, view.bounds.west], [view.bounds.north, view.bounds.east]], { ...opts, maxZoom: 15 });
    else m.flyTo([view.lat, view.lon], view.zoom, opts);
  }, [view.seq]); // eslint-disable-line react-hooks/exhaustive-deps

  // Search activation: a dashed outline of the exact area being searched, only while the search runs.
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    if (searching && searchArea) {
      area.current?.remove();
      area.current = L.rectangle([[searchArea.south, searchArea.west], [searchArea.north, searchArea.east]], {
        color: SELECTED, weight: 1.5, opacity: 0.85, fillColor: SELECTED, fillOpacity: 0.035, interactive: false, className: "search-area",
      }).addTo(m);
    } else if (area.current) {
      const rect = area.current;
      area.current = null;
      (rect.getElement() as SVGElement | undefined)?.classList.add("done");
      window.setTimeout(() => rect.remove(), 620);
    }
  }, [searching, searchArea]);

  useEffect(draw, [points, revealSeq]); // eslint-disable-line react-hooks/exhaustive-deps

  const frac = typeof window !== "undefined" && window.devicePixelRatio % 1 !== 0;
  return <div ref={box} className={`mapbox${clean ? " map-clean" : ""}${frac ? " frac-dpr" : ""}`} role="region" aria-label="Map" />;
}
