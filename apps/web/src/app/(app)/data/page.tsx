"use client";
import { useEffect, useState } from "react";
import { api, newKey } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Field, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const KINDS: [string, string, string][] = [
  ["full_json", "Full data bundle (JSON)", "Everything needed to move systems: source terms, evidence provenance and every suppression. No passwords or credentials."],
  ["prospects_csv", "Prospects (CSV)", "One row per prospect with its source and export permission. Rows whose source forbids export are withheld."],
  ["suppressions_csv", "Suppressions (CSV)", "Every address that must not be contacted, with reason and date."],
  ["ledger_csv", "Payment ledger (CSV)", "Receipts, refunds and reversals with allocations."],
];

export default function DataPage() {
  return (
    <>
      <PageHeader title="Data, retention and backups" sub="Exports are built in the background and downloaded while signed in. Retention never removes suppressions, the audit trail or financial records." />
      <Exports />
      <Retention />
      <Backups />
    </>
  );
}

function Exports() {
  const list = useLoad(() => api<any[]>("/exports"));
  const pending = (list.data || []).some((j: any) => ["queued", "running"].includes(j.status));
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(list.reload, 2000);
    return () => clearInterval(t);
  }, [pending, list.reload]);
  return (
    <Card title="Exports">
      <div className="grid2">{KINDS.map(([k, l, d]) => (
        <div key={k} className="card inset"><strong>{l}</strong><p className="muted">{d}</p>
          <ActionButton small onAction={async () => { await api("/exports", { method: "POST", json: { kind: k } }); list.reload(); }}>Prepare</ActionButton></div>
      ))}</div>
      {list.loading && !list.data ? <Loading /> : list.error ? <ErrorBox error={list.error} /> : !list.data?.length ? <Empty>No exports yet.</Empty> : (
        <div className="table-wrap"><table>
          <thead><tr><th>Requested</th><th>Kind</th><th>Status</th><th>Rows</th><th>SHA-256</th><th></th></tr></thead>
          <tbody>{list.data.map((j: any) => (
            <tr key={j.id}><td><Dt value={j.created_at} /></td><td>{j.kind.replace("_", " ")}</td><td><StateBadge state={j.status} />{j.error && <div className="error">{j.error}</div>}</td>
              <td className="muted">{j.row_counts ? (j.kind === "full_json" ? `${Object.values(j.row_counts).reduce((a: number, b: any) => a + b, 0)} rows in ${Object.keys(j.row_counts).length} tables`
                : Object.entries(j.row_counts).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v}`).join(", ")) : "—"}</td>
              <td className="muted" title={j.sha256 || ""}>{j.sha256 ? j.sha256.slice(0, 12) + "…" : "—"}</td>
              <td>{j.status === "done" && <a className="btn small" href={`/api/v1/exports/${j.id}/download`}>Download ({Math.ceil(j.size_bytes / 1024)} KB)</a>}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </Card>
  );
}

function Retention() {
  const { data, error, loading, reload, setData } = useLoad(() => api("/retention"));
  const r = data as any;
  const [result, setResult] = useState<any>(null);
  if (loading && !r) return <Card title="Retention"><Loading /></Card>;
  if (error) return <Card title="Retention"><ErrorBox error={error} onRetry={reload} /></Card>;
  const due = Object.values(r.preview as Record<string, number>).reduce((a, b) => a + b, 0);
  return (
    <Card title="Retention" actions={<ActionButton small tone="danger" disabled={due === 0}
      confirmText={`Apply retention now? ${due} record(s) will be erased or removed. This cannot be undone.`}
      onAction={async () => { setResult(await api("/retention/run", { method: "POST", idempotencyKey: newKey() })); reload(); }}>Apply now ({due})</ActionButton>}>
      <p className="muted">No legal duration is assumed. A class runs only when you set a period and record why it fits. The worker applies the periods daily.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Data</th><th>Effect</th><th>Keep for</th><th>Basis</th><th className="num">Due now</th><th></th></tr></thead>
        <tbody>{r.policies.map((p: any) => <PolicyRow key={p.data_class} p={p} due={r.preview[p.data_class]} onSaved={setData} />)}</tbody>
      </table></div>
      <p className="muted">Never removed here: {r.never.join("; ")}.</p>
      {result && <div className="notice">Applied: {Object.entries(result.counts).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(", ") || "nothing was due"}.</div>}
      {r.runs.length > 0 && <><h3>Recent runs</h3><ul>{r.runs.map((x: any) => (
        <li key={x.id}><Dt value={x.at} /> ({x.trigger}): {Object.entries(x.counts).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(", ") || "nothing due"}</li>))}</ul></>}
    </Card>
  );
}

function PolicyRow({ p, due, onSaved }: { p: any; due: number | undefined; onSaved: (d: any) => void }) {
  const [days, setDays] = useState(p.keep_days === null ? "" : String(p.keep_days));
  const [basis, setBasis] = useState(p.basis || "");
  const changed = days !== (p.keep_days === null ? "" : String(p.keep_days)) || basis !== (p.basis || "");
  return (
    <tr>
      <td><strong>{p.label}</strong></td><td className="muted">{p.effect}</td>
      <td><input aria-label={`Days to keep ${p.label}`} style={{ width: 80 }} inputMode="numeric" placeholder="keep" value={days} onChange={(e) => setDays(e.target.value)} /> days</td>
      <td><input aria-label={`Basis for ${p.label}`} value={basis} onChange={(e) => setBasis(e.target.value)} placeholder="Why this period" /></td>
      <td className="num">{due === undefined ? <span className="muted">off</span> : due}</td>
      <td><ActionButton small disabled={!changed} onAction={async () => {
        onSaved(await api(`/retention/${p.data_class}`, { method: "PUT", json: { version: p.version, keep_days: days === "" ? null : Number(days), basis } }));
      }}>Save</ActionButton></td>
    </tr>
  );
}

function Backups() {
  const { data, error, loading } = useLoad(() => api("/diagnostics"));
  const b = (data as any)?.backups;
  return (
    <Card title="Backups and restore checks">
      {loading && !data ? <Loading /> : error ? <ErrorBox error={error} /> : (
        <>
          <div className="grid2">
            <div><h3>Last backup</h3>{b.last_backup ? <p><Badge tone={b.last_backup.age_hours > 168 ? "warn" : "good"}>{Math.round(b.last_backup.age_hours)} h ago</Badge> {b.last_backup.file}
              <span className="muted"> · {Math.ceil(b.last_backup.size_bytes / 1024)} KB · sha256 {b.last_backup.sha256?.slice(0, 12)}…</span></p> : <p><Badge tone="bad">none</Badge></p>}</div>
            <div><h3>Last successful restore check</h3>{b.last_restore_check ? <p><Badge tone="good">{Math.round(b.last_restore_check.age_hours)} h ago</Badge> {b.last_restore_check.file}
              <span className="muted"> · {b.last_restore_check.details}</span></p> : <p><Badge tone="bad">none</Badge></p>}</div>
          </div>
          {b.warnings.map((w: string) => <div key={w} className="notice" style={{ marginTop: 6 }}>{w}</div>)}
          <p className="muted">Backups run on the host with the database tool container; the browser cannot start them. See README → Backup and restore:</p>
          <pre>{`docker compose run --rm backup backup
docker compose run --rm backup verify <caw-YYYYMMDD-HHMMSS.dump>`}</pre>
        </>
      )}
    </Card>
  );
}
