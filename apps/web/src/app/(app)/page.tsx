"use client";
// Overview: an editorial briefing. One sentence states the day; five real figures; the work waiting today beside the
// acquisition pipeline; then money, proposals, mail and deadlines as ruled columns. Actual values only.
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Empty, ErrorBox, Loading, Money, useLoad } from "@/components/ui";
import { BrandMark, Icon } from "@/components/icons";
import { AnimatedNumber } from "@/motion";

const TASK_KIND: Record<string, string> = { reply_needed: "reply", mail_review: "mail review", change_request: "change request", follow_up: "follow-up" };
// The acquisition journey, as counted by /reports/funnel (operational counts, not revenue).
const STAGES: [string, string][] = [
  ["Prospects recorded", "Prospects"], ["Researched", "Researched"], ["Qualified (scored)", "Qualified"], ["Replied", "Replied"],
  ["Interested", "Interested"], ["Proposal sent", "Proposal sent"], ["Proposal accepted", "Won"], ["Deposit received", "Deposit received"], ["Completed", "Completed"],
];
const TASKS_SHOWN = 8;

function Header({ title, actions }: { title: string; actions?: React.ReactNode }) {
  const date = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return (
    <header className="ov-head">
      <div>
        <h1 className="brand-title"><BrandMark size={34} id="ov" />{title}</h1>
        <div className="ov-date">{date}</div>
      </div>
      {actions && <div className="row">{actions}</div>}
    </header>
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
    <div className="ov-pipe">
      {rows.map((r, i) => (
        <div className={`pr${r.won ? " won" : ""}`} key={r.label}>
          <span className="lab"><span className="bar" aria-hidden="true" style={{ width: grown ? `${Math.max(r.count ? 2 : 0, (r.count / max) * 100)}%` : 0, transitionDelay: `${i * 30}ms` }} />{r.label}</span>
          <span className="n"><AnimatedNumber value={r.count} from={0} /></span>
          <span className="pct">{i > 0 && rows[0].count > 0 ? `${Math.round((r.count / rows[0].count) * 100)}%` : ""}</span>
        </div>
      ))}
    </div>
  );
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const kind = (k: string) => TASK_KIND[k] || k.replaceAll("_", " ");

export default function Overview() {
  const { t } = useI18n();
  const { data, error, loading, reload } = useLoad(() => Promise.all([api("/overview"), api("/reports/funnel").catch(() => null)]));
  if (loading && !data) return <><Header title={t("overview.title")} /><Loading rows={6} /></>;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const [d, funnel] = data as [any, any];
  const collected = Object.entries(d.collected_by_currency || {}) as [string, string][];
  const today = new Date().toLocaleDateString("en-CA");
  const followUps = d.tasks.filter((x: any) => x.due_on && x.due_on <= today);
  const overdue = d.tasks.filter((x: any) => x.due_on && x.due_on < today).length;
  const step = (label: string) => funnel?.steps?.find((s: any) => s.label === label)?.count ?? null;
  const proposalsOpen = d.proposals_awaiting.length;
  const mailIssues = d.uncertain_sends + d.sends_needing_review;
  const task = (x: any) => (
    <li key={x.id}>
      <span className={`when${x.due_on && x.due_on < today ? " late" : x.due_on === today ? " due" : ""}`}>
        {!x.due_on ? "no date" : x.due_on < today ? `overdue ${x.due_on}` : x.due_on === today ? "today" : x.due_on}</span>
      <span className="what">
        {x.opportunity_id ? <Link href={`/prospects/${x.opportunity_id}`}>{x.title}</Link> : x.project_id ? <Link href={`/projects/${x.project_id}`}>{x.title}</Link> : x.title}
        {x.business && <span className="who">{x.business}</span>}
      </span>
      <span className="kind">{kind(x.kind)}</span>
    </li>
  );

  return (
    <>
      <Header title={t("overview.title")} actions={<>
        <Link className="btn" href="/prospects">Prospects</Link>
        <Link className="btn primary" href="/map"><Icon name="target" size={15} />Discover businesses</Link>
      </>} />

      {d.prospect_count === 0 ? (
        <>
          <p className="ov-lede">Your next client is already on the map. <b>Start by discovering businesses</b> in a city you know.</p>
          <div className="ov-start">
            <Link className="btn primary" href="/map">Discover on the map</Link><Link className="btn" href="/imports">Import a CSV</Link><Link className="btn" href="/prospects">Add manually</Link>
          </div>
          <Empty>{t("overview.empty")}</Empty>
        </>
      ) : (
        <p className="ov-lede">
          <b>{plural(d.prospect_count, "prospect", "prospects")}</b> in your workspace.{" "}
          {followUps.length > 0
            ? <><span className="hl"><b>{plural(followUps.length, "follow-up", "follow-ups")}</b> due</span>{overdue > 0 && <>, <span className="warn">{overdue} overdue</span></>}. </>
            : <>No follow-up due today. </>}
          {d.replies_awaiting > 0 ? <><b>{plural(d.replies_awaiting, "reply", "replies")}</b> waiting for an answer.</> : <>No reply waiting.</>}
        </p>
      )}

      <section className="ov-figures" aria-label="Key figures">
        <div className="ov-fig"><div className="k">Prospects</div><div className="v"><AnimatedNumber value={d.prospect_count} from={0} /></div>
          <div className="s">{step("Qualified (scored)") !== null ? <><span className="tnum">{step("Qualified (scored)")}</span> qualified · <span className="tnum">{step("Researched")}</span> researched</> : " "}</div></div>
        <div className={`ov-fig${overdue > 0 ? " alert" : ""}`}><div className="k">Follow-ups due</div><div className="v"><AnimatedNumber value={followUps.length} from={0} /></div>
          <div className="s">{overdue ? `${overdue} overdue` : "nothing overdue"}</div></div>
        <div className="ov-fig"><div className="k">Replies waiting</div><div className="v"><AnimatedNumber value={d.replies_awaiting} from={0} /></div>
          <div className="s"><Link href="/inbox">Open inbox</Link></div></div>
        <div className="ov-fig"><div className="k">Proposals open</div><div className="v"><AnimatedNumber value={proposalsOpen} from={0} /></div>
          <div className="s">{step("Proposal accepted") !== null ? <><span className="tnum">{step("Proposal accepted")}</span> accepted so far</> : " "}</div></div>
        <div className="ov-fig"><div className="k">Collected</div>
          <div className="v">{collected.length === 0 ? <span className="tnum">0</span> : collected.length === 1
            ? <><AnimatedNumber value={Number(collected[0][1])} decimals={2} from={0} /><span className="cur">{collected[0][0]}</span></>
            : <span className="tnum" style={{ fontSize: 20 }}>{collected.map(([c, v]) => `${v} ${c}`).join(" · ")}</span>}</div>
          <div className="s">verified receipts only</div></div>
      </section>

      <div className="ov-main">
        <section className="ov-sec" aria-labelledby="ov-tasks">
          <header><h2 id="ov-tasks">Follow-ups and tasks<span className="count">{d.tasks.length}</span></h2></header>
          {d.tasks.length === 0 ? <p className="muted empty-line">Nothing waiting.</p> : (
            <>
              <ul className="ov-tasks">{d.tasks.slice(0, TASKS_SHOWN).map(task)}</ul>
              {d.tasks.length > TASKS_SHOWN && (
                <details className="ov-more"><summary className="link-btn">Show {d.tasks.length - TASKS_SHOWN} more</summary>
                  <ul className="ov-tasks">{d.tasks.slice(TASKS_SHOWN).map(task)}</ul></details>
              )}
            </>
          )}
        </section>
        <section className="ov-sec" aria-labelledby="ov-pipe">
          <header><h2 id="ov-pipe">Acquisition pipeline</h2><Link href="/reports">Reports <Icon name="arrowRight" size={12} /></Link></header>
          {funnel ? <Pipeline steps={funnel.steps} /> : <p className="muted empty-line">The pipeline could not be loaded.</p>}
          <p className="ov-note">{funnel?.note}{funnel?.small_sample ? " Fewer than 30 prospects: read the percentages as counts, not rates." : ""}</p>
        </section>
      </div>

      <div className="ov-cols">
        <section className="ov-sec" aria-labelledby="ov-props">
          <header><h2 id="ov-props">Proposals awaiting<span className="count">{proposalsOpen}</span></h2></header>
          {proposalsOpen === 0 ? <p className="muted empty-line">None.</p> : (
            <ul className="ov-list">{d.proposals_awaiting.map((p: any) => (
              <li key={p.id}><span><Link href={`/prospects/${p.opportunity_id}`}>Proposal</Link><span className="meta">expires {p.expires_on}</span></span>
                <span className="amt"><Money amount={p.total} currency={p.currency} /></span></li>))}</ul>
          )}
        </section>
        <section className="ov-sec" aria-labelledby="ov-money">
          <header><h2 id="ov-money">Deposits and balances<span className="count">{d.money_due.length}</span></h2></header>
          {d.money_due.length === 0 ? <p className="muted empty-line">No issued invoice has an outstanding amount.</p> : (
            <ul className="ov-list">{d.money_due.map((m: any) => (
              <li key={m.invoice_no}><span><Link className="nowrap" href={`/projects/${m.project_id}`}>{m.invoice_no}</Link><span className="meta">{m.kind} · due {m.due_on}</span></span>
                <span className="amt"><Money amount={m.outstanding} currency={m.currency} /></span></li>))}</ul>
          )}
        </section>
        <section className="ov-sec" aria-labelledby="ov-mail">
          <header><h2 id="ov-mail">Mail needing attention<span className="count">{mailIssues}</span></h2><Link href="/outbox">Outbox <Icon name="arrowRight" size={12} /></Link></header>
          <ul className="ov-list">
            <li><span>Uncertain deliveries<span className="meta">Never retried automatically: check them by hand.</span></span><span className={d.uncertain_sends ? "hot" : "zero"}>{d.uncertain_sends}</span></li>
            <li><span>Messages needing review</span><span className={d.sends_needing_review ? "hot" : "zero"}>{d.sends_needing_review}</span></li>
          </ul>
        </section>
        <section className="ov-sec" aria-labelledby="ov-dead">
          <header><h2 id="ov-dead">Delivery deadlines<span className="count">{d.deadlines.length}</span></h2></header>
          {d.deadlines.length === 0 ? <p className="muted empty-line">No dated tasks.</p> : (
            <ul className="ov-list">{d.deadlines.map((x: any, i: number) => (
              <li key={i}><span>{x.project_id ? <Link href={`/projects/${x.project_id}`}>{x.title}</Link> : x.title}</span><span className="tnum">{x.due_on}</span></li>))}</ul>
          )}
        </section>
      </div>
    </>
  );
}
