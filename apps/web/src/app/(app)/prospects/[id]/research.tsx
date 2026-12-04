"use client";
// Phase 2 research panels: reported financials, planning scenarios, commercial profile and qualification overrides.
// The backend computes and validates everything; these components only collect inputs and display results.
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, ErrorBox, Field, Money, StateBadge } from "@/components/ui";

type P = { d: any; reload: () => void };

const PERIMETERS = ["legal_entity", "consolidated_group", "establishment", "service_line"];
const label = (s: string) => s.replaceAll("_", " ");

// ------------------------------------------------------------------ reported financials
export function ReportedFinancials({ d, reload }: P) {
  const c = d.company;
  const locs = [d.location, ...d.other_locations];
  const blank = {
    perimeter: "legal_entity", location_id: d.location.id, period_start: "", period_end: "", currency: "EUR",
    tax_basis: "excluding_vat", value_kind: "exact", amount: "", lower_amount: "", upper_amount: "",
    assessment: "reported_not_audited", evidence_kind: "public_filing", source_url: "", source_location: "", publisher: "",
    origin_reference: "",
  };
  const [v, setV] = useState<any>(blank);
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState({ status: c.financial_research_status, note: c.financial_research_note || "" });
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  const nullify = (o: any) => Object.fromEntries(Object.entries(o).map(([k, x]) => [k, x === "" ? null : x]));
  return (
    <Card title="Reported financials">
      {d.turnover.length === 0 ? (
        <p><span className="unknown">Unknown — no suitable financial evidence.</span></p>
      ) : d.turnover.map((t: any) => (
        <div key={t.id} className="fact" style={{ marginBottom: 10 }}>
          <strong>{t.value_kind === "exact" ? <Money amount={t.amount} currency={t.currency} /> : <>{t.lower_amount}–{t.upper_amount} {t.currency}</>}</strong>{" "}
          <Badge tone={t.display_status === "conflicting" ? "bad" : t.display_status === "stale" ? "warn" : "good"}>{t.display_status}</Badge>{" "}
          <Badge>{t.period_start} → {t.period_end}</Badge> <Badge tone="info">{label(t.tax_basis)}</Badge> <Badge>{label(t.assessment)}</Badge>
          <div className="muted">{t.scope_label}</div>
          <div className="muted">
            {t.publisher && <>Publisher: {t.publisher} · </>}{t.origin_reference && <>Original source: {t.origin_reference} · </>}
            Independent sources for this period: {t.independent_sources_for_this_period}
            {t.source_url && <> · <a href={t.source_url} target="_blank" rel="noopener noreferrer nofollow">source</a></>}
          </div>
          {t.warnings.map((w: string, i: number) => <div key={i} className="notice" style={{ marginTop: 4 }}>{w}</div>)}
        </div>
      ))}
      <div className="form cols" style={{ marginTop: 8 }}>
        <Field label="Research status"><select value={status.status} onChange={(e) => setStatus({ ...status, status: e.target.value })}>
          {["not_searched", "not_available", "confidential", "source_unlicensed", "found"].map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></Field>
        <Field label="Note"><input value={status.note} onChange={(e) => setStatus({ ...status, note: e.target.value })} /></Field>
      </div>
      <div className="row" style={{ marginTop: 6 }}>
        <ActionButton small onAction={async () => { await api(`/companies/${c.id}/financial-status`, { method: "POST", json: { version: c.version, ...status } }); reload(); }}>Save status</ActionButton>
        <button className="btn small" onClick={() => setOpen(!open)}>{open ? "Close" : "Record a reported figure…"}</button>
      </div>
      {c.financial_research_status === "confidential" && <div className="notice" style={{ marginTop: 6 }}>Accounts are confidential: filings are not extracted or reconstructed. Only an authorized owner statement can be recorded.</div>}
      {open && (
        <div style={{ marginTop: 10 }}>
          <p className="muted">Only what the source states, for the entity, period and perimeter it states. A figure you calculated (for example a group total divided by branches) is not reported turnover.</p>
          <div className="form cols">
            <Field label="Source kind"><select value={v.evidence_kind} onChange={set("evidence_kind")}>
              <option value="public_filing">public filing</option><option value="authorized_owner_statement">authorized owner statement</option>
              <option value="business_published_fact">figure published by the business</option></select></Field>
            <Field label="Perimeter"><select value={v.perimeter} onChange={set("perimeter")}>{PERIMETERS.map((p) => <option key={p} value={p}>{label(p)}</option>)}</select></Field>
            {v.perimeter === "establishment" && <Field label="Establishment"><select value={v.location_id} onChange={set("location_id")}>{locs.map((l: any) => <option key={l.id} value={l.id}>{l.trading_name}</option>)}</select></Field>}
            <Field label="Period start"><input type="date" value={v.period_start} onChange={set("period_start")} /></Field>
            <Field label="Period end"><input type="date" value={v.period_end} onChange={set("period_end")} /></Field>
            <Field label="Currency"><select value={v.currency} onChange={set("currency")}>{["EUR", "CHF", "USD", "TND", "GBP"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="Tax basis"><select value={v.tax_basis} onChange={set("tax_basis")}>{["excluding_vat", "including_vat", "mixed", "unknown"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
            <Field label="Value"><select value={v.value_kind} onChange={set("value_kind")}><option value="exact">exact figure</option><option value="reported_range">reported range</option></select></Field>
            {v.value_kind === "exact" ? <Field label="Amount"><input inputMode="decimal" value={v.amount} onChange={set("amount")} /></Field> : <>
              <Field label="Lower bound"><input inputMode="decimal" value={v.lower_amount} onChange={set("lower_amount")} /></Field>
              <Field label="Upper bound"><input inputMode="decimal" value={v.upper_amount} onChange={set("upper_amount")} /></Field></>}
            <Field label="Assessment"><select value={v.assessment} onChange={set("assessment")}>{["reported_not_audited", "audited_filing", "owner_reported"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
            <Field label="Publisher"><input value={v.publisher} onChange={set("publisher")} /></Field>
            <Field label="Source URL"><input value={v.source_url} onChange={set("source_url")} /></Field>
            <Field label="Field or page in the source" hint="Required when the same source is already recorded at another perimeter."><input value={v.source_location} onChange={set("source_location")} /></Field>
            <Field label="Original source reference" hint="e.g. the filing number. Reposts of one filing share it and are not independent."><input value={v.origin_reference} onChange={set("origin_reference")} /></Field>
          </div>
          <div style={{ marginTop: 8 }}>
            <ActionButton tone="primary" onAction={async () => {
              const body: any = nullify(v);
              if (v.value_kind === "exact") { body.lower_amount = null; body.upper_amount = null; } else body.amount = null;
              if (v.perimeter !== "establishment") body.location_id = null;
              await api(`/companies/${c.id}/turnover`, { method: "POST", json: body });
              setV(blank); setOpen(false); reload();
            }}>Record reported figure</ActionButton>
          </div>
        </div>
      )}
      <p className="muted" style={{ marginTop: 8 }}>Reviews, staff photos, job adverts or popularity never become turnover, budget or a price multiplier.</p>
    </Card>
  );
}

// ------------------------------------------------------------------ planning scenarios
type Row = { key: string; low: string; base: string; high: string; evidence_ids: string[]; assumption_reason: string; tax_basis: string; dependency_group: string };

function emptyRows(m: any): Row[] {
  return m.params.map((p: any) => ({ key: p.key, low: "", base: "", high: "", evidence_ids: [], assumption_reason: "", tax_basis: p.kind === "money" ? "excluding_vat" : "", dependency_group: "" }));
}

export function ScenarioCalculator({ d, reload }: P) {
  const models: any[] = d.scenario_models;
  const year = new Date().getFullYear() - 1;
  const [modelKey, setModelKey] = useState(models[0].model);
  const model = models.find((m) => m.model === modelKey);
  const [env, setEnv] = useState<any>({ perimeter: "service_line", location_id: d.location.id, period_start: `${year}-01-01`, period_end: `${year}-12-31`, currency: "EUR", tax_basis: "excluding_vat", label: "", dependency_note: "" });
  const [rows, setRows] = useState<Row[]>(() => emptyRows(model));
  const [vat, setVat] = useState<Row | null>(null);
  const [supersedes, setSupersedes] = useState<string | null>(null);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<any>(null);
  const timer = useRef<any>(null);
  const evidence = d.evidence.filter((e: any) => e.verification_state !== "rejected");

  const payload = () => ({
    model: modelKey, ...env, location_id: env.perimeter === "establishment" ? env.location_id : null,
    supersedes_id: supersedes,
    parameters: [...rows, ...(vat ? [vat] : [])].map((r) => ({ ...r, tax_basis: r.tax_basis || null, dependency_group: r.dependency_group || null })),
  });
  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try { setRes(await api(`/companies/${d.company.id}/scenarios/preview`, { method: "POST", json: payload() })); setErr(null); }
      catch (e) { setErr(e); setRes(null); }
    }, 350);
    return () => clearTimeout(timer.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelKey, env, rows, vat]);

  const switchModel = (k: string) => { setModelKey(k); setRows(emptyRows(models.find((m) => m.model === k))); setVat(null); setSupersedes(null); };
  const upd = (i: number, k: keyof Row, val: any) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: val } : r)));
  const revise = (sc: any) => {
    setModelKey(sc.model);
    setEnv({ perimeter: sc.perimeter, location_id: sc.location_id || d.location.id, period_start: sc.period_start, period_end: sc.period_end, currency: sc.currency, tax_basis: sc.tax_basis, label: sc.label || "", dependency_note: sc.dependency_note || "" });
    const toRow = (p: any): Row => ({ key: p.key, low: p.low ?? "", base: p.base ?? "", high: p.high ?? "", evidence_ids: p.evidence_ids, assumption_reason: p.assumption_reason || "", tax_basis: p.tax_basis || "", dependency_group: p.dependency_group || "" });
    setRows(sc.parameters.filter((p: any) => p.key !== "vat_rate").map(toRow));
    const v = sc.parameters.find((p: any) => p.key === "vat_rate");
    setVat(v ? toRow(v) : null);
    setSupersedes(sc.id);
  };
  const plabel = (k: string) => k === "vat_rate" ? model.optional_params[0].label : model.params.find((p: any) => p.key === k)?.label || k;
  const pkind = (k: string) => k === "vat_rate" ? "fraction" : model.params.find((p: any) => p.key === k)?.kind;

  const paramRow = (r: Row, i: number, onChange: (k: keyof Row, v: any) => void) => (
    <tr key={r.key}>
      <td>{plabel(r.key)}{pkind(r.key) === "money" && (
        <div><select aria-label="Tax basis of this price" value={r.tax_basis} onChange={(e) => onChange("tax_basis", e.target.value)}>
          {["excluding_vat", "including_vat", "mixed", "unknown"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></div>)}</td>
      {(["low", "base", "high"] as const).map((b) => (
        <td key={b} className="num"><input aria-label={`${plabel(r.key)} ${b}`} style={{ width: 80 }} inputMode="decimal" value={r[b]} placeholder="unknown" onChange={(e) => onChange(b, e.target.value)} /></td>))}
      <td>
        <select aria-label="Supporting evidence" multiple style={{ minWidth: 140, height: 48 }} value={r.evidence_ids} onChange={(e) => onChange("evidence_ids", Array.from(e.target.selectedOptions).map((o) => o.value))}>
          {evidence.map((e: any) => <option key={e.id} value={e.id}>{label(e.claim_type)}: {(e.value || "").slice(0, 30)}</option>)}</select>
        <input aria-label="Why this assumption" placeholder="or: why this assumption" value={r.assumption_reason} onChange={(e) => onChange("assumption_reason", e.target.value)} />
      </td>
      <td><input aria-label="Dependency group" style={{ width: 70 }} value={r.dependency_group} placeholder="—" onChange={(e) => onChange("dependency_group", e.target.value)} /></td>
      <td>{i >= 0 ? null : <button className="btn small" onClick={() => setVat(null)}>Remove</button>}</td>
    </tr>
  );

  return (
    <Card title="Scenario calculator">
      <div className="notice"><strong>Planning scenario based on listed assumptions.</strong> Not measured turnover, not a budget, and never an input to the quote.</div>
      <div className="form cols" style={{ marginTop: 8 }}>
        <Field label="Model"><select value={modelKey} onChange={(e) => switchModel(e.target.value)}>{models.map((m) => <option key={m.model} value={m.model}>{m.label}</option>)}</select></Field>
        <Field label="Perimeter"><select value={env.perimeter} onChange={(e) => setEnv({ ...env, perimeter: e.target.value })}>{PERIMETERS.map((p) => <option key={p} value={p}>{label(p)}</option>)}</select></Field>
        {env.perimeter === "establishment" && <Field label="Establishment"><select value={env.location_id} onChange={(e) => setEnv({ ...env, location_id: e.target.value })}>{[d.location, ...d.other_locations].map((l: any) => <option key={l.id} value={l.id}>{l.trading_name}</option>)}</select></Field>}
        <Field label="Period start"><input type="date" value={env.period_start} onChange={(e) => setEnv({ ...env, period_start: e.target.value })} /></Field>
        <Field label="Period end"><input type="date" value={env.period_end} onChange={(e) => setEnv({ ...env, period_end: e.target.value })} /></Field>
        <Field label="Result basis"><select value={env.tax_basis} onChange={(e) => setEnv({ ...env, tax_basis: e.target.value })}><option value="excluding_vat">excluding VAT</option><option value="including_vat">including VAT</option></select></Field>
        <Field label="Currency"><select value={env.currency} onChange={(e) => setEnv({ ...env, currency: e.target.value })}>{["EUR", "CHF", "USD", "TND", "GBP"].map((x) => <option key={x}>{x}</option>)}</select></Field>
      </div>
      <p className="muted">Formula: {model.formula}. Blank inputs stay unknown — they are never treated as zero.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Input</th><th className="num">Low</th><th className="num">Base</th><th className="num">High</th><th>Evidence or reason</th><th>Moves with</th><th></th></tr></thead>
        <tbody>
          {rows.map((r, i) => paramRow(r, i, (k, val) => upd(i, k, val)))}
          {vat && paramRow(vat, -1, (k, val) => setVat({ ...vat, [k]: val }))}
        </tbody>
      </table></div>
      <div className="form cols" style={{ marginTop: 8 }}>
        <Field label="Scenario label"><input value={env.label} onChange={(e) => setEnv({ ...env, label: e.target.value })} /></Field>
        <Field label="Dependency note" hint="Required when inputs share a group: why they move together."><input value={env.dependency_note} onChange={(e) => setEnv({ ...env, dependency_note: e.target.value })} /></Field>
      </div>
      {!vat && <button className="btn small" style={{ marginTop: 6 }} onClick={() => setVat({ key: "vat_rate", low: "", base: "", high: "", evidence_ids: [], assumption_reason: "", tax_basis: "", dependency_group: "" })}>Add VAT rate for an explicit conversion</button>}
      <ErrorBox error={err} />
      {res && (
        <div style={{ marginTop: 10 }} aria-live="polite">
          <div className="row"><StateBadge state={res.result_status} /> <Badge>{label(res.evidence_strength)}</Badge></div>
          {res.result_status === "computed_scenario" ? (
            <table style={{ marginTop: 6 }}><tbody><tr>
              <th>Low</th><td className="num">{res.low_output} {res.currency}</td><th>Base</th><td className="num">{res.base_output} {res.currency}</td><th>High</th><td className="num">{res.high_output} {res.currency}</td>
            </tr></tbody></table>
          ) : <p className="unknown">No result: {res.result_status === "invalid" ? "fix the inputs below." : "inputs are missing."}</p>}
          {res.errors.length > 0 && <ul className="error">{res.errors.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}
          {res.missing.length > 0 && <p className="muted">Missing: {res.missing.join(", ")}</p>}
          <ul className="muted">{res.limitations.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>
          <div className="row">
            <ActionButton tone="primary" disabled={res.result_status === "invalid"} onAction={async () => {
              await api(`/companies/${d.company.id}/scenarios`, { method: "POST", json: payload() });
              setSupersedes(null); reload();
            }}>{supersedes ? "Save as a new version" : "Save scenario"}</ActionButton>
            {supersedes && <button className="btn small" onClick={() => setSupersedes(null)}>Save as independent instead</button>}
          </div>
        </div>
      )}
      {d.scenarios.length > 0 && (
        <>
          <h3 style={{ marginTop: 14 }}>Saved scenarios</h3>
          <p className="muted">Saved scenarios are immutable. Revising one saves a new version and keeps the old one.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Scenario</th><th>Perimeter, period</th><th className="num">Low</th><th className="num">Base</th><th className="num">High</th><th>Status</th><th></th></tr></thead>
            <tbody>{d.scenarios.map((s: any) => (
              <tr key={s.id} style={{ opacity: s.is_current ? 1 : 0.6 }}>
                <td>{s.label || label(s.model)} <span className="muted">{s.model_version}</span>{!s.is_current && <> <Badge>superseded</Badge></>}<div className="muted">{s.planning_label}</div></td>
                <td>{label(s.perimeter)} · {s.period_start} → {s.period_end} · {label(s.tax_basis)}</td>
                <td className="num">{s.low_output ?? <span className="unknown">unknown</span>}</td>
                <td className="num">{s.base_output ?? <span className="unknown">unknown</span>}</td>
                <td className="num">{s.high_output ?? <span className="unknown">unknown</span>}</td>
                <td><StateBadge state={s.result_status} /> <Badge>{label(s.evidence_strength)}</Badge></td>
                <td>{s.is_current && <button className="btn small" onClick={() => revise(s)}>Revise</button>}</td>
              </tr>))}</tbody>
          </table></div>
        </>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ commercial profile (incl. scale)
export function CommercialProfile({ d, reload }: P) {
  const o = d.opportunity;
  const [budget, setBudget] = useState({ amount: o.declared_budget_amount || "", currency: o.declared_budget_currency || "EUR", note: o.declared_budget_note || "" });
  const [scale, setScale] = useState({ scale_state: o.scale_state, scale_note: o.scale_note || "", scale_evidence_id: o.scale_evidence_id || "" });
  return (
    <Card title="Commercial profile">
      <dl className="kv">
        <dt>Purchase intent</dt><dd><StateBadge state={o.purchase_intent} /> {o.purchase_intent_note}</dd>
        <dt>Declared budget</dt><dd>{o.declared_budget_amount ? <><Money amount={o.declared_budget_amount} currency={o.declared_budget_currency} /> — {o.declared_budget_note}</> : <span className="unknown">Unknown</span>}</dd>
        <dt>Scale</dt><dd><StateBadge state={o.scale_state} /> {o.scale_note}</dd>
      </dl>
      <div className="form cols" style={{ marginTop: 8 }}>
        <Field label="Budget stated by an authorized representative"><input value={budget.amount} onChange={(e) => setBudget({ ...budget, amount: e.target.value })} placeholder="e.g. 900" /></Field>
        <Field label="Currency"><select value={budget.currency} onChange={(e) => setBudget({ ...budget, currency: e.target.value })}>{["EUR", "CHF", "USD", "TND"].map((c) => <option key={c}>{c}</option>)}</select></Field>
        <Field label="Who said it, when"><input value={budget.note} onChange={(e) => setBudget({ ...budget, note: e.target.value })} /></Field>
      </div>
      <ActionButton onAction={async () => { await api(`/opportunities/${o.id}`, { method: "PATCH", json: { version: o.version, declared_budget_amount: budget.amount || null, declared_budget_currency: budget.currency, declared_budget_note: budget.note || null } }); reload(); }}>Save budget</ActionButton>
      <div className="form cols" style={{ marginTop: 10 }}>
        <Field label="Scale" hint="Size of the operation as observed or stated — not turnover."><select value={scale.scale_state} onChange={(e) => setScale({ ...scale, scale_state: e.target.value })}>
          {["unknown", "observed", "owner_confirmed", "conflicting"].map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></Field>
        <Field label="What shows it"><input value={scale.scale_note} onChange={(e) => setScale({ ...scale, scale_note: e.target.value })} placeholder="e.g. 2 service bays seen on site, 2026-11-20" /></Field>
        <Field label="Linked evidence"><select value={scale.scale_evidence_id} onChange={(e) => setScale({ ...scale, scale_evidence_id: e.target.value })}>
          <option value="">—</option>{d.evidence.filter((e: any) => e.verification_state !== "rejected").map((e: any) => <option key={e.id} value={e.id}>{label(e.claim_type)}: {(e.value || "").slice(0, 30)}</option>)}</select></Field>
      </div>
      <ActionButton onAction={async () => { await api(`/opportunities/${o.id}`, { method: "PATCH", json: { version: o.version, scale_state: scale.scale_state, scale_note: scale.scale_note || null, scale_evidence_id: scale.scale_evidence_id || null } }); reload(); }}>Save scale</ActionButton>
    </Card>
  );
}

// ------------------------------------------------------------------ qualification with overrides
export function QualificationCard({ d, reload }: P) {
  const o = d.opportunity;
  const q = d.qualification;
  const [edit, setEdit] = useState<string | null>(null);
  const [v, setV] = useState({ awarded: "", reason: "" });
  const save = async (component: string, awarded: number | null, reason: string | null) => {
    await api(`/opportunities/${o.id}/qualification/override`, { method: "POST", json: { version: o.version, component, awarded, reason } });
    setEdit(null); reload();
  };
  return (
    <Card title="Qualification" actions={<ActionButton small onAction={async () => { await api(`/opportunities/${o.id}/qualify`, { method: "POST" }); reload(); }}>Recalculate</ActionButton>}>
      {!q ? <p className="muted">Not scored yet. The score explains research priority; it is never a probability of sale and never overrides contact permission.</p> : (
        <>
          <p><span className="stat">{q.total_points}</span> / {q.max_points} internal prioritization points · {q.rubric_version} · {q.evidence_coverage}</p>
          <div className="table-wrap"><table><tbody>
            {q.components.map((c: any) => (
              <tr key={c.key}>
                <td>{label(c.key)}</td>
                <td className="num">{c.awarded}/{c.max}{(c.computed_awarded !== undefined) && <div className="muted">computed {c.computed_awarded}</div>}</td>
                <td><Badge tone={c.knowledge_state === "unknown" || c.knowledge_state === "conflicting" ? "warn" : "neutral"}>{c.knowledge_state}</Badge>{(c.computed_awarded !== undefined) && <> <Badge tone="accent">manual</Badge></>}</td>
                <td className="muted wrap-any">{c.reason}{c.reviewer && c.computed_awarded === undefined && <div>Review: {c.reviewer}</div>}</td>
                <td>
                  {edit === c.key ? (
                    <div className="form">
                      <Field label={`Points (0–${c.max})`}><input inputMode="numeric" value={v.awarded} onChange={(e) => setV({ ...v, awarded: e.target.value })} /></Field>
                      <Field label="Why (required)"><input value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} /></Field>
                      <div className="row"><ActionButton small tone="primary" onAction={() => save(c.key, Number(v.awarded), v.reason)}>Apply</ActionButton><button className="btn small" onClick={() => setEdit(null)}>Cancel</button></div>
                    </div>
                  ) : (
                    <div className="row">
                      <button className="btn small" onClick={() => { setEdit(c.key); setV({ awarded: String(c.awarded), reason: "" }); }}>Adjust</button>
                      {(c.computed_awarded !== undefined) && <ActionButton small onAction={() => save(c.key, null, null)}>Clear</ActionButton>}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody></table></div>
          {q.override_note && <p className="muted">Manual adjustments: {q.override_note}</p>}
          <p>Suggested next action: <strong>{q.next_action}</strong></p>
        </>
      )}
    </Card>
  );
}
