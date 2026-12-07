"use client";
// Map workspace. The geography is the canvas; four regions float on it:
// command bar (where / country / business type / filters / Discover), system status, a business inspector that
// exists only while something is selected, and a results dock (collapsed, medium, expanded).
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { contactPriority, type Priority } from "@/lib/leadscore";
import { ActionButton } from "@/components/ui";
import { Icon } from "@/components/icons";
import { EnvPill, MailMode, useShell } from "@/components/shell";
import { AnimatedNumber } from "@/motion";
import type { Bounds, Inset, MapPoint, View } from "@/components/mapview";
import { COUNTRIES } from "./countries";

const MapView = dynamic(() => import("@/components/mapview"), { ssr: false, loading: () => <div className="mapbox mapbox-loading">Loading the map…</div> });

const MAX_SPAN = 0.6;
const ROW_H = 42;           // results table row height (px): only the rows in view are drawn
const ZOOM_SHIFT = 1;       // country table zooms were set for 256 px raster tiles; vector tiles use 512 px
const COLOR: Record<string, string> = { none: "#e0362c", social: "#e8890b", listed: "#2e9e6a", unknown: "#9aa1ab" };
const CLASS_LABEL: Record<string, string> = { none: "No website", social: "Social page only", listed: "Has a website", unknown: "Not checked" };
const CLASS_LONG: Record<string, string> = { none: "No website listed", social: "Only a social or booking page", listed: "Website listed", unknown: "Website not checked yet" };
const CLASS_NOTE: Record<string, string> = {
  none: "OpenStreetMap lists no website. A lead to check, not proof: search the name before relying on it.",
  social: "Only a social network or booking page is listed. Often a good candidate for a real website.",
  listed: "A website is listed in OpenStreetMap.",
  unknown: "The website has not been checked yet.",
};
const ORDER = ["none", "social", "listed", "unknown"];
const TOP_N = 20;
const TIER_LABEL: Record<Priority["tier"], string> = { high: "Contact first", medium: "Worth checking", low: "Low priority" };

type Place = { osm_ref: string; name: string; lat: number; lon: number; address: string | null; postal_code: string | null; city: string | null;
  country: string; phone: string | null; mobile?: string | null; email: string | null; website: string | null; website_class: string; opening_hours: string | null;
  activity: string | null; prospect_id: string | null };
type Mine = { id: string; name: string; lat: number; lon: number; stage: string; website_status: string; website_class: string;
  phone: string | null; city: string | null; activity: string | null };
type Found = { name: string; lat: number; lon: number; kind: string | null; bounds: Bounds | null };
type Dock = "collapsed" | "medium" | "expanded";
type Research = { score: number | null; max: number | null; coverage: number | null; nextAction: string | null; research: string; stage: string; evidence: number; contacts: number; calls: number };

const words = (s: string | null) => (s || "").replaceAll("_", " ");

function useSize(ref: React.RefObject<HTMLElement | null>) {
  const [size, setSize] = useState({ w: 1280, h: 800 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return size;
}

export default function MapPage() {
  const shell = useShell();
  const [country, setCountry] = useState("CH");
  const [category, setCategory] = useState("hairdresser");
  const [categories, setCategories] = useState<{ key: string; label: string }[]>([]);
  const [view, setView] = useState<View>({ lat: COUNTRIES.CH.c[0], lon: COUNTRIES.CH.c[1], zoom: COUNTRIES.CH.c[2] - ZOOM_SHIFT, seq: 0 });
  const [bounds, setBounds] = useState<Bounds | null>(null);
  const [places, setPlaces] = useState<Place[]>([]);
  const [meta, setMeta] = useState<{ truncated: boolean; label: string } | null>(null);
  const [mine, setMine] = useState<Mine[]>([]);
  const [show, setShow] = useState<Record<string, boolean>>({ none: true, social: true, listed: true, unknown: true });
  const [showMine, setShowMine] = useState(true);
  const [hideAdded, setHideAdded] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [justSaved, setJustSaved] = useState<Set<string>>(new Set());
  const [research, setResearch] = useState<Record<string, Research | "loading" | "error">>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [searched, setSearched] = useState<Bounds | null>(null);
  const [searchArea, setSearchArea] = useState<Bounds | null>(null);
  const [revealSeq, setRevealSeq] = useState(0);
  const [dock, setDock] = useState<Dock>("collapsed");
  const [pop, setPop] = useState<null | "where" | "filters">(null);
  const [sort, setSort] = useState<{ by: "priority" | "status" | "name"; dir: 1 | -1 }>({ by: "priority", dir: 1 });
  const [topOnly, setTopOnly] = useState(false);
  const [scrollTop, setScrollTop] = useState(0);
  const [bodyH, setBodyH] = useState(300);
  const [q, setQ] = useState("");
  const [placeQ, setPlaceQ] = useState("");  // the text last turned into a place
  const [found, setFound] = useState<Found[] | null>(null);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const autoSearch = useRef(false); // search once the map has finished moving to the chosen place
  const latest = useRef(0);         // only the newest search may update the screen
  const tableBody = useRef<HTMLDivElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const cmd = useRef<HTMLDivElement>(null);
  const size = useSize(root);

  useEffect(() => { api("/map/categories").then((c: any) => setCategories(c)).catch(() => {}); }, []);
  const span = bounds ? Math.max(bounds.north - bounds.south, bounds.east - bounds.west) : 99;
  const canSearch = span <= MAX_SPAN;

  const loadMine = async (b: Bounds | null = bounds) => {
    if (!b) return;
    try { setMine(((await api(`/map/prospects?${new URLSearchParams(Object.entries(b).map(([k, v]) => [k, String(v)]))}`)) as any).prospects); } catch { /* not essential */ }
  };
  useEffect(() => { const t = setTimeout(() => loadMine(), 300); return () => clearTimeout(t); }, [bounds]); // eslint-disable-line react-hooks/exhaustive-deps

  // Real elapsed time while OpenStreetMap answers (no invented progress).
  useEffect(() => {
    if (!busy) return;
    setElapsed(0);
    const t0 = Date.now();
    const id = window.setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  // Popovers close on an outside click or Escape; Escape also closes the inspector.
  useEffect(() => {
    const down = (e: MouseEvent) => { if (pop && cmd.current && !cmd.current.contains(e.target as Node)) setPop(null); };
    const key = (e: KeyboardEvent) => { if (e.key !== "Escape") return; if (pop) setPop(null); else setSelected(null); };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key); };
  }, [pop]);

  const go = (lat: number, lon: number, zoom: number, b?: Bounds | null) => setView((v) => ({ lat, lon, zoom, bounds: b || null, seq: v.seq + 1 }));
  const pickCountry = (c: string) => { setCountry(c); autoSearch.current = false; setFound(null); setPlaceError(null); const x = COUNTRIES[c].c; go(x[0], x[1], x[2] - ZOOM_SHIFT); };
  const goCity = (lat: number, lon: number, b?: Bounds | null) => {
    autoSearch.current = true;
    setPop(null);
    // A city's whole boundary can be larger than one search; centre on it at street level instead.
    const small = b && b.north - b.south <= MAX_SPAN * 0.9 && b.east - b.west <= MAX_SPAN * 0.9;
    go(lat, lon, 13.4, small ? b : null);
  };

  const search = async (cat: string = category, b: Bounds | null = bounds) => {
    if (!b || busy) return;
    const mineSeq = ++latest.current;
    setBusy(true); setError(null); setSearchArea(b); setPop(null);
    try {
      const qs = new URLSearchParams({ category: cat, country, ...Object.fromEntries(Object.entries(b).map(([k, v]) => [k, String(v)])) });
      const d: any = await api(`/map/search?${qs}`);
      if (mineSeq !== latest.current) return;
      setPlaces(d.places); setChecked(new Set()); setSelected(null); setSearched(b); setJustSaved(new Set());
      setMeta({ truncated: d.truncated, label: categories.find((c) => c.key === cat)?.label || cat });
      setRevealSeq((s) => s + 1); setScrollTop(0); setDock("collapsed");
      tableBody.current?.scrollTo({ top: 0 });
    } catch (e: any) {
      if (mineSeq !== latest.current) return;
      setError(e?.message || String(e)); setPlaces([]); setMeta(null); setSearched(null); setSelected(null);
    } finally { if (mineSeq === latest.current) setBusy(false); }
  };
  useEffect(() => {
    if (autoSearch.current && bounds && canSearch && categories.length) { autoSearch.current = false; search(); }
  }, [bounds, categories]); // eslint-disable-line react-hooks/exhaustive-deps

  const findPlace = async (text: string = q) => {
    setPlaceError(null); setFound(null); setPlaceQ(text);
    try {
      const r = (await api(`/map/place?${new URLSearchParams({ q: text, country })}`)) as Found[];
      if (r.length === 0) { setPlaceError(`Nothing found for “${text}” in ${COUNTRIES[country].name}.`); setPop("where"); }
      else if (r.length === 1) goCity(r[0].lat, r[0].lon, r[0].bounds);
      else { setFound(r); setPop("where"); }
    } catch (e: any) { setPlaceError(e?.message || String(e)); setPop("where"); }
  };
  // Discover: a newly typed place first takes the camera there (the search follows when it lands); otherwise search the view.
  const discover = () => {
    const text = q.trim();
    if (text.length >= 2 && text !== placeQ) findPlace(text);
    else if (canSearch) search();
    else setPop("where");
  };

  const select = (key: string | null) => { setSelected(key); setPop(null); };

  const add = async (refs: string[]) => {
    const d: any = await api("/map/add", { method: "POST", json: { osm_refs: refs, country } });
    // Only after the server confirms: mark the businesses as prospects (the marker gains its ring, counts update).
    setPlaces((ps) => ps.map((p) => (d.prospects[p.osm_ref] ? { ...p, prospect_id: d.prospects[p.osm_ref] } : p)));
    setJustSaved((s) => new Set([...s, ...Object.keys(d.prospects)]));
    setChecked(new Set());
    loadMine();
  };

  const rank = (c: string) => ORDER.indexOf(c);
  // Contact priority per business: plain rules over the facts the search returned (see lib/leadscore.ts).
  const prio = useMemo(() => new Map(places.map((p) => [p.osm_ref, contactPriority(p)])), [places]);
  const pr = (p: Place) => prio.get(p.osm_ref)!;
  // Highest priority first; businesses already saved go last.
  const byPriority = (a: Place, b: Place) => (+!!a.prospect_id - +!!b.prospect_id) || pr(b).score - pr(a).score || a.name.localeCompare(b.name);
  const visible = useMemo(() => {
    let list = places.filter((p) => show[p.website_class] && !(hideAdded && p.prospect_id));
    if (topOnly) { const top = new Set(list.filter((p) => !p.prospect_id).sort(byPriority).slice(0, TOP_N).map((p) => p.osm_ref)); list = list.filter((p) => top.has(p.osm_ref)); }
    return list.sort((a, b) => sort.by === "priority" ? byPriority(a, b) * sort.dir
      : sort.by === "status" ? (rank(a.website_class) - rank(b.website_class)) * sort.dir || a.name.localeCompare(b.name)
      : a.name.localeCompare(b.name) * sort.dir);
  }, [places, show, hideAdded, sort, topOnly, prio]); // eslint-disable-line react-hooks/exhaustive-deps
  const mineVisible = useMemo(() => {
    const placeRefs = new Set(places.map((p) => p.prospect_id).filter(Boolean));
    return showMine ? mine.filter((m) => show[m.website_class] && !placeRefs.has(m.id)) : [];
  }, [places, mine, show, showMine]);
  const points: MapPoint[] = useMemo(() => [
    ...visible.map((p) => ({ key: `p:${p.osm_ref}`, lat: p.lat, lon: p.lon, color: COLOR[p.website_class], cls: p.website_class, mine: !!p.prospect_id,
      label: p.name, status: CLASS_LONG[p.website_class], selected: selected === `p:${p.osm_ref}` })),
    ...mineVisible.map((m) => ({ key: `m:${m.id}`, lat: m.lat, lon: m.lon, color: COLOR[m.website_class], cls: m.website_class, mine: true,
      label: m.name, status: `${CLASS_LONG[m.website_class]} · ${words(m.stage)}`, selected: selected === `m:${m.id}` })),
  ], [visible, mineVisible, selected]);
  const counts: Record<string, number> = { none: 0, social: 0, listed: 0, unknown: 0 };
  places.forEach((p) => { counts[p.website_class] = (counts[p.website_class] || 0) + 1; });
  const sel = selected?.startsWith("p:") ? places.find((p) => `p:${p.osm_ref}` === selected) : null;
  const selMine = selected?.startsWith("m:") ? mine.find((m) => `m:${m.id}` === selected) : null;
  const toAdd = [...checked].filter((r) => !places.find((p) => p.osm_ref === r)?.prospect_id);
  const center = bounds ? { lat: (bounds.north + bounds.south) / 2, lon: (bounds.east + bounds.west) / 2 } : null;
  const moved = !!(searched && center && (center.lat < searched.south || center.lat > searched.north || center.lon < searched.west || center.lon > searched.east));
  const catLabel = (categories.find((c) => c.key === category)?.label || "").toLowerCase();
  const tick = (ref: string, on: boolean) => { const s = new Set(checked); if (on) { if (s.size < 50) s.add(ref); } else s.delete(ref); setChecked(s); };
  const inspecting = !!(sel || selMine);
  const prospectId = sel?.prospect_id || selMine?.id || null;
  const filtersOff = ORDER.filter((k) => !show[k]).length + (showMine ? 0 : 1) + (hideAdded ? 1 : 0);

  // Research already recorded for a saved prospect (score, next action, evidence): fetched when it is opened.
  useEffect(() => {
    if (!prospectId || research[prospectId]) return;
    setResearch((r) => ({ ...r, [prospectId]: "loading" }));
    api(`/opportunities/${prospectId}`).then((d: any) => {
      // Built here, not inside the state updater, so an unexpected response lands in .catch instead of breaking the page.
      const qr = d.qualification, o = d.opportunity;
      const info = {
        score: qr ? Number(qr.total_points) : null, max: qr ? Number(qr.max_points) : null, coverage: qr ? Number(qr.evidence_coverage) : null,
        nextAction: o.next_action || qr?.next_action || null, research: o.research_state, stage: o.sales_stage,
        evidence: (d.evidence || []).length, contacts: (d.contacts || []).length, calls: (d.contact_logs || []).length,
      };
      setResearch((r) => ({ ...r, [prospectId]: info }));
    }).catch(() => setResearch((r) => ({ ...r, [prospectId]: "error" })));
  }, [prospectId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Layout: the panels the camera must keep clear, and the dock height in each state.
  const phone = size.w <= 860;
  const wide = size.w > 1100;
  const dockH = places.length === 0 ? 0 : dock === "collapsed" ? (phone ? 64 : 76) : dock === "medium" ? (phone ? size.h * 0.52 : Math.min(size.h * 0.44, 420)) : size.h - (phone ? 84 : 116);
  const gap = phone ? 10 : 20;
  const inset: Inset = {
    top: phone ? 74 : 96, left: gap,
    right: inspecting && !phone ? (wide ? (size.w <= 1280 ? 392 : 424) : (size.w <= 1280 ? 372 : 404)) : gap,
    bottom: (inspecting && phone ? size.h * 0.6 : dockH ? dockH + gap : 0) + gap,
  };
  const cssVars = { "--ctrl-bottom": `${dockH ? dockH + gap + 12 : gap}px`, "--dock-space": `${!wide && dockH ? dockH + gap : 0}px` } as React.CSSProperties;

  // Selecting a marker brings its row into view in the results table.
  useEffect(() => {
    if (!sel || dock === "collapsed" || !tableBody.current) return;
    const i = visible.findIndex((p) => p.osm_ref === sel.osm_ref);
    if (i < 0) return;
    const el = tableBody.current, top = i * ROW_H, head = 40;
    if (top < el.scrollTop || top + ROW_H > el.scrollTop + el.clientHeight - head) el.scrollTo({ top: Math.max(0, top - el.clientHeight / 3), behavior: "smooth" });
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = tableBody.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBodyH(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, [dock !== "collapsed" && places.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const first = Math.max(0, Math.floor(scrollTop / ROW_H) - 8);
  const last = Math.min(visible.length, Math.ceil((scrollTop + bodyH) / ROW_H) + 8);
  const rows = visible.slice(first, last);
  const sortBy = (by: "priority" | "status" | "name") => setSort((s) => ({ by, dir: s.by === by ? (s.dir === 1 ? -1 : 1) : 1 }));
  const nextDock: Record<Dock, Dock> = { collapsed: "medium", medium: "expanded", expanded: "collapsed" };

  const note = busy ? (
    <div className="cw-note cw-surface" role="status"><span className="live" aria-hidden="true" />
      <span className="grow">Searching this area for {catLabel}… <span className="muted tnum">{elapsed}s</span>
        <span className="sub">OpenStreetMap usually answers in 10–40 s; when busy, up to a minute and a half.</span></span></div>
  ) : error ? (
    <div className="cw-note cw-surface error" role="alert"><span className="grow">{error}</span>{canSearch && <button className="btn primary small" onClick={() => search()}>Try again</button>}</div>
  ) : !canSearch && places.length === 0 ? (
    <div className="cw-note cw-surface"><Icon name="target" size={16} /><span className="grow"><strong>Nothing searched yet.</strong>{mine.length > 0 && showMine ? ` The ${mine.length === 1 ? "dark-ringed dot is a shop" : `${mine.length} dark-ringed dots are shops`} you already saved.` : ""} Type a city or postcode and press Discover.</span></div>
  ) : moved ? (
    <div className="cw-note cw-surface"><span className="grow">You moved the map: the results are from the previous area.</span><button className="btn dark small" onClick={() => search()}>Search here</button></div>
  ) : canSearch && places.length === 0 && !inspecting ? (
    <div className="cw-note cw-surface"><span className="grow">Ready to discover {catLabel} in this area.</span></div>
  ) : null;

  const priorityBlock = (q: Priority) => (
    <section className="ci-sec ci-prio"><h3>Contact priority</h3>
      <div className="ci-score"><b>{q.score}</b><span>of 100 · {q.added ? "already a prospect" : TIER_LABEL[q.tier].toLowerCase()}</span></div>
      <div className={`ci-meter ${q.tier}`} aria-hidden="true"><i style={{ width: `${q.score}%` }} /></div>
      <ul className="ci-reasons">{q.reasons.map((r) => <li key={r.label}><span>{r.label}</span><b className="tnum">{r.points > 0 ? `+${r.points}` : "·"}</b></li>)}</ul>
      <p className="ci-hint">Who to check first from the listed facts, not who will buy. Verify the business before contacting it.</p>
    </section>
  );
  const presence = (cls: string, extra?: React.ReactNode) => (
    <div className="ci-presence"><i className="dot" style={{ background: COLOR[cls] }} /><div><strong>{CLASS_LONG[cls]}</strong>{extra}</div></div>
  );
  const researchBlock = (id: string | null) => {
    if (!id) return (
      <section className="ci-sec"><h3>Opportunity</h3>
        <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>Not a prospect yet. The opportunity score is calculated after saving and researching it.</p></section>
    );
    const r = research[id];
    if (!r || r === "loading") return <section className="ci-sec"><h3>Opportunity</h3><div className="sk" style={{ width: "60%" }} /></section>;
    if (r === "error") return <section className="ci-sec"><h3>Opportunity</h3><p className="muted" style={{ margin: 0 }}>The research could not be loaded.</p></section>;
    return (
      <section className="ci-sec"><h3>Opportunity</h3>
        {r.score !== null && r.max ? (
          <>
            <div className="ci-score"><b>{r.score}</b><span>of {r.max} points{r.coverage !== null ? ` · evidence ${Math.round(r.coverage * 100)}%` : ""}</span></div>
            <div className="ci-meter" aria-hidden="true"><i style={{ width: `${Math.min(100, (r.score / r.max) * 100)}%` }} /></div>
          </>
        ) : <p className="muted" style={{ margin: "0 0 6px", fontSize: 13.5 }}>Not scored yet: qualify it on the prospect page.</p>}
        <dl className="ci-facts" style={{ marginTop: 12 }}>
          <dt>Stage</dt><dd style={{ textTransform: "capitalize" }}>{words(r.stage)} · {words(r.research)}</dd>
          {r.nextAction && <><dt>Next</dt><dd>{r.nextAction}</dd></>}
          <dt>Recorded</dt><dd>{r.evidence} evidence · {r.contacts} contacts · {r.calls} calls or visits</dd>
        </dl>
      </section>
    );
  };

  return (
    <div ref={root} className={`cw-map${inspecting ? " inspecting" : ""}${places.length ? " has-results" : ""}${places.length && dock === "expanded" ? " dock-full" : ""}`} style={cssVars}>
      <h1 className="sr-only">Map</h1>
      <div className="cw-canvas">
        <MapView points={points} view={view} searching={busy} searchArea={searchArea} revealSeq={revealSeq} inset={inset} onSelect={select} onBounds={setBounds} />
      </div>

      <div ref={cmd} className={`cw-cmd cw-surface${busy ? " busy" : ""}`} role="search" aria-label="Discover businesses">
        <label className="cw-field cw-where"><span>Where</span>
          <input aria-label="City, town or postcode" placeholder={`City or postcode in ${COUNTRIES[country].name}`} value={q} autoComplete="off"
            onFocus={() => setPop("where")} onChange={(e) => { setQ(e.target.value); setPlaceError(null); }}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); discover(); } }} />
        </label>
        <label className="cw-field cw-country"><span>Country</span>
          <select aria-label="Country" value={country} onChange={(e) => pickCountry(e.target.value)}>
            {Object.entries(COUNTRIES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select>
          <span className="chev"><Icon name="chevron" size={12} /></span>
        </label>
        <label className="cw-field cw-type"><span>Business type</span>
          <select aria-label="Business type" value={category} onChange={(e) => { setCategory(e.target.value); if (canSearch && places.length) search(e.target.value); }}>
            {categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select>
          <span className="chev"><Icon name="chevron" size={12} /></span>
        </label>
        <button className="cw-cmd-btn" aria-expanded={pop === "filters"} aria-haspopup="dialog" onClick={() => setPop(pop === "filters" ? null : "filters")}>
          <Icon name="sliders" size={16} /><span className="lbl">Filters</span>{filtersOff > 0 && <span className="n">{filtersOff}</span>}
        </button>
        <button className="cw-discover" disabled={busy || !categories.length || (!canSearch && q.trim().length < 2)} aria-busy={busy} onClick={discover}>
          {busy ? <><span className="spin" aria-hidden="true" />Searching<span className="lbl-long tnum">&nbsp;{elapsed}s</span></> : <><Icon name="target" size={16} />Discover</>}
        </button>

        {pop === "where" && (
          <div className="cw-pop cw-surface" role="dialog" aria-label="Places">
            {placeError && <p className="warn">{placeError}</p>}
            {found && <><h4>Places found</h4>{found.map((f, i) => (
              <button key={i} className="opt" onClick={() => { setFound(null); goCity(f.lat, f.lon, f.bounds); }}><Icon name="pin" size={15} />{f.name}{f.kind && <small>{f.kind}</small>}</button>))}</>}
            <h4>Cities in {COUNTRIES[country].name}</h4>
            <div className="chips" aria-label="Cities">
              {COUNTRIES[country].cities.map(([n, lat, lon]) => <button key={n} className="chip" onClick={() => { setQ(n); setPlaceQ(n); goCity(lat, lon); }}>{n}</button>)}
            </div>
          </div>
        )}
        {pop === "filters" && (
          <div className="cw-pop cw-filters cw-surface" role="dialog" aria-label="Filters">
            <div className="only-narrow" style={{ marginBottom: 8 }}>
              <label className="field"><span className="label">Country</span>
                <select value={country} onChange={(e) => pickCountry(e.target.value)}>{Object.entries(COUNTRIES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
              <label className="field" style={{ marginTop: 8 }}><span className="label">Business type</span>
                <select value={category} onChange={(e) => setCategory(e.target.value)}>{categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
              <hr />
            </div>
            <div className="cw-checks">
              {ORDER.map((k) => (
                <label key={k}><input type="checkbox" aria-label={CLASS_LONG[k]} checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} />
                  <i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}{places.length > 0 && <span className="n">{counts[k]}</span>}</label>))}
              <label><input type="checkbox" checked={showMine} onChange={(e) => setShowMine(e.target.checked)} /><i className="dot ring" />My prospects</label>
              <label><input type="checkbox" checked={hideAdded} onChange={(e) => setHideAdded(e.target.checked)} />Hide businesses already added</label>
              <label><input type="checkbox" checked={topOnly} onChange={(e) => setTopOnly(e.target.checked)} />Only the top {TOP_N} to contact</label>
            </div>
            <p>“No website” comes from OpenStreetMap: a lead to check, not proof. Added businesses keep the source “OpenStreetMap (map search)”.</p>
          </div>
        )}
      </div>

      {note}

      <div className="cw-sys cw-surface" aria-label="Workspace status">
        <MailMode t={shell.mail} onChange={shell.refreshMail} />
        {shell.env && <EnvPill env={shell.env} />}
      </div>

      {places.length === 0 && (
        <div className="cw-legend cw-surface" aria-label="Legend">
          {(["none", "social", "listed"] as const).map((k) => <span key={k}><i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}</span>)}
          <span className="lg-extra"><i className="dot" style={{ background: COLOR.unknown }} />Not checked</span>
          <span><i className="dot ring" />Prospect</span>
        </div>
      )}

      {inspecting && (
        <aside className="cw-insp cw-surface" aria-label="Business inspector">
          {sel ? (
            <div className="ci-body mp-details" key={selected!}>
              <header className="ci-head">
                <div className="ci-kicker"><i className="dot" style={{ background: COLOR[sel.website_class] }} />{words(sel.activity) || "Business"}{sel.prospect_id ? " · prospect" : ""}</div>
                <h2 className="ci-name">{sel.name}</h2>
                <div className="ci-sub">{[sel.address, [sel.postal_code, sel.city].filter(Boolean).join(" ")].filter(Boolean).join(", ") || COUNTRIES[sel.country]?.name || sel.country}</div>
                <button className="icon-btn ci-close" onClick={() => setSelected(null)} aria-label="Close the inspector"><Icon name="close" size={16} /></button>
              </header>
              <div className="ci-scroll">
                {priorityBlock(pr(sel))}
                <section className="ci-sec"><h3>Digital presence</h3>
                  {presence(sel.website_class, <><span>{CLASS_NOTE[sel.website_class]}</span>
                    {sel.website && <span><a href={sel.website} target="_blank" rel="noreferrer noopener" className="break">{sel.website.replace(/^https?:\/\/(www\.)?/, "")}</a></span>}</>)}
                </section>
                <section className="ci-sec"><h3>Contact</h3>
                  <dl className="ci-facts">
                    <dt>Phone</dt><dd>{sel.phone ? <a href={`tel:${sel.phone}`}>{sel.phone}</a> : <span className="faint">not listed</span>}</dd>
                    {sel.mobile && sel.mobile !== sel.phone && <><dt>Mobile</dt><dd><a href={`tel:${sel.mobile}`}>{sel.mobile}</a></dd></>}
                    {sel.email && <><dt>Email</dt><dd>{sel.email}</dd></>}
                    {sel.opening_hours && <><dt>Hours</dt><dd>{sel.opening_hours}</dd></>}
                  </dl>
                </section>
                {researchBlock(sel.prospect_id)}
                <section className="ci-sec"><h3>Evidence</h3>
                  <dl className="ci-facts"><dt>Source</dt><dd>OpenStreetMap · <a href={`https://www.openstreetmap.org/${sel.osm_ref}`} target="_blank" rel="noreferrer noopener">{sel.osm_ref} <Icon name="external" size={11} /></a></dd></dl>
                </section>
              </div>
              <div className="ci-actions">
                {sel.prospect_id ? (
                  <>
                    {justSaved.has(sel.osm_ref) && <div className="ci-saved" role="status"><span className="tick"><Icon name="check" size={12} stroke={3} /></span>Saved as a prospect</div>}
                    <Link className="btn dark" href={`/prospects/${sel.prospect_id}`}>Open prospect<Icon name="arrowRight" size={15} /></Link>
                  </>
                ) : (
                  <ActionButton tone="primary" onAction={() => add([sel.osm_ref])}>Add as prospect</ActionButton>
                )}
                <div className="row">
                  {!sel.prospect_id && <button className="btn" onClick={() => tick(sel.osm_ref, !checked.has(sel.osm_ref))}>{checked.has(sel.osm_ref) ? "Remove from list" : "Add to my list"}</button>}
                  {pr(sel).whatsapp && <a className="btn" href={`https://wa.me/${pr(sel).whatsapp}`} target="_blank" rel="noreferrer noopener"><Icon name="chat" size={14} />WhatsApp</a>}
                  {sel.phone && <a className="btn" href={`tel:${sel.phone}`}><Icon name="phone" size={14} />Call</a>}
                </div>
              </div>
            </div>
          ) : selMine && (
            <div className="ci-body mp-details" key={selected!}>
              <header className="ci-head">
                <div className="ci-kicker"><i className="dot ring" />Prospect · {words(selMine.activity) || "business"}</div>
                <h2 className="ci-name">{selMine.name}</h2>
                <div className="ci-sub">{selMine.city || ""}</div>
                <button className="icon-btn ci-close" onClick={() => setSelected(null)} aria-label="Close the inspector"><Icon name="close" size={16} /></button>
              </header>
              <div className="ci-scroll">
                <section className="ci-sec"><h3>Digital presence</h3>{presence(selMine.website_class, <span>Recorded status: {words(selMine.website_status)}.</span>)}</section>
                <section className="ci-sec"><h3>Contact</h3>
                  <dl className="ci-facts"><dt>Phone</dt><dd>{selMine.phone ? <a href={`tel:${selMine.phone}`}>{selMine.phone}</a> : <span className="faint">not listed</span>}</dd></dl>
                </section>
                {researchBlock(selMine.id)}
              </div>
              <div className="ci-actions">
                <Link className="btn dark" href={`/prospects/${selMine.id}`}>Open prospect<Icon name="arrowRight" size={15} /></Link>
                {selMine.phone && <div className="row"><a className="btn" href={`tel:${selMine.phone}`}><Icon name="phone" size={14} />Call</a></div>}
              </div>
            </div>
          )}
        </aside>
      )}

      {places.length > 0 && meta && (
        <section className={`cw-dock cw-surface ${dock}`} aria-label="Results">
          <div className="cd-bar">
            <div className="cd-head">
              <div className="t"><AnimatedNumber value={places.length} from={0} /> {meta.label.toLowerCase()} found{counts.none > 0 && <>. <em><AnimatedNumber value={counts.none} from={0} /></em> with no website listed</>}</div>
              <div className="s">{meta.truncated ? "First 800 only: zoom in for the rest. " : ""}OpenStreetMap · a lead to check, not proof</div>
            </div>
            <div className="cd-dist" aria-hidden="true">
              <div className="bar">{ORDER.filter((k) => counts[k]).map((k) => <i key={k} style={{ flexGrow: counts[k], background: COLOR[k] }} />)}</div>
              <div className="leg">{ORDER.filter((k) => counts[k]).map((k) => <span key={k}><i className="dot" style={{ background: COLOR[k] }} /><b>{counts[k]}</b>{CLASS_LABEL[k].toLowerCase()}</span>)}</div>
            </div>
            <div className="cd-ctl">
              {checked.size > 0 && <>
                <button className="btn ghost hide-sm" onClick={() => setChecked(new Set())}>Clear</button>
                <ActionButton tone="primary" disabled={toAdd.length === 0} onAction={() => add(toAdd)}>{`Add ${toAdd.length} as prospects`}</ActionButton>
              </>}
              <button className={`btn${topOnly ? " dark" : ""}`} aria-pressed={topOnly} onClick={() => { setTopOnly(!topOnly); setScrollTop(0); tableBody.current?.scrollTo({ top: 0 }); }}
                title={`Show only the ${TOP_N} businesses to contact first (not yet saved)`}><Icon name="target" size={15} /><span className="hide-sm">Top {TOP_N}</span></button>
              <button className="btn" onClick={() => setDock(nextDock[dock])} aria-expanded={dock !== "collapsed"}>
                <Icon name="list" size={15} /><span className="hide-sm">{dock === "collapsed" ? "Show table" : dock === "medium" ? "Expand" : "Collapse"}</span>
              </button>
            </div>
          </div>
          {dock !== "collapsed" && (
            <div className="cd-body" ref={tableBody} onScroll={(e) => setScrollTop((e.target as HTMLDivElement).scrollTop)}>
              <table className="res-table">
                <thead><tr>
                  <th style={{ width: 44 }}><span className="sr-only">Select</span></th>
                  <th style={{ width: 104 }}><button onClick={() => sortBy("priority")} title="Contact priority: who to check first, not who will buy">Priority<Icon name="sort" size={11} /></button></th>
                  <th><button onClick={() => sortBy("name")}>Business<Icon name="sort" size={11} /></button></th>
                  <th style={{ width: 180 }}><button onClick={() => sortBy("status")}>Website<Icon name="sort" size={11} /></button></th>
                  <th className="col-addr">Address</th>
                  <th className="col-phone" style={{ width: 170 }}>Phone</th>
                </tr></thead>
                <tbody className="mp-results">
                  {first > 0 && <tr aria-hidden="true"><td colSpan={6} style={{ height: first * ROW_H, padding: 0, border: 0 }} /></tr>}
                  {rows.map((p) => (
                    <tr key={p.osm_ref} className={selected === `p:${p.osm_ref}` ? "selected" : ""} style={{ height: ROW_H }}>
                      <td>{p.prospect_id ? <span className="mp-added" title="Already a prospect">✓</span>
                        : <input type="checkbox" aria-label={`Select ${p.name}`} checked={checked.has(p.osm_ref)} onChange={(e) => tick(p.osm_ref, e.target.checked)} />}</td>
                      <td><span className={`prio ${pr(p).tier}`} title={TIER_LABEL[pr(p).tier]}>{pr(p).score}</span>
                        {pr(p).whatsapp && <span className="wa-mark" title="Mobile number: likely on WhatsApp"><Icon name="phone" size={11} /></span>}</td>
                      <td><button className="mp-row" onClick={() => { select(`p:${p.osm_ref}`); go(p.lat, p.lon, Math.max(view.zoom, 15.5)); }}>
                        <i className="dot" style={{ background: COLOR[p.website_class] }} /><strong>{p.name}</strong></button></td>
                      <td><span className="cls-tag">{CLASS_LABEL[p.website_class]}</span></td>
                      <td className="col-addr muted">{[p.address, p.city].filter(Boolean).join(", ") || <span className="faint">not listed</span>}</td>
                      <td className="col-phone muted tnum">{p.phone || <span className="faint">—</span>}</td>
                    </tr>))}
                  {last < visible.length && <tr aria-hidden="true"><td colSpan={6} style={{ height: (visible.length - last) * ROW_H, padding: 0, border: 0 }} /></tr>}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
