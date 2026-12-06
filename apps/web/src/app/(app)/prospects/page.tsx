"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Card, Empty, ErrorBox, Field, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";
import { Icon } from "@/components/icons";

const WEBSITE = ["", "not_searched", "no_link_in_source", "search_found_none", "social_or_booking_only", "independent_site_found",
  "owner_confirmed_none", "verified_problem"];
const STAGES = ["", "research", "qualified", "contacted", "replied", "discovery", "proposal_sent", "won", "lost", "archived"];

export default function Prospects() {
  const [f, setF] = useState({ q: "", country: "", stage: "", website_status: "", research_state: "" });
  const [page, setPage] = useState(1);
  const [showNew, setShowNew] = useState(false);
  const qs = new URLSearchParams(Object.entries({ ...f, page: String(page) }).filter(([, v]) => v) as [string, string][]).toString();
  const { data, error, loading, reload } = useLoad(() => api(`/opportunities?${qs}`), [qs]);
  const d = data as any;
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setPage(1); setF({ ...f, [k]: e.target.value }); };
  const active = Object.entries(f).filter(([k, v]) => k !== "q" && v).length;
  const first = d ? (page - 1) * d.page_size + 1 : 0;
  return (
    <>
      <PageHeader title="Prospects" sub="Internal prioritization points are a workflow aid, not a probability of purchase."
        actions={<>
          <button className="btn" onClick={() => setShowNew((v) => !v)}>{showNew ? "Close the form" : "Add a business manually"}</button>
          <Link className="btn primary" href="/map"><Icon name="target" size={15} />Discover on the map</Link>
        </>} />
      {showNew && <NewProspect onDone={() => { setShowNew(false); reload(); }} />}
      <section className="ledger" aria-label="Prospect list">
        <div className="ledger-tools" role="search">
          <label className="lt-search"><Icon name="search" size={15} /><span className="sr-only">Search</span>
            <input aria-label="Search" value={f.q} placeholder="Search a name or town" onChange={set("q")} /></label>
          <label className="lt-sel"><span>Country</span><select value={f.country} onChange={set("country")}>
            {["", "FR", "CH", "DE", "US"].map((c) => <option key={c} value={c}>{c || "All"}</option>)}</select></label>
          <label className="lt-sel"><span>Sales stage</span><select value={f.stage} onChange={set("stage")}>
            {STAGES.map((c) => <option key={c} value={c}>{c ? words(c) : "All"}</option>)}</select></label>
          <label className="lt-sel"><span>Website status</span><select value={f.website_status} onChange={set("website_status")}>
            {WEBSITE.map((c) => <option key={c} value={c}>{c ? words(c) : "All"}</option>)}</select></label>
          <label className="lt-sel"><span>Research</span><select value={f.research_state} onChange={set("research_state")}>
            {["", "unreviewed", "researching", "sufficient", "needs_update", "archived"].map((c) => <option key={c} value={c}>{c ? words(c) : "All"}</option>)}</select></label>
          {active > 0 && <button className="link-btn" onClick={() => { setPage(1); setF({ q: f.q, country: "", stage: "", website_status: "", research_state: "" }); }}>Clear {active} filter{active > 1 ? "s" : ""}</button>}
        </div>
        {loading && !d ? <div className="ledger-pad"><Loading /></div> : error ? <div className="ledger-pad"><ErrorBox error={error} onRetry={reload} /></div> : d.items.length === 0 ? (
          <div className="ledger-pad"><Empty>No prospects match. Discover businesses on the <Link href="/map">map</Link>, <Link href="/imports">import a CSV</Link> or add one manually.</Empty></div>
        ) : (
          <>
            <div className="table-wrap"><table className="ledger-table">
              <thead><tr><th>Business</th><th>Place</th><th>Website</th><th>Research</th><th>Stage</th><th className="num">Points</th><th>Next action</th></tr></thead>
              <tbody>
                {d.items.map((o: any) => (
                  <tr key={o.id}>
                    <td className="lg-name"><Link href={`/prospects/${o.id}`}>{o.trading_name}</Link> <Fixture on={o.is_fixture} />
                      {o.legal_name && o.legal_name !== o.trading_name && <div className="muted">{o.legal_name}</div>}</td>
                    <td className="nowrap">{o.locality || "—"} <span className="muted">{o.country}</span></td>
                    <td><span className="web-status"><i className={`dot ${WEB_TONE[o.website_status] || "unknown"}`} aria-hidden="true" />{words(o.website_status)}</span></td>
                    <td><StateBadge state={o.research_state} /></td>
                    <td><StateBadge state={o.sales_stage} /></td>
                    <td className="num">{o.points === null ? <span className="muted">not scored</span>
                      : <span className="pts"><span className="pts-bar" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, o.points))}%` }} /></span><span className="tnum">{o.points}<span className="muted">/100</span></span></span>}</td>
                    <td className="lg-next">{o.next_action || <span className="muted">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <footer className="ledger-foot">
              <span className="muted tnum">{first}–{first + d.items.length - 1} of {d.total}</span>
              <span className="row">
                <button className="btn small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                <button className="btn small" disabled={page * d.page_size >= d.total} onClick={() => setPage(page + 1)}>Next</button>
              </span>
            </footer>
          </>
        )}
      </section>
    </>
  );
}

const words = (s: string) => { const w = s.replaceAll("_", " "); return w.charAt(0).toUpperCase() + w.slice(1); };
// The same colour language as the map: red = no website found, amber = social or booking page only, green = a site exists.
const WEB_TONE: Record<string, string> = {
  no_link_in_source: "none", search_found_none: "none", owner_confirmed_none: "none", verified_problem: "none",
  social_or_booking_only: "social", independent_site_found: "listed", not_searched: "unknown",
};

function NewProspect({ onDone }: { onDone: () => void }) {
  const sources = useLoad(() => api<any[]>("/sources"));
  const [v, setV] = useState<any>({ legal_name: "", trading_name: "", country: "FR", registry_id: "", locality: "", postal_code: "", activity: "", timezone: "Europe/Paris", source_policy_id: "" });
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  if (sources.loading) return <Loading />;
  if (!sources.data?.length) return <Card><Empty>Record a source first (<Link href="/sources">Sources</Link>), even for manual entry: it states where the facts came from.</Empty></Card>;
  return (
    <Card title="Add a business">
      <div className="form cols">
        <Field label="Legal name"><input value={v.legal_name} onChange={set("legal_name")} /></Field>
        <Field label="Trading name"><input value={v.trading_name} onChange={set("trading_name")} /></Field>
        <Field label="Country (ISO)"><input value={v.country} maxLength={2} onChange={set("country")} /></Field>
        <Field label="Registry identifier" hint="SIREN, UID, EIN… leave empty if unknown"><input value={v.registry_id} onChange={set("registry_id")} /></Field>
        <Field label="Town"><input value={v.locality} onChange={set("locality")} /></Field>
        <Field label="Postal code"><input value={v.postal_code} onChange={set("postal_code")} /></Field>
        <Field label="Activity"><input value={v.activity} onChange={set("activity")} /></Field>
        <Field label="Time zone (IANA)"><input value={v.timezone} onChange={set("timezone")} /></Field>
        <Field label="Source"><select value={v.source_policy_id} onChange={set("source_policy_id")}>
          <option value="">Choose…</option>{sources.data.map((s: any) => <option key={s.id} value={s.id}>{s.name} ({s.status})</option>)}</select></Field>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => {
          const r = await api("/opportunities", { method: "POST", json: { ...v, registry_id: v.registry_id || null, timezone: v.timezone || null } });
          onDone();
          window.location.href = `/prospects/${r.id}`;
        }}>Create</ActionButton>
      </div>
    </Card>
  );
}
