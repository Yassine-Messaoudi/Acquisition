"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { ActionButton, Badge, Card, ErrorBox, Field, StateBadge } from "@/components/ui";

const USE_BASES: [string, string][] = [["client_owned", "Owned by the client"], ["client_licensed", "Licensed by the client"],
  ["supplier_licensed", "Licensed by me (e.g. stock licence)"], ["created_for_client", "Created for the client"]];
const METHODS: [string, string][] = [["written_reply", "Written reply"], ["signed_document", "Signed document"], ["manual_record", "Manual record"]];

export function ContentIntake({ p, reload }: { p: any; reload: () => void }) {
  const c = p.content;
  const [n, setN] = useState({ label: "", kind: "other" });
  return (
    <Card title={<>Content intake {c.ready ? <Badge tone="good">ready</Badge> : !c.tracked ? <Badge tone="warn">no checklist</Badge> : <Badge tone="warn">{c.outstanding.length} outstanding</Badge>}</>}>
      <p className="muted">Work starts once required content is accepted (or you record why you start anyway). Photos and logos need a recorded right to use them.</p>
      {c.override_reason && <div className="notice">Started before content was complete: {c.override_reason}</div>}
      {!c.tracked && <div className="notice">This project has no content checklist yet (it was created before content intake existed). Add the items you need from the client below.</div>}
      {c.tracked && <div className="table-wrap"><table>
        <thead><tr><th>Item</th><th>Status</th><th>Use basis</th><th></th></tr></thead>
        <tbody>{c.items.map((i: any) => <ContentRow key={i.id} i={i} reload={reload} />)}</tbody>
      </table></div>}
      <div className="form cols" style={{ marginTop: 10 }}>
        <Field label="Request more content"><input value={n.label} onChange={(e) => setN({ ...n, label: e.target.value })} placeholder="e.g. Opening hours for holidays" /></Field>
        <Field label="Kind"><select value={n.kind} onChange={(e) => setN({ ...n, kind: e.target.value })}>
          {["business_details", "text", "image", "logo", "access", "other"].map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}</select></Field>
      </div>
      <ActionButton small disabled={!n.label.trim()} onAction={async () => { await api(`/projects/${p.id}/content`, { method: "POST", json: n }); setN({ label: "", kind: "other" }); reload(); }}>Add request</ActionButton>
    </Card>
  );
}

function ContentRow({ i, reload }: { i: any; reload: () => void }) {
  const [basis, setBasis] = useState(i.use_basis || "");
  const [err, setErr] = useState<ApiError | null>(null);
  const needsBasis = i.kind === "image" || i.kind === "logo";
  const set = async (status: string) => {
    setErr(null);
    let note: string | null = null;
    if (status === "not_needed") { note = window.prompt("Why is this content not needed?"); if (!note) return; }
    try {
      await api(`/content/${i.id}`, { method: "PATCH", json: { version: i.version, status, ...(needsBasis ? { use_basis: basis || null } : {}), ...(note ? { note } : {}) } });
      reload();
    } catch (e) { setErr(e as ApiError); }
  };
  return (
    <tr>
      <td>{i.label}{!i.required && <Badge>optional</Badge>}{i.note && <div className="muted">{i.note}</div>}</td>
      <td><StateBadge state={i.status === "not_needed" ? "not needed" : i.status} />{i.received_on && <div className="muted">received {i.received_on}</div>}</td>
      <td>{needsBasis ? <select aria-label={`Use basis for ${i.label}`} style={{ width: "auto" }} value={basis} onChange={(e) => setBasis(e.target.value)}>
        <option value="">— not recorded —</option>{USE_BASES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : <span className="muted">n/a</span>}</td>
      <td className="row">
        {i.status === "requested" && <button className="btn small" onClick={() => set("received")}>Received</button>}
        {i.status !== "accepted" && <button className="btn small primary" onClick={() => set("accepted")}>Accept</button>}
        {i.status !== "not_needed" && i.status !== "accepted" && <button className="btn small" onClick={() => set("not_needed")}>Not needed…</button>}
        {(i.status === "accepted" || i.status === "not_needed") && <button className="btn small" onClick={() => set("requested")}>Reopen</button>}
        {err && <ErrorBox error={err} />}
      </td>
    </tr>
  );
}

export function ChangeRequests({ p, reload }: { p: any; reload: () => void }) {
  const [v, setV] = useState({ title: "", description: "", price: "", est_hours: "" });
  const closed = ["completed", "cancelled"].includes(p.status);
  return (
    <Card title="Change requests">
      <p className="muted">Work outside proposal v{p.proposal.version_no}. The accepted proposal never changes; an accepted priced change gets its own draft invoice.
        Agreed total: <strong>{p.economics.agreed_total} {p.currency}</strong> (contract {p.contract_total} + changes {p.economics.accepted_changes}).</p>
      {p.change_requests.length > 0 && <div className="table-wrap"><table>
        <thead><tr><th>#</th><th>Change</th><th className="num">Price</th><th className="num">Est. h</th><th>Status</th><th></th></tr></thead>
        <tbody>{p.change_requests.map((c: any) => (
          <tr key={c.id}><td>{c.number}</td><td><strong>{c.title}</strong><div className="muted">{c.description}</div>
            {c.decision_evidence && <div className="muted">Evidence: {c.decision_evidence}</div>}</td>
            <td className="num">{c.price} {c.currency}</td><td className="num">{c.est_hours}</td><td><StateBadge state={c.status} /></td>
            <td className="row">{c.status === "proposed" && <>
              <AcceptWithEvidence label="Client accepted…" onAccept={(method, evidence) => api(`/change-requests/${c.id}/accept`, { method: "POST", json: { version: c.version, method, evidence } }).then(reload)} />
              <ActionButton small onAction={async () => { await api(`/change-requests/${c.id}/decline`, { method: "POST", json: { version: c.version } }); reload(); }}>Declined</ActionButton>
              <ActionButton small onAction={async () => { await api(`/change-requests/${c.id}/withdraw`, { method: "POST", json: { version: c.version } }); reload(); }}>Withdraw</ActionButton></>}</td></tr>
        ))}</tbody>
      </table></div>}
      {!closed && <>
        <div className="form cols" style={{ marginTop: 8 }}>
          <Field label="Title"><input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} /></Field>
          <Field label={`Price (${p.currency})`} hint="0 if done without charge"><input inputMode="decimal" value={v.price} onChange={(e) => setV({ ...v, price: e.target.value })} /></Field>
          <Field label="Estimated hours"><input inputMode="decimal" value={v.est_hours} onChange={(e) => setV({ ...v, est_hours: e.target.value })} /></Field>
        </div>
        <Field label="What the client asked for"><textarea rows={2} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></Field>
        <ActionButton small disabled={!v.title.trim() || !v.description.trim() || v.price === ""} onAction={async () => {
          await api(`/projects/${p.id}/change-requests`, { method: "POST", json: { ...v, est_hours: v.est_hours || "0" } });
          setV({ title: "", description: "", price: "", est_hours: "" }); reload();
        }}>Propose change</ActionButton>
      </>}
    </Card>
  );
}

export function AcceptWithEvidence({ label, onAccept }: { label: string; onAccept: (method: string, evidence: string) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [method, setMethod] = useState("written_reply");
  const [evidence, setEvidence] = useState("");
  if (!open) return <button className="btn small primary" onClick={() => setOpen(true)}>{label}</button>;
  return (
    <span className="row">
      <select aria-label="Acceptance method" style={{ width: "auto" }} value={method} onChange={(e) => setMethod(e.target.value)}>{METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      <input aria-label="Acceptance evidence" placeholder="Evidence (date, message, document)" value={evidence} onChange={(e) => setEvidence(e.target.value)} />
      <ActionButton small tone="primary" disabled={!evidence.trim()} onAction={async () => { await onAccept(method, evidence); setOpen(false); }}>Record</ActionButton>
      <button className="btn small" onClick={() => setOpen(false)}>Cancel</button>
    </span>
  );
}

export function Revisions({ p, reload }: { p: any; reload: () => void }) {
  const r = p.revisions;
  const used = r.rounds.filter((x: any) => x.within_allowance).length;
  const open = r.rounds.find((x: any) => x.status === "open");
  const nextNo = r.rounds.length + 1;
  const beyond = r.allowance === null || nextNo > r.allowance;
  const accepted = p.change_requests.filter((c: any) => c.status === "accepted" && !r.rounds.some((x: any) => x.change_request_id === c.id));
  const [summary, setSummary] = useState("");
  const [cover, setCover] = useState("");
  const [reason, setReason] = useState("");
  return (
    <Card title={<>Revision rounds <Badge tone={beyond ? "warn" : "neutral"}>{used} of {r.allowance ?? "?"} agreed used</Badge></>}>
      {r.rounds.length === 0 && <p className="muted">No revision round recorded.{r.allowance === null ? " The proposal does not state how many rounds are included." : ""}</p>}
      <ul className="checklist">{r.rounds.map((x: any) => (
        <li key={x.id} className={x.status === "done" ? "ok" : "todo"}>Round {x.round_no} ({x.requested_on}): {x.summary}
          {!x.within_allowance && <Badge tone="warn">{x.change_request_id ? "covered by a change request" : `absorbed: ${x.overage_reason}`}</Badge>}
          {x.status === "open" && <ActionButton small onAction={async () => { await api(`/revisions/${x.id}/done`, { method: "POST" }); reload(); }}>Mark done</ActionButton>}</li>
      ))}</ul>
      {open ? <p className="muted">Finish round {open.round_no} before opening another.</p> : !["completed", "cancelled"].includes(p.status) && <>
        <Field label={`Round ${nextNo}: requested revisions`}><textarea rows={2} value={summary} onChange={(e) => setSummary(e.target.value)} /></Field>
        {beyond && <div className="notice">Round {nextNo} is beyond the {r.allowance ?? "unknown"} agreed round(s). Link an accepted change request or record why you absorb it.
          <div className="form cols" style={{ marginTop: 6 }}>
            <Field label="Accepted change request"><select value={cover} onChange={(e) => setCover(e.target.value)}><option value="">—</option>
              {accepted.map((c: any) => <option key={c.id} value={c.id}>#{c.number} {c.title}</option>)}</select></Field>
            <Field label="Or: reason to absorb it"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          </div></div>}
        <ActionButton small disabled={!summary.trim()} onAction={async () => {
          await api(`/projects/${p.id}/revisions`, { method: "POST", json: { summary, change_request_id: cover || null, overage_reason: reason || null } });
          setSummary(""); setCover(""); setReason(""); reload();
        }}>Open round {nextNo}</ActionButton>
      </>}
    </Card>
  );
}

export function Milestones({ p, reload }: { p: any; reload: () => void }) {
  const [err, setErr] = useState<{ id: string; e: ApiError } | null>(null);
  const [title, setTitle] = useState("");
  const set = async (t: any, status: string) => {
    setErr(null);
    let reason: string | null = null;
    if (status === "not_applicable") { reason = window.prompt(`Why does “${t.title}” not apply?`); if (!reason) return; }
    try { await api(`/tasks/${t.id}`, { method: "PATCH", json: { status, reason } }); reload(); } catch (e) { setErr({ id: t.id, e: e as ApiError }); }
  };
  return (
    <Card title="Milestones and tasks">
      <p className="muted">Milestones are completed in order. Content, client acceptance, final payment and handover are checked before their milestone can be marked done.</p>
      <table><tbody>{p.tasks.map((t: any) => (
        <tr key={t.id}><td>{t.title}{t.kind !== "milestone" && <Badge>{t.kind.replace("_", " ")}</Badge>}{t.status_reason && <div className="muted">n/a: {t.status_reason}</div>}
          {err && err.id === t.id && <ErrorBox error={err.e} />}</td>
          <td><select aria-label={`Status of ${t.title}`} style={{ width: "auto" }} value={t.status} onChange={(e) => set(t, e.target.value)}>
            {["todo", "doing", "done", "not_applicable"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}</select></td></tr>
      ))}</tbody></table>
      <div className="row" style={{ marginTop: 8 }}>
        <input aria-label="New task" placeholder="Add a task (e.g. call about photos)" value={title} onChange={(e) => setTitle(e.target.value)} />
        <ActionButton small disabled={!title.trim()} onAction={async () => { await api(`/projects/${p.id}/tasks`, { method: "POST", json: { title } }); setTitle(""); reload(); }}>Add</ActionButton>
      </div>
    </Card>
  );
}

export function AcceptanceAndHandover({ p, reload }: { p: any; reload: () => void }) {
  const h = p.handover;
  const ca = p.client_acceptance;
  const [v, setV] = useState({ domain_owner: h.domain_owner || "", hosting_owner: h.hosting_owner || "", backup_location: h.backup_location || "",
    access_confirmed: h.access_confirmed, guide_delivered: h.guide_delivered, care_decision: h.care_decision, notes: h.notes || "" });
  const done = !!h.completed_at;
  return (
    <Card title={<>Acceptance and handover {done ? <Badge tone="good">handed over</Badge> : <Badge tone="warn">{h.missing.length} to do</Badge>}</>}>
      <h3>Client acceptance of the delivered site</h3>
      {ca.accepted_at ? <p><Badge tone="good">accepted</Badge> {ca.method?.replace("_", " ")} — {ca.evidence}</p> :
        !["completed", "cancelled"].includes(p.status) && <AcceptWithEvidence label="Record acceptance…" onAccept={(method, evidence) => api(`/projects/${p.id}/client-acceptance`, { method: "POST", json: { method, evidence } }).then(reload)} />}
      <h3>Handover checklist</h3>
      <fieldset disabled={done} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className="form cols">
          <Field label="Domain registered to"><input value={v.domain_owner} onChange={(e) => setV({ ...v, domain_owner: e.target.value })} placeholder="e.g. Client, at their registrar" /></Field>
          <Field label="Hosting account owner"><input value={v.hosting_owner} onChange={(e) => setV({ ...v, hosting_owner: e.target.value })} /></Field>
          <Field label="Backup kept at"><input value={v.backup_location} onChange={(e) => setV({ ...v, backup_location: e.target.value })} /></Field>
          <Field label="Maintenance"><select value={v.care_decision} onChange={(e) => setV({ ...v, care_decision: e.target.value })}>
            <option value="undecided">Not decided</option><option value="care_plan">Written care plan</option><option value="none">No care plan</option></select></Field>
        </div>
        <label className="row"><input type="checkbox" checked={v.access_confirmed} onChange={(e) => setV({ ...v, access_confirmed: e.target.checked })} /> Client confirmed working access to their accounts</label>
        <label className="row"><input type="checkbox" checked={v.guide_delivered} onChange={(e) => setV({ ...v, guide_delivered: e.target.checked })} /> Short written guide delivered</label>
        <div className="row" style={{ marginTop: 8 }}>
          <ActionButton small onAction={async () => { await api(`/projects/${p.id}/handover`, { method: "PUT", json: { ...v, version: h.version } }); reload(); }}>Save checklist</ActionButton>
          <ActionButton small tone="primary" disabled={h.missing.length > 0} onAction={async () => { await api(`/projects/${p.id}/handover/complete`, { method: "POST" }); reload(); }}>Complete handover</ActionButton>
        </div>
      </fieldset>
      {!done && h.missing.length > 0 && <ul className="checklist">{h.missing.map((m: string) => <li key={m} className="todo">{m}</li>)}</ul>}
      {done && <p className="muted">Completed {new Date(h.completed_at).toLocaleString()}.</p>}
    </Card>
  );
}
