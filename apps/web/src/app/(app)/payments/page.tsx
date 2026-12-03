"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { Card, Empty, ErrorBox, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Payments() {
  const { data, error, loading } = useLoad(() => api<any[]>("/payments"));
  return (
    <>
      <PageHeader title="Payment ledger" sub="Receipts and refunds are separate entries; nothing is deleted to make a total look right. Record and allocate payments from a project." />
      <Card>
        {loading ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty>No payments recorded.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Date</th><th>Type</th><th>Currency</th><th className="num">Gross</th><th className="num">Fee</th><th className="num">Net</th><th>Status</th><th className="num">Allocated</th><th>Reference</th><th>Project</th></tr></thead>
            <tbody>{data.map((x: any) => (
              <tr key={x.id}><td>{x.received_on}</td><td>{x.entry_type}</td><td>{x.currency}</td><td className="num">{x.gross_amount}</td><td className="num">{x.fee_amount}</td>
                <td className="num">{x.net_amount}</td><td><StateBadge state={x.status} /></td><td className="num">{x.allocated}</td><td>{x.reference}</td>
                <td>{x.project_id ? <Link href={`/projects/${x.project_id}`}>open</Link> : "—"}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Card>
    </>
  );
}
