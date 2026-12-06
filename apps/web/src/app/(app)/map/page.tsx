"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Field, PageHeader } from "@/components/ui";
import type { Bounds, MapPoint } from "@/components/mapview";

const MapView = dynamic(() => import("@/components/mapview"), { ssr: false, loading: () => <div className="mapbox mapbox-loading">Loading the map…</div> });

// Country view and a few cities to jump to (zoomed in enough to search).
const COUNTRIES: Record<string, { name: string; c: [number, number, number]; cities: [string, number, number][] }> = {
  CH: { name: "Switzerland", c: [46.8, 8.23, 8], cities: [["Zürich", 47.3769, 8.5417], ["Genève", 46.2044, 6.1432], ["Basel", 47.5596, 7.5886], ["Lausanne", 46.5197, 6.6323], ["Bern", 46.948, 7.4474], ["Lugano", 46.0037, 8.9511], ["Luzern", 47.0502, 8.3093], ["St. Gallen", 47.4245, 9.3767]] },
  FR: { name: "France", c: [46.6, 2.4, 6], cities: [["Paris", 48.8566, 2.3522], ["Lyon", 45.764, 4.8357], ["Marseille", 43.2965, 5.3698], ["Toulouse", 43.6047, 1.4442], ["Lille", 50.6292, 3.0573], ["Nice", 43.7102, 7.262], ["Bordeaux", 44.8378, -0.5792], ["Valence", 44.9334, 4.8924]] },
  DE: { name: "Germany", c: [51.1, 10.4, 6], cities: [["Berlin", 52.52, 13.405], ["Hamburg", 53.5511, 9.9937], ["München", 48.1351, 11.582], ["Köln", 50.9375, 6.9603], ["Frankfurt", 50.1109, 8.6821], ["Stuttgart", 48.7758, 9.1829]] },
  AT: { name: "Austria", c: [47.6, 14.1, 7], cities: [["Wien", 48.2082, 16.3738], ["Graz", 47.0707, 15.4395], ["Linz", 48.3069, 14.2858], ["Salzburg", 47.8095, 13.055], ["Innsbruck", 47.2692, 11.4041]] },
  BE: { name: "Belgium", c: [50.6, 4.6, 8], cities: [["Bruxelles", 50.8503, 4.3517], ["Antwerpen", 51.2194, 4.4025], ["Liège", 50.6326, 5.5797], ["Gent", 51.0543, 3.7174]] },
  NL: { name: "Netherlands", c: [52.2, 5.3, 7], cities: [["Amsterdam", 52.3676, 4.9041], ["Rotterdam", 51.9244, 4.4777], ["Den Haag", 52.0705, 4.3007], ["Utrecht", 52.0907, 5.1214]] },
  LU: { name: "Luxembourg", c: [49.8, 6.1, 10], cities: [["Luxembourg", 49.6116, 6.1319], ["Esch-sur-Alzette", 49.4958, 5.9806]] },
  IT: { name: "Italy", c: [42.8, 12.5, 6], cities: [["Milano", 45.4642, 9.19], ["Roma", 41.9028, 12.4964], ["Torino", 45.0703, 7.6869], ["Napoli", 40.8518, 14.2681]] },
  ES: { name: "Spain", c: [40.3, -3.7, 6], cities: [["Madrid", 40.4168, -3.7038], ["Barcelona", 41.3874, 2.1686], ["Valencia", 39.4699, -0.3763], ["Sevilla", 37.3891, -5.9845]] },
  PT: { name: "Portugal", c: [39.6, -8.0, 7], cities: [["Lisboa", 38.7223, -9.1393], ["Porto", 41.1579, -8.6291]] },
  GB: { name: "United Kingdom", c: [54.0, -2.5, 6], cities: [["London", 51.5072, -0.1276], ["Manchester", 53.4808, -2.2426], ["Birmingham", 52.4862, -1.8904], ["Glasgow", 55.8642, -4.2518]] },
  IE: { name: "Ireland", c: [53.4, -8.0, 7], cities: [["Dublin", 53.3498, -6.2603], ["Cork", 51.8985, -8.4756]] },
  MA: { name: "Morocco", c: [31.8, -7.1, 6], cities: [["Casablanca", 33.5731, -7.5898], ["Rabat", 34.0209, -6.8416], ["Marrakech", 31.6295, -7.9811], ["Fès", 34.0181, -5.0078], ["Tanger", 35.7595, -5.834], ["Agadir", 30.4278, -9.5981]] },
  TN: { name: "Tunisia", c: [34.0, 9.5, 7], cities: [["Tunis", 36.8065, 10.1815], ["Sfax", 34.7406, 10.7603], ["Sousse", 35.8256, 10.636]] },
  DZ: { name: "Algeria", c: [28.0, 2.6, 5], cities: [["Alger", 36.7538, 3.0588], ["Oran", 35.6971, -0.6308], ["Constantine", 36.365, 6.6147]] },
};
const MAX_SPAN = 0.6;
const COLOR: Record<string, string> = { none: "#d92d20", social: "#f79009", listed: "#12b76a", unknown: "#98a2b3" };
const CLASS_LABEL: Record<string, string> = { none: "No website listed", social: "Social / booking page only", listed: "Website listed", unknown: "Not checked yet" };

type Place = { osm_ref: string; name: string; lat: number; lon: number; address: string | null; postal_code: string | null; city: string | null;
  country: string; phone: string | null; email: string | null; website: string | null; website_class: string; opening_hours: string | null;
  activity: string | null; prospect_id: string | null };
type Mine = { id: string; name: string; lat: number; lon: number; stage: string; website_status: string; website_class: string;
  phone: string | null; city: string | null; activity: string | null };

export default function MapPage() {
  const [country, setCountry] = useState("CH");
  const [category, setCategory] = useState("hairdresser");
  const [categories, setCategories] = useState<{ key: string; label: string }[]>([]);
  const [view, setView] = useState({ lat: COUNTRIES.CH.c[0], lon: COUNTRIES.CH.c[1], zoom: COUNTRIES.CH.c[2], seq: 0 });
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
  const [city, setCity] = useState("");
  const [searched, setSearched] = useState<Bounds | null>(null);
  const autoSearch = useRef(false); // search once the map has finished moving to the chosen city
  const details = useRef<HTMLDivElement>(null);

  useEffect(() => { api("/map/categories").then((c: any) => setCategories(c)).catch(() => {}); }, []);
  const span = bounds ? Math.max(bounds.north - bounds.south, bounds.east - bounds.west) : 99;
  const canSearch = span <= MAX_SPAN;

  const loadMine = async (b: Bounds | null = bounds) => {
    if (!b) return;
    try { setMine(((await api(`/map/prospects?${new URLSearchParams(Object.entries(b).map(([k, v]) => [k, String(v)]))}`)) as any).prospects); } catch { /* shown elsewhere */ }
  };
  useEffect(() => { const t = setTimeout(() => loadMine(), 300); return () => clearTimeout(t); }, [bounds]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = (lat: number, lon: number, zoom: number) => setView((v) => ({ lat, lon, zoom, seq: v.seq + 1 }));
  const pickCountry = (c: string) => { setCountry(c); setCity(""); autoSearch.current = false; const x = COUNTRIES[c].c; go(x[0], x[1], x[2]); };

  const search = async (cat: string = category, b: Bounds | null = bounds) => {
    if (!b || busy) return;
    setBusy(true); setError(null);
    try {
      const qs = new URLSearchParams({ category: cat, country, ...Object.fromEntries(Object.entries(b).map(([k, v]) => [k, String(v)])) });
      const d: any = await api(`/map/search?${qs}`);
      setPlaces(d.places); setChecked(new Set()); setSelected(null); setSearched(b);
      setMeta({ truncated: d.truncated, label: categories.find((c) => c.key === cat)?.label || cat });
    } catch (e: any) {
      // Never leave the previous area's dots and counts on screen after a failed search.
      setError(e?.message || String(e)); setPlaces([]); setMeta(null); setSearched(null); setSelected(null);
    } finally { setBusy(false); }
  };
  useEffect(() => {
    if (autoSearch.current && bounds && canSearch && categories.length) { autoSearch.current = false; search(); }
  }, [bounds, categories]); // eslint-disable-line react-hooks/exhaustive-deps
  const select = (key: string) => {
    setSelected(key);
    if (window.innerWidth < 900) setTimeout(() => details.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50);
  };
  const center = bounds ? { lat: (bounds.north + bounds.south) / 2, lon: (bounds.east + bounds.west) / 2 } : null;
  const moved = !!(searched && center && (center.lat < searched.south || center.lat > searched.north || center.lon < searched.west || center.lon > searched.east));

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
    ...visible.map((p) => ({ key: `p:${p.osm_ref}`, lat: p.lat, lon: p.lon, color: COLOR[p.website_class], mine: !!p.prospect_id,
      label: `${p.name}${p.prospect_id ? " (prospect)" : ""}`, selected: selected === `p:${p.osm_ref}` })),
    ...mineVisible.map((m) => ({ key: `m:${m.id}`, lat: m.lat, lon: m.lon, color: COLOR[m.website_class], mine: true,
      label: `${m.name} (prospect, ${m.stage})`, selected: selected === `m:${m.id}` })),
  ];
  const counts = { none: 0, social: 0, listed: 0 } as Record<string, number>;
  places.forEach((p) => { counts[p.website_class] = (counts[p.website_class] || 0) + 1; });
  const sel = selected?.startsWith("p:") ? places.find((p) => `p:${p.osm_ref}` === selected) : null;
  const selMine = selected?.startsWith("m:") ? mine.find((m) => `m:${m.id}` === selected) : null;
  const toAdd = [...checked].filter((r) => !places.find((p) => p.osm_ref === r)?.prospect_id);

  return (
    <>
      <PageHeader title="Map" sub="Find local businesses on OpenStreetMap and see which ones list no website. Red: no website listed. Orange: only a social or booking page. Green: a website is listed." />
      <Card>
        <div className="form cols map-controls">
          <Field label="Country"><select value={country} onChange={(e) => pickCountry(e.target.value)}>
            {Object.entries(COUNTRIES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></Field>
          <Field label="City"><select value={city} onChange={(e) => { const c = COUNTRIES[country].cities.find((x) => x[0] === e.target.value); setCity(e.target.value); if (c) { autoSearch.current = true; go(c[1], c[2], 14); } }}>
            <option value="">Jump to a city…</option>{COUNTRIES[country].cities.map(([n]) => <option key={n} value={n}>{n}</option>)}</select></Field>
          <Field label="Business type"><select value={category} onChange={(e) => { setCategory(e.target.value); if (canSearch) search(e.target.value); }}>
            {categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
          <div className="field"><span className="label">&nbsp;</span>
            <button className="btn primary" disabled={!canSearch || busy || !categories.length} onClick={() => search()}>{busy ? "Searching…" : "Search this area"}</button>
            {!canSearch && <span className="hint">Zoom in to a city to search.</span>}</div>
        </div>
        <div className="row map-legend">
          {(["none", "social", "listed", "unknown"] as const).map((k) => (
            <label key={k} className="row"><input type="checkbox" checked={show[k]} onChange={(e) => setShow({ ...show, [k]: e.target.checked })} />
              <span className="dot" style={{ background: COLOR[k] }} />{CLASS_LABEL[k]}{k !== "unknown" && places.length > 0 && <span className="muted"> ({counts[k]})</span>}</label>))}
          <label className="row"><input type="checkbox" checked={showMine} onChange={(e) => setShowMine(e.target.checked)} /><span className="dot ring" />My prospects</label>
          <label className="row"><input type="checkbox" checked={hideAdded} onChange={(e) => setHideAdded(e.target.checked)} />Hide places already added</label>
        </div>
        {meta && <p className="muted small">{places.length} {meta.label.toLowerCase()} found in this area{meta.truncated ? " (only the first 800: zoom in to see all)" : ""}. OpenStreetMap is volunteer data: “no website listed” is a lead, not proof. Check before you call.</p>}
      </Card>

      <div className="map-layout">
        <div className="map-wrap">
          <MapView points={points} view={view} onSelect={select} onBounds={setBounds} />
          {busy ? <div className="map-overlay"><span className="spinner" />Searching OpenStreetMap for {(categories.find((c) => c.key === category)?.label || "").toLowerCase()}… this usually takes 10 to 40 seconds, sometimes up to a minute and a half.</div>
            : error ? <div className="map-overlay map-overlay-error"><span>{error}</span>{canSearch && <button className="btn primary small" onClick={() => search()}>Try again</button>}</div>
            : !canSearch && places.length === 0 ? <div className="map-overlay">Choose a city above, or zoom in on the map, to see the shops.</div>
            : moved ? <div className="map-overlay"><button className="btn primary small" onClick={() => search()}>Search here</button> You moved the map: the dots are from the previous area.</div>
            : null}
        </div>
        <div ref={details}><Card title="Details" className="map-details">
          {sel ? (
            <div className="stack">
              <div><strong>{sel.name}</strong>{sel.activity && <div className="muted">{sel.activity.replaceAll("_", " ")}</div>}</div>
              <div><Badge tone={sel.website_class === "none" ? "bad" : sel.website_class === "social" ? "warn" : "good"}>{CLASS_LABEL[sel.website_class]}</Badge></div>
              <div>{[sel.address, [sel.postal_code, sel.city].filter(Boolean).join(" ")].filter(Boolean).join(", ") || <span className="muted">No address listed</span>}</div>
              {sel.phone && <div>Phone: <a href={`tel:${sel.phone}`}>{sel.phone}</a></div>}
              {sel.email && <div>Email: {sel.email}</div>}
              {sel.website && <div className="break">Website: <a href={sel.website} target="_blank" rel="noreferrer noopener">{sel.website}</a></div>}
              {sel.opening_hours && <div className="muted small">Hours: {sel.opening_hours}</div>}
              <div className="small"><a href={`https://www.openstreetmap.org/${sel.osm_ref}`} target="_blank" rel="noreferrer noopener">View on OpenStreetMap</a></div>
              {sel.prospect_id ? <Link className="btn" href={`/prospects/${sel.prospect_id}`}>Open prospect</Link>
                : <ActionButton tone="primary" onAction={() => add([sel.osm_ref])}>Add as prospect</ActionButton>}
            </div>
          ) : selMine ? (
            <div className="stack">
              <div><strong>{selMine.name}</strong>{selMine.activity && <div className="muted">{selMine.activity}</div>}</div>
              <div><Badge tone={selMine.website_class === "none" ? "bad" : selMine.website_class === "social" ? "warn" : selMine.website_class === "listed" ? "good" : "neutral"}>{CLASS_LABEL[selMine.website_class]}</Badge> <Badge>{selMine.stage}</Badge></div>
              {selMine.phone && <div>Phone: <a href={`tel:${selMine.phone}`}>{selMine.phone}</a></div>}
              <Link className="btn" href={`/prospects/${selMine.id}`}>Open prospect</Link>
            </div>
          ) : <p className="muted">Click a point on the map, or a row below.</p>}
        </Card></div>
      </div>

      {places.length > 0 && (
        <Card title={`Results (${visible.length} shown)`} actions={<ActionButton tone="primary" disabled={toAdd.length === 0} onAction={() => add(toAdd)}>{`Add selected as prospects (${toAdd.length})`}</ActionButton>}>
          <div className="table-wrap map-results"><table>
            <thead><tr><th><input type="checkbox" aria-label="Select all shown" checked={visible.filter((p) => !p.prospect_id).length > 0 && visible.filter((p) => !p.prospect_id).every((p) => checked.has(p.osm_ref))}
              onChange={(e) => setChecked(e.target.checked ? new Set(visible.filter((p) => !p.prospect_id).slice(0, 50).map((p) => p.osm_ref)) : new Set())} /></th>
              <th>Business</th><th>Address</th><th>Phone</th><th>Website</th><th></th></tr></thead>
            <tbody>{visible.map((p) => (
              <tr key={p.osm_ref} className={selected === `p:${p.osm_ref}` ? "selected" : ""} onClick={() => { select(`p:${p.osm_ref}`); go(p.lat, p.lon, Math.max(view.zoom, 16)); }}>
                <td onClick={(e) => e.stopPropagation()}>{!p.prospect_id && <input type="checkbox" aria-label={`Select ${p.name}`} checked={checked.has(p.osm_ref)}
                  onChange={(e) => { const s = new Set(checked); if (e.target.checked) { if (s.size < 50) s.add(p.osm_ref); } else s.delete(p.osm_ref); setChecked(s); }} />}</td>
                <td><span className="dot" style={{ background: COLOR[p.website_class] }} /> {p.name}</td>
                <td className="muted">{[p.address, p.city].filter(Boolean).join(", ") || "—"}</td>
                <td className="nowrap">{p.phone ? <a href={`tel:${p.phone}`} onClick={(e) => e.stopPropagation()}>{p.phone}</a> : <span className="muted">—</span>}</td>
                <td className="break">{p.website_class === "none" ? <Badge tone="bad">none listed</Badge> : p.website ? <a href={p.website} target="_blank" rel="noreferrer noopener" onClick={(e) => e.stopPropagation()}>{p.website.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40)}</a> : <Badge tone="warn">social only</Badge>}</td>
                <td onClick={(e) => e.stopPropagation()}>{p.prospect_id ? <Link href={`/prospects/${p.prospect_id}`}>Prospect</Link> : null}</td>
              </tr>))}</tbody>
          </table></div>
        </Card>
      )}
      <p className="muted small">Map data and search results © OpenStreetMap contributors, available under the Open Database License. Places you add are stored with the source “OpenStreetMap (map search)”.</p>
    </>
  );
}
