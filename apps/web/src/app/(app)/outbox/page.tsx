"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Card, Dt, Empty, ErrorBox, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const STATES = ["", "scheduled", "needs_review", "claimed", "dispatching", "accepted_by_transport", "rejected_retryable", "rejected_permanent", "delivery_unknown", "canceled"];

export default function Outbox() {
  const [state, setState] = useState("");
  const { data, error, loading, reload } = useLoad(() => api<any[]>(`/outbox${state ? `?state=${state}` : ""}`), [state]);
  return (
    <>
      <PageHeader title="Outbox" sub="Accepted by transport means the mail server took the message — not that it reached an inbox or was read. Uncertain submissions are never retried automatically."
        actions={<><select style={{ width: "auto" }} value={state} onChange={(e) => setState(e.target.value)}>{STATES.map((s) => <option key={s} value={s}>{s ? s.replaceAll("_", " ") : "All states"}</option>)}</select>
          <button className="btn" onClick={reload}>Refresh</button></>} />
      <Card>
        {loading && !data ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty>No messages.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Recipient</th><th>Subject</th><th>Step</th><th>State</th><th>Scheduled</th><th>Attempts</th><th></th></tr></thead>
            <tbody>{data.map((i: any) => (
              <tr key={i.id}>
                <td><Link href={`/prospects/${i.opportunity_id}#messages`}>{i.recipient}</Link> <Fixture on={i.is_fixture} /></td>
                <td>{i.subject}</td><td>{i.step}</td>
                <td><StateBadge state={i.state} />{i.state_reason && <div className="muted">{i.state_reason}</div>}
                  {i.state === "delivery_unknown" && <div className="notice">Outcome unknown: check the relay or recipient before any resend. A resend needs a new, separately reviewed draft.</div>}</td>
                <td><Dt value={i.scheduled_for} /></td>
                <td>{i.attempts_detail.map((a: any) => <div key={a.no} className="muted">#{a.no} {a.phase} {a.outcome || ""} {a.code || ""} {a.enhanced || ""}</div>)}</td>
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
