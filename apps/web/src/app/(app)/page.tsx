"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Badge, Card, Dt, Empty, ErrorBox, Loading, Money, PageHeader, useLoad } from "@/components/ui";
import { BrandMark, Icon } from "@/components/icons";
import { AnimatedNumber } from "@/motion";

const TASK_KIND: Record<string, string> = { reply_needed: "reply", mail_review: "mail review", change_request: "change request", follow_up: "follow-up" };
// The acquisition journey, as counted by /reports/funnel (operational counts, not revenue).
const STAGES: [string, string][] = [
  ["Prospects recorded", "Prospects"], ["Researched", "Researched"], ["Qualified (scored)", "Qualified"], ["Replied", "Replied"],
  ["Interested", "Interested"], ["Proposal sent", "Proposal sent"], ["Proposal accepted", "Won"], ["Deposit received", "Deposit received"], ["Completed", "Completed"],
];

// Overview heading carries the Clientward mark (the arrow follows the text colour: navy in light, white in dark).
const OverviewTitle = ({ text }: { text: string }) => (
  <span className="brand-title"><BrandMark size={30} id="ov" />{text}</span>
);

function Kpi({ label, value, sub, alert, icon }: { label: string; value: React.ReactNode; sub?: React.ReactNode; alert?: boolean; icon: string }) {
  return (
    <div className={`kpi${alert ? " alert" : ""}`}>
      <div className="kpi-label"><Icon name={icon} size={14} />{label}</div>
      <div className="kpi-value">{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}

function Pipeline({ steps }: { steps: { label: string; count: number }[] }) {
  const by = Object.fromEntries(steps.map((s) => [s.label, s.count]));
  const rows = STAGES.filter(([k]) => k in by).map(([k, label]) => ({ label, count: by[k] as number, won: k === "Proposal accepted" || k === "Completed" }));
  const max = Math.max(1, ...rows.map((r) => r.count));
  const [grown, setGrown] = useState(false);
  useEffect(() => {
    if (document.hidden) { setGrown(true); return; }
    const r = requestAnimationFrame(() => setGrown(true));
    return () => cancelAnimationFrame(r);
  }, []);
  return (
    <div className="pipeline">
      {rows.map((r, i) => (
        <div className="pipe-row" key={r.label}>
          <span className="pipe-label">{r.label}</span>
          <span className="pipe-track" aria-hidden="true">
            <span className={`pipe-bar${r.won ? " won" : ""}`} style={{ width: grown ? `${Math.max(r.count ? 1.5 : 0, (r.count / max) * 100)}%` : 0, transitionDelay: `${i * 35}ms` }} />
          </span>
          <span className="pipe-count"><AnimatedNumber value={r.count} from={0} />
            {i > 0 && rows[0].count > 0 && <small>{Math.round((r.count / rows[0].count) * 100)}%</small>}</span>
        </div>
      ))}
    </div>
  );
}

export default function Overview() {
  const { t } = useI18n();
  const { data, error, loading, reload } = useLoad(() => Promise.all([api("/overview"), api("/reports/funnel").catch(() => null)]));
  if (loading && !data) return <><PageHeader title={<OverviewTitle text={t("overview.title")} />} /><Loading rows={6} /></>;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const [d, funnel] = data as [any, any];
  const collected = Object.entries(d.collected_by_currency || {}) as [string, string][];
  const today = new Date().toLocaleDateString("en-CA");
  const followUps = d.tasks.filter((x: any) => x.due_on && x.due_on <= today);
  const overdue = d.tasks.filter((x: any) => x.due_on && x.due_on < today).length;
  const step = (label: string) => funnel?.steps?.find((s: any) => s.label === label)?.count ?? null;
  const proposalsOpen = d.proposals_awaiting.length;

  return (
    <>
      <PageHeader title={<OverviewTitle text={t("overview.title")} />} sub="Your acquisition journey from discovery to payment. Actual values only; amounts are never summed across currencies."
        actions={<><Link className="btn" href="/prospects">Prospects</Link><Link className="btn primary" href="/map"><Icon name="target" size={15} />Find businesses</Link></>} />
      {d.prospect_count === 0 && (
        <Card>
          <Empty>
            {t("overview.empty")}{" "}
            <Link href="/map">Search the map</Link> · <Link href="/imports">Import a CSV</Link> · <Link href="/prospects">Add manually</Link>
          </Empty>
        </Card>
      )}

      <section className="kpis stagger" aria-label="Key figures">
        <Kpi icon="prospects" label="Prospects" value={<AnimatedNumber value={d.prospect_count} from={0} />}
          sub={step("Qualified (scored)") !== null ? <><span className="tnum">{step("Qualified (scored)")}</span> qualified · <span className="tnum">{step("Researched")}</span> researched</> : undefined} />
        <Kpi icon="clock" label="Follow-ups due" alert={overdue > 0} value={<AnimatedNumber value={followUps.length} from={0} />}
          sub={overdue ? `${overdue} overdue` : "nothing overdue"} />
        <Kpi icon="inbox" label="Replies waiting" value={<AnimatedNumber value={d.replies_awaiting} from={0} />} sub={<Link href="/inbox">Open inbox</Link>} />
        <Kpi icon="projects" label="Proposals open" value={<AnimatedNumber value={proposalsOpen} from={0} />}
          sub={step("Proposal accepted") !== null ? <><span className="tnum">{step("Proposal accepted")}</span> accepted so far</> : undefined} />
        <Kpi icon="payments" label="Collected" value={collected.length === 0 ? <span className="tnum">0</span> : collected.length === 1
          ? <><AnimatedNumber value={Number(collected[0][1])} decimals={2} from={0} /><span className="cur">{collected[0][0]}</span></>
          : <span className="tnum" style={{ fontSize: 18 }}>{collected.map(([c, v]) => `${v} ${c}`).join(" · ")}</span>}
          sub="verified receipts only" />
      </section>

      <div className="work" style={{ marginTop: 16 }}>
        <Card title="Acquisition pipeline" actions={<Link className="small" href="/reports">Reports <Icon name="arrowRight" size={12} /></Link>}>
          {funnel ? <Pipeline steps={funnel.steps} /> : <p className="muted">The pipeline could not be loaded.</p>}
          <p className="pipe-note">{funnel?.note}{funnel?.small_sample ? " Fewer than 30 prospects: read the percentages as counts, not rates." : ""}</p>
        </Card>
        <Card title={<>Follow-ups and tasks <span className="count">{d.tasks.length}</span></>}>
          {d.tasks.length === 0 ? <p className="muted">Nothing waiting.</p> : (
            <ul className="work-list">
              {d.tasks.map((x: any) => (
                <li key={x.id}>
                  <div className="work-title">
                    {x.opportunity_id ? <Link href={`/prospects/${x.opportunity_id}`}>{x.title}</Link> : x.project_id ? <Link href={`/projects/${x.project_id}`}>{x.title}</Link> : x.title}
                    {x.business && <div className="work-meta">{x.business}</div>}
                  </div>
                  <div className="work-side">
                    {!x.due_on ? <Dt value={x.created_at} /> : x.due_on < today ? <Badge tone="warn">overdue {x.due_on}</Badge> : x.due_on === today ? <Badge tone="info">due today</Badge> : <span className="tnum">due {x.due_on}</span>}
                    <span>{TASK_KIND[x.kind] || x.kind.replaceAll("_", " ")}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="work" style={{ marginTop: 16 }}>
        <Card title={<>Proposals awaiting a decision <span className="count">{proposalsOpen}</span></>}>
          {proposalsOpen === 0 ? <p className="muted">None.</p> : (
            <ul className="work-list">
              {d.proposals_awaiting.map((p: any) => (
                <li key={p.id}><div className="work-title"><Link href={`/prospects/${p.opportunity_id}`}>Proposal</Link><div className="work-meta">expires {p.expires_on}</div></div>
                  <div className="work-side"><strong className="num" style={{ color: "var(--text)" }}><Money amount={p.total} currency={p.currency} /></strong></div></li>
              ))}
            </ul>
          )}
        </Card>
        <Card title={<>Deposits and balances due <span className="count">{d.money_due.length}</span></>}>
          {d.money_due.length === 0 ? <p className="muted">No issued invoice has an outstanding amount.</p> : (
            <ul className="work-list">
              {d.money_due.map((m: any) => (
                <li key={m.invoice_no}><div className="work-title"><Link className="nowrap" href={`/projects/${m.project_id}`}>{m.invoice_no}</Link><div className="work-meta">{m.kind} · due {m.due_on}</div></div>
                  <div className="work-side"><strong className="num" style={{ color: "var(--text)" }}><Money amount={m.outstanding} currency={m.currency} /></strong><span>outstanding</span></div></li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Mail needing attention">
          <ul className="work-list">
            <li><div className="work-title">Uncertain deliveries<div className="work-meta">Never retried automatically: check them by hand.</div></div>
              <div className="work-side"><Badge tone={d.uncertain_sends ? "bad" : "neutral"}>{d.uncertain_sends}</Badge></div></li>
            <li><div className="work-title">Messages needing review</div><div className="work-side"><Badge tone={d.sends_needing_review ? "warn" : "neutral"}>{d.sends_needing_review}</Badge></div></li>
          </ul>
          <p style={{ marginTop: 10 }}><Link href="/outbox">Open outbox <Icon name="arrowRight" size={12} /></Link></p>
        </Card>
        <Card title="Delivery deadlines">
          {d.deadlines.length === 0 ? <p className="muted">No dated tasks.</p> : (
            <ul className="work-list">{d.deadlines.map((x: any, i: number) => (
              <li key={i}><div className="work-title">{x.project_id ? <Link href={`/projects/${x.project_id}`}>{x.title}</Link> : x.title}</div>
                <div className="work-side"><span className="tnum">{x.due_on}</span></div></li>))}</ul>
          )}
        </Card>
      </div>
    </>
  );
}
