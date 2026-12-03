"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Card, Empty, ErrorBox, Field, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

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
  return (
    <>
      <PageHeader title="Prospects" sub="Internal prioritization points are a workflow aid, not a probability of purchase."
        actions={<button className="btn" onClick={() => setShowNew((v) => !v)}>Add a business manually</button>} />
      {showNew && <NewProspect onDone={() => { setShowNew(false); reload(); }} />}
      <Card>
        <div className="form cols">
          <Field label="Search"><input value={f.q} placeholder="Name or town" onChange={(e) => { setPage(1); setF({ ...f, q: e.target.value }); }} /></Field>
          <Field label="Country"><select value={f.country} onChange={(e) => { setPage(1); setF({ ...f, country: e.target.value }); }}>
            {["", "FR", "CH", "DE", "US"].map((c) => <option key={c} value={c}>{c || "All"}</option>)}</select></Field>
          <Field label="Sales stage"><select value={f.stage} onChange={(e) => { setPage(1); setF({ ...f, stage: e.target.value }); }}>
            {STAGES.map((c) => <option key={c} value={c}>{c || "All"}</option>)}</select></Field>
          <Field label="Website status"><select value={f.website_status} onChange={(e) => { setPage(1); setF({ ...f, website_status: e.target.value }); }}>
            {WEBSITE.map((c) => <option key={c} value={c}>{c ? c.replaceAll("_", " ") : "All"}</option>)}</select></Field>
          <Field label="Research"><select value={f.research_state} onChange={(e) => { setPage(1); setF({ ...f, research_state: e.target.value }); }}>
            {["", "unreviewed", "researching", "sufficient", "needs_update", "archived"].map((c) => <option key={c} value={c}>{c || "All"}</option>)}</select></Field>
        </div>
      </Card>
      <Card>
        {loading && !d ? <Loading /> : error ? <ErrorBox error={error} onRetry={reload} /> : d.items.length === 0 ? (
          <Empty>No prospects match. Discovery needs a permitted source: <Link href="/imports">import a CSV</Link> or add one manually.</Empty>
        ) : (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>Business</th><th>Place</th><th>Website</th><th>Research</th><th>Stage</th><th className="num">Points</th><th>Next action</th></tr></thead>
              <tbody>
                {d.items.map((o: any) => (
                  <tr key={o.id}>
                    <td><Link href={`/prospects/${o.id}`}>{o.trading_name}</Link> <Fixture on={o.is_fixture} /><div className="muted">{o.legal_name}</div></td>
                    <td>{o.locality || "—"} {o.country}</td>
                    <td>{o.website_status.replaceAll("_", " ")}</td>
                    <td><StateBadge state={o.research_state} /></td>
                    <td><StateBadge state={o.sales_stage} /></td>
                    <td className="num">{o.points === null ? <span className="muted">not scored</span> : `${o.points}/100`}</td>
                    <td>{o.next_action || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
            <div className="row" style={{ marginTop: 8 }}>
              <span className="muted">{d.total} total</span>
              <button className="btn small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <button className="btn small" disabled={page * d.page_size >= d.total} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          </>
        )}
      </Card>
    </>
  );
}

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
