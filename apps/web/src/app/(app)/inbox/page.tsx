"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, ErrorBox, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const CLASSES = ["human_reply", "interested", "declined", "opt_out", "auto_reply", "bounce"];

export default function Inbox() {
  const { data, error, loading, reload } = useLoad(() => api("/inbox/threads"));
  const [open, setOpen] = useState<string | null>(null);
  const d = data as any;
  return (
    <>
      <PageHeader title="Inbox" sub="Any reply pauses queued messages on that conversation. Out-of-office and delivery reports are not counted as engagement." />
      <div className="notice" style={{ marginBottom: 16 }}>Replies, bounces and complaints arrive through the mailbox synchronisation configured under Mail transport (see Diagnostics for its last run). In development you can also simulate a reply from a conversation on the prospect's Messages tab.</div>
      {loading && !d ? <Loading /> : error ? <ErrorBox error={error} onRetry={reload} /> : (
        <>
          {d.unmatched.length > 0 && (
            <Card title="Unmatched messages">
              {d.unmatched.map((m: any) => <div key={m.id}><strong>{m.from}</strong> — {m.subject} <StateBadge state={m.classification} /><pre className="message">{m.body}</pre></div>)}
            </Card>
          )}
          <Card title="Conversations">
            {d.threads.length === 0 ? <Empty>No conversations yet.</Empty> : (
              <table><thead><tr><th>Business</th><th>Subject</th><th>Status</th><th>Last in</th><th>Last out</th></tr></thead><tbody>
                {d.threads.map((t: any) => (
                  <tr key={t.id}>
                    <td><Link href={`/prospects/${t.opportunity_id}#messages`}>{t.business}</Link><div className="muted">{t.contact}</div></td>
                    <td><button className="linkbtn" onClick={() => setOpen(open === t.id ? null : t.id)}>{t.subject}</button></td>
                    <td><StateBadge state={t.status} /> {t.automation_paused && <Badge tone="warn">paused</Badge>}</td>
                    <td><Dt value={t.last_in_at} /></td><td><Dt value={t.last_out_at} /></td>
                  </tr>
                ))}
              </tbody></table>
            )}
          </Card>
          {open && <ThreadView id={open} onChange={reload} />}
        </>
      )}
    </>
  );
}

function ThreadView({ id, onChange }: { id: string; onChange: () => void }) {
  const { data, error, loading, reload } = useLoad(() => api(`/inbox/threads/${id}`), [id]);
  const t = data as any;
  if (loading && !t) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  return (
    <Card title={t.subject} actions={<ActionButton small onAction={async () => { await api(`/inbox/threads/${id}`, { method: "PATCH", json: { status: "closed" } }); reload(); onChange(); }}>Close conversation</ActionButton>}>
      <div className="timeline">
        {t.items.map((m: any, i: number) => (
          <div key={i} className={m.direction}>
            <div className="row"><strong>{m.direction === "in" ? m.from : "Sent"}</strong> <StateBadge state={m.state || m.classification} /> <Dt value={m.at} /></div>
            <pre className="message">{m.body}</pre>
            {m.direction === "in" && (
              <div className="row" style={{ marginTop: 4 }}>
                <span className="muted">Classify:</span>
                {CLASSES.filter((c) => c !== m.classification).map((c) => (
                  <ActionButton key={c} small tone={c === "opt_out" || c === "declined" ? "danger" : "default"}
                    onAction={async () => { await api(`/inbox/messages/${m.id}/classify`, { method: "POST", json: { classification: c } }); reload(); onChange(); }}>
                    {c.replaceAll("_", " ")}
                  </ActionButton>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}
