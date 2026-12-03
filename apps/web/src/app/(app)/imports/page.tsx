"use client";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Field, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Imports() {
  const sources = useLoad(() => api<any[]>("/sources"));
  const history = useLoad(() => api<any[]>("/imports"));
  const profiles = useLoad(() => api<any[]>("/import-profiles"));
  const [profileId, setProfileId] = useState("");
  const [profileName, setProfileName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [sourceId, setSourceId] = useState("");
  const [country, setCountry] = useState("FR");
  const [preview, setPreview] = useState<any>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [error, setError] = useState<ApiError | null>(null);

  async function runPreview(map?: Record<string, string>) {
    if (!file || !sourceId) return;
    setError(null);
    const fd = new FormData();
    fd.append("file", file);
    fd.append("source_policy_id", sourceId);
    fd.append("default_country", country);
    if (profileId && !map) fd.append("profile_id", profileId);
    if (map) fd.append("mapping", JSON.stringify(Object.fromEntries(Object.entries(map).filter(([, v]) => v))));
    try {
      const r = await api("/imports/preview", { method: "POST", body: fd });
      setPreview(r);
      setMapping(r.mapping);
    } catch (e) {
      setError(e as ApiError);
    }
  }

  return (
    <>
      <PageHeader title="Import a permitted file" sub="Preview (dry run) first; the commit applies exactly that preview. Imports never send mail." />
      <Card title="1. File and source">
        {sources.loading ? <Loading /> : !sources.data?.length ? <Empty>Record the file's source and its permissions first: <Link href="/sources">Sources</Link>.</Empty> : (
          <div className="form cols">
            <Field label="CSV file" hint="UTF-8 or Windows-1252, comma or semicolon. Max 5 MB / 20,000 rows: filter large registries locally.">
              <input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }} />
            </Field>
            <Field label="Source policy"><select value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
              <option value="">Choose…</option>
              {sources.data.map((s: any) => <option key={s.id} value={s.id} disabled={s.status === "prohibited"}>{s.name} ({s.status}, prospecting: {s.perm_prospecting})</option>)}
            </select></Field>
            <Field label="Default country"><input maxLength={2} value={country} onChange={(e) => setCountry(e.target.value.toUpperCase())} /></Field>
            <Field label="Mapping profile" hint="Automatic: a saved profile with the same columns is applied."><select value={profileId} onChange={(e) => setProfileId(e.target.value)}>
              <option value="">Automatic</option>{(profiles.data || []).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
            <ActionButton tone="primary" disabled={!file || !sourceId} onAction={() => runPreview()}>Preview</ActionButton>
          </div>
        )}
        <ErrorBox error={error} />
      </Card>
      {preview && (
        <>
          {preview.targets && <Card title="2. Field mapping">
            <div className="form cols">
              {preview.targets.map((t: string) => (
                <Field key={t} label={t.replaceAll("_", " ")}>
                  <select value={mapping[t] || ""} onChange={(e) => setMapping({ ...mapping, [t]: e.target.value })}>
                    <option value="">— not mapped —</option>
                    {preview.headers.map((h: string) => <option key={h} value={h}>{h}</option>)}
                  </select>
                </Field>
              ))}
            </div>
            {preview.profile && <p className="muted">Applied saved profile: <strong>{preview.profile}</strong></p>}
            <div className="row" style={{ marginTop: 10 }}>
              <ActionButton onAction={() => runPreview(mapping)}>Preview again with this mapping</ActionButton>
              <input aria-label="Profile name" placeholder="Profile name" value={profileName} onChange={(e) => setProfileName(e.target.value)} />
              <ActionButton disabled={!profileName.trim()} onAction={async () => { await api(`/imports/${preview.id}/profile`, { method: "POST", json: { name: profileName } }); setProfileName(""); profiles.reload(); }}>Save mapping as profile</ActionButton>
            </div>
          </Card>}
          {preview.source_warnings?.length > 0 && <Card title="Source rights">{preview.source_warnings.map((w: string, i: number) => <div key={i} className="notice" style={{ marginBottom: 4 }}>{w}</div>)}</Card>}
          <Card title="3. Dry-run result" actions={preview.status === "previewed" ? (
            <ActionButton tone="primary" onAction={async () => { const r = await api(`/imports/${preview.id}/commit`, { method: "POST" }); setPreview({ ...preview, ...r }); history.reload(); }}>Commit this preview</ActionButton>
          ) : <Badge tone="good">committed</Badge>}>
            <p>{Object.entries(preview.counts).map(([k, v]) => <Badge key={k} tone={k === "rejected" || k === "conflicting" ? "warn" : "neutral"}>{k}: {v as number}</Badge>)} <span className="muted">encoding {preview.encoding}</span></p>
            <div className="table-wrap"><table>
              <thead><tr><th>Row</th><th>Outcome</th><th>Name</th><th>Address</th><th>Email</th><th>Messages</th><th>Decision</th></tr></thead>
              <tbody>{preview.rows.map((r: any) => (
                <tr key={r.row}><td>{r.row}</td><td><StateBadge state={r.outcome} /></td><td>{r.trading_name || "—"}{r.registry_id && <div className="muted">{r.registry_id}</div>}</td>
                  <td>{[r.address, r.postal_code, r.country].filter(Boolean).join(", ") || "—"}</td><td>{r.email || "—"}</td>
                  <td className="muted">{r.messages.join(" ")}{r.candidate && <div>Existing: <strong>{r.candidate.trading_name}</strong> — {[r.candidate.address, r.candidate.postal_code].filter(Boolean).join(", ")}</div>}</td>
                  <td>{r.resolution ? <><StateBadge state={r.resolution} />{r.resolution_reason && <div className="muted">{r.resolution_reason}</div>}</> :
                    r.outcome === "conflicting" && preview.status === "committed" ? <Resolve r={r} onDone={async () => { const r = await api(`/imports/${preview.id}`); setPreview({ ...preview, ...r }); }} /> : null}</td></tr>
              ))}</tbody>
            </table></div>
          </Card>
        </>
      )}
      <Card title="Import history">
        {history.loading ? <Loading /> : !history.data?.length ? <p className="muted">No imports yet.</p> : (
          <table><thead><tr><th>File</th><th>Source</th><th>Status</th><th>Counts</th><th>When</th><th></th></tr></thead><tbody>
            {history.data.map((b: any) => <tr key={b.id}><td>{b.filename}</td><td>{b.source}</td><td><StateBadge state={b.status} /></td>
              <td className="muted">{b.counts ? Object.entries(b.counts).map(([k, v]) => `${k} ${v}`).join(" · ") : ""}</td><td><Dt value={b.committed_at || b.created_at} /></td>
              <td><ActionButton small onAction={async () => { setPreview(await api(`/imports/${b.id}`)); window.scrollTo(0, 0); }}>Open</ActionButton></td></tr>)}
          </tbody></table>
        )}
      </Card>
    </>
  );
}

function Resolve({ r, onDone }: { r: any; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const go = (action: string) => async () => {
    await api(`/import-rows/${r.id}/resolve`, { method: "POST", json: { action, reason: reason || null } });
    onDone();
  };
  return (
    <div className="form" style={{ minWidth: 200 }}>
      <input aria-label={`Reason for row ${r.row}`} placeholder="Why (required to create or link)" value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="row">
        <ActionButton small disabled={!reason.trim()} onAction={go("create_new")}>Separate business</ActionButton>
        {r.candidate && <ActionButton small disabled={!reason.trim()} onAction={go("link_existing")}>Same as existing</ActionButton>}
        <ActionButton small onAction={go("ignore")}>Ignore row</ActionButton>
      </div>
    </div>
  );
}
