"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { Badge, Card, Empty, ErrorBox, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

const LINES: [string, string][] = [
  ["receipts_gross", "Receipts (gross settlement)"], ["fees_withheld", "Fees withheld"], ["refunds_gross", "Refunds"],
  ["net_cash", "Net cash received"], ["receipts_allocated", "Receipts allocated to invoices"], ["refunds_allocated", "Refunds allocated"],
  ["invoiced_total", "Issued invoices"], ["invoices_settled", "Settled on invoices"], ["invoices_outstanding", "Outstanding on invoices"],
];

export default function Payments() {
  const { data, error, loading } = useLoad(() => api<any[]>("/payments"));
  const rec = useLoad(() => api("/reconciliation"));
  const r = rec.data as any;
  return (
    <>
      <PageHeader title="Payment ledger" sub="Receipts, refunds and reversals are separate entries; nothing is deleted to make a total look right. Record and allocate payments from a project." />
      <Card title="Reconciliation">
        {rec.loading && !r ? <Loading /> : rec.error ? <ErrorBox error={rec.error} /> : Object.keys(r.currencies).length === 0 ? <Empty>No ledger entries yet.</Empty> : (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th></th>{Object.keys(r.currencies).map((c) => <th key={c} className="num">{c}</th>)}</tr></thead>
              <tbody>
                {LINES.map(([k, l]) => <tr key={k}><td>{l}</td>{Object.values(r.currencies).map((v: any, i) => <td key={i} className="num">{v[k] ?? "0.00"}</td>)}</tr>)}
                <tr><td>Ledger and invoices agree</td>{Object.values(r.currencies).map((v: any, i) => <td key={i} className="num" title={v.check}>
                  {v.balanced ? <Badge tone="good">balanced</Badge> : <Badge tone="bad">check</Badge>}</td>)}</tr>
                <tr><td className="muted">Not counted: unverified / rejected / reversed</td>{Object.values(r.currencies).map((v: any, i) => <td key={i} className="num muted">
                  {v.unverified_count ?? 0} / {v.rejected_count ?? 0} / {v.reversed_count ?? 0}</td>)}</tr>
              </tbody>
            </table></div>
            <p className="muted">{r.basis} Currencies are never summed together.</p>
            <div className="grid2">
              <div><h3>Verified money not yet allocated</h3>
                {r.unallocated.length === 0 ? <p className="muted">None.</p> : <ul>{r.unallocated.map((u: any) => (
                  <li key={u.id}>{u.received_on} {u.entry_type} {u.unallocated} {u.currency} {u.reference && <span className="muted">({u.reference})</span>} {u.project_id && <Link href={`/projects/${u.project_id}`}>allocate</Link>}</li>))}</ul>}</div>
              <div><h3>Overdue invoices</h3>
                {r.overdue.length === 0 ? <p className="muted">None.</p> : <ul>{r.overdue.map((o: any) => (
                  <li key={o.invoice_no}>{o.invoice_no}: {o.outstanding} {o.currency}, due {o.due_on} <Link href={`/projects/${o.project_id}`}>open</Link></li>))}</ul>}</div>
            </div>
          </>
        )}
      </Card>
      <Card title="Entries">
        {loading ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty>No payments recorded.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Date</th><th>Type</th><th>Currency</th><th className="num">Gross</th><th className="num">Fee</th><th className="num">Net</th><th>Status</th><th className="num">Allocated</th><th>Reference</th><th>Project</th></tr></thead>
            <tbody>{data.map((x: any) => (
              <tr key={x.id}><td>{x.received_on}</td><td>{x.entry_type}</td><td>{x.currency}</td><td className="num">{x.gross_amount}</td><td className="num">{x.fee_amount}</td>
                <td className="num">{x.net_amount}</td><td><StateBadge state={x.status} />{x.reversal_reason && <div className="muted">{x.reversal_reason}</div>}</td><td className="num">{x.allocated}</td><td>{x.reference}</td>
                <td>{x.project_id ? <Link href={`/projects/${x.project_id}`}>open</Link> : "—"}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </>
  );
}
