"use client";
import Link from "next/link";
import { useState } from "react";
import { api, newKey } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Field, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Campaigns() {
  const list = useLoad(() => api<any[]>("/campaigns"));
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHeader title="Campaigns"
        sub="A campaign is a fixed set of reviewed drafts. Approving it authorizes exactly those messages, spread over days by its daily cap. Nothing is added later, and every message is rechecked before it is sent." />
      <NewCampaign onCreated={(id) => { list.reload(); setOpen(id); }} />
      <Card title="All campaigns">
        {list.loading && !list.data ? <Loading /> : list.error ? <ErrorBox error={list.error} /> : !list.data?.length ? <Empty>No campaigns yet.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Name</th><th>Status</th><th>Drafts</th><th>Daily cap</th><th>Messages</th><th>Approved</th><th></th></tr></thead>
            <tbody>{list.data.map((c: any) => (
              <tr key={c.id}><td>{c.name}</td><td><StateBadge state={c.status} /></td><td>{c.drafts}</td><td>{c.daily_cap}/day</td>
                <td>{Object.entries(c.states).map(([k, n]) => <Badge key={k}>{k.replaceAll("_", " ")}: {String(n)}</Badge>)}</td>
                <td><Dt value={c.approved_at} /></td>
                <td><button className="btn small" onClick={() => setOpen(open === c.id ? null : c.id)}>{open === c.id ? "Close" : "Open"}</button></td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
      {open && <CampaignDetail id={open} onChange={list.reload} />}
    </>
  );
}

function NewCampaign({ onCreated }: { onCreated: (id: string) => void }) {
  const cands = useLoad(() => api<any[]>("/campaigns/candidates"));
  const [name, setName] = useState("");
  const [cap, setCap] = useState("5");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const toggle = (id: string) => { const s = new Set(sel); s.has(id) ? s.delete(id) : s.add(id); setSel(s); };
  return (
    <Card title="New campaign">
      <div className="form cols">
        <Field label="Name"><input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Garages Lyon — wave 1" /></Field>
        <Field label="Daily cap" hint="Never above the sender's daily limit."><input inputMode="numeric" value={cap} onChange={(e) => setCap(e.target.value)} /></Field>
      </div>
      <h3>Unscheduled drafts</h3>
      {cands.loading && !cands.data ? <Loading /> : cands.error ? <ErrorBox error={cands.error} /> : !cands.data?.length ? (
        <Empty>No unscheduled first-contact or follow-up drafts. Create drafts from a prospect's Messages tab first.</Empty>
      ) : (
        <div className="table-wrap"><table>
          <thead><tr><th></th><th>Company</th><th>Recipient</th><th>Step</th><th>Created</th></tr></thead>
          <tbody>{cands.data.map((d: any) => (
            <tr key={d.draft_id}>
              <td><input type="checkbox" aria-label={`Include ${d.recipient}`} checked={sel.has(d.draft_id)} onChange={() => toggle(d.draft_id)} /></td>
              <td><Link href={`/prospects/${d.opportunity_id}#messages`}>{d.company || "—"}</Link>{d.in_draft_campaign && <Badge>in a draft campaign</Badge>}</td>
              <td>{d.recipient}</td><td>{d.step}</td><td><Dt value={d.created_at} /></td></tr>
          ))}</tbody>
        </table></div>
      )}
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" disabled={!name.trim() || sel.size === 0} onAction={async () => {
          const c = await api("/campaigns", { method: "POST", json: { name, daily_cap: Number(cap), draft_ids: [...sel] } });
          setSel(new Set()); setName(""); cands.reload(); onCreated(c.id);
        }}>Create campaign ({sel.size})</ActionButton>
      </div>
    </Card>
  );
}

function CampaignDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const { data, error, loading, reload } = useLoad(() => api(`/campaigns/${id}`), [id]);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const c = data as any;
  const refresh = () => { reload(); onChange(); };
  const act = (a: string, confirmText?: string) => (
    <ActionButton small tone={a === "cancel" ? "danger" : "default"} confirmText={confirmText}
      onAction={async () => { await api(`/campaigns/${id}/${a}`, { method: "POST", json: { reason: `${a} from campaigns page` } }); refresh(); }}>
      {a[0].toUpperCase() + a.slice(1)}</ActionButton>
  );
  const notReady = (c.rows || []).filter((r: any) => r.status !== "Ready to send").length;
  return (
    <Card title={<>Campaign: {c.name} <StateBadge state={c.status} /></>} actions={<>
      {c.status === "draft" && (
        <ActionButton tone="primary" disabled={notReady > 0}
          confirmText={`Approve ${c.drafts} message(s), at most ${c.daily_cap} per day? The set is frozen after approval.`}
          onAction={async () => { await api(`/campaigns/${id}/approve`, { method: "POST", idempotencyKey: newKey() }); refresh(); }}>Approve and schedule</ActionButton>)}
      {c.status === "approved" && act("pause")}
      {c.stored_status === "paused" && act("resume")}
      {["draft", "approved", "paused"].includes(c.stored_status) && c.status !== "completed" && act("cancel", "Cancel every unsent message in this campaign?")}
    </>}>
      <p className="muted">{c.drafts} draft(s), {c.daily_cap} per day{c.frozen_hash && <> · frozen set {c.frozen_hash.slice(0, 12)}…</>}. Sender limits, recipient-local sending hours and suppressions still apply to every message.</p>
      {notReady > 0 && c.status === "draft" && <p className="notice">{notReady} draft(s) are not ready to send. Fix them on the prospect page or remove them before approving.</p>}
      <div className="table-wrap"><table>
        <thead><tr><th>Recipient</th><th>Subject</th><th>Readiness</th><th>Why</th></tr></thead>
        <tbody>{(c.rows || []).map((r: any) => (
          <tr key={r.draft_id}><td><Link href={`/prospects/${r.opportunity_id}#messages`}>{r.recipient}</Link></td><td>{r.subject || "—"}</td>
            <td><StateBadge state={r.status} /></td>
            <td className="muted">{[...(r.missing_fields || []).map((f: string) => `missing ${f}`), ...(r.status === "Ready to send" ? [] : r.explanations || [])].join("; ") || "—"}</td></tr>
        ))}</tbody>
      </table></div>
      {c.status === "draft" && c.drafts > 0 && (
        <ActionButton small onAction={async () => {
          const keep = (c.rows || []).filter((r: any) => r.status === "Ready to send").map((r: any) => r.draft_id);
          await api(`/campaigns/${id}`, { method: "PATCH", json: { version: c.version, draft_ids: keep } }); refresh();
        }}>Remove drafts that are not ready</ActionButton>
      )}
    </Card>
  );
}
