"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { Badge, Card, Empty, ErrorBox, Fixture, Loading, Money, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Projects() {
  const { data, error, loading } = useLoad(() => api<any[]>("/projects"));
  return (
    <>
      <PageHeader title="Projects" sub="A project starts from an accepted proposal. Won is an agreement, not money received." />
      <Card>
        {loading ? <Loading /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty>No projects yet. Record an accepted proposal on a prospect.</Empty> : (
          <table><thead><tr><th>Project</th><th>Status</th><th className="num">Contract</th><th>Deposit</th></tr></thead><tbody>
            {data.map((p: any) => (
              <tr key={p.id}><td><Link href={`/projects/${p.id}`}>{p.name}</Link> <Fixture on={p.is_fixture} /></td><td><StateBadge state={p.status} /></td>
                <td className="num"><Money amount={p.contract_total} currency={p.currency} /></td>
                <td>{p.deposit_satisfied ? <Badge tone="good">deposit met</Badge> : <Badge tone="warn">{p.deposit_settled} / {p.deposit_required} {p.currency}</Badge>}</td></tr>
            ))}
          </tbody></table>
        )}
      </Card>
    </>
  );
}
