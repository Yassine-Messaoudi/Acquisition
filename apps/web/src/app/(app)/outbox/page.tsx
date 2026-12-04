"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const EVENT_TONE: Record<string, "good" | "warn" | "bad" | "info" | "neutral" | "accent"> = {
  human_reply: "accent", auto_reply: "neutral", unsubscribed: "bad", bounce_hard: "bad", bounce_soft: "warn", delayed: "warn",
  bounce_policy: "bad", bounce_other: "warn", complaint: "bad", unmatched_report: "warn",
};
const FIXTURES: [string, string][] = [
  ["reply", "Reply"], ["auto_reply", "Auto-reply"], ["unsubscribe_reply", "Objection reply"], ["hard_bounce", "Hard bounce"],
  ["soft_bounce", "Soft bounce"], ["policy_bounce", "Policy bounce"], ["complaint", "Complaint"],
];

function DevFixtures({ intentId, onDone }: { intentId: string; onDone: () => void }) {
  const [kind, setKind] = useState("reply");
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <details className="dev-fixture"><summary className="muted">Local test mail</summary>
      <div className="row wrap">
        <select aria-label="Fixture kind" style={{ width: "auto" }} value={kind} onChange={(e) => setKind(e.target.value)}>{FIXTURES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <ActionButton small onAction={async () => {
          await api("/dev/mail-fixture", { method: "POST", json: { kind, intent_id: intentId } });
          const r = await api("/mail/sync-now", { method: "POST" });
          setMsg(`Delivered to the local sink; sync ${r.status}: ${Object.entries(r.outcomes || {}).map(([k, n]) => `${k} ${n}`).join(", ") || "nothing new"}${r.error ? ` (${r.error})` : ""}`);
          onDone();
        }}>Send to sender mailbox and sync</ActionButton>
      </div>
      {msg && <div className="muted">{msg}</div>}
    </details>
  );
}

const STATES = ["", "scheduled", "needs_review", "claimed", "dispatching", "accepted_by_transport", "rejected_retryable", "rejected_permanent", "delivery_unknown", "canceled"];

export default function Outbox() {
  const [state, setState] = useState("");
  const { data, error, loading, reload } = useLoad(() => api<any[]>(`/outbox${state ? `?state=${state}` : ""}`), [state]);
  const [env, setEnv] = useState<string>("production");
  useEffect(() => { api("/auth/me").then((m) => setEnv(m.app_env)).catch(() => {}); }, []);
  return (
    <>
      <PageHeader title="Outbox" sub="Accepted by transport means the mail server took the message — not that it reached an inbox or was read. Bounces, complaints and replies arrive later and are listed separately; they never rewrite the transmission state. Uncertain submissions are never retried automatically."
        actions={<><select aria-label="Filter by state" style={{ width: "auto" }} value={state} onChange={(e) => setState(e.target.value)}>{STATES.map((s) => <option key={s} value={s}>{s ? s.replaceAll("_", " ") : "All states"}</option>)}</select>
          <button className="btn" onClick={reload}>Refresh</button></>} />
      <Card>
        {loading && !data ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty>No messages.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Recipient</th><th>Subject</th><th>Step</th><th>State</th><th>Scheduled</th><th>Attempts</th><th>After sending</th><th></th></tr></thead>
            <tbody>{data.map((i: any) => (
              <tr key={i.id}>
                <td><Link href={`/prospects/${i.opportunity_id}#messages`}>{i.recipient}</Link> <Fixture on={i.is_fixture} /></td>
                <td>{i.subject}</td><td>{i.step}</td>
                <td><StateBadge state={i.state} />{i.state_reason && <div className="muted">{i.state_reason}</div>}
                  {i.state === "delivery_unknown" && <div className="notice">Outcome unknown: check the relay or recipient before any resend. A resend needs a new, separately reviewed draft.</div>}</td>
                <td><Dt value={i.scheduled_for} /></td>
                <td>{i.attempts_detail.map((a: any) => <div key={a.no} className="muted">#{a.no} {a.phase} {a.outcome || ""} {a.code || ""} {a.enhanced || ""}</div>)}</td>
                <td>{i.events.length === 0 ? <span className="muted">—</span> : i.events.map((e: any, n: number) => (
                  <div key={n}><Badge tone={EVENT_TONE[e.kind] || "neutral"} title={e.diagnostic || ""}>{e.kind.replaceAll("_", " ")}{e.status_code ? ` ${e.status_code}` : ""}</Badge> <Dt value={e.at} /></div>))}
                  {i.campaign_id && <div><Link href="/campaigns" className="muted">campaign</Link></div>}
                  {env !== "production" && i.state === "accepted_by_transport" && <DevFixtures intentId={i.id} onDone={reload} />}</td>
                <td>{["scheduled", "needs_review", "rejected_retryable", "claimed"].includes(i.state) && (
                  <ActionButton small tone="danger" onAction={async () => { await api(`/outbox/${i.id}/cancel`, { method: "POST", json: { reason: "canceled from outbox" } }); reload(); }}>Cancel</ActionButton>)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </>
  );
}
