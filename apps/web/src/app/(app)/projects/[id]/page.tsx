"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, ErrorBox, Field, Fixture, Loading, Money, PageHeader, StateBadge, useLoad } from "@/components/ui";
import { StartTimer } from "@/components/timer";
import { AcceptanceAndHandover, ChangeRequests, ContentIntake, Milestones, Revisions } from "./delivery";
import { CarePlans } from "./care";

export default function ProjectDetail() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useLoad(() => api(`/projects/${id}`), [id]);
  useEffect(() => {
    window.addEventListener("caw-time-logged", reload);
    return () => window.removeEventListener("caw-time-logged", reload);
  }, [reload]);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const p = data as any;
  const e = p.economics;
  const dep = e.deposit;
  return (
    <>
      <PageHeader title={<>{p.name} <Fixture on={p.is_fixture} /></>}
        sub={<>Contract <Money amount={p.contract_total} currency={p.currency} /> · <Link href={`/prospects/${p.opportunity_id}#proposals`}>proposal v{p.proposal.version_no}</Link></>}
        actions={<><StartTimer projectId={p.id} /><StateBadge state={p.status} />{p.transitions.map((t: string) => (
          <ActionButton key={t} small tone={t === "cancelled" ? "danger" : "default"} onAction={async () => {
            let reason: string | null = null;
            if (t === "completed" && e.outstanding_total !== "0.00") reason = window.prompt(`${e.outstanding_total} ${p.currency} is outstanding. Reason to complete anyway?`);
            if (t === "active" && !p.content.ready && !p.content.override_reason) {
              reason = window.prompt(`Content is not ready (${p.content.outstanding.join("; ")}). Reason to start anyway?`);
              if (!reason) return;
            }
            await api(`/projects/${id}/transition`, { method: "POST", json: { to: t, reason } });
            reload();
          }}>{t.replaceAll("_", " ")}</ActionButton>
        ))}</>} />
      <div className="grid3">
        <Card title="Deposit">
          <p className="stat">{dep.settled} / {dep.required} {p.currency}</p>
          {dep.satisfied ? <Badge tone="good">{dep.waived ? "waived" : "met"}</Badge> : <Badge tone="warn">{dep.remaining} {p.currency} remaining</Badge>}
          {!dep.satisfied && p.status === "planned" && <div style={{ marginTop: 8 }}><ActionButton small onAction={async () => {
            const reason = window.prompt("Reason for waiving or deferring the deposit (audited)");
            if (!reason) return;
            await api(`/projects/${id}/transition`, { method: "POST", json: { to: "waive_deposit", reason } });
            reload();
          }}>Waive/defer deposit…</ActionButton></div>}
        </Card>
        <Card title="Not yet collected"><p className="stat"><Money amount={e.outstanding_total} currency={p.currency} /></p><p className="muted">Issued unpaid {e.issued_outstanding} · draft invoices {e.draft_invoices} · not invoiced {e.uninvoiced}. Agreed total {e.agreed_total} (incl. accepted changes {e.accepted_changes}); care invoices are separate.</p></Card>
        <Card title="Payment readiness"><StateBadge state={p.payment_readiness} />{p.payment_readiness !== "verified" && <p className="muted">Invoices with payment instructions cannot be issued until readiness is verified in <Link href="/setup">Setup</Link>.</p>}</Card>
      </div>
      <ContentIntake p={p} reload={reload} />
      <div className="grid2" style={{ marginTop: 16 }}>
        <Milestones p={p} reload={reload} />
        <Revisions p={p} reload={reload} />
      </div>
      <ChangeRequests p={p} reload={reload} />
      <Invoices p={p} reload={reload} />
      <Payments p={p} reload={reload} />
      <div className="grid2" style={{ marginTop: 16 }}>
        <AcceptanceAndHandover p={p} reload={reload} />
        <CarePlans p={p} reload={reload} />
      </div>
      <TimeAndCosts p={p} reload={reload} />
      <Card title="Realized economics" className="" >
        <p className="muted">{e.basis}</p>
        {Object.keys(e.currency_results).length === 0 ? <p className="muted">No verified money yet.</p> : (
          <div className="table-wrap"><table><thead><tr><th>Currency</th><th className="num">Net sale collected</th><th className="num">Fees withheld</th><th className="num">Direct expenses</th><th className="num">Contribution</th><th className="num">Per actual hour</th><th className="num">Tax collected (separate)</th></tr></thead><tbody>
            {Object.entries(e.currency_results).map(([cur, r]: any) => (
              <tr key={cur}><td>{cur}</td><td className="num">{r.net_sale_collected}</td><td className="num">{r.fees_withheld}</td><td className="num">{r.direct_expenses}</td>
                <td className="num"><strong>{r.contribution}</strong></td><td className="num">{r.effective_hourly_contribution ?? <span className="unknown">unknown</span>}</td><td className="num">{r.tax_collected_separately}</td></tr>
            ))}
          </tbody></table></div>
        )}
        <p>Actual hours (acquisition + delivery): <strong>{e.hours}</strong> {Object.entries(e.minutes_by_category).map(([k, v]) => <Badge key={k}>{k} {Math.round((v as number) / 6) / 10}h</Badge>)}</p>
        {e.warnings.map((w: string, i: number) => <div key={i} className="notice" style={{ marginTop: 6 }}>{w}</div>)}
      </Card>
    </>
  );
}

function Invoices({ p, reload }: { p: any; reload: () => void }) {
  return (
    <Card title="Invoices" actions={p.economics.uninvoiced !== "0.00" && !["completed", "cancelled"].includes(p.status) && <ActionButton small onAction={async () => { await api(`/projects/${p.id}/balance-invoice`, { method: "POST" }); reload(); }}>Draft balance invoice</ActionButton>}>
      <div className="table-wrap"><table><thead><tr><th>No.</th><th>Kind</th><th>Status</th><th className="num">Total</th><th className="num">Settled</th><th className="num">Outstanding</th><th>Due</th><th></th></tr></thead><tbody>
        {p.invoices.map((i: any) => (
          <tr key={i.id}><td className="nowrap">{i.invoice_no || <span className="muted">draft</span>}</td><td>{i.kind.replace("_", " ")}{i.period_start && <div className="muted">{i.period_start} → {i.period_end}</div>}{i.void_reason && <div className="muted">void: {i.void_reason}</div>}</td><td><StateBadge state={i.status === "issued" && i.outstanding === "0.00" ? "paid" : i.status} /></td>
            <td className="num">{i.total}</td><td className="num">{i.settled}</td><td className="num">{i.outstanding}</td><td>{i.due_on || "—"}</td>
            <td className="row">{i.status === "draft" && <ActionButton small tone="primary" disabled={p.payment_readiness !== "verified"} onAction={async () => { await api(`/invoices/${i.id}/issue`, { method: "POST", json: {} }); reload(); }}>Issue</ActionButton>}
              {i.status !== "void" && i.settled === "0.00" && <ActionButton small tone="danger" onAction={async () => {
                const reason = window.prompt("Why is this invoice voided? Its number stays used."); if (!reason) return;
                await api(`/invoices/${i.id}/void`, { method: "POST", json: { reason } }); reload();
              }}>Void…</ActionButton>}</td></tr>
        ))}
      </tbody></table></div>
      <p className="muted">An issued invoice is not paid. Tax treatment comes from your configured setup; no exemption is assumed.</p>
    </Card>
  );
}

function Payments({ p, reload }: { p: any; reload: () => void }) {
  const [v, setV] = useState({ entry_type: "receipt", gross_amount: "", fee_amount: "0", reference: "", evidence_note: "", received_on: "" });
  const issued = p.invoices.filter((i: any) => i.status === "issued" && i.outstanding !== "0.00");
  return (
    <Card title="Payment ledger">
      <p className="muted">Record what the client settled (gross) and any fee withheld before the money reached you. Gross − fee = net received. A payment promise is not a receipt.</p>
      <div className="form cols">
        <Field label="Type"><select value={v.entry_type} onChange={(e) => setV({ ...v, entry_type: e.target.value })}><option value="receipt">Receipt</option><option value="refund">Refund</option></select></Field>
        <Field label={`Gross (${p.currency})`}><input inputMode="decimal" value={v.gross_amount} onChange={(e) => setV({ ...v, gross_amount: e.target.value })} /></Field>
        <Field label="Fee withheld"><input inputMode="decimal" value={v.fee_amount} onChange={(e) => setV({ ...v, fee_amount: e.target.value })} /></Field>
        <Field label="Received on"><input type="date" value={v.received_on} onChange={(e) => setV({ ...v, received_on: e.target.value })} /></Field>
        <Field label="Transaction reference"><input value={v.reference} onChange={(e) => setV({ ...v, reference: e.target.value })} /></Field>
        <Field label="Evidence checked"><input value={v.evidence_note} onChange={(e) => setV({ ...v, evidence_note: e.target.value })} /></Field>
      </div>
      <div style={{ marginTop: 10 }}><ActionButton tone="primary" onAction={async () => {
        await api("/payments", { method: "POST", json: { ...v, project_id: p.id, currency: p.currency, received_on: v.received_on || null } });
        setV({ ...v, gross_amount: "", fee_amount: "0", reference: "", evidence_note: "" }); reload();
      }}>Record (unverified)</ActionButton></div>
      <div className="table-wrap"><table style={{ marginTop: 12 }}><thead><tr><th>Date</th><th>Type</th><th className="num">Gross</th><th className="num">Fee</th><th className="num">Net</th><th>Status</th><th className="num">Unallocated</th><th></th></tr></thead><tbody>
        {p.payments.map((x: any) => <PaymentRow key={x.id} x={x} issued={issued} reload={reload} />)}
      </tbody></table></div>
    </Card>
  );
}

function PaymentRow({ x, issued, reload }: { x: any; issued: any[]; reload: () => void }) {
  const [picked, setInv] = useState("");
  const inv = issued.some((i) => i.id === picked) ? picked : issued[0]?.id || "";
  const [amt, setAmt] = useState(x.unallocated);
  return (
    <tr>
      <td className="nowrap">{x.received_on}</td><td>{x.entry_type}</td><td className="num">{x.gross_amount}</td><td className="num">{x.fee_amount}</td><td className="num">{x.net_amount}</td>
      <td><StateBadge state={x.status} /> <span className="muted">{x.reference}</span>{x.reversal_reason && <div className="muted">reversed: {x.reversal_reason}</div>}</td><td className="num">{x.unallocated}</td>
      <td className="row">
        {x.status === "unverified" && <>
          <ActionButton small tone="primary" onAction={async () => { await api(`/payments/${x.id}/verify`, { method: "POST", json: { action: "verify" } }); reload(); }}>Verify</ActionButton>
          <ActionButton small tone="danger" onAction={async () => { await api(`/payments/${x.id}/verify`, { method: "POST", json: { action: "reject" } }); reload(); }}>Reject</ActionButton></>}
        {x.status === "verified" && x.unallocated !== "0.00" && issued.length > 0 && <>
          <select aria-label="Invoice to allocate to" style={{ width: "auto" }} value={inv} onChange={(e) => setInv(e.target.value)}>{issued.map((i) => <option key={i.id} value={i.id}>{i.invoice_no} ({i.kind})</option>)}</select>
          <input aria-label="Amount to allocate" style={{ width: 90 }} value={amt} onChange={(e) => setAmt(e.target.value)} />
          <ActionButton small onAction={async () => { await api(`/payments/${x.id}/allocate`, { method: "POST", json: { invoice_id: inv, amount: amt } }); reload(); }}>Allocate</ActionButton></>}
        {x.status === "verified" && <ActionButton small tone="danger" onAction={async () => {
          const reason = window.prompt("Why is this entry reversed (e.g. transfer returned)? It stays in the ledger."); if (!reason) return;
          await api(`/payments/${x.id}/reverse`, { method: "POST", json: { reason } }); reload();
        }}>Reverse…</ActionButton>}
      </td>
    </tr>
  );
}

function TimeAndCosts({ p, reload }: { p: any; reload: () => void }) {
  const [t, setT] = useState({ category: "implementation", minutes: "", note: "" });
  const [x, setX] = useState({ amount: "", description: "", category: "other", evidence_note: "" });
  return (
    <Card title="Time and direct costs (actual)">
      <div className="form cols">
        <Field label="Category"><select value={t.category} onChange={(e) => setT({ ...t, category: e.target.value })}>
          {["implementation", "revisions", "deployment", "meetings", "administration", "support", "sales", "research"].map((c) => <option key={c}>{c}</option>)}</select></Field>
        <Field label="Minutes"><input inputMode="numeric" value={t.minutes} onChange={(e) => setT({ ...t, minutes: e.target.value })} /></Field>
        <Field label="Note"><input value={t.note} onChange={(e) => setT({ ...t, note: e.target.value })} /></Field>
      </div>
      <ActionButton onAction={async () => { await api("/time-entries", { method: "POST", json: { project_id: p.id, category: t.category, minutes: Number(t.minutes), note: t.note || null } }); setT({ ...t, minutes: "", note: "" }); reload(); }}>Log time</ActionButton>
      <table style={{ marginTop: 8 }}><tbody>{p.time_entries.map((e: any) => (
        <tr key={e.id}><td>{e.worked_on}</td><td>{e.category}</td><td className="num">{e.minutes} min</td><td className="muted">{e.note}{e.edit_reason && ` (edited: ${e.edit_reason})`}</td>
          <td><ActionButton small onAction={async () => {
            const m = window.prompt("Corrected minutes", String(e.minutes)); if (!m) return;
            const reason = window.prompt("Reason for the correction"); if (!reason) return;
            await api(`/time-entries/${e.id}`, { method: "PATCH", json: { minutes: Number(m), reason } }); reload();
          }}>Edit</ActionButton></td></tr>
      ))}</tbody></table>
      <h3>Direct expense</h3>
      <div className="form cols">
        <Field label={`Amount (${p.currency})`}><input value={x.amount} onChange={(e) => setX({ ...x, amount: e.target.value })} /></Field>
        <Field label="Description"><input value={x.description} onChange={(e) => setX({ ...x, description: e.target.value })} /></Field>
        <Field label="Category"><select value={x.category} onChange={(e) => setX({ ...x, category: e.target.value })}>
          {["hosting", "domain", "software", "subcontractor", "stock_media", "travel", "advertising", "other"].map((c) => <option key={c} value={c}>{c.replace("_", " ")}</option>)}</select></Field>
        <Field label="Receipt / evidence"><input value={x.evidence_note} onChange={(e) => setX({ ...x, evidence_note: e.target.value })} /></Field>
      </div>
      <ActionButton onAction={async () => { await api("/expenses", { method: "POST", json: { project_id: p.id, currency: p.currency, ...x } }); setX({ amount: "", description: "", category: "other", evidence_note: "" }); reload(); }}>Record expense</ActionButton>
      <ul>{p.expenses.map((e: any) => <li key={e.id}>{e.incurred_on} — {e.description} <Badge>{e.category.replace("_", " ")}</Badge>: {e.amount} {e.currency}</li>)}</ul>
    </Card>
  );
}
