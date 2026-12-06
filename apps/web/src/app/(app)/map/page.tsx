"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ui";
import type { Bounds, MapPoint, View } from "@/components/mapview";
import { COUNTRIES } from "./countries";

const MapView = dynamic(() => import("@/components/mapview"), { ssr: false, loading: () => <div className="mapbox mapbox-loading">Loading the map…</div> });

const MAX_SPAN = 0.6;
const COLOR: Record<string, string> = { none: "#d92d20", social: "#f79009", listed: "#12b76a", unknown: "#98a2b3" };
const CLASS_LABEL: Record<string, string> = { none: "No website", social: "Social page only", listed: "Has a website", unknown: "Not checked" };
const CLASS_LONG: Record<string, string> = { none: "No website listed", social: "Only a social or booking page", listed: "Website listed", unknown: "Website not checked yet" };

type Place = { osm_ref: string; name: string; lat: number; lon: number; address: string | null; postal_code: string | null; city: string | null;
  country: string; phone: string | null; email: string | null; website: string | null; website_class: string; opening_hours: string | null;
  activity: string | null; prospect_id: string | null };
type Mine = { id: string; name: string; lat: number; lon: number; stage: string; website_status: string; website_class: string;
  phone: string | null; city: string | null; activity: string | null };
type Found = { name: string; lat: number; lon: number; kind: string | null; bounds: Bounds | null };

function Section({ title, count, open, onToggle, children, actions }: {
  title: string; count?: ReactNode; open: boolean; onToggle: () => void; children: ReactNode; actions?: ReactNode;
}) {
  return (
    <section className="mp-section">
      <header>
        <button className="mp-toggle" aria-expanded={open} onClick={onToggle}>
          <span className="mp-chev">{open ? "▾" : "▸"}</span>{title}{count !== undefined && <span className="mp-count">{count}</span>}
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
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [searched, setSearched] = useState<Bounds | null>(null);
  const [clean, setClean] = useState(true);
  const [panel, setPanel] = useState(true);
  const [open, setOpen] = useState<Record<string, boolean>>({ find: true, show: true, details: true, list: true, results: true });
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const autoSearch = useRef(false); // search once the map has finished moving to the chosen place
  const panelBody = useRef<HTMLDivElement>(null);

  useEffect(() => { api("/map/categories").then((c: any) => setCategories(c)).catch(() => {}); }, []);
  const span = bounds ? Math.max(bounds.north - bounds.south, bounds.east - bounds.west) : 99;
  const canSearch = span <= MAX_SPAN;
  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));

  const loadMine = async (b: Bounds | null = bounds) => {
    if (!b) return;
    try { setMine(((await api(`/map/prospects?${new URLSearchParams(Object.entries(b).map(([k, v]) => [k, String(v)]))}`)) as any).prospects); } catch { /* not essential */ }
  };
  useEffect(() => { const t = setTimeout(() => loadMine(), 300); return () => clearTimeout(t); }, [bounds]); // eslint-disable-line react-hooks/exhaustive-deps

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
    setBusy(true); setError(null);
    try {
      const qs = new URLSearchParams({ category: cat, country, ...Object.fromEntries(Object.entries(b).map(([k, v]) => [k, String(v)])) });
      const d: any = await api(`/map/search?${qs}`);
      setPlaces(d.places); setChecked(new Set()); setSelected(null); setSearched(b);
      setMeta({ truncated: d.truncated, label: categories.find((c) => c.key === cat)?.label || cat });
      setOpen((o) => ({ ...o, results: true }));
    } catch (e: any) {
      setError(e?.message || String(e)); setPlaces([]); setMeta(null); setSearched(null); setSelected(null);
    } finally { setBusy(false); }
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

  const select = (key: string) => {
    setSelected(key); setPanel(true); setOpen((o) => ({ ...o, details: true }));
    setTimeout(() => panelBody.current?.scrollTo({ top: 0, behavior: "smooth" }), 30);
  };

  const add = async (refs: string[]) => {
    const d: any = await api("/map/add", { method: "POST", json: { osm_refs: refs, country } });
    setPlaces((ps) => ps.map((p) => (d.prospects[p.osm_ref] ? { ...p, prospect_id: d.prospects[p.osm_ref] } : p)));
    setChecked(new Set());
    loadMine();
  };

  const visible = useMemo(() => places.filter((p) => show[p.website_class] && !(hideAdded && p.prospect_id))
    .sort((a, b) => ["none", "social", "listed"].indexOf(a.website_class) - ["none", "social", "listed"].indexOf(b.website_class) || a.name.localeCompare(b.name)),
    [places, show, hideAdded]);
  const placeRefs = new Set(places.map((p) => p.prospect_id).filter(Boolean));
  const mineVisible = showMine ? mine.filter((m) => show[m.website_class] && !placeRefs.has(m.id)) : [];
  const points: MapPoint[] = [
    ...visible.map((p) => ({ key: `p:${p.osm_ref}`, lat: p.lat, lon: p.lon, color: COLOR[p.website_class], cls: p.website_class, mine: !!p.prospect_id,
      label: `${p.name}${p.prospect_id ? " (prospect)" : ""}`, selected: selected === `p:${p.osm_ref}` })),
    ...mineVisible.map((m) => ({ key: `m:${m.id}`, lat: m.lat, lon: m.lon, color: COLOR[m.website_class], cls: m.website_class, mine: true,
      label: `${m.name} (prospect, ${m.stage})`, selected: selected === `m:${m.id}` })),
  ];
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

  return (
    <div className={`mp${panel ? "" : " mp-panel-closed"}`}>
      <h1 className="sr-only">Map</h1>
      <div className="mp-map">
        <MapView points={points} view={view} clean={clean} onSelect={select} onBounds={setBounds} />
        <div className="mp-style" role="group" aria-label="Map style">
          <button className={clean ? "on" : ""} onClick={() => setClean(true)}>Clean</button>
          <button className={clean ? "" : "on"} onClick={() => setClean(false)}>Colour</button>
        </div>
        {busy ? <div className="map-overlay"><span className="spinner" />Searching OpenStreetMap for {catLabel}… usually 10 to 40 seconds, sometimes up to a minute and a half.</div>
          : error ? <div className="map-overlay map-overlay-error"><span>{error}</span>{canSearch && <button className="btn primary small" onClick={() => search()}>Try again</button>}</div>
          : !canSearch && places.length === 0 ? <div className="map-overlay"><span><strong>Nothing searched yet.</strong>{mine.length > 0 && showMine ? ` The ${mine.length === 1 ? "dot is the shop" : `${mine.length} dots are shops`} you already saved.` : ""} Shops appear once you search a city: type one in the panel or click a city name.</span></div>
          : moved ? <div className="map-overlay"><button className="btn primary small" onClick={() => search()}>Search here</button> You moved the map: the dots are from the previous area.</div>
          : canSearch && places.length === 0 ? <div className="map-overlay"><button className="btn primary small" onClick={() => search()}>Search this area</button> for {catLabel}</div>
          : null}
        <div className="mp-legend" aria-label="Legend">
          {(["none", "social", "listed"] as const).map((k) => <span key={k}><i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}</span>)}
          <span><i className="dot ring" />My prospect</span>
        </div>
        <button className="mp-panel-btn" onClick={() => setPanel(!panel)} aria-label={panel ? "Hide the panel" : "Show the panel"}>{panel ? "›" : "‹ Panel"}</button>
      </div>

      {panel && (
        <aside className="mp-panel" aria-label="Map panel">
          <div className="mp-search">
            <input aria-label="Search a city, town or postcode" placeholder={`City, town or postcode in ${COUNTRIES[country].name}`} value={q}
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && q.trim().length >= 2) findPlace(); }} />
            <button className="btn primary" disabled={q.trim().length < 2} onClick={findPlace}>Go</button>
          </div>
          {placeError && <p className="mp-note warn">{placeError}</p>}
          {found && (
            <ul className="mp-found">{found.map((f, i) => (
              <li key={i}><button className="link-btn" onClick={() => { setFound(null); goCity(f.lat, f.lon, f.bounds); }}>{f.name}</button></li>))}</ul>
          )}
          <div className="mp-scroll" ref={panelBody}>
            {(sel || selMine) && (
              <Section title="Selected shop" open={open.details} onToggle={() => toggle("details")}
                actions={<button className="link-btn small" onClick={() => setSelected(null)}>Close</button>}>
                {sel ? (
                  <div className="mp-details">
                    <div className="mp-name">{sel.name}</div>
                    {sel.activity && <div className="muted small">{sel.activity.replaceAll("_", " ")}</div>}
                    <div className={`mp-pill ${sel.website_class}`}><i className="dot" style={{ background: COLOR[sel.website_class] }} />{CLASS_LONG[sel.website_class]}</div>
                    <dl>
                      <dt>Address</dt><dd>{[sel.address, [sel.postal_code, sel.city].filter(Boolean).join(" ")].filter(Boolean).join(", ") || <span className="muted">not listed</span>}</dd>
                      <dt>Phone</dt><dd>{sel.phone ? <a href={`tel:${sel.phone}`}>{sel.phone}</a> : <span className="muted">not listed</span>}</dd>
                      {sel.email && <><dt>Email</dt><dd className="break">{sel.email}</dd></>}
                      {sel.website && <><dt>Web</dt><dd className="break"><a href={sel.website} target="_blank" rel="noreferrer noopener">{sel.website.replace(/^https?:\/\/(www\.)?/, "")}</a></dd></>}
                      {sel.opening_hours && <><dt>Hours</dt><dd className="small">{sel.opening_hours}</dd></>}
                    </dl>
                    <div className="mp-actions">
                      {sel.prospect_id ? <Link className="btn primary" href={`/prospects/${sel.prospect_id}`}>Open prospect</Link>
                        : <ActionButton tone="primary" onAction={() => add([sel.osm_ref])}>Add as prospect</ActionButton>}
                      {!sel.prospect_id && <button className="btn" onClick={() => tick(sel.osm_ref, !checked.has(sel.osm_ref))}>{checked.has(sel.osm_ref) ? "Remove from list" : "Add to my list"}</button>}
                      <a className="small" href={`https://www.openstreetmap.org/${sel.osm_ref}`} target="_blank" rel="noreferrer noopener">OpenStreetMap ↗</a>
                    </div>
                  </div>
                ) : selMine && (
                  <div className="mp-details">
                    <div className="mp-name">{selMine.name}</div>
                    <div className={`mp-pill ${selMine.website_class}`}><i className="dot" style={{ background: COLOR[selMine.website_class] }} />{CLASS_LONG[selMine.website_class]}</div>
                    <dl>
                      <dt>Stage</dt><dd>{selMine.stage}</dd>
                      <dt>Phone</dt><dd>{selMine.phone ? <a href={`tel:${selMine.phone}`}>{selMine.phone}</a> : <span className="muted">not listed</span>}</dd>
                    </dl>
                    <div className="mp-actions"><Link className="btn primary" href={`/prospects/${selMine.id}`}>Open prospect</Link></div>
                  </div>
                )}
              </Section>
            )}

            <Section title="Find businesses" open={open.find} onToggle={() => toggle("find")}>
              <label className="mp-field"><span>Country</span>
                <select aria-label="Country" value={country} onChange={(e) => pickCountry(e.target.value)}>
                  {Object.entries(COUNTRIES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
              <label className="mp-field"><span>Business type</span>
                <select aria-label="Business type" value={category} onChange={(e) => { setCategory(e.target.value); if (canSearch) search(e.target.value); }}>
                  {categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></label>
              <div className="mp-chips" aria-label="Cities">
                {COUNTRIES[country].cities.map(([n, lat, lon]) => <button key={n} className="chip" onClick={() => goCity(lat, lon)}>{n}</button>)}
              </div>
              <button className="btn primary mp-wide" disabled={!canSearch || busy || !categories.length} onClick={() => search()}>{busy ? "Searching…" : "Search this area"}</button>
              {!canSearch && <p className="mp-note">Zoom in to a city to search.</p>}
            </Section>

            <Section title="Show on the map" open={open.show} onToggle={() => toggle("show")}>
              <div className="mp-checks">
                {(["none", "social", "listed", "unknown"] as const).map((k) => (
                  <label key={k}><input type="checkbox" aria-label={CLASS_LONG[k]} checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} />
                    <i className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}{places.length > 0 && k !== "unknown" && <span className="mp-n">{counts[k]}</span>}</label>))}
                <label><input type="checkbox" checked={showMine} onChange={(e) => setShowMine(e.target.checked)} /><i className="dot ring" />My prospects</label>
                <label><input type="checkbox" checked={hideAdded} onChange={(e) => setHideAdded(e.target.checked)} />Hide added</label>
              </div>
              {meta && <p className="mp-note">{places.length} {meta.label.toLowerCase()} found{meta.truncated ? " (first 800 only: zoom in)" : ""}. “No website” comes from OpenStreetMap: a lead to check, not proof.</p>}
            </Section>

            <Section title="My list" count={checked.size} open={open.list} onToggle={() => toggle("list")}>
              {listPlaces.length === 0 ? <p className="mp-note">Tick shops in the results (or “Add to my list”) to add several at once, up to 50.</p> : (
                <>
                  <ul className="mp-list">{listPlaces.map((p) => (
                    <li key={p.osm_ref}><i className="dot" style={{ background: COLOR[p.website_class] }} /><button className="link-btn" onClick={() => select(`p:${p.osm_ref}`)}>{p.name}</button>
                      <button className="link-btn small danger" onClick={() => tick(p.osm_ref, false)}>Remove</button></li>))}</ul>
                  <ActionButton tone="primary" disabled={toAdd.length === 0} onAction={() => add(toAdd)}>{`Add ${toAdd.length} as prospects`}</ActionButton>
                </>
              )}
            </Section>

            {places.length > 0 && (
              <Section title="Results" count={visible.length} open={open.results} onToggle={() => toggle("results")}>
                <ul className="mp-results">{visible.map((p) => (
                  <li key={p.osm_ref} className={selected === `p:${p.osm_ref}` ? "selected" : ""}>
                    {p.prospect_id ? <span className="mp-added" title="Already a prospect">✓</span>
                      : <input type="checkbox" aria-label={`Select ${p.name}`} checked={checked.has(p.osm_ref)} onChange={(e) => tick(p.osm_ref, e.target.checked)} />}
                    <button className="mp-row" onClick={() => { select(`p:${p.osm_ref}`); go(p.lat, p.lon, Math.max(view.zoom, 17)); }}>
                      <i className="dot" style={{ background: COLOR[p.website_class] }} />
                      <span className="mp-row-main"><strong>{p.name}</strong><span className="muted small">{[p.address, p.city].filter(Boolean).join(", ") || "no address listed"}{p.phone ? ` · ${p.phone}` : ""}</span></span>
                    </button>
                  </li>))}</ul>
              </Section>
            )}
          </div>
          <p className="mp-credit">Map data © OpenStreetMap contributors (ODbL). Added shops are stored with the source “OpenStreetMap (map search)”.</p>
        </aside>
      )}
    </div>
  );
}
