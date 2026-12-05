"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Badge, Card, Dt, Empty, ErrorBox, Loading, Money, PageHeader, useLoad } from "@/components/ui";

const TASK_KIND: Record<string, string> = { reply_needed: "reply", mail_review: "mail review", change_request: "change request", follow_up: "follow-up" };

export default function Overview() {
  const { t } = useI18n();
  const { data, error, loading, reload } = useLoad(() => api("/overview"));
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const d = data as any;
  const collected = Object.entries(d.collected_by_currency || {});
  const today = new Date().toLocaleDateString("en-CA");
  return (
    <>
      <PageHeader title={t("overview.title")} sub="Actual values are separated from estimates. Amounts are never summed across currencies." />
      {d.prospect_count === 0 && (
        <Card>
          <Empty>
            {t("overview.empty")}{" "}
            <Link href="/sources">Record a source</Link> · <Link href="/imports">Import a CSV</Link> · <Link href="/prospects">Add manually</Link>
          </Empty>
        </Card>
      )}
      <div className="grid3">
        <Card title="Collected (verified receipts)">
          {collected.length === 0 ? <p className="muted">No verified money received yet.</p> :
            collected.map(([cur, v]) => <div key={cur} className="stat"><Money amount={v as string} currency={cur} /></div>)}
        </Card>
        <Card title="Replies awaiting response">
          <div className="stat">{d.replies_awaiting}</div>
          <Link href="/inbox">Open inbox</Link>
        </Card>
        <Card title="Messages needing attention">
          <div className="row">
            <Badge tone={d.uncertain_sends ? "bad" : "neutral"}>{d.uncertain_sends} uncertain delivery</Badge>
            <Badge tone={d.sends_needing_review ? "warn" : "neutral"}>{d.sends_needing_review} need review</Badge>
          </div>
          <Link href="/outbox">Open outbox</Link>
        </Card>
      </div>
      <div className="grid2" style={{ marginTop: 16 }}>
        <Card title="Tasks requiring action">
          {d.tasks.length === 0 ? <p className="muted">Nothing waiting.</p> : (
            <table>
              <tbody>
                {d.tasks.map((x: any) => (
                  <tr key={x.id}>
                    <td>{x.business && <strong>{x.business}: </strong>}{x.opportunity_id ? <Link href={`/prospects/${x.opportunity_id}`}>{x.title}</Link> : x.project_id ? <Link href={`/projects/${x.project_id}`}>{x.title}</Link> : x.title}</td>
                    <td className="muted small" style={{ width: "9.5em" }}><Badge>{TASK_KIND[x.kind] || x.kind.replaceAll("_", " ")}</Badge>
                      <div>{!x.due_on ? <Dt value={x.created_at} /> : x.due_on < today ? <Badge tone="warn">overdue {x.due_on}</Badge> : x.due_on === today ? <Badge tone="info">due today</Badge> : `due ${x.due_on}`}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <Card title="Proposals awaiting a decision">
          {d.proposals_awaiting.length === 0 ? <p className="muted">None.</p> : (
            <table><tbody>
              {d.proposals_awaiting.map((p: any) => (
                <tr key={p.id}><td><Link href={`/prospects/${p.opportunity_id}`}>Proposal</Link></td><td className="num"><Money amount={p.total} currency={p.currency} /></td><td>expires {p.expires_on}</td></tr>
              ))}
            </tbody></table>
          )}
        </Card>
        <Card title="Deposits and balances due">
          {d.money_due.length === 0 ? <p className="muted">No issued invoice has an outstanding amount.</p> : (
            <table><tbody>
              {d.money_due.map((m: any) => (
                <tr key={m.invoice_no}><td><Link className="nowrap" href={`/projects/${m.project_id}`}>{m.invoice_no}</Link><div><Badge>{m.kind}</Badge></div></td><td className="num"><Money amount={m.outstanding} currency={m.currency} /></td><td>due <span className="nowrap">{m.due_on}</span></td></tr>
              ))}
            </tbody></table>
          )}
        </Card>
        <Card title="Delivery deadlines">
          {d.deadlines.length === 0 ? <p className="muted">No dated tasks.</p> : (
            <ul>{d.deadlines.map((x: any, i: number) => <li key={i}>{x.title} — {x.due_on}</li>)}</ul>
          )}
        </Card>
      </div>
    </>
  );
}
