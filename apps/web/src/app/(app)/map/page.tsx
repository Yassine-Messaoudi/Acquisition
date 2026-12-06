"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ui";
import { Icon } from "@/components/icons";
import { AnimatedNumber } from "@/motion";
import type { Bounds, MapPoint, View } from "@/components/mapview";
import { COUNTRIES } from "./countries";

const MapView = dynamic(() => import("@/components/mapview"), { ssr: false, loading: () => <div className="mapbox mapbox-loading">Loading the map…</div> });

const MAX_SPAN = 0.6;
const ROW_H = 37;           // results table row height (px), used to draw only the rows in view
const COLOR: Record<string, string> = { none: "#d92d20", social: "#e8890b", listed: "#12a160", unknown: "#98a2b3" };
const CLASS_LABEL: Record<string, string> = { none: "No website", social: "Social page only", listed: "Has a website", unknown: "Not checked" };
const CLASS_LONG: Record<string, string> = { none: "No website listed", social: "Only a social or booking page", listed: "Website listed", unknown: "Website not checked yet" };
const CLASS_NOTE: Record<string, string> = {
  none: "OpenStreetMap lists no website. A lead to check, not proof: search the name before relying on it.",
  social: "Only a social network or booking page is listed. Often a good candidate for a real website.",
  listed: "A website is listed in OpenStreetMap.",
  unknown: "The website has not been checked yet.",
};
const ORDER = ["none", "social", "listed", "unknown"];

type Place = { osm_ref: string; name: string; lat: number; lon: number; address: string | null; postal_code: string | null; city: string | null;
  country: string; phone: string | null; email: string | null; website: string | null; website_class: string; opening_hours: string | null;
  activity: string | null; prospect_id: string | null };
type Mine = { id: string; name: string; lat: number; lon: number; stage: string; website_status: string; website_class: string;
  phone: string | null; city: string | null; activity: string | null };
type Found = { name: string; lat: number; lon: number; kind: string | null; bounds: Bounds | null };
type DrawerState = "peek" | "open" | "full";

const initials = (name: string) => name.split(/[\s&-]+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "·";
const words = (s: string | null) => (s || "").replaceAll("_", " ");

function Section({ title, count, open, onToggle, children, actions }: {
  title: string; count?: ReactNode; open: boolean; onToggle: () => void; children: ReactNode; actions?: ReactNode;
}) {
  return (
    <section className="mp-section">
      <header>
        <button className="mp-toggle" aria-expanded={open} onClick={onToggle}>
          <span className="mp-chev"><Icon name="chevron" size={13} /></span>{title}{count !== undefined && <span className="mp-count">{count}</span>}
        </button>
        {actions}
      </header>
      {open && <div className="mp-body">{children}</div>}
    </section>
  );
}

export default function MapPage() {
  const [country, setCountry] = useState("CH");
  const [category, setCategory] = useState("hairdresser");
  const [categories, setCategories] = useState<{ key: string; label: string }[]>([]);
  const [view, setView] = useState<View>({ lat: COUNTRIES.CH.c[0], lon: COUNTRIES.CH.c[1], zoom: COUNTRIES.CH.c[2], seq: 0 });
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
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [searched, setSearched] = useState<Bounds | null>(null);
  const [searchArea, setSearchArea] = useState<Bounds | null>(null);
  const [revealSeq, setRevealSeq] = useState(0);
  const [summary, setSummary] = useState(false);
  const [clean, setClean] = useState(true);
  const [dock, setDock] = useState(true);
  const [drawer, setDrawer] = useState<DrawerState>("peek");
  const [sort, setSort] = useState<{ by: "status" | "name"; dir: 1 | -1 }>({ by: "status", dir: 1 });
  const [scrollTop, setScrollTop] = useState(0);
  const [bodyH, setBodyH] = useState(300);
  const [open, setOpen] = useState<Record<string, boolean>>({ find: true, show: true, list: true });
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const autoSearch = useRef(false); // search once the map has finished moving to the chosen place
  const latest = useRef(0);         // only the newest search may update the screen
  const tableBody = useRef<HTMLDivElement>(null);

  useEffect(() => { api("/map/categories").then((c: any) => setCategories(c)).catch(() => {}); }, []);
  const span = bounds ? Math.max(bounds.north - bounds.south, bounds.east - bounds.west) : 99;
  const canSearch = span <= MAX_SPAN;
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));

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

  const go = (lat: number, lon: number, zoom: number, b?: Bounds | null) => setView((v) => ({ lat, lon, zoom, bounds: b || null, seq: v.seq + 1 }));
  const pickCountry = (c: string) => { setCountry(c); autoSearch.current = false; const x = COUNTRIES[c].c; go(x[0], x[1], x[2]); };
  const goCity = (lat: number, lon: number, b?: Bounds | null) => {
    autoSearch.current = true;
    // A city's whole boundary can be larger than one search; centre on it at street level instead.
    const small = b && b.north - b.south <= MAX_SPAN * 0.9 && b.east - b.west <= MAX_SPAN * 0.9;
    go(lat, lon, 14, small ? b : null);
  };

  const search = async (cat: string = category, b: Bounds | null = bounds) => {
    if (!b || busy) return;
    const mineSeq = ++latest.current;
    setBusy(true); setError(null); setSearchArea(b); setSummary(false);
    try {
      const qs = new URLSearchParams({ category: cat, country, ...Object.fromEntries(Object.entries(b).map(([k, v]) => [k, String(v)])) });
      const d: any = await api(`/map/search?${qs}`);
      if (mineSeq !== latest.current) return;
      setPlaces(d.places); setChecked(new Set()); setSelected(null); setSearched(b); setJustSaved(new Set());
      setMeta({ truncated: d.truncated, label: categories.find((c) => c.key === cat)?.label || cat });
      setRevealSeq((s) => s + 1); setSummary(true); setScrollTop(0);
      // On a phone the search sheet steps aside so the map and the summary show; the results bar waits at the bottom.
      const phone = window.matchMedia("(max-width: 860px)").matches;
      if (phone && d.places.length) setDock(false);
      setDrawer(d.places.length && !phone ? "open" : "peek");
      tableBody.current?.scrollTo({ top: 0 });
    } catch (e: any) {
      if (mineSeq !== latest.current) return;
      setError(e?.message || String(e)); setPlaces([]); setMeta(null); setSearched(null); setSelected(null);
    } finally { if (mineSeq === latest.current) setBusy(false); }
  };
  useEffect(() => {
    if (autoSearch.current && bounds && canSearch && categories.length) { autoSearch.current = false; search(); }
  }, [bounds, categories]); // eslint-disable-line react-hooks/exhaustive-deps

  const findPlace = async () => {
    setPlaceError(null); setFound(null);
    try {
      const r = (await api(`/map/place?${new URLSearchParams({ q, country })}`)) as Found[];
      if (r.length === 0) setPlaceError(`Nothing found for “${q}” in ${COUNTRIES[country].name}.`);
      else if (r.length === 1) { goCity(r[0].lat, r[0].lon, r[0].bounds); }
      else setFound(r);
    } catch (e: any) { setPlaceError(e?.message || String(e)); }
  };

  const select = (key: string) => setSelected(key);

  const add = async (refs: string[]) => {
    const d: any = await api("/map/add", { method: "POST", json: { osm_refs: refs, country } });
    // Only after the server confirms: mark the businesses as prospects (the marker gains its ring, counts update).
    setPlaces((ps) => ps.map((p) => (d.prospects[p.osm_ref] ? { ...p, prospect_id: d.prospects[p.osm_ref] } : p)));
    setJustSaved((s) => new Set([...s, ...Object.keys(d.prospects)]));
    setChecked(new Set());
    loadMine();
  };

  const rank = (c: string) => ORDER.indexOf(c);
  const visible = useMemo(() => places.filter((p) => show[p.website_class] && !(hideAdded && p.prospect_id))
    .sort((a, b) => (sort.by === "status" ? (rank(a.website_class) - rank(b.website_class)) * sort.dir || a.name.localeCompare(b.name)
      : a.name.localeCompare(b.name) * sort.dir)),
    [places, show, hideAdded, sort]);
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
  const listPlaces = [...checked].map((r) => places.find((p) => p.osm_ref === r)).filter(Boolean) as Place[];
  const toAdd = listPlaces.filter((p) => !p.prospect_id).map((p) => p.osm_ref);
  const center = bounds ? { lat: (bounds.north + bounds.south) / 2, lon: (bounds.east + bounds.west) / 2 } : null;
  const moved = !!(searched && center && (center.lat < searched.south || center.lat > searched.north || center.lon < searched.west || center.lon > searched.east));
  const catLabel = (categories.find((c) => c.key === category)?.label || "").toLowerCase();
  const tick = (ref: string, on: boolean) => { const s = new Set(checked); if (on) { if (s.size < 50) s.add(ref); } else s.delete(ref); setChecked(s); };
  const savedHere = places.filter((p) => p.prospect_id).length + mineVisible.length;

  // Selecting a marker brings its row into view in the results table.
  useEffect(() => {
    if (!sel || drawer === "peek" || !tableBody.current) return;
    const i = visible.findIndex((p) => p.osm_ref === sel.osm_ref);
    if (i < 0) return;
    const el = tableBody.current, top = i * ROW_H, head = 34;
    if (top < el.scrollTop || top + ROW_H > el.scrollTop + el.clientHeight - head) el.scrollTo({ top: Math.max(0, top - el.clientHeight / 3), behavior: "smooth" });
  }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const el = tableBody.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBodyH(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, [places.length > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const first = Math.max(0, Math.floor(scrollTop / ROW_H) - 8);
  const last = Math.min(visible.length, Math.ceil((scrollTop + bodyH) / ROW_H) + 8);
  const rows = visible.slice(first, last);
  const sortBy = (by: "status" | "name") => setSort((s) => ({ by, dir: s.by === by ? (s.dir === 1 ? -1 : 1) : 1 }));
  const inspecting = !!(sel || selMine);

  const status = busy ? (
    <div className="mp-float glass map-overlay" role="status"><span className="live-dot" />
      <span className="grow">Searching this area for {catLabel}… <span className="muted tnum">{elapsed}s</span>
        <span className="muted small" style={{ display: "block" }}>OpenStreetMap usually answers in 10–40 s; when busy, up to a minute and a half.</span></span></div>
  ) : error ? (
    <div className="mp-float glass map-overlay map-overlay-error" role="alert"><span className="grow">{error}</span>{canSearch && <button className="btn primary small" onClick={() => search()}>Try again</button>}</div>
  ) : !canSearch && places.length === 0 ? (
    <div className="mp-float glass map-overlay"><Icon name="target" size={16} /><span className="grow"><strong>Nothing searched yet.</strong>{mine.length > 0 && showMine ? ` The ${mine.length === 1 ? "dot is the shop" : `${mine.length} dots are shops`} you already saved.` : ""} Shops appear once you search a city: type one in the panel or click a city name.</span></div>
  ) : moved ? (
    <div className="mp-float glass map-overlay"><span className="grow">You moved the map: the dots are from the previous area.</span><button className="btn primary small" onClick={() => search()}>Search here</button></div>
  ) : canSearch && places.length === 0 ? (
    <div className="mp-float glass map-overlay"><span className="grow">Ready to search this area for {catLabel}.</span><button className="btn primary small" onClick={() => search()}>Search this area</button></div>
  ) : null;

  return (
    <div className={`mp ${dock ? "dock-open" : "dock-hidden"}${inspecting ? " inspecting" : ""}${places.length ? " has-drawer" : ""}${places.length && drawer !== "peek" ? " drawer-open" : ""}`}>
      <h1 className="sr-only">Map</h1>
      <div className="mp-map">
        <MapView points={points} view={view} clean={clean} searching={busy} searchArea={searchArea} revealSeq={revealSeq} onSelect={select} onBounds={setBounds} />
      </div>

      {status}

      {summary && meta && !busy && !error && (
        <div className="mp-float glass mp-summary" role="status" aria-label="Search summary">
          <div className="sum-cell"><b><AnimatedNumber value={places.length} from={0} /></b><span>{meta.label.toLowerCase()} found</span></div>
          <div className="sum-cell lead"><b><AnimatedNumber value={counts.none} from={0} /></b><span><i className="dot" style={{ background: COLOR.none }} />no website</span></div>
          <div className="sum-cell"><b><AnimatedNumber value={counts.social} from={0} /></b><span><i className="dot" style={{ background: COLOR.social }} />social only</span></div>
          <div className="sum-cell"><b><AnimatedNumber value={counts.listed} from={0} /></b><span><i className="dot" style={{ background: COLOR.listed }} />website</span></div>
          {counts.unknown > 0 && <div className="sum-cell"><b><AnimatedNumber value={counts.unknown} from={0} /></b><span><i className="dot" style={{ background: COLOR.unknown }} />not checked</span></div>}
          <button className="sum-close" onClick={() => setSummary(false)} aria-label="Hide the summary"><Icon name="close" size={14} /></button>
        </div>
      )}

      <div className="mp-float mp-tools">
        <div className="seg glass" role="group" aria-label="Map style">
          <button className={clean ? "on" : ""} aria-pressed={clean} onClick={() => setClean(true)}>Clean</button>
          <button className={clean ? "" : "on"} aria-pressed={!clean} onClick={() => setClean(false)}>Colour</button>
        </div>
        <button className="glass tool-btn" onClick={() => setDock(!dock)} aria-expanded={dock} aria-label={dock ? "Hide the search panel" : "Show the search panel"}>
          <Icon name={dock ? "panel" : "search"} size={15} /><span className="lbl">{dock ? "Hide panel" : "Find"}</span>
        </button>
      </div>

      <div className="mp-float glass mp-legend" aria-label="Legend">
        {(["none", "social", "listed"] as const).map((k) => <span key={k}><i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}</span>)}
        <span className="lg-extra"><i className="dot" style={{ background: COLOR.unknown }} />Not checked</span>
        <span><i className="dot ring" />Prospect</span>
      </div>

      <aside className={`mp-float glass mp-dock${dock ? "" : " hidden"}`} aria-label="Map panel" inert={!dock}>
        <div className="mp-dock-head">
          <div style={{ flex: 1 }}><div className="eyebrow">Discover</div><h2>Find businesses</h2></div>
          {savedHere > 0 && <span className="badge good" title="Prospects in this map area">{savedHere} saved here</span>}
        </div>
        <div className="mp-search">
          <div className="field-icon">
            <Icon name="search" size={15} />
            <input aria-label="Search a city, town or postcode" placeholder={`City, town or postcode in ${COUNTRIES[country].name}`} value={q}
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && q.trim().length >= 2) findPlace(); }} />
          </div>
          <button className="btn primary" disabled={q.trim().length < 2} onClick={findPlace}>Go</button>
        </div>
        {placeError && <p className="mp-note warn">{placeError}</p>}
        {found && (
          <ul className="mp-found">{found.map((f, i) => (
            <li key={i}><button className="link-btn" onClick={() => { setFound(null); goCity(f.lat, f.lon, f.bounds); }}>{f.name}</button></li>))}</ul>
        )}
        <div className="mp-scroll">
          <Section title="Area and type" open={open.find} onToggle={() => toggle("find")}>
            <label className="mp-field"><span>Country</span>
              <select aria-label="Country" value={country} onChange={(e) => pickCountry(e.target.value)}>
                {Object.entries(COUNTRIES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
            <label className="mp-field"><span>Business type</span>
              <select aria-label="Business type" value={category} onChange={(e) => { setCategory(e.target.value); if (canSearch) search(e.target.value); }}>
                {categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
            <div className="mp-chips" aria-label="Cities">
              {COUNTRIES[country].cities.map(([n, lat, lon]) => <button key={n} className="chip" onClick={() => goCity(lat, lon)}>{n}</button>)}
            </div>
            <button className={`btn primary mp-wide discover-btn${busy ? " running" : ""}`} disabled={!canSearch || busy || !categories.length} aria-busy={busy} onClick={() => search()}>
              {busy ? <><span className="spin" aria-hidden="true" />Searching…</> : <><Icon name="target" size={15} />Search this area</>}
            </button>
            {!canSearch && <p className="mp-note">Zoom in to a city to search.</p>}
          </Section>

          <Section title="Show on the map" open={open.show} onToggle={() => toggle("show")}>
            <div className="mp-checks">
              {ORDER.map((k) => (
                <label key={k}><input type="checkbox" aria-label={CLASS_LONG[k]} checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} />
                  <i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}{places.length > 0 && <span className="mp-n">{counts[k]}</span>}</label>))}
              <label><input type="checkbox" checked={showMine} onChange={(e) => setShowMine(e.target.checked)} /><i className="dot ring" />My prospects<span className="mp-n"><AnimatedNumber value={savedHere} /></span></label>
              <label><input type="checkbox" checked={hideAdded} onChange={(e) => setHideAdded(e.target.checked)} />Hide added</label>
            </div>
            {meta && <p className="mp-note">{places.length} {meta.label.toLowerCase()} found{meta.truncated ? " (first 800 only: zoom in)" : ""}. “No website” comes from OpenStreetMap: a lead to check, not proof.</p>}
          </Section>

          <Section title="My list" count={checked.size} open={open.list} onToggle={() => toggle("list")}>
            {listPlaces.length === 0 ? <p className="mp-note">Tick businesses in the results (or “Add to my list”) to add several at once, up to 50.</p> : (
              <>
                <ul className="mp-list">{listPlaces.map((p) => (
                  <li key={p.osm_ref}><i className="dot" style={{ background: COLOR[p.website_class] }} /><button className="link-btn" onClick={() => select(`p:${p.osm_ref}`)}>{p.name}</button>
                    <button className="link-btn small danger" onClick={() => tick(p.osm_ref, false)}>Remove</button></li>))}</ul>
                <ActionButton tone="primary" disabled={toAdd.length === 0} onAction={() => add(toAdd)}>{`Add ${toAdd.length} as prospects`}</ActionButton>
              </>
            )}
          </Section>
        </div>
        <p className="mp-credit">Map data © OpenStreetMap contributors (ODbL). Added businesses are stored with the source “OpenStreetMap (map search)”.</p>
      </aside>

      {inspecting && (
        <aside className="mp-float glass mp-inspector" aria-label="Business inspector">
          {sel ? (
            <div className="mp-details insp-swap" key={selected!} style={{ display: "flex", flexDirection: "column", minHeight: 0, flex: 1 }}>
              <div className="insp-head">
                <span className="insp-mark" aria-hidden="true">{initials(sel.name)}<i style={{ background: COLOR[sel.website_class] }} /></span>
                <div className="insp-title"><div className="mp-name">{sel.name}</div><div className="sub">{words(sel.activity) || "business"}{sel.city ? ` · ${sel.city}` : ""}</div></div>
                <button className="icon-btn insp-close" onClick={() => setSelected(null)} aria-label="Close the inspector"><Icon name="close" size={16} /></button>
              </div>
              <div className="insp-scroll insp-stagger">
                <div className="insp-section">
                  <h3>Digital presence</h3>
                  <div className={`presence ${sel.website_class}`}><i style={{ background: COLOR[sel.website_class] }} />
                    <div><strong>{CLASS_LONG[sel.website_class]}</strong><span>{CLASS_NOTE[sel.website_class]}</span>
                      {sel.website && <span><a href={sel.website} target="_blank" rel="noreferrer noopener" className="break">{sel.website.replace(/^https?:\/\/(www\.)?/, "")}</a></span>}</div></div>
                </div>
                <div className="insp-section">
                  <h3>Contact and location</h3>
                  <dl className="insp-facts">
                    <dt>Address</dt><dd>{[sel.address, [sel.postal_code, sel.city].filter(Boolean).join(" ")].filter(Boolean).join(", ") || <span className="faint">not listed</span>}</dd>
                    <dt>Phone</dt><dd>{sel.phone ? <a href={`tel:${sel.phone}`}>{sel.phone}</a> : <span className="faint">not listed</span>}</dd>
                    {sel.email && <><dt>Email</dt><dd>{sel.email}</dd></>}
                    {sel.opening_hours && <><dt>Hours</dt><dd>{sel.opening_hours}</dd></>}
                    <dt>Country</dt><dd>{COUNTRIES[sel.country]?.name || sel.country}</dd>
                  </dl>
                </div>
                <div className="insp-section">
                  <h3>Research</h3>
                  <dl className="insp-facts">
                    <dt>Status</dt><dd>{sel.prospect_id ? "Saved as a prospect" : "Not saved yet"}</dd>
                    <dt>Score</dt><dd>{sel.prospect_id ? "Scored on the prospect page" : <span className="faint">scored after saving and research</span>}</dd>
                    <dt>Source</dt><dd>OpenStreetMap · <a href={`https://www.openstreetmap.org/${sel.osm_ref}`} target="_blank" rel="noreferrer noopener">{sel.osm_ref} <Icon name="external" size={11} /></a></dd>
                  </dl>
                </div>
              </div>
              <div className="insp-actions">
                {sel.prospect_id ? (
                  <>
                    {justSaved.has(sel.osm_ref) && <div className="saved-state"><span className="tick"><Icon name="check" size={12} stroke={3} /></span>Saved as a prospect</div>}
                    <Link className="btn primary" href={`/prospects/${sel.prospect_id}`}>Open prospect<Icon name="arrowRight" size={14} /></Link>
                  </>
                ) : (
                  <ActionButton tone="primary" onAction={() => add([sel.osm_ref])}>Add as prospect</ActionButton>
                )}
                <div className="row">
                  {!sel.prospect_id && <button className="btn" onClick={() => tick(sel.osm_ref, !checked.has(sel.osm_ref))}>{checked.has(sel.osm_ref) ? "Remove from list" : "Add to my list"}</button>}
                  {sel.phone && <a className="btn" href={`tel:${sel.phone}`}><Icon name="phone" size={14} />Call</a>}
                </div>
              </div>
            </div>
          ) : selMine && (
            <div className="mp-details insp-swap" key={selected!} style={{ display: "flex", flexDirection: "column", minHeight: 0, flex: 1 }}>
              <div className="insp-head">
                <span className="insp-mark" aria-hidden="true">{initials(selMine.name)}<i style={{ background: COLOR[selMine.website_class] }} /></span>
                <div className="insp-title"><div className="mp-name">{selMine.name}</div><div className="sub">{words(selMine.activity) || "business"}{selMine.city ? ` · ${selMine.city}` : ""}</div></div>
                <button className="icon-btn insp-close" onClick={() => setSelected(null)} aria-label="Close the inspector"><Icon name="close" size={16} /></button>
              </div>
              <div className="insp-scroll insp-stagger">
                <div className="insp-section">
                  <h3>Digital presence</h3>
                  <div className={`presence ${selMine.website_class}`}><i style={{ background: COLOR[selMine.website_class] }} />
                    <div><strong>{CLASS_LONG[selMine.website_class]}</strong><span>Recorded status: {words(selMine.website_status)}.</span></div></div>
                </div>
                <div className="insp-section">
                  <h3>Prospect</h3>
                  <dl className="insp-facts">
                    <dt>Stage</dt><dd style={{ textTransform: "capitalize" }}>{words(selMine.stage)}</dd>
                    <dt>Phone</dt><dd>{selMine.phone ? <a href={`tel:${selMine.phone}`}>{selMine.phone}</a> : <span className="faint">not listed</span>}</dd>
                  </dl>
                </div>
              </div>
              <div className="insp-actions">
                <Link className="btn primary" href={`/prospects/${selMine.id}`}>Open prospect<Icon name="arrowRight" size={14} /></Link>
                {selMine.phone && <a className="btn" href={`tel:${selMine.phone}`}><Icon name="phone" size={14} />Call</a>}
              </div>
            </div>
          )}
        </aside>
      )}

      {places.length > 0 && (
        <section className={`mp-float glass mp-drawer ${drawer}`} aria-label="Results">
          <div className="drawer-head">
            <h2><Icon name="list" size={15} />Results <span className="mp-count">{visible.length}</span></h2>
            <div className="mini" aria-hidden="true">
              {ORDER.filter((k) => counts[k]).map((k) => <span key={k}><i className="dot" style={{ background: COLOR[k] }} />{counts[k]}</span>)}
            </div>
            <div className="topbar-space" />
            {checked.size > 0 && <span className="small muted">{checked.size} in my list</span>}
            {drawer !== "peek" && <button className="icon-btn" onClick={() => setDrawer(drawer === "full" ? "open" : "full")} aria-label={drawer === "full" ? "Shrink the results" : "Expand the results"}>
              <Icon name={drawer === "full" ? "collapse" : "expand"} size={15} /></button>}
            <button className="icon-btn" onClick={() => setDrawer(drawer === "peek" ? "open" : "peek")} aria-expanded={drawer !== "peek"}
              aria-label={drawer === "peek" ? "Show the results" : "Hide the results"}>
              <span style={{ display: "inline-grid", transform: drawer === "peek" ? "rotate(180deg)" : "none", transition: "transform var(--d-menu) var(--ease-standard)" }}><Icon name="chevron" size={16} /></span>
            </button>
          </div>
          <div className="drawer-body" ref={tableBody} onScroll={(e) => setScrollTop((e.target as HTMLDivElement).scrollTop)} hidden={drawer === "peek"}>
            <table className="res-table">
              <thead><tr>
                <th style={{ width: 36 }}><span className="sr-only">Select</span></th>
                <th><button onClick={() => sortBy("name")}>Business<Icon name="sort" size={11} /></button></th>
                <th style={{ width: 170 }}><button onClick={() => sortBy("status")}>Website<Icon name="sort" size={11} /></button></th>
                <th className="col-addr">Address</th>
                <th style={{ width: 150 }}>Phone</th>
              </tr></thead>
              <tbody className="mp-results">
                {first > 0 && <tr aria-hidden="true"><td colSpan={5} style={{ height: first * ROW_H, padding: 0, border: 0 }} /></tr>}
                {rows.map((p) => (
                  <tr key={p.osm_ref} className={selected === `p:${p.osm_ref}` ? "selected" : ""} style={{ height: ROW_H }}>
                    <td>{p.prospect_id ? <span className="mp-added" title="Already a prospect">✓</span>
                      : <input type="checkbox" aria-label={`Select ${p.name}`} checked={checked.has(p.osm_ref)} onChange={(e) => tick(p.osm_ref, e.target.checked)} />}</td>
                    <td><button className="mp-row" onClick={() => { select(`p:${p.osm_ref}`); go(p.lat, p.lon, Math.max(view.zoom, 17)); }}>
                      <i className="dot" style={{ background: COLOR[p.website_class] }} /><strong>{p.name}</strong></button></td>
                    <td><span className="cls-tag">{CLASS_LABEL[p.website_class]}</span></td>
                    <td className="col-addr muted">{[p.address, p.city].filter(Boolean).join(", ") || <span className="faint">not listed</span>}</td>
                    <td className="muted tnum">{p.phone || <span className="faint">—</span>}</td>
                  </tr>))}
                {last < visible.length && <tr aria-hidden="true"><td colSpan={5} style={{ height: (visible.length - last) * ROW_H, padding: 0, border: 0 }} /></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
