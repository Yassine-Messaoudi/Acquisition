"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, Field, StateBadge } from "@/components/ui";

const EMPTY = { duties: "", response_expectation: "", included_minutes: "60", exclusions: "", cadence: "monthly", price: "",
  starts_on: "", renewal_terms: "", cancellation_terms: "", subscriptions_owner: "" };

export function CarePlans({ p, reload }: { p: any; reload: () => void }) {
  const [v, setV] = useState({ ...EMPTY });
  const [show, setShow] = useState(false);
  const hasActive = p.care_plans.some((c: any) => c.status === "active");
  const f = (k: keyof typeof EMPTY, label: string, area = false, hint?: string) => (
    <Field label={label} hint={hint}>{area ? <textarea rows={2} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
      : <input value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />}</Field>);
  return (
    <Card title="Care plan" actions={!hasActive && p.status !== "cancelled" && <button className="btn small" onClick={() => setShow(!show)}>{show ? "Close" : "New care plan"}</button>}>
      <p className="muted">Maintenance only under written terms. Each period creates a draft invoice and a review task; nothing is charged automatically.
        Support time beyond the included allowance needs your decision.</p>
      {show && <div className="card inset">
        <div className="form cols">
          {f("duties", "Duties", true)}{f("exclusions", "Excluded work", true)}
          {f("response_expectation", "Response expectation", false, "e.g. reply within 2 working days")}
          {f("included_minutes", "Included minutes per period")}
          <Field label="Billing cadence"><select value={v.cadence} onChange={(e) => setV({ ...v, cadence: e.target.value })}>
            <option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="yearly">Yearly</option></select></Field>
          {f("price", `Price per period (${p.currency})`)}
          <Field label="Starts on"><input type="date" value={v.starts_on} onChange={(e) => setV({ ...v, starts_on: e.target.value })} /></Field>
          {f("renewal_terms", "Renewal terms")}{f("cancellation_terms", "Cancellation terms")}
          {f("subscriptions_owner", "Who owns and pays hosting/domain subscriptions")}
        </div>
        <ActionButton tone="primary" onAction={async () => {
          await api(`/projects/${p.id}/care-plans`, { method: "POST", json: { ...v, included_minutes: Number(v.included_minutes), starts_on: v.starts_on || null } });
          setV({ ...EMPTY }); setShow(false); reload();
        }}>Save draft</ActionButton>
      </div>}
      {p.care_plans.length === 0 && !show && <p className="muted">No care plan.</p>}
      {p.care_plans.map((c: any) => <Plan key={c.id} c={c} reload={reload} />)}
    </Card>
  );
}

function Plan({ c, reload }: { c: any; reload: () => void }) {
  const [evidence, setEvidence] = useState("");
  return (
    <div className="card inset" style={{ marginTop: 8 }}>
      <div className="row"><StateBadge state={c.status} /><strong>{c.price} {c.currency} / {c.cadence.replace("ly", "")}</strong>
        <span className="muted">from {c.starts_on}{c.ends_on && ` until ${c.ends_on}`} · {c.included_minutes} min included</span></div>
      <dl className="compact">
        <dt>Duties</dt><dd>{c.duties}</dd><dt>Response</dt><dd>{c.response_expectation}</dd><dt>Excluded</dt><dd>{c.exclusions}</dd>
        <dt>Renewal / cancellation</dt><dd>{c.renewal_terms} · {c.cancellation_terms}</dd><dt>Subscriptions</dt><dd>{c.subscriptions_owner}</dd>
        {c.agreement_evidence && <><dt>Agreement</dt><dd>{c.agreement_evidence}</dd></>}
        {c.cancel_reason && <><dt>Ended because</dt><dd>{c.cancel_reason}</dd></>}
      </dl>
      {c.status === "draft" && <div className="row">
        <input aria-label="Agreement evidence" placeholder="Client's written agreement (date, message, document)" value={evidence} onChange={(e) => setEvidence(e.target.value)} />
        <ActionButton small tone="primary" disabled={!evidence.trim()} onAction={async () => { await api(`/care-plans/${c.id}/activate`, { method: "POST", json: { agreement_evidence: evidence } }); reload(); }}>Activate</ActionButton>
      </div>}
      {c.status === "active" && <ActionButton small tone="danger" onAction={async () => {
        const reason = window.prompt("Why does the care plan end (client notice, terms…)?"); if (!reason) return;
        await api(`/care-plans/${c.id}/cancel`, { method: "POST", json: { reason } }); reload();
      }}>End plan…</ActionButton>}
      {c.periods.length > 0 && <div className="table-wrap"><table style={{ marginTop: 8 }}>
        <thead><tr><th>Period</th><th className="num">Support time</th><th>Invoice</th><th>Over allowance</th></tr></thead>
        <tbody>{c.periods.map((per: any) => (
          <tr key={per.start}><td>{per.start} → {per.end}</td><td className="num">{per.used_minutes} / {per.included_minutes} min</td>
            <td>{per.invoice ? <><StateBadge state={per.invoice.status} /> {per.invoice.invoice_no}</> : <span className="muted">none (no price)</span>}</td>
            <td>{per.over_minutes === 0 ? <span className="muted">—</span> : per.decision
              ? <Badge tone="neutral">{per.decision.decision.replace("_", " ")}{per.decision.amount && ` ${per.decision.amount}`}: {per.decision.reason}</Badge>
              : <Overage c={c} per={per} reload={reload} />}</td></tr>
        ))}</tbody>
      </table></div>}
    </div>
  );
}

function Overage({ c, per, reload }: { c: any; per: any; reload: () => void }) {
  const [d, setD] = useState("bill_separately");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  return (
    <span className="row">
      <Badge tone="warn">{per.over_minutes} min over</Badge>
      <select aria-label="Overage decision" style={{ width: "auto" }} value={d} onChange={(e) => setD(e.target.value)}>
        <option value="bill_separately">Bill separately (agreed)</option><option value="absorbed">Absorb</option><option value="scope_change">Scope change</option></select>
      {d === "bill_separately" && <input aria-label="Agreed charge" style={{ width: 90 }} placeholder={c.currency} value={amount} onChange={(e) => setAmount(e.target.value)} />}
      <input aria-label="Reason or agreement" placeholder="Reason / agreement" value={reason} onChange={(e) => setReason(e.target.value)} />
      <ActionButton small disabled={!reason.trim()} onAction={async () => {
        await api(`/care-plans/${c.id}/overage`, { method: "POST", json: { period_start: per.start, decision: d, reason, amount: d === "bill_separately" ? amount : null } });
        reload();
      }}>Record</ActionButton>
    </span>
  );
}
