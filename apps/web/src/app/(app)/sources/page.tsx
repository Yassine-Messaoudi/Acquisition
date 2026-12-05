"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Empty, ErrorBox, Field, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const BLANK = { name: "", publisher: "", url: "", source_type: "csv_file", jurisdiction: "", terms_url: "", status: "unknown",
  perm_retention: "unknown", perm_enrichment: "unknown", perm_export: "unknown", perm_prospecting: "unknown",
  attribution: "", explanation: "", reviewer: "", reviewed_at: "", review_due: "", allowed_fields: "" };

export default function Sources() {
  const { data, error, loading, reload } = useLoad(() => api<any[]>("/sources"));
  const [edit, setEdit] = useState<any>(null);
  return (
    <>
      <PageHeader title="Source registry" sub="Data permission, privacy basis and permission to contact are separate questions. A source licence is not marketing consent."
        actions={<button className="btn" onClick={() => setEdit({ ...BLANK })}>Record a source</button>} />
      {edit && <SourceForm v={edit} setV={setEdit} onDone={() => { setEdit(null); reload(); }} />}
      <Card>
        {loading ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? (
          <Empty>No sources yet. Typical permitted sources: your own manual research, official open data (e.g. Insee Sirene under its reuse terms), files a business gave you. Google Maps content cannot be harvested into this database.</Empty>
        ) : (
          <div className="table-wrap"><table>
            <thead><tr><th>Name</th><th>Status</th><th>Retain</th><th>Enrich</th><th>Export</th><th>Prospect</th><th>Why allowed</th><th>Review due</th><th></th></tr></thead>
            <tbody>{data.map((s: any) => (
              <tr key={s.id}><td>{s.name} <Fixture on={s.is_fixture} /><div className="muted">{s.publisher}</div></td><td><StateBadge state={s.status} /></td>
                <td>{s.perm_retention}</td><td>{s.perm_enrichment}</td><td>{s.perm_export}</td><td>{s.perm_prospecting}</td>
                <td className="muted">{s.explanation}</td><td>{s.review_due || "—"}{s.review_due && s.review_due < new Date().toISOString().slice(0, 10) && <div><Badge tone="warn">review overdue</Badge></div>}{s.allowed_fields?.length > 0 && <div className="muted">fields: {s.allowed_fields.join(", ")}</div>}</td>
                <td><button className="btn small" onClick={() => setEdit({ ...BLANK, ...Object.fromEntries(Object.entries(s).map(([k, v]) => [k, v ?? ""])) })}>Edit</button></td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </>
  );
}

function SourceForm({ v, setV, onDone }: { v: any; setV: (x: any) => void; onDone: () => void }) {
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  const yn = (k: string) => (
    <Field label={k.replace("perm_", "").replace("_", " ")}><select value={v[k]} onChange={set(k)}>{["unknown", "yes", "no"].map((o) => <option key={o}>{o}</option>)}</select></Field>
  );
  return (
    <Card title={v.id ? "Edit source" : "Record a source"}>
      <div className="form cols">
        <Field label="Name"><input value={v.name} onChange={set("name")} /></Field>
        <Field label="Publisher"><input value={v.publisher} onChange={set("publisher")} /></Field>
        <Field label="URL"><input value={v.url} onChange={set("url")} /></Field>
        <Field label="Terms / licence URL"><input value={v.terms_url} onChange={set("terms_url")} /></Field>
        <Field label="Type"><select value={v.source_type} onChange={set("source_type")}>{["csv_file", "manual", "owner_supplied", "official_open_data", "open_data"].map((o) => <option key={o}>{o}</option>)}</select></Field>
        <Field label="Jurisdiction"><input maxLength={2} value={v.jurisdiction} onChange={set("jurisdiction")} /></Field>
        <Field label="Status"><select value={v.status} onChange={set("status")}>{["unknown", "approved", "restricted", "prohibited"].map((o) => <option key={o}>{o}</option>)}</select></Field>
        {yn("perm_retention")}{yn("perm_enrichment")}{yn("perm_export")}{yn("perm_prospecting")}
        <Field label="Reviewer"><input value={v.reviewer} onChange={set("reviewer")} /></Field>
        <Field label="Reviewed on"><input type="date" value={v.reviewed_at} onChange={set("reviewed_at")} /></Field>
        <Field label="Review due"><input type="date" value={v.review_due} onChange={set("review_due")} /></Field>
      </div>
      <div className="form" style={{ marginTop: 10 }}>
        <Field label="Why the intended use is allowed" hint="Required for approved sources."><textarea value={v.explanation} onChange={set("explanation")} /></Field>
        <Field label="Required attribution"><input value={v.attribution} onChange={set("attribution")} /></Field>
        <Field label="Fields this source allows (comma-separated; empty = all)" hint="Identity fields (names, country) are always kept. Others are dropped on import, e.g. phone,address,postal_code,locality,activity.">
          <input value={Array.isArray(v.allowed_fields) ? v.allowed_fields.join(",") : v.allowed_fields || ""} onChange={set("allowed_fields")} /></Field>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => {
          const af = Array.isArray(v.allowed_fields) ? v.allowed_fields : String(v.allowed_fields || "").split(",").map((x: string) => x.trim()).filter(Boolean);
          const body = { ...v, allowed_fields: af, reviewed_at: v.reviewed_at || null, review_due: v.review_due || null, jurisdiction: v.jurisdiction || null };
          if (v.id) await api(`/sources/${v.id}`, { method: "PUT", json: body });
          else await api("/sources", { method: "POST", json: body });
          onDone();
        }}>Save</ActionButton>
        <button className="btn" onClick={() => setV(null)}>Cancel</button>
      </div>
    </Card>
  );
}
