"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, newKey } from "@/lib/api";
import {
  ActionButton, Badge, Card, Dt, Empty, ErrorBox, Field, Fixture, Loading, Money, PageHeader, StateBadge, TabPanel, Tabs, useLoad,
} from "@/components/ui";
import { CommercialProfile, QualificationCard, ReportedFinancials, ScenarioCalculator } from "./research";
import { StartTimer } from "@/components/timer";
import { ContactLogTab } from "./contacts";
import { OutreachTab } from "./outreach";

const TABS = [
  { key: "overview", label: "Overview" }, { key: "evidence", label: "Evidence" }, { key: "website", label: "Website" },
  { key: "commercial", label: "Commercial" }, { key: "outreach", label: "WhatsApp" }, { key: "contact", label: "Calls & visits" }, { key: "messages", label: "Emails" }, { key: "proposals", label: "Proposals" },
  { key: "activity", label: "Activity & time" },
];

export default function ProspectDetail() {
  const { id } = useParams<{ id: string }>();
  const [tab, setTab] = useState("overview");
  const { data, error, loading, reload } = useLoad(() => api(`/opportunities/${id}`), [id]);
  useEffect(() => {
    const h = window.location.hash.slice(1);
    if (TABS.some((t) => t.key === h)) setTab(h);
  }, []);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const d = data as any;
  const change = (k: string) => { setTab(k); history.replaceState(null, "", `#${k}`); };
  return (
    <>
      <PageHeader
        title={<>{d.location.trading_name} <Fixture on={d.opportunity.is_fixture} /></>}
        sub={<>Legal entity: <strong>{d.company.legal_name}</strong>{d.company.registry_id && <> · {d.company.registry_name} {d.company.registry_id}</>}
          {" · "}{[d.location.locality, d.location.country].filter(Boolean).join(", ")} · Source: {d.company.source || "not recorded"}</>}
        actions={<><StateBadge state={d.opportunity.research_state} /><StateBadge state={d.opportunity.sales_stage} />
          {d.project && <Link className="btn small" href={`/projects/${d.project.id}`}>Project ({d.project.status})</Link>}
          {!d.project && !d.opportunity.erased_at && <StartTimer opportunityId={d.opportunity.id} defaultCategory="research" />}
          {!d.project && !d.opportunity.erased_at && <ActionButton small tone="danger" onAction={async () => {
            const reason = window.prompt("Erase this prospect's personal and research details? Record why (e.g. the person asked to be forgotten). Anonymous funnel counts are kept.");
            if (!reason) return;
            const suppress = window.confirm("Also keep a suppression for the contact address(es), so they are never contacted again? (Recommended for a removal request.)");
            await api(`/opportunities/${d.opportunity.id}/erase`, { method: "POST", json: { reason, suppress } });
            reload();
          }}>Erase…</ActionButton>}</>}
      />
      {d.opportunity.do_not_contact_at && !d.opportunity.erased_at && <div className="notice">This business asked not to be contacted. Calls, visits and email are blocked (see Calls &amp; visits).</div>}
      {d.opportunity.erased_at && <div className="notice">Erased on {new Date(d.opportunity.erased_at).toLocaleDateString()}: {d.opportunity.erasure_reason}. Personal and research details were removed; any suppression is kept.</div>}
      <Tabs tabs={TABS} active={tab} onChange={change} />
      <TabPanel k={tab}>
        {tab === "overview" && <OverviewTab d={d} reload={reload} />}
        {tab === "evidence" && <EvidenceTab d={d} reload={reload} />}
        {tab === "website" && <WebsiteTab d={d} reload={reload} />}
        {tab === "commercial" && <CommercialTab d={d} reload={reload} />}
        {tab === "outreach" && <OutreachTab d={d} reload={reload} />}
        {tab === "contact" && <ContactLogTab d={d} reload={reload} />}
        {tab === "messages" && <MessagesTab d={d} reload={reload} />}
        {tab === "proposals" && <ProposalsTab d={d} reload={reload} />}
        {tab === "activity" && <ActivityTab d={d} reload={reload} />}
      </TabPanel>
    </>
  );
}

type P = { d: any; reload: () => void };

// ------------------------------------------------------------------ overview
function OverviewTab({ d, reload }: P) {
  const o = d.opportunity;
  const problems = d.evidence.filter((e: any) => e.verification_state === "verified" && e.claim_type !== "identity_record");
  return (
    <div className="stack">
      <div className="grid2">
        <Card title="Summary">
          <dl className="kv">
            <dt>Observed problem</dt>
            <dd>{o.observed_problem ? <span className="judgment">{o.observed_problem}</span> : <span className="unknown">Not yet recorded</span>}</dd>
            <dt>Supporting evidence</dt>
            <dd>{problems.length === 0 ? <span className="unknown">No verified evidence yet</span> :
              problems.slice(0, 3).map((e: any) => <div key={e.id} className="fact">{e.claim_type.replaceAll("_", " ")}: {e.value} <span className="muted">({e.observed_at?.slice(0, 10)})</span></div>)}</dd>
            <dt>Still unknown</dt>
            <dd>
              {[d.turnover.length === 0 && "turnover", !o.declared_budget_amount && "budget", o.purchase_intent === "unknown" && "purchase intent",
                d.contacts.length === 0 && "a professional contact"].filter(Boolean).join(", ") || "—"}
            </dd>
            <dt>Next action</dt><dd><strong>{o.next_action || "—"}</strong></dd>
            <dt>Contact eligibility</dt>
            <dd>{d.contacts.length === 0 ? <span className="unknown">No contact — a record without an email is still useful research.</span> :
              d.contacts.map((c: any) => <ContactEligibility key={c.id} c={c} />)}</dd>
          </dl>
        </Card>
        <QualificationCard d={d} reload={reload} />
      </div>
      <OpportunityForm d={d} reload={reload} />
      <ContactsCard d={d} reload={reload} />
      {d.other_locations.length > 0 && (
        <Card title="Other establishments of this legal entity">
          <ul>{d.other_locations.map((l: any) => <li key={l.id}>{l.trading_name} — {l.locality}</li>)}</ul>
          <p className="muted">Each establishment is its own record. Entity-level figures are never split between them.</p>
        </Card>
      )}
    </div>
  );
}

function ContactEligibility({ c }: { c: any }) {
  const { data } = useLoad(() => api(`/contacts/${c.id}/eligibility`), [c.id, c.permissions.length, c.suppressed]);
  const e = data as any;
  return (
    <div style={{ marginBottom: 6 }}>
      {c.email || c.name || "contact"}: {e ? <StateBadge state={e.decision} /> : "…"} {c.suppressed && <Badge tone="bad">suppressed</Badge>}
      {e?.explanations?.length > 0 && <ul className="muted">{e.explanations.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}
    </div>
  );
}

function OpportunityForm({ d, reload }: P) {
  const o = d.opportunity;
  const [v, setV] = useState<any>({
    research_state: o.research_state, observed_problem: o.observed_problem || "", playbook: o.playbook || "",
    purchase_intent: o.purchase_intent, purchase_intent_note: o.purchase_intent_note || "", next_action: o.next_action || "",
    fit_assessment: { business_service_fit: "unknown", language_fit: "unknown", realistic_scope: "unknown", ...o.fit_assessment },
    loss_reason: o.loss_reason || "",
  });
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  const fit = (k: string) => (e: any) => setV({ ...v, fit_assessment: { ...v.fit_assessment, [k]: e.target.value } });
  return (
    <Card title="Research and qualification inputs">
      <div className="form cols">
        <Field label="Research state"><select value={v.research_state} onChange={set("research_state")}>
          {["unreviewed", "researching", "sufficient", "needs_update", "archived"].map((s) => <option key={s}>{s}</option>)}</select></Field>
        <Field label="Playbook"><select value={v.playbook} onChange={set("playbook")}>
          {["", "no_independent_website", "difficult_inquiry", "new_service", "requested_redesign", "agency_subcontract"].map((s) => <option key={s} value={s}>{s ? s.replaceAll("_", " ") : "—"}</option>)}</select></Field>
        {["business_service_fit", "language_fit", "realistic_scope"].map((k) => (
          <Field key={k} label={k.replaceAll("_", " ")}><select value={v.fit_assessment[k]} onChange={fit(k)}>
            {["unknown", "yes", "no"].map((s) => <option key={s}>{s}</option>)}</select></Field>
        ))}
        <Field label="Purchase intent" hint="Only an actual statement counts as owner-confirmed."><select value={v.purchase_intent} onChange={set("purchase_intent")}>
          {["unknown", "observed", "owner_confirmed", "conflicting"].map((s) => <option key={s}>{s}</option>)}</select></Field>
      </div>
      <div className="form" style={{ marginTop: 10 }}>
        <Field label="Observed problem (your judgment, linked to evidence)"><textarea value={v.observed_problem} onChange={set("observed_problem")} /></Field>
        <Field label="Intent note (who said what, when)"><input value={v.purchase_intent_note} onChange={set("purchase_intent_note")} /></Field>
        <Field label="Next action"><input value={v.next_action} onChange={set("next_action")} /></Field>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => {
          await api(`/opportunities/${o.id}`, { method: "PATCH", json: { version: o.version, ...v, playbook: v.playbook || null } });
          reload();
        }}>Save</ActionButton>
        <ActionButton tone="danger" onAction={async () => {
          const reason = window.prompt("Loss reason (required)");
          if (!reason) return;
          await api(`/opportunities/${o.id}`, { method: "PATCH", json: { version: o.version, sales_stage: "lost", loss_reason: reason } });
          reload();
        }}>Mark lost…</ActionButton>
      </div>
    </Card>
  );
}

const BASES = ["relevant_b2b_rule", "express_consent", "verified_existing_customer_exception", "requested_response", "documented_introduction"];

function ContactsCard({ d, reload }: P) {
  const [adding, setAdding] = useState(false);
  const [nc, setNc] = useState<any>({ name: "", role: "", email: "", timezone: d.location.timezone || "", jurisdiction: d.company.country, source_note: "", verified: false });
  return (
    <Card title="Contacts and permission basis" actions={<button className="btn small" onClick={() => setAdding(!adding)}>Add contact</button>}>
      {adding && (
        <div className="form cols" style={{ marginBottom: 12 }}>
          {["name", "role", "email", "timezone", "jurisdiction", "source_note"].map((k) => (
            <Field key={k} label={k.replace("_", " ")} hint={k === "email" ? "Only an address you found or were given. Never guess one." : undefined}>
              <input value={nc[k]} onChange={(e) => setNc({ ...nc, [k]: e.target.value })} />
            </Field>
          ))}
          <label className="row"><input type="checkbox" style={{ width: "auto" }} checked={nc.verified} onChange={(e) => setNc({ ...nc, verified: e.target.checked })} /> Verified now</label>
          <ActionButton tone="primary" onAction={async () => {
            await api("/contacts", { method: "POST", json: { ...nc, company_id: d.company.id, location_id: d.location.id, email: nc.email || null, timezone: nc.timezone || null } });
            setAdding(false); reload();
          }}>Save contact</ActionButton>
        </div>
      )}
      {d.contacts.length === 0 ? <p className="muted">No contact recorded.</p> : d.contacts.map((c: any) => <ContactRow key={c.id} c={c} reload={reload} />)}
    </Card>
  );
}

function ContactRow({ c, reload }: { c: any; reload: () => void }) {
  const [open, setOpen] = useState(false);
  const [p, setP] = useState<any>({ basis: "relevant_b2b_rule", professional_role: c.role || "", relevance_explanation: "", source_notice_version: "notice-v1", basis_evidence: "" });
  return (
    <div style={{ borderTop: "1px solid var(--border)", padding: "8px 0" }}>
      <div className="row">
        <strong>{c.name || c.role || "Contact"}</strong> {c.email ? <span>{c.email}</span> : <span className="unknown">no email</span>}
        <Badge>{c.jurisdiction || "?"}</Badge> <span className="muted">{c.timezone || "time zone unknown"}</span>
        {c.verified_at ? <Badge tone="good">verified {c.verified_at.slice(0, 10)}</Badge> : <Badge tone="warn">unverified</Badge>}
        {c.suppressed && <Badge tone="bad">suppressed</Badge>}<Fixture on={c.is_fixture} />
        <span className="muted">source: {c.source_note || c.source || "—"}</span>
        <button className="btn small" onClick={() => setOpen(!open)}>Record permission basis</button>
      </div>
      {c.permissions.length > 0 && (
        <table style={{ marginTop: 6 }}><tbody>
          {c.permissions.map((x: any) => (
            <tr key={x.id}><td>{x.basis.replaceAll("_", " ")}</td><td>{x.purpose.replaceAll("_", " ")}</td><td>{x.jurisdictions.join(", ")}</td>
              <td className="muted">{x.basis_evidence || x.relevance_explanation}</td>
              <td>{x.withdrawn_at ? <Badge tone="bad">withdrawn</Badge> : <ActionButton small tone="danger" onAction={async () => { await api(`/permissions/${x.id}/withdraw`, { method: "POST" }); reload(); }}>Withdraw</ActionButton>}</td></tr>
          ))}
        </tbody></table>
      )}
      {open && (
        <div className="form cols" style={{ marginTop: 8 }}>
          <Field label="Basis"><select value={p.basis} onChange={(e) => setP({ ...p, basis: e.target.value })}>{BASES.map((b) => <option key={b} value={b}>{b.replaceAll("_", " ")}</option>)}</select></Field>
          <Field label="Professional role"><input value={p.professional_role} onChange={(e) => setP({ ...p, professional_role: e.target.value })} /></Field>
          <Field label="Why the offer is relevant to that role"><input value={p.relevance_explanation} onChange={(e) => setP({ ...p, relevance_explanation: e.target.value })} /></Field>
          <Field label="Data-origin notice version"><input value={p.source_notice_version} onChange={(e) => setP({ ...p, source_notice_version: e.target.value })} /></Field>
          <Field label="Basis evidence" hint="Consent/introduction: who, when, how, for what purpose"><input value={p.basis_evidence} onChange={(e) => setP({ ...p, basis_evidence: e.target.value })} /></Field>
          <ActionButton tone="primary" onAction={async () => { await api(`/contacts/${c.id}/permissions`, { method: "POST", json: p }); setOpen(false); reload(); }}>Save and evaluate</ActionButton>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ evidence
function EvidenceTab({ d, reload }: P) {
  const sources = useLoad(() => api<any[]>("/sources"));
  const [v, setV] = useState<any>({ subject_type: "location", claim_type: "no_independent_website", value: "", kind: "operator_observation", source_policy_id: "", source_url: "", excerpt: "" });
  const nConflicts = Object.keys(d.conflicts).length;
  const [mark, setMark] = useState<{ a: string; b: string; note: string } | null>(null);
  const evLabel = (e: any) => `${e.claim_type.replaceAll("_", " ")}: ${(e.value || "").slice(0, 40)}`;
  return (
    <div className="stack">
      {nConflicts > 0 && <div className="notice">{nConflicts} observations contradict another one. Both claims are kept and shown; nothing is averaged or silently chosen. Reject the wrong one once you have checked.</div>}
      <Card title="Evidence">
        {d.evidence.length === 0 ? <Empty>No evidence yet.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Claim</th><th>Value</th><th>Kind</th><th>Source</th><th>Observed</th><th>Reuse</th><th>State</th><th></th></tr></thead>
            <tbody>
              {d.evidence.map((e: any) => (
                <tr key={e.id}>
                  <td>{e.claim_type.replaceAll("_", " ")} {e.conflicts_with.length > 0 && <Badge tone="bad" title={`Contradicts ${e.conflicts_with.length} other observation(s)`}>conflict</Badge>} {e.stale && <Badge tone="warn" title={e.freshness_note}>recheck · {e.age_days} d</Badge>}
                    {e.conflicts_with.length > 0 && <div className="muted">vs {e.conflicts_with.map((id: string) => { const o = d.evidence.find((x: any) => x.id === id); return o ? evLabel(o) : id; }).join("; ")}</div>}</td>
                  <td className={e.kind === "fact" || e.kind === "owner_statement" ? "fact" : "judgment"}>{e.value}{e.source_location && <div className="muted">{e.source_location}</div>}</td>
                  <td>{e.kind.replaceAll("_", " ")}</td>
                  <td>{e.source || "—"} {e.source_status && <StateBadge state={e.source_status} />}{e.source_url && <div><a href={e.source_url} rel="noopener noreferrer nofollow" target="_blank">link</a></div>}</td>
                  <td><Dt value={e.observed_at} /></td>
                  <td><StateBadge state={e.reuse_status} /></td>
                  <td><StateBadge state={e.verification_state} /></td>
                  <td className="row">
                    {e.verification_state !== "verified" && <ActionButton small onAction={async () => { await api(`/evidence/${e.id}/verify`, { method: "POST", json: { state: "verified" } }); reload(); }}>Verify</ActionButton>}
                    {e.verification_state !== "rejected" && <ActionButton small tone="danger" onAction={async () => { await api(`/evidence/${e.id}/verify`, { method: "POST", json: { state: "rejected" } }); reload(); }}>Reject</ActionButton>}
                    {e.verification_state !== "rejected" && <button className="btn small" onClick={() => setMark({ a: e.id, b: "", note: "" })}>Mark conflict…</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </Card>
      {mark && (
        <Card title="Mark a contradiction">
          <p className="muted">Both observations stay. Use this when two claims about the same subject cannot both be true.</p>
          <div className="form cols">
            <Field label="Observation"><input disabled value={evLabel(d.evidence.find((x: any) => x.id === mark.a))} /></Field>
            <Field label="Contradicts"><select value={mark.b} onChange={(e) => setMark({ ...mark, b: e.target.value })}><option value="">Choose…</option>
              {d.evidence.filter((x: any) => x.id !== mark.a && x.verification_state !== "rejected" && x.subject_id === d.evidence.find((y: any) => y.id === mark.a)?.subject_id).map((x: any) => <option key={x.id} value={x.id}>{evLabel(x)}</option>)}</select></Field>
            <Field label="Note"><input value={mark.note} onChange={(e) => setMark({ ...mark, note: e.target.value })} /></Field>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <ActionButton tone="primary" disabled={!mark.b} onAction={async () => { await api(`/evidence/${mark.a}/conflict`, { method: "POST", json: { with_evidence_id: mark.b, note: mark.note || null } }); setMark(null); reload(); }}>Mark conflict</ActionButton>
            <button className="btn" onClick={() => setMark(null)}>Cancel</button>
          </div>
        </Card>
      )}
      <Card title="Add evidence">
        <div className="form cols">
          <Field label="About"><select value={v.subject_type} onChange={(e) => setV({ ...v, subject_type: e.target.value })}><option value="location">This establishment</option><option value="company">The legal entity</option></select></Field>
          <Field label="Claim type"><select value={v.claim_type} onChange={(e) => setV({ ...v, claim_type: e.target.value })}>
            {d.claim_types.map((s: string) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</select></Field>
          <Field label="Kind"><select value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>{["operator_observation", "fact", "owner_statement", "assumption"].map((s) => <option key={s}>{s}</option>)}</select></Field>
          <Field label="Source"><select value={v.source_policy_id} onChange={(e) => setV({ ...v, source_policy_id: e.target.value })}><option value="">My own observation</option>{(sources.data || []).map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Source URL"><input value={v.source_url} onChange={(e) => setV({ ...v, source_url: e.target.value })} /></Field>
        </div>
        <div className="form" style={{ marginTop: 10 }}>
          <Field label="What you observed (dated, specific)"><textarea value={v.value} onChange={(e) => setV({ ...v, value: e.target.value })} /></Field>
          <Field label="Short permitted excerpt (optional)" hint="Store a small fact, not a copy of the site. No Maps reviews or photos."><input value={v.excerpt} onChange={(e) => setV({ ...v, excerpt: e.target.value })} /></Field>
        </div>
        <div style={{ marginTop: 10 }}>
          <ActionButton tone="primary" onAction={async () => {
            await api(`/opportunities/${d.opportunity.id}/evidence`, { method: "POST", json: { ...v, source_policy_id: v.source_policy_id || null, source_url: v.source_url || null } });
            setV({ ...v, value: "", excerpt: "" }); reload();
          }}>Add evidence</ActionButton>
        </div>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ website
function WebsiteTab({ d, reload }: P) {
  const l = d.location;
  const [v, setV] = useState({ website_status: l.website_status, website_url: l.website_url || "" });
  const [check, setCheck] = useState<any>(null);
  return (
    <Card title="Website assessment">
      <p className="muted">Manual observations first. {d.website_checks_enabled
        ? "An optional automated check can look at the saved URL once: the HTTP answer, redirects, HTTPS, the page title, visible contact routes and broken internal links."
        : "Automated website checks are off in this installation, so no request is ever made to prospect sites."} A basic HTTP check never measures mobile usability, accessibility, search ranking, conversion loss or security.</p>
      <div className="form cols">
        <Field label="Status"><select value={v.website_status} onChange={(e) => setV({ ...v, website_status: e.target.value })}>
          {["not_searched", "no_link_in_source", "search_found_none", "social_or_booking_only", "independent_site_found", "owner_confirmed_none", "verified_problem"].map((s) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</select></Field>
        <Field label="URL"><input value={v.website_url} onChange={(e) => setV({ ...v, website_url: e.target.value })} /></Field>
      </div>
      <p className="muted">Last checked: <Dt value={l.website_checked_at} /></p>
      <div className="row">
        <ActionButton tone="primary" onAction={async () => { await api(`/locations/${l.id}`, { method: "PATCH", json: { version: l.version, website_status: v.website_status, website_url: v.website_url || null } }); reload(); }}>Save observation</ActionButton>
        {v.website_url && <ActionButton onAction={async () => setCheck(await api("/tools/url-safety", { method: "POST", json: { url: v.website_url } }))}>Check URL against the fetch policy</ActionButton>}
        {v.website_url && <a className="btn" href={v.website_url} target="_blank" rel="noopener noreferrer nofollow">Open in a new tab</a>}
      </div>
      {check && <div className={check.allowed ? "info-box" : "error"} style={{ marginTop: 10 }}>{check.message}</div>}
      <SiteChecks d={d} reload={reload} saved={!!l.website_url && v.website_url === l.website_url} />
    </Card>
  );
}

function SiteChecks({ d, reload, saved }: P & { saved: boolean }) {
  const checks: any[] = d.website_checks || [];
  const pending = checks.some((c) => c.status === "queued" || c.status === "running");
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [pending, reload]);
  if (!d.website_checks_enabled && checks.length === 0) return null;
  return (
    <>
      <h3>Automated checks</h3>
      {d.website_checks_enabled && <div className="row">
        <ActionButton disabled={!saved || pending} onAction={async () => { await api(`/locations/${d.location.id}/website-check`, { method: "POST" }); reload(); }}>
          Check the saved URL now</ActionButton>
        <span className="muted">{saved ? "GET requests only, at most 7, one check per site per day. Forms are never submitted." : "Save the URL first."}</span>
      </div>}
      {checks.length === 0 ? <p className="muted">No automated check yet.</p> : checks.map((c) => <SiteCheck key={c.id} c={c} />)}
    </>
  );
}

const OUTCOME: Record<string, [string, "good" | "warn" | "bad" | "neutral"]> = {
  ok: ["page answered", "good"], http_error: ["HTTP error", "warn"], too_many_redirects: ["too many redirects", "warn"],
  tls_failed: ["HTTPS failed", "warn"], timeout: ["no answer in time", "neutral"], connection_failed: ["connection failed", "neutral"],
  unresolvable: ["host not found", "neutral"], blocked: ["refused by policy", "bad"], stopped: ["stopped", "neutral"],
};

function SiteCheck({ c }: { c: any }) {
  const r = c.result;
  const [label, tone]: [string, "good" | "warn" | "bad" | "neutral"] = r ? (OUTCOME[r.outcome] || [r.outcome, "neutral"]) : ["", "neutral"];
  return (
    <div className="card inset" style={{ marginTop: 8 }}>
      <div className="row"><StateBadge state={c.status} />{r && <Badge tone={tone}>{label}{r.http_status ? ` · ${r.http_status}` : ""}</Badge>}
        <span className="muted"><Dt value={c.finished_at || c.created_at} /> · {c.host}</span></div>
      {c.error && <div className="error">{c.error}</div>}
      {r && <dl className="compact">
        {r.note && <><dt>Note</dt><dd>{r.note}</dd></>}
        {r.final_url && r.final_url !== r.requested_url && <><dt>Ended at</dt><dd className="break">{r.final_url}</dd></>}
        {r.redirects?.length > 0 && <><dt>Redirects</dt><dd>{r.redirects.map((x: any) => `${x.status} → ${x.to}`).join(" · ")}</dd></>}
        {r.http_status && <><dt>HTTPS</dt><dd>{r.https ? "yes, certificate verified" : "no (plain HTTP)"}{r.upgraded_to_https && ", redirected from HTTP"}</dd></>}
        {r.title !== undefined && <><dt>Title</dt><dd>{r.title || <span className="muted">none</span>}</dd></>}
        {r.contact_routes && <><dt>Contact routes</dt><dd>{r.contact_routes.length === 0 ? <span className="muted">none visible on the page</span>
          : r.contact_routes.map((x: any) => x.kind === "contact_page" ? `contact page ${x.path}` : `${x.kind.replace("_", " ")} ×${x.count}`).join(" · ")}</dd></>}
        {r.checked_paths && <><dt>Internal links</dt><dd>{r.checked_paths.length === 0 ? <span className="muted">none checked</span>
          : r.checked_paths.map((x: any) => `${x.path} ${x.status ?? "–"}`).join(" · ")}
          {r.broken_paths?.length > 0 && <> <Badge tone="warn">{r.broken_paths.length} broken</Badge></>}</dd></>}
        {r.truncated && <><dt>Size</dt><dd>page longer than the 512 KB read limit; the rest was not read</dd></>}
      </dl>}
      {r && <p className="muted small">{r.limitations}</p>}
    </div>
  );
}

// ------------------------------------------------------------------ commercial
function CommercialTab({ d, reload }: P) {
  const o = d.opportunity;
  const pb = useLoad(() => api("/price-book"));
  const [sel, setSel] = useState<Record<string, string>>({});
  const [extra, setExtra] = useState({ acquisition_hours: "", discount_amount: "", discount_reason: "", below_floor_override: "", period_fixed_costs: "" });
  const book = pb.data as any;
  return (
    <div className="stack">
      <div className="grid2">
        <ReportedFinancials d={d} reload={reload} />
        <CommercialProfile d={d} reload={reload} />
      </div>
      <ScenarioCalculator d={d} reload={reload} />
      <Card title="Quote (scope and economics)">
        {pb.loading ? <Loading /> : pb.error ? <ErrorBox error={pb.error} /> : (
          <>
            <p className="muted">Price book v{book.version_no} ({book.currency}) · internal cost {book.internal_hourly_cost}/h · contingency {Number(book.contingency_fraction) * 100}% · target margin {Number(book.target_margin_fraction) * 100}% · payment fee {Number(book.payment_fee_fraction) * 100}%{book.payment_fee_base_multiplier !== "1" && Number(book.payment_fee_base_multiplier) !== 1 && <> on {book.payment_fee_base_multiplier}× the price</>} · step {book.price_step}. Example prices are editable in Setup and are not market averages.</p>
            <table><thead><tr><th>Item</th><th className="num">List price</th><th className="num">Est. hours</th><th className="num">Quantity</th></tr></thead><tbody>
              {book.items.map((i: any) => (
                <tr key={i.item_key}><td>{i.label} {i.is_example && <Badge>example</Badge>}{i.price_reason && <div className="muted">{i.price_reason}</div>}</td><td className="num">{i.list_price}</td><td className="num">{i.est_hours}</td>
                  <td className="num"><input aria-label={`Quantity of ${i.label}`} style={{ width: 70 }} inputMode="decimal" value={sel[i.item_key] || ""} placeholder="0" onChange={(e) => setSel({ ...sel, [i.item_key]: e.target.value })} /></td></tr>
              ))}
            </tbody></table>
            <div className="form cols" style={{ marginTop: 10 }}>
              <Field label="Allocated acquisition hours" hint={`Default ${book.default_acquisition_hours}`}><input value={extra.acquisition_hours} onChange={(e) => setExtra({ ...extra, acquisition_hours: e.target.value })} /></Field>
              <Field label="Discount"><input value={extra.discount_amount} onChange={(e) => setExtra({ ...extra, discount_amount: e.target.value })} /></Field>
              <Field label="Discount reason"><input value={extra.discount_reason} onChange={(e) => setExtra({ ...extra, discount_reason: e.target.value })} /></Field>
              <Field label="Below-floor decision" hint="Only if you knowingly accept an unprofitable price"><input value={extra.below_floor_override} onChange={(e) => setExtra({ ...extra, below_floor_override: e.target.value })} /></Field>
              <Field label="Fixed costs for break-even (optional)" hint="e.g. monthly overhead; shows how many such jobs cover it"><input inputMode="decimal" value={extra.period_fixed_costs} onChange={(e) => setExtra({ ...extra, period_fixed_costs: e.target.value })} /></Field>
            </div>
            <div style={{ marginTop: 10 }}>
              <ActionButton tone="primary" onAction={async () => {
                const items = Object.entries(sel).filter(([, q]) => q && Number(q) > 0).map(([item_key, quantity]) => ({ item_key, quantity }));
                await api(`/opportunities/${o.id}/quotes`, { method: "POST", json: { items, acquisition_hours: extra.acquisition_hours || null, discount_amount: extra.discount_amount || null, discount_reason: extra.discount_reason || null, below_floor_override: extra.below_floor_override || null, period_fixed_costs: extra.period_fixed_costs || null } });
                reload();
              }}>Calculate and save quote</ActionButton>
            </div>
          </>
        )}
        {d.quotes.map((q: any) => <QuoteView key={q.id} q={q} />)}
      </Card>
    </div>
  );
}

function QuoteView({ q }: { q: any }) {
  const b = q.breakdown;
  return (
    <div className="card" style={{ marginTop: 12, background: q.status === "superseded" ? "#fafafa" : undefined }}>
      <div className="row"><strong>Quote v{q.version_no}</strong> <StateBadge state={q.status} /> <span className="muted">price book v{q.price_book_version_no} · {q.calc_version}</span></div>
      <div className="grid2" style={{ marginTop: 8 }}>
        <table><tbody>
          {q.items.map((i: any) => <tr key={i.item_key}><td>{i.label} × {i.quantity}</td><td className="num">{i.line_total}</td></tr>)}
          <tr><th>Scope (price book)</th><td className="num">{q.scope_price}</td></tr>
          <tr><th>Viable floor</th><td className="num">{q.price_floor}</td></tr>
          {q.discount_amount !== "0.00" && <tr><th>Discount ({q.discount_reason})</th><td className="num">−{q.discount_amount}</td></tr>}
          <tr><th>Quoted price</th><td className="num"><strong>{q.final_price} {q.currency}</strong></td></tr>
        </tbody></table>
        <dl className="kv">
          <dt>Labor</dt><dd>{b.labor_hours} h → {b.labor_cost}</dd>
          <dt>Acquisition</dt><dd>{q.inputs.acquisition_hours} h → {b.acquisition_cost}</dd>
          <dt>Fixed costs</dt><dd>{b.fixed_costs}</dd>
          <dt>With contingency</dt><dd>{b.cost_with_contingency}</dd>
          <dt>Unrounded floor</dt><dd>{Number(b.raw_price_floor).toFixed(4)}</dd>
          {b.fee_at_final && <><dt>Payment fee at price</dt><dd>{b.fee_at_final}</dd></>}
          {b.contribution_at_final && <><dt>Contribution</dt><dd>{b.contribution_at_final}</dd></>}
          <dt>Margin at price</dt><dd>{(Number(q.margin_fraction_at_final) * 100).toFixed(1)}%</dd>
          {b.break_even_jobs != null && <><dt>Break-even</dt><dd>{b.break_even_jobs} such jobs cover {q.inputs.period_fixed_costs}</dd></>}
          <dt>Recommendation</dt><dd><StateBadge state={q.recommendation} /></dd>
        </dl>
      </div>
      {q.warnings.map((w: string, i: number) => <div key={i} className="notice" style={{ marginTop: 6 }}>{w}</div>)}
      <p className="muted">Excluding any applicable tax. Revenue estimates never change this price.</p>
    </div>
  );
}

// ------------------------------------------------------------------ messages
function MessagesTab({ d, reload }: P) {
  const contacts = d.contacts.filter((c: any) => c.email);
  const [nd, setNd] = useState({ contact_id: contacts[0]?.id || "", template_key: "no_independent_website", language: "en" });
  const initialTemplates = d.templates.filter((t: any) => t.step === "initial");
  // While the worker is about to submit (due now or claimed), refresh so the outcome appears without a reload.
  const inFlight = d.drafts.some((dr: any) => dr.intent && (["claimed", "dispatching"].includes(dr.intent.state)
    || (dr.intent.state === "scheduled" && new Date(dr.intent.scheduled_for).getTime() < Date.now() + 60_000)));
  useEffect(() => {
    if (!inFlight) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [inFlight, reload]);
  return (
    <div className="stack">
      <Card title="New message">
        {contacts.length === 0 ? <p className="muted">No contact with an email address. Research can continue without one.</p> : (
          <div className="form cols">
            <Field label="Recipient"><select value={nd.contact_id} onChange={(e) => setNd({ ...nd, contact_id: e.target.value })}>{contacts.map((c: any) => <option key={c.id} value={c.id}>{c.email}</option>)}</select></Field>
            <Field label="Playbook template"><select value={nd.template_key} onChange={(e) => setNd({ ...nd, template_key: e.target.value })}>{initialTemplates.map((t: any) => <option key={t.key} value={t.key}>{t.label}</option>)}</select></Field>
            <ActionButton tone="primary" onAction={async () => { await api(`/opportunities/${d.opportunity.id}/drafts`, { method: "POST", json: { ...nd, fields: {} } }); reload(); }}>Create draft</ActionButton>
          </div>
        )}
      </Card>
      {d.drafts.map((dr: any) => <Composer key={dr.id} dr={dr} d={d} reload={reload} />)}
      {d.threads.map((t: any) => <ThreadCard key={t.id} t={t} d={d} reload={reload} />)}
    </div>
  );
}

function Composer({ dr, d, reload }: { dr: any; d: any; reload: () => void }) {
  const [fields, setFields] = useState<Record<string, string>>(dr.fields || {});
  const [delay, setDelay] = useState(String(dr.follow_up_delay_days ?? ""));
  const preview = useLoad(() => api(`/drafts/${dr.id}/preview`), [dr.id, dr.version, dr.intent?.state]);
  const [key] = useState(newKey());
  const p = preview.data as any;
  const tpl = d.templates.find((t: any) => t.key === dr.template_key);
  const evidence = d.evidence.filter((e: any) => e.verification_state === "verified");
  const locked = dr.intent && ["dispatching", "accepted_by_transport", "delivery_unknown", "rejected_permanent"].includes(dr.intent.state);
  const editable = ["observation", "observation_evidence_id", "hypothesis", "offer_scope", "next_step", "greeting_name", "body"].filter((f) =>
    tpl?.step === "reply" ? f === "body" : tpl?.step === "follow_up" ? ["next_step", "greeting_name"].includes(f) : f !== "body");
  return (
    <Card title={<>{tpl?.label || dr.template_key} · {dr.language.toUpperCase()} {p && <StateBadge state={p.status} />}</>}
      actions={dr.intent && <span className="row"><StateBadge state={dr.intent.state} /> {dr.intent.state_reason && <span className="muted">{dr.intent.state_reason}</span>}</span>}>
      <div className="grid2">
        <div className="form">
          {editable.map((f) => f === "observation_evidence_id" ? (
            <Field key={f} label="Supporting evidence (verified)"><select disabled={locked} value={fields[f] || ""} onChange={(e) => setFields({ ...fields, [f]: e.target.value })}>
              <option value="">Choose…</option>{evidence.map((e: any) => <option key={e.id} value={e.id}>{e.claim_type}: {e.value?.slice(0, 60)}</option>)}</select></Field>
          ) : (
            <Field key={f} label={f.replaceAll("_", " ")} hint={d.template_fields[f]}>
              {f === "observation" || f === "body" ? <textarea disabled={locked} value={fields[f] || ""} onChange={(e) => setFields({ ...fields, [f]: e.target.value })} /> :
                <input disabled={locked} value={fields[f] || ""} onChange={(e) => setFields({ ...fields, [f]: e.target.value })} />}
            </Field>
          ))}
          {dr.step === "follow_up" && <Field label="Delay (days after now)"><input disabled={locked} value={delay} onChange={(e) => setDelay(e.target.value)} /></Field>}
          {!locked && <ActionButton onAction={async () => { await api(`/drafts/${dr.id}`, { method: "PATCH", json: { version: dr.version, fields, follow_up_delay_days: delay ? Number(delay) : null } }); reload(); }}>Save draft</ActionButton>}
        </div>
        <div>
          {preview.loading && !p ? <Loading /> : preview.error ? <ErrorBox error={preview.error} /> : (
            <>
              <dl className="kv">
                <dt>To</dt><dd>{p.recipient} <span className="muted">({p.recipient_timezone || "time zone unknown"})</span></dd>
                <dt>Eligibility</dt><dd><StateBadge state={p.eligibility.decision} /> {p.eligibility.rule_pack && <span className="muted">{p.eligibility.rule_pack}, basis: {p.eligibility.basis || "none"}</span>}</dd>
                <dt>Transport</dt><dd>{p.transport.label}</dd>
              </dl>
              {p.eligibility.explanations.length > 0 && <ul className="notice" style={{ paddingLeft: 24 }}>{p.eligibility.explanations.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}
              {p.transport.problems.length > 0 && <ul className="notice" style={{ paddingLeft: 24 }}>{p.transport.problems.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}
              {p.missing_fields.length > 0 && <div className="notice">Needs: {p.missing_fields.join(", ")}. Missing facts are never invented.</div>}
              {locked && <p className="muted">The exact version that was sent is frozen in the conversation below.</p>}
              {p.rendered && !locked && <><h3>{p.rendered.subject}</h3><pre className="message">{p.rendered.text}</pre></>}
              <div className="row" style={{ marginTop: 10 }}>
                {!locked && <ActionButton tone="primary" disabled={p.status !== "Ready to send"} onAction={async () => {
                  await api(`/drafts/${dr.id}/send`, { method: "POST", json: {}, idempotencyKey: `${key}-${dr.version}` });
                  reload();
                }}>Send</ActionButton>}
                {dr.intent && ["scheduled", "needs_review", "rejected_retryable", "claimed"].includes(dr.intent.state) && (
                  <ActionButton tone="danger" onAction={async () => { await api(`/outbox/${dr.intent.id}/cancel`, { method: "POST", json: { reason: "canceled by operator" } }); reload(); }}>Cancel unsent message</ActionButton>
                )}
              </div>
              {p.status !== "Ready to send" && !locked && <p className="muted">Send is available when the status is “Ready to send”.</p>}
              {dr.intent?.state === "accepted_by_transport" && <p className="muted">Accepted by the mail server. This is not proof of inbox delivery or reading.</p>}
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

function ThreadCard({ t, d, reload }: { t: any; d: any; reload: () => void }) {
  const [reply, setReply] = useState("");
  return (
    <Card title={<>Conversation: {t.subject}</>} actions={<>{t.automation_paused && <Badge tone="warn">automation paused</Badge>}<StateBadge state={t.status} /></>}>
      <div className="timeline">
        {t.items.map((m: any, i: number) => (
          <div key={i} className={m.direction}>
            <div className="row"><strong>{m.direction === "in" ? `From ${m.from}` : "Sent"}</strong> <StateBadge state={m.state || m.classification} /> <span className="muted"><Dt value={m.at} /></span>
              {m.direction === "out" && m.state === "scheduled" && <span className="muted">scheduled for <Dt value={m.scheduled_for} /></span>}</div>
            {m.state_reason && <div className="muted">{m.state_reason}</div>}
            <details><summary>{m.subject}</summary><pre className="message">{m.body}</pre></details>
          </div>
        ))}
      </div>
      <div className="row" style={{ marginTop: 8 }}>
        <ActionButton small onAction={async () => {
          await api(`/opportunities/${d.opportunity.id}/drafts`, { method: "POST", json: { contact_id: t.contact_id, template_key: "follow_up", language: "en", thread_id: t.id, follow_up_delay_days: 5, fields: {} } });
          reload();
        }}>Draft one follow-up</ActionButton>
        <ActionButton small onAction={async () => {
          await api(`/opportunities/${d.opportunity.id}/drafts`, { method: "POST", json: { contact_id: t.contact_id, template_key: "manual_reply", language: "en", thread_id: t.id, fields: {} } });
          reload();
        }}>Draft a reply</ActionButton>
        {t.automation_paused && <ActionButton small onAction={async () => { await api(`/inbox/threads/${t.id}`, { method: "PATCH", json: { automation_paused: false } }); reload(); }}>Resume automation</ActionButton>}
      </div>
      <details style={{ marginTop: 10 }}>
        <summary className="muted">Development: simulate an inbound reply on this conversation</summary>
        <div className="form" style={{ marginTop: 6 }}>
          <textarea aria-label="Synthetic reply text" value={reply} placeholder="Reply text (fictional)" onChange={(e) => setReply(e.target.value)} />
          <ActionButton onAction={async () => {
            const c = d.contacts.find((x: any) => x.id === t.contact_id);
            await api("/dev/inbound", { method: "POST", json: { from_email: c.email, subject: `Re: ${t.subject}`, body: reply, thread_id: t.id } });
            setReply(""); reload();
          }}>Ingest synthetic reply</ActionButton>
        </div>
      </details>
    </Card>
  );
}

// ------------------------------------------------------------------ proposals
function ProposalsTab({ d, reload }: P) {
  const latest = d.quotes.find((q: any) => q.status !== "superseded");
  return (
    <div className="stack">
      <Card title="Prepare a proposal">
        {!latest ? <p className="muted">Calculate a quote first (Commercial tab).</p> : (
          <div className="row">
            <span>From quote v{latest.version_no}: <Money amount={latest.final_price} currency={latest.currency} /></span>
            <ActionButton tone="primary" onAction={async () => { await api(`/opportunities/${d.opportunity.id}/proposals`, { method: "POST", json: { quote_id: latest.id, language: "en" } }); reload(); }}>Create proposal version</ActionButton>
          </div>
        )}
      </Card>
      {d.proposals.map((p: any) => <ProposalRow key={p.id} p={p} d={d} reload={reload} />)}
    </div>
  );
}

function ProposalRow({ p, d, reload }: { p: any; d: any; reload: () => void }) {
  const [acc, setAcc] = useState({ method: "written_reply", evidence: "", inbound_message_id: "" });
  const inbound = d.threads.flatMap((t: any) => t.items.filter((m: any) => m.direction === "in"));
  return (
    <Card title={<>Proposal v{p.version_no} <StateBadge state={p.status} /></>} actions={<Link className="btn small" href={`/proposals/${p.id}`} target="_blank">Print view</Link>}>
      <dl className="kv">
        <dt>Total</dt><dd><Money amount={p.total} currency={p.currency} /> (deposit <Money amount={p.deposit_amount} currency={p.currency} />)</dd>
        <dt>Valid until</dt><dd>{p.expires_on}</dd>
        <dt>Content hash</dt><dd className="muted">{p.content_hash.slice(0, 16)}…</dd>
        {p.acceptance_evidence && <><dt>Decision evidence</dt><dd>{p.acceptance_method} — {p.acceptance_evidence}</dd></>}
      </dl>
      {p.status === "draft" && <ActionButton onAction={async () => { await api(`/proposals/${p.id}/mark_sent`, { method: "POST", json: {} }); reload(); }}>Mark as sent to the client</ActionButton>}
      {p.status === "sent" && (
        <div className="form cols" style={{ marginTop: 8 }}>
          <Field label="How was it accepted?"><select value={acc.method} onChange={(e) => setAcc({ ...acc, method: e.target.value })}>
            <option value="written_reply">Written reply</option><option value="signed_document">Signed document</option><option value="manual_record">Manual record</option></select></Field>
          <Field label="Evidence"><input value={acc.evidence} onChange={(e) => setAcc({ ...acc, evidence: e.target.value })} placeholder="e.g. email of 4 Dec accepting v1" /></Field>
          <Field label="Linked inbound message"><select value={acc.inbound_message_id} onChange={(e) => setAcc({ ...acc, inbound_message_id: e.target.value })}>
            <option value="">—</option>{inbound.map((m: any) => <option key={m.id} value={m.id}>{m.subject} ({m.at.slice(0, 10)})</option>)}</select></Field>
          <div className="row">
            <ActionButton tone="primary" onAction={async () => { await api(`/proposals/${p.id}/accept`, { method: "POST", json: { ...acc, inbound_message_id: acc.inbound_message_id || null } }); reload(); }}>Record acceptance</ActionButton>
            <ActionButton tone="danger" onAction={async () => { await api(`/proposals/${p.id}/decline`, { method: "POST", json: { evidence: acc.evidence || null } }); reload(); }}>Record decline</ActionButton>
          </div>
        </div>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------ activity & time
function ActivityTab({ d, reload }: P) {
  const act = useLoad(() => api<any[]>(`/opportunities/${d.opportunity.id}/activity`), [d.opportunity.version]);
  const [t, setT] = useState({ category: "research", minutes: "", note: "" });
  return (
    <div className="grid2">
      <Card title="Acquisition time (actual)">
        <div className="form cols">
          <Field label="Category"><select value={t.category} onChange={(e) => setT({ ...t, category: e.target.value })}>{["research", "sales", "meetings", "administration"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Minutes"><input inputMode="numeric" value={t.minutes} onChange={(e) => setT({ ...t, minutes: e.target.value })} /></Field>
          <Field label="Note"><input value={t.note} onChange={(e) => setT({ ...t, note: e.target.value })} /></Field>
        </div>
        <ActionButton onAction={async () => { await api("/time-entries", { method: "POST", json: { opportunity_id: d.opportunity.id, category: t.category, minutes: Number(t.minutes), note: t.note || null } }); setT({ ...t, minutes: "", note: "" }); reload(); }}>Log time</ActionButton>
        <table style={{ marginTop: 10 }}><tbody>{d.time_entries.map((x: any) => <tr key={x.id}><td>{x.worked_on}</td><td>{x.category}</td><td className="num">{x.minutes} min</td><td className="muted">{x.note}</td></tr>)}</tbody></table>
      </Card>
      <Card title="Activity log">
        {act.loading ? <Loading /> : act.error ? <ErrorBox error={act.error} /> : (act.data || []).length === 0 ? <p className="muted">No recorded changes.</p> : (
          <table><tbody>{(act.data || []).map((e: any, i: number) => <tr key={i}><td className="muted"><Dt value={e.at} /></td><td>{e.action}</td><td className="muted">{e.reason || ""}</td></tr>)}</tbody></table>
        )}
      </Card>
    </div>
  );
}
