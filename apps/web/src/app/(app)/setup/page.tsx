"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Badge, Card, ErrorBox, Field, Fixture, Loading, PageHeader, StateBadge, useLoad } from "@/components/ui";

export default function Setup() {
  const { data, error, loading, reload } = useLoad(() => api("/setup"));
  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const d = data as any;
  return (
    <>
      <PageHeader title="Setup" sub="Each item gates a specific action. Missing items block only what they are needed for." />
      {d.missing.length > 0 && <div className="notice" style={{ marginBottom: 12 }}><strong>Still needed:</strong><ul>{d.missing.map((m: string) => <li key={m}>{m}</li>)}</ul></div>}
      <div className="grid2">
        <Sender s={d.sender} transport={d.transport} reload={reload} />
        <Readiness pr={d.payment_readiness} reload={reload} />
      </div>
      <PriceBook pb={d.price_book} reload={reload} />
      <Card title="Market rule packs">
        <p className="muted">Rule packs are reviewed summaries, not legal advice. An expired or unreviewed pack blocks first contact in that jurisdiction.</p>
        <div className="table-wrap"><table><thead><tr><th>Jurisdiction</th><th>Version</th><th>Status</th><th>Allowed bases</th><th>Required fields</th><th>Review due</th></tr></thead><tbody>
          {d.rule_packs.map((r: any) => (
            <tr key={r.id}><td>{r.jurisdiction}</td><td>{r.version}</td><td><StateBadge state={r.status} /></td><td>{(r.allowed_bases || []).join(", ")}</td>
              <td>{(r.required_fields || []).join(", ")}</td><td>{r.review_due?.slice(0, 10) || "—"}</td></tr>
          ))}
        </tbody></table></div>
      </Card>
    </>
  );
}

function Sender({ s, transport, reload }: { s: any; transport: any; reload: () => void }) {
  const [v, setV] = useState<any>(s);
  useEffect(() => setV(s), [s]);
  const f = (k: string, label: string, multi = false) => (
    <Field label={label}>{multi ? <textarea rows={2} value={v[k] || ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
      : <input value={v[k] || ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} />}</Field>
  );
  return (
    <Card title={<>Sender identity <Fixture on={s.is_fixture} /></>}>
      <div className="form">
        {f("legal_name", "Legal name")}{f("trading_name", "Trading name")}{f("country", "Country (ISO)")}
        {f("from_name", "From name")}{f("from_email", "From address")}{f("reply_to", "Reply-to")}
        {f("postal_address", "Postal address", true)}{f("privacy_url", "Privacy notice URL")}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => { await api("/setup/sender", { method: "PUT", json: v }); reload(); }}>Save sender</ActionButton>
      </div>
      <h3>Mail transport</h3>
      <p><StateBadge state={transport.paused ? "paused" : transport.mode} /> {transport.label}</p>
      {transport.problems?.length > 0 && <ul className="muted">{transport.problems.map((p: string) => <li key={p}>{p}</li>)}</ul>}
      <p><a href="/mail">Provider settings, readiness checks and limits →</a></p>
      <ActionButton tone={s.global_pause ? "primary" : "danger"} onAction={async () => {
        await api("/setup/mail-pause", { method: "POST", json: { paused: !s.global_pause } }); reload();
      }}>{s.global_pause ? "Resume sending" : "Pause all sending"}</ActionButton>
    </Card>
  );
}

const READY_FIELDS: [string, string][] = [
  ["accepted_activity", "Provider accepts this activity / country (your confirmation)"],
  ["invoice_identity", "Identity shown on invoices"],
  ["receiving_method", "Receiving method"],
  ["payment_instructions", "Payment instructions shown to clients"],
  ["fees_note", "Expected fees"],
  ["withdrawal_path", "Withdrawal path to your bank"],
  ["tax_note", "Tax treatment note"],
];

function Readiness({ pr, reload }: { pr: any; reload: () => void }) {
  const [v, setV] = useState<any>(pr || {});
  useEffect(() => setV(pr || {}), [pr]);
  if (!pr) return <Card title="Payment readiness"><p className="muted">Not initialised.</p></Card>;
  return (
    <Card title="Payment readiness">
      <p className="muted">The app never contacts a payment provider. "Verified" records your own confirmation that you can legally receive and withdraw client payments.</p>
      <div className="form">
        <Field label="Status"><select value={v.status} onChange={(e) => setV({ ...v, status: e.target.value })}>
          {["unverified", "setup_in_progress", "verified", "suspended"].map((x) => <option key={x}>{x}</option>)}</select></Field>
        {READY_FIELDS.map(([k, label]) => <Field key={k} label={label}><textarea rows={2} value={v[k] || ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>)}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <ActionButton tone="primary" onAction={async () => { await api("/setup/payment-readiness", { method: "PUT", json: v }); reload(); }}>Save</ActionButton>
        {pr.confirmed_at && <Badge tone="good">confirmed {pr.confirmed_at.slice(0, 10)}</Badge>}
      </div>
    </Card>
  );
}

const NUM_FIELDS: [string, string][] = [
  ["internal_hourly_cost", "Internal hourly cost"], ["contingency_fraction", "Contingency (0–1)"],
  ["target_margin_fraction", "Target margin (0–1)"], ["payment_fee_fraction", "Payment fee (0–1)"],
  ["payment_fee_base_multiplier", "Fee charged on (× net price, e.g. 1.2 if on gross incl. 20% VAT)"],
  ["price_step", "Rounding step"], ["default_acquisition_hours", "Acquisition hours per sale"], ["deposit_fraction", "Deposit (0–1)"],
];

function PriceBook({ pb, reload }: { pb: any; reload: () => void }) {
  const [v, setV] = useState<any>(pb);
  useEffect(() => setV(pb), [pb]);
  if (!pb) return <Card title="Price book"><p className="muted">No price book.</p></Card>;
  const setItem = (i: number, k: string, val: string) => setV({ ...v, items: v.items.map((it: any, j: number) => (j === i ? { ...it, [k]: val } : it)) });
  return (
    <Card title={`Price book — version ${pb.version_no} (${pb.currency})`}>
      <p className="muted">Saving publishes a new immutable version. Existing quotes keep the version they were calculated with. Starter values are examples, not market prices.</p>
      <div className="form cols">
        {NUM_FIELDS.map(([k, label]) => <Field key={k} label={label}><input inputMode="decimal" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>)}
      </div>
      <Field label="Tax treatment"><input value={v.tax_treatment} onChange={(e) => setV({ ...v, tax_treatment: e.target.value })} /></Field>
      <div className="table-wrap"><table style={{ marginTop: 10 }}><thead><tr><th>Key</th><th>Label</th><th>Kind</th><th className="num">List price</th><th className="num">Est. hours</th><th className="num">Fixed cost</th><th>Why this price</th><th></th></tr></thead><tbody>
        {v.items.map((it: any, i: number) => (
          <tr key={i}><td>{it._new ? <input aria-label="Item key" value={it.item_key} onChange={(e) => setItem(i, "item_key", e.target.value)} /> : it.item_key} {it.is_example && <Badge>example</Badge>}</td>
            <td><input aria-label={`Label of ${it.item_key || "new item"}`} value={it.label} onChange={(e) => setItem(i, "label", e.target.value)} /></td>
            <td><select aria-label={`Kind of ${it.item_key || "new item"}`} value={it.kind} onChange={(e) => setItem(i, "kind", e.target.value)}>{["package", "addon", "hourly", "recurring"].map((k) => <option key={k}>{k}</option>)}</select></td>
            <td><input aria-label={`List price of ${it.item_key || "new item"}`} inputMode="decimal" value={it.list_price} onChange={(e) => setItem(i, "list_price", e.target.value)} /></td>
            <td><input aria-label={`Estimated hours of ${it.item_key || "new item"}`} inputMode="decimal" value={it.est_hours} onChange={(e) => setItem(i, "est_hours", e.target.value)} /></td>
            <td><input aria-label={`Fixed cost of ${it.item_key || "new item"}`} inputMode="decimal" value={it.fixed_cost} onChange={(e) => setItem(i, "fixed_cost", e.target.value)} /></td>
            <td><input aria-label="Price reason" value={it.price_reason || ""} placeholder="e.g. 5 h at cost + margin" onChange={(e) => setItem(i, "price_reason", e.target.value)} /></td>
            <td><button className="btn small" disabled={v.items.length <= 1} onClick={() => setV({ ...v, items: v.items.filter((_: any, j: number) => j !== i) })}>Remove</button></td></tr>
        ))}
      </tbody></table></div>
      <button className="btn small" style={{ marginTop: 6 }} onClick={() => setV({ ...v, items: [...v.items, { _new: true, item_key: "", label: "", kind: "addon", list_price: "", est_hours: "", fixed_cost: "0", price_reason: "", is_example: false }] })}>Add item</button>
      <div style={{ marginTop: 10 }}><ActionButton tone="primary" onAction={async () => { await api("/price-book", { method: "POST", json: { ...v, items: v.items.map(({ _new, ...it }: any) => it) } }); reload(); }}>Publish new version</ActionButton></div>
    </Card>
  );
}
