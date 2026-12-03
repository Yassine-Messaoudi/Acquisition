"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Field, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";
import { useShell } from "@/components/shell";

const TONE: Record<string, "good" | "warn" | "bad" | "info" | "neutral"> = { pass: "good", warn: "warn", fail: "bad", unknown: "warn", pending: "info" };

export default function Mail() {
  const { data, error, loading, reload } = useLoad(() => api("/mail/transport"));
  const { refreshMail } = useShell();
  const refresh = () => { reload(); refreshMail(); };
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const d = data as any;
  return (
    <>
      <PageHeader title="Mail transport and sender readiness"
        sub={<>Outside production, every message goes to the local capture sink ({d.dispatch_target}). In production, only a provider that passes every readiness check, and that the owner has switched on, is used.</>} />
      <div className="grid2">
        <TransportForm t={d.transport} reload={refresh} />
        <ReadinessPanel d={d} reload={refresh} />
      </div>
      <SyncPanel />
      <Suppressions />
    </>
  );
}

const TEXT: [string, string, string?][] = [
  ["smtp_host", "SMTP host", "e.g. smtp.your-provider.example"], ["smtp_port", "SMTP port"], ["smtp_username", "SMTP username"],
  ["imap_host", "IMAP host", "mailbox that receives replies and bounces"], ["imap_port", "IMAP port"], ["imap_username", "IMAP username"],
  ["imap_mailbox", "IMAP mailbox"], ["dkim_selector", "DKIM selector", "the part before ._domainkey"],
  ["controlled_test_recipient", "Controlled test recipient", "a mailbox you own; the only address the readiness test goes to"],
];
const LIMITS: [string, string][] = [
  ["provider_daily_limit", "Provider daily limit (blank = unknown)"], ["sender_daily_limit", "Sender daily limit"],
  ["domain_daily_limit", "Per recipient domain / day"], ["workspace_daily_limit", "Workspace daily limit"],
  ["min_interval_seconds", "Minimum seconds between messages"], ["complaint_pause_threshold", "Complaints (30 days) before pausing"],
];

function TransportForm({ t, reload }: { t: any; reload: () => void }) {
  const blank = { smtp_port: 587, smtp_security: "starttls", imap_port: 993, imap_security: "tls", imap_mailbox: "INBOX",
    sender_daily_limit: 10, domain_daily_limit: 3, workspace_daily_limit: 20, min_interval_seconds: 120, complaint_pause_threshold: 1 };
  const [v, setV] = useState<any>(t.configured ? t : blank);
  const [pw, setPw] = useState({ smtp_password: "", imap_password: "" });
  useEffect(() => setV(t.configured ? t : blank), [t]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: string, val: any) => setV({ ...v, [k]: val });
  return (
    <Card title="Provider settings">
      <p className="muted">Passwords are encrypted on the server and never shown again. Leave a password blank to keep the stored one. Changing a connection setting switches live sending off and requires the checks to run again.</p>
      <div className="form cols">
        {TEXT.map(([k, label, hint]) => <Field key={k} label={label} hint={hint}><input value={v[k] ?? ""} onChange={(e) => set(k, e.target.value)} /></Field>)}
        <Field label="SMTP security"><select value={v.smtp_security || "starttls"} onChange={(e) => set("smtp_security", e.target.value)}>
          <option value="starttls">STARTTLS (required, never downgraded)</option><option value="tls">Implicit TLS</option><option value="none">None (local fixture only)</option></select></Field>
        <Field label="IMAP security"><select value={v.imap_security || "tls"} onChange={(e) => set("imap_security", e.target.value)}>
          <option value="tls">Implicit TLS</option><option value="starttls">STARTTLS</option><option value="none">None (local fixture only)</option></select></Field>
        <Field label={`SMTP password ${t.smtp_password_set ? "(stored)" : "(not set)"}`}><input type="password" autoComplete="new-password" value={pw.smtp_password} onChange={(e) => setPw({ ...pw, smtp_password: e.target.value })} /></Field>
        <Field label={`IMAP password ${t.imap_password_set ? "(stored)" : "(not set)"}`}><input type="password" autoComplete="new-password" value={pw.imap_password} onChange={(e) => setPw({ ...pw, imap_password: e.target.value })} /></Field>
      </div>
      <h3>Limits</h3>
      <p className="muted">The effective limit is the lowest of your policy and the provider's limit. Start low and raise gradually.</p>
      <div className="form cols">
        {LIMITS.map(([k, label]) => <Field key={k} label={label}><input inputMode="numeric" value={v[k] ?? ""} onChange={(e) => set(k, e.target.value)} /></Field>)}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => {
          const body: any = {};
          for (const [k] of TEXT) body[k] = v[k] === "" ? null : v[k];
          for (const [k] of LIMITS) if (v[k] !== "" && v[k] !== null && v[k] !== undefined) body[k] = v[k]; else if (k === "provider_daily_limit") body[k] = null;
          body.smtp_security = v.smtp_security; body.imap_security = v.imap_security;
          if (t.configured) body.version = t.version;
          if (pw.smtp_password) body.smtp_password = pw.smtp_password;
          if (pw.imap_password) body.imap_password = pw.imap_password;
          await api("/mail/transport", { method: "PUT", json: body });
          setPw({ smtp_password: "", imap_password: "" });
          reload();
        }}>Save provider settings</ActionButton>
      </div>
    </Card>
  );
}

function ReadinessPanel({ d, reload }: { d: any; reload: () => void }) {
  const r = d.readiness;
  const [headers, setHeaders] = useState("");
  const post = (p: string, json?: unknown) => async () => { await api(p, { method: "POST", json: json ?? {} }); reload(); };
  const configured = d.transport.configured;
  return (
    <Card title="Readiness" actions={<StateBadge state={d.status.paused ? "paused" : d.status.mode} />}>
      <p className="muted">{r.note}</p>
      <ul className="checklist">
        {r.items.map((i: any) => (
          <li key={i.key}><Badge tone={TONE[i.status] || "neutral"}>{i.status}</Badge> <strong>{i.label}</strong><div className="muted">{i.detail}</div></li>
        ))}
      </ul>
      <div className="row wrap" style={{ marginTop: 8 }}>
        <ActionButton small disabled={!configured} onAction={post("/mail/transport/check-smtp")}>Check SMTP (no mail sent)</ActionButton>
        <ActionButton small disabled={!configured} onAction={post("/mail/transport/check-imap")}>Check IMAP (read-only)</ActionButton>
        <ActionButton small disabled={!configured} onAction={post("/mail/transport/check-dns")}>Check DNS records</ActionButton>
        <ActionButton small disabled={!configured} confirmText="Send one test message through the provider to your controlled test recipient?"
          onAction={post("/mail/transport/readiness-test")}>Send readiness test</ActionButton>
      </div>
      {d.checks.auth_test?.status === "pending" && (
        <div style={{ marginTop: 10 }}>
          <p className="muted">Waiting for the test message ({d.checks.auth_test.test_message_id}). If the test mailbox is not the synchronized one, open the received message, copy its full headers and paste them here.</p>
          <Field label="Received headers"><textarea rows={5} value={headers} onChange={(e) => setHeaders(e.target.value)} /></Field>
          <ActionButton small onAction={async () => { await api("/mail/transport/readiness-test/headers", { method: "POST", json: { raw: headers } }); setHeaders(""); reload(); }}>Evaluate headers</ActionButton>
        </div>
      )}
      <CheckDetails checks={d.checks} />
      <h3>Live sending</h3>
      {d.app_env !== "production" ? (
        <p className="notice">This is a {d.app_env} environment: messages always go to the local capture sink, whatever is configured here. Readiness checks may still be run against a provider for diagnosis.</p>
      ) : r.live_enabled ? (
        <ActionButton tone="danger" onAction={post("/mail/transport/live", { enabled: false })}>Switch live sending off</ActionButton>
      ) : (
        <ActionButton tone="primary" disabled={!r.ready} confirmText="Messages will go to real recipients through your provider. Continue?"
          onAction={post("/mail/transport/live", { enabled: true })}>Switch live sending on</ActionButton>
      )}
      {!r.ready && <p className="muted">Blocking: {r.blocking.join(", ")}</p>}
    </Card>
  );
}

function CheckDetails({ checks }: { checks: Record<string, any> }) {
  const list = Object.values(checks || {}).filter(Boolean);
  if (!list.length) return null;
  return (
    <details style={{ marginTop: 10 }}><summary>Last check details</summary>
      {list.map((c: any) => (
        <div key={c.id} style={{ marginTop: 6 }}>
          <Badge tone={TONE[c.status] || "neutral"}>{c.kind} {c.status}</Badge> <Dt value={c.completed_at || c.created_at} />
          <div className="muted">{c.summary}</div>
          {c.details?.steps && <ul>{c.details.steps.map((s: any, i: number) => <li key={i}>{s.ok ? "✓" : "✗"} {s.step}: {s.detail}</li>)}</ul>}
          {c.details?.checks && <ul>{Object.entries(c.details.checks).map(([k, x]: any) => <li key={k}>{k.toUpperCase()}: <Badge tone={TONE[x.status]}>{x.status}</Badge> {x.detail}</li>)}</ul>}
          {c.details?.results && <pre className="pre">{JSON.stringify(c.details.results, null, 2)}</pre>}
        </div>
      ))}
    </details>
  );
}

function SyncPanel() {
  const { data, error, reload } = useLoad(() => api<any[]>("/mail/sync-state"));
  const [last, setLast] = useState<any>(null);
  return (
    <Card title="Inbound mailbox synchronization" actions={<ActionButton small onAction={async () => { setLast(await api("/mail/sync-now", { method: "POST" })); reload(); }}>Sync now</ActionButton>}>
      <p className="muted">Read-only: messages are examined, never moved, deleted or marked as read. Replies, bounces and complaints are matched to messages you actually sent; anything else goes to review with no automatic effect.</p>
      {error && <ErrorBox error={error} />}
      {last && <p>Last run: <Badge tone={last.status === "ok" ? "good" : last.status === "error" ? "bad" : "warn"}>{last.status}</Badge> {last.processed} message(s) {last.error && <span className="muted">— {last.error}</span>}
        {last.outcomes && Object.entries(last.outcomes).map(([k, n]) => <Badge key={k}>{k}: {String(n)}</Badge>)}</p>}
      {!data?.length ? <Empty>No mailbox synchronized yet.</Empty> : (
        <div className="table-wrap"><table><thead><tr><th>Account</th><th>Mailbox</th><th>UIDVALIDITY</th><th>Last UID</th><th>Rescans</th><th>Last sync</th><th>Last error</th></tr></thead>
          <tbody>{data.map((s: any) => <tr key={s.account + s.mailbox}><td>{s.account}</td><td>{s.mailbox}</td><td>{s.uid_validity ?? "—"}</td><td>{s.last_uid}</td><td>{s.rescans}</td><td><Dt value={s.last_sync_at} /></td><td>{s.last_error || "—"}</td></tr>)}</tbody></table></div>
      )}
    </Card>
  );
}

function Suppressions() {
  const { data, error, reload } = useLoad(() => api<any[]>("/suppressions"));
  return (
    <Card title="Suppressions">
      <p className="muted">Unsubscribes, objections, hard bounces and complaints are permanent. Only a temporary pause after repeated soft bounces can be lifted, with a reason.</p>
      {error && <ErrorBox error={error} />}
      {!data?.length ? <Empty>No suppressed addresses.</Empty> : (
        <div className="table-wrap"><table><thead><tr><th>Address</th><th>Reason</th><th>Scope</th><th>Source</th><th>Since</th><th></th></tr></thead>
          <tbody>{data.map((s: any) => (
            <tr key={s.id}><td>{s.email_key}</td><td>{s.reason.replaceAll("_", " ")}</td><td><Badge tone={s.scope === "paused" ? "warn" : "bad"}>{s.scope.replaceAll("_", " ")}</Badge></td>
              <td className="muted">{s.source_event}</td><td><Dt value={s.created_at} /></td>
              <td>{s.scope === "paused" && <ActionButton small onAction={async () => {
                const reason = window.prompt("Why can this address receive mail again?");
                if (!reason) return;
                await api(`/suppressions/${s.id}/lift`, { method: "POST", json: { reason } }); reload();
              }}>Lift pause</ActionButton>}</td></tr>
          ))}</tbody></table></div>
      )}
    </Card>
  );
}
