"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, ErrorBox, Field, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Diagnostics() {
  const { data, error, loading, reload } = useLoad(() => api("/diagnostics"));
  const [url, setUrl] = useState("");
  const [res, setRes] = useState<any>(null);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const d = data as any;
  return (
    <>
      <PageHeader title="Diagnostics" sub="What is running, what is configured, and what is not." actions={<ActionButton small onAction={async () => reload()}>Refresh</ActionButton>} />
      <div className="grid2">
        <Card title="Runtime">
          <dl className="kv"><dt>Environment</dt><dd>{d.app_env}</dd><dt>Database</dt><dd><Badge tone="good">{d.database}</Badge></dd></dl>
          <h3>Workers</h3>
          {d.workers.length === 0 ? <p className="notice">No worker heartbeat recorded. Scheduled mail will not be sent.</p> : (
            <ul>{d.workers.map((w: any) => <li key={w.id}>{w.alive ? <Badge tone="good">alive</Badge> : <Badge tone="bad">stale</Badge>} {w.id} — <Dt value={w.seen_at} /></li>)}</ul>
          )}
          {d.older_workers > 0 && <p className="muted">{d.older_workers} older worker record(s) from previous restarts hidden.</p>}
        </Card>
        <Card title="Mail">
          <p><StateBadge state={d.mail.transport.paused ? "paused" : d.mail.transport.mode} /> {d.mail.transport.label}</p>
          <dl className="kv">
            <dt>SMTP</dt><dd>{d.mail.smtp_host || "—"}:{d.mail.smtp_port} ({d.mail.smtp_security})</dd>
            <dt>Daily limit</dt><dd>{d.mail.daily_limit}</dd><dt>Send window</dt><dd>{d.mail.send_window}</dd>
            <dt>Oldest scheduled</dt><dd>{d.mail.oldest_scheduled ? <Dt value={d.mail.oldest_scheduled} /> : "—"}</dd>
          </dl>
          <p>{Object.entries(d.mail.outbox_states).map(([k, v]) => <Badge key={k}>{k.replaceAll("_", " ")}: {String(v)}</Badge>)}</p>
          <h3>Inbound mailbox</h3>
          <p className="muted">{d.inbox.imap} · every {d.inbox.sync_interval_seconds} s</p>
          {(d.inbox.mailboxes || []).map((m: any) => (
            <p key={m.account + m.mailbox}>{m.last_error ? <Badge tone="bad">error</Badge> : <Badge tone="good">ok</Badge>} {m.mailbox} — UID {m.last_uid}, UIDVALIDITY {m.uid_validity ?? "—"}, {m.rescans} rescan(s), last sync <Dt value={m.last_sync_at} />{m.last_error && <span className="muted"> — {m.last_error}</span>}</p>
          ))}
        </Card>
      </div>
      <Card title="Backups, exports and website checks">
        <dl className="kv">
          <dt>Last backup</dt><dd>{d.backups.last_backup
            ? <><Badge tone={d.backups.last_backup.age_hours > 168 ? "warn" : "good"}>{Math.round(d.backups.last_backup.age_hours)} h ago</Badge> {d.backups.last_backup.file}</>
            : <Badge tone="bad">none</Badge>}</dd>
          <dt>Last restore check</dt><dd>{d.backups.last_restore_check
            ? <><Badge tone="good">{Math.round(d.backups.last_restore_check.age_hours)} h ago</Badge> {d.backups.last_restore_check.file}</>
            : <Badge tone="bad">none</Badge>}</dd>
          <dt>Exports waiting</dt><dd>{d.exports_pending}</dd>
          <dt>Website checks</dt><dd>{d.website_checks}</dd>
        </dl>
        {d.backups.warnings.map((w: string) => <div key={w} className="notice" style={{ marginTop: 6 }}>{w}</div>)}
        <p className="muted">Details and commands: <a href="/data">Data &amp; backups</a>. Limits: import {d.limits.import_max_bytes} bytes / {d.limits.import_max_rows} rows; page size {d.limits.page_size_max}.</p>
      </Card>
      <Card title="URL safety check (no request is made)">
        <div className="row"><Field label="URL"><input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://garage.example" /></Field>
          <ActionButton onAction={async () => setRes(await api("/tools/url-safety", { method: "POST", json: { url } }))}>Check</ActionButton></div>
        {res && <p>{res.allowed ? <Badge tone="good">allowed</Badge> : <Badge tone="bad">blocked</Badge>} {res.message}</p>}
      </Card>
    </>
  );
}
