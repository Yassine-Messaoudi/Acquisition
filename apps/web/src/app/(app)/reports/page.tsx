"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, Card, ErrorBox, Fixture, Loading, PageHeader, Tabs, useLoad } from "@/components/ui";

export default function Reports() {
  const funnel = useLoad(() => api("/reports/funnel"));
  const econ = useLoad(() => api("/reports/economics"));
  const f = funnel.data as any;
  const e = econ.data as any;
  return (
    <>
      <PageHeader title="Reports" sub="Lead counts, drafts and messages are operational counts — not revenue, profit or proof of demand." />
      <div className="grid2">
        <Card title="Funnel">
          {funnel.loading ? <Loading /> : funnel.error ? <ErrorBox error={funnel.error} /> : (
            <>
              {f.small_sample && <div className="notice" style={{ marginBottom: 8 }}>Small sample ({f.denominator} prospects): do not read rates from these counts.</div>}
              {/* Bars scale to the largest step: they compare counts, they are not conversion rates. */}
              <div className="ov-pipe funnel-bars">{f.steps.map((s: any) => {
                const max = Math.max(1, ...f.steps.map((x: any) => x.count));
                return (<div className="pr" key={s.label}>
                  <span className="lab"><span className="bar" aria-hidden="true" style={{ width: `${Math.max(s.count ? 2 : 0, (s.count / max) * 100)}%` }} />{s.label}</span>
                  <span className="n">{s.count}</span></div>);
              })}</div>
              <p className="muted">{f.note}</p>
            </>
          )}
        </Card>
        <Card title="Realized contribution by project">
          {econ.loading ? <Loading /> : econ.error ? <ErrorBox error={econ.error} /> : (
            <>
              {e.projects.length === 0 ? <p className="muted">No projects yet.</p> : (
                <table><thead><tr><th>Project</th><th>Currency</th><th className="num">Contribution</th><th className="num">Hours</th><th className="num">Per hour</th></tr></thead><tbody>
                  {e.projects.flatMap((p: any) => {
                    const rows = Object.entries(p.currency_results);
                    if (rows.length === 0) return [<tr key={p.project_id}><td><Link href={`/projects/${p.project_id}`}>{p.name}</Link> <Fixture on={p.is_fixture} /></td><td colSpan={4} className="muted">no verified money yet</td></tr>];
                    return rows.map(([cur, r]: any) => (
                      <tr key={p.project_id + cur}><td><Link href={`/projects/${p.project_id}`}>{p.name}</Link> <Fixture on={p.is_fixture} /></td><td>{cur}</td>
                        <td className="num">{r.contribution}</td><td className="num">{p.hours}</td><td className="num">{r.effective_hourly_contribution ?? "unknown"}</td></tr>
                    ));
                  })}
                </tbody></table>
              )}
              <p className="muted">Acquisition time on prospects that did not become projects: {Math.round(e.acquisition_minutes_without_sale / 6) / 10} h. It is a real cost of the channel even without a sale.</p>
            </>
          )}
        </Card>
      </div>
      <Cohorts />
    </>
  );
}

const DIMS = [{ key: "channel", label: "Channel" }, { key: "niche", label: "Niche" }, { key: "market", label: "Market" }, { key: "month", label: "First-contact month" }];

function Cohorts() {
  const [by, setBy] = useState("channel");
  const [fixtures, setFixtures] = useState(true);
  const { data, error, loading } = useLoad(() => api(`/reports/cohorts?by=${by}&fixtures=${fixtures}`), [by, fixtures]);
  const r = data as any;
  return (
    <Card title="Cohorts" actions={<label className="row"><input type="checkbox" checked={fixtures} onChange={(e) => setFixtures(e.target.checked)} /> include demo records</label>}>
      <Tabs tabs={DIMS} active={by} onChange={setBy} />
      {loading && !r ? <Loading /> : error ? <ErrorBox error={error} /> : r.rows.length === 0 ? <p className="muted">No prospects yet.</p> : (
        <>
          <div className="table-wrap"><table className="cohort">
            <thead><tr><th>{r.dimension_label}</th><th className="num">n</th>{r.steps.slice(1).map((s: any) => <th key={s.key} className="num" title={s.label}>{s.label}</th>)}<th className="num">Hours</th><th>Contribution</th></tr></thead>
            <tbody>{r.rows.map((row: any) => (
              <tr key={row.key}>
                <td>{row.key} {row.sample !== "ok" && <Badge tone="warn" title={`Fewer than ${row.sample === "too_small" ? r.thresholds.too_small : r.thresholds.small} prospects`}>{row.sample === "too_small" ? "too small for rates" : "small sample"}</Badge>}
                  {row.fixtures > 0 && <Badge>{row.fixtures} demo</Badge>}</td>
                <td className="num">{row.denominator}</td>
                {r.steps.slice(1).map((s: any) => (
                  <td key={s.key} className="num">{row.counts[s.key]}{row.sample !== "too_small" && row.denominator > 0 &&
                    <div className="rate">{Math.round((row.counts[s.key] / row.denominator) * 100)}%</div>}</td>))}
                <td className="num">{row.hours}</td>
                <td>{Object.keys(row.currencies).length === 0 ? <span className="muted">no verified money</span> : Object.entries(row.currencies).map(([cur, v]: any) => (
                  <div key={cur}>{v.contribution} {cur} <span className="muted">({v.per_actual_hour ?? "unknown"}/h)</span></div>))}
                  {row.warnings.map((w: string) => <div key={w} className="muted">{w}</div>)}</td>
              </tr>
            ))}</tbody>
          </table></div>
          <p className="muted">{r.basis}</p>
        </>
      )}
    </Card>
  );
}
