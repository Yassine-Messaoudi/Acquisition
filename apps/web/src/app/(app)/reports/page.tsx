"use client";
import Link from "next/link";
import { api } from "@/lib/api";
import { Card, ErrorBox, Fixture, Loading, PageHeader, useLoad } from "@/components/ui";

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
              <table><tbody>{f.steps.map((s: any) => <tr key={s.label}><td>{s.label}</td><td className="num">{s.count}</td></tr>)}</tbody></table>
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
    </>
  );
}
