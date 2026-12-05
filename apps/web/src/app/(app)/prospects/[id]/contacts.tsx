"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Dt, Empty, Field } from "@/components/ui";

const CHANNELS: [string, string][] = [
  ["phone", "Phone call"], ["visit", "Visit to the shop"], ["sms", "Text message"], ["whatsapp", "WhatsApp"],
  ["social", "Social media message"], ["other", "Other"],
];
const OUTCOMES: [string, string, string][] = [
  ["no_answer", "No answer", "Moves the prospect to contacted."],
  ["left_message", "Left a message", "Moves the prospect to contacted."],
  ["call_back", "Asked me to come back later", "Needs a follow-up date."],
  ["interested", "Interested", "Moves the prospect to replied. Write down what they want."],
  ["not_interested", "Not interested", "Closes the prospect as lost; the note becomes the reason."],
  ["do_not_contact", "Asked not to be contacted", "Permanent: closes the prospect, blocks every email and further calls or visits."],
  ["other", "Other", "Describe what happened."],
];
const OUTCOME_TONE: Record<string, "neutral" | "good" | "warn" | "bad" | "info"> = {
  interested: "good", call_back: "info", not_interested: "warn", do_not_contact: "bad",
};
const label = (list: [string, string, ...string[]][], k: string) => list.find((x) => x[0] === k)?.[1] || k;

function nowLocal() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

export function ContactLogTab({ d, reload }: { d: any; reload: () => void }) {
  const blocked = !!d.opportunity.do_not_contact_at;
  const blank = () => ({ channel: "phone", direction: blocked ? "inbound" : "outbound", outcome: "no_answer", contact_id: "",
    spoke_with: "", note: "", happened_at: nowLocal(), follow_up_on: "" });
  const [v, setV] = useState<any>(blank);
  const direction = blocked ? "inbound" : v.direction; // only a contact they start can be recorded
  const outcome = OUTCOMES.find((o) => o[0] === v.outcome)!;
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  const logs: any[] = d.contact_logs || [];
  const phone = d.location.phone;

  return (
    <div className="stack">
      {blocked && <div className="notice">This business asked not to be contacted on <Dt value={d.opportunity.do_not_contact_at} />. Only a contact they start themselves can be recorded; no email can be sent.</div>}
      <Card title="Record a call, visit or message">
        <p className="muted small">For conversations outside the app's email. {phone ? <>Shop phone: <a href={`tel:${phone}`}>{phone}</a>.</> : "No shop phone recorded yet (Overview)."}</p>
        <div className="form cols">
          <Field label="How"><select value={v.channel} onChange={set("channel")}>{CHANNELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="Who started it"><select value={direction} onChange={set("direction")} disabled={blocked}>
            <option value="outbound">I contacted them</option><option value="inbound">They contacted me</option></select></Field>
          <Field label="Outcome" hint={outcome[2]}><select value={v.outcome} onChange={set("outcome")}>{OUTCOMES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="When"><input type="datetime-local" value={v.happened_at} max={nowLocal()} onChange={set("happened_at")} /></Field>
          <Field label="Spoke with (optional)" hint="e.g. the owner, a barber on shift"><input value={v.spoke_with} onChange={set("spoke_with")} /></Field>
          {d.contacts.length > 0 && <Field label="Contact (optional)"><select value={v.contact_id} onChange={set("contact_id")}>
            <option value="">—</option>{d.contacts.map((c: any) => <option key={c.id} value={c.id}>{c.name || c.role || c.email || "Contact"}</option>)}</select></Field>}
          {!["not_interested", "do_not_contact"].includes(v.outcome) && <Field label={v.outcome === "call_back" ? "Contact again on" : "Follow up on (optional)"}>
            <input type="date" value={v.follow_up_on} onChange={set("follow_up_on")} /></Field>}
          <Field label="Note"><textarea rows={3} value={v.note} onChange={set("note")} placeholder="What was said, what they need, best time to reach them" /></Field>
        </div>
        <div className="row">
          <ActionButton tone={v.outcome === "do_not_contact" ? "danger" : "primary"}
            confirmText={v.outcome === "do_not_contact" ? "Record that this business asked not to be contacted? This is permanent: the prospect is closed and every email to it is blocked." : undefined}
            onAction={async () => {
              await api(`/opportunities/${d.opportunity.id}/contact-logs`, { method: "POST", json: {
                channel: v.channel, direction, outcome: v.outcome, contact_id: v.contact_id || null,
                spoke_with: v.spoke_with || null, note: v.note || null, follow_up_on: v.follow_up_on || null,
                happened_at: v.happened_at ? new Date(v.happened_at).toISOString() : null,
              } });
              setV(blank());
              reload();
            }}>Save</ActionButton>
        </div>
      </Card>
      <Card title={`History (${logs.length})`}>
        {logs.length === 0 ? <Empty>No call, visit or message recorded yet.</Empty> : (
          <table>
            <thead><tr><th>When</th><th>How</th><th>Outcome</th><th>Note</th><th>Follow up</th></tr></thead>
            <tbody>{logs.map((l) => (
              <tr key={l.id}>
                <td className="nowrap"><Dt value={l.happened_at} /></td>
                <td>{label(CHANNELS, l.channel)}{l.direction === "inbound" && <span className="muted"> (they started)</span>}</td>
                <td><Badge tone={OUTCOME_TONE[l.outcome] || "neutral"}>{label(OUTCOMES, l.outcome)}</Badge></td>
                <td className="wrap-any">{l.spoke_with && <strong>{l.spoke_with}: </strong>}{l.note || <span className="muted">—</span>}</td>
                <td className="nowrap">{l.follow_up_on || <span className="muted">—</span>}</td>
              </tr>))}</tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
