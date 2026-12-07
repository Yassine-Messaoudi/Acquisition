"use client";
// WhatsApp: write to this business with a filled-in template and the link to the example site you made for them.
// The app never sends anything: "Open in WhatsApp" opens the owner's own WhatsApp with the text ready.
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton, Card, Empty, ErrorBox, Field, Loading, useLoad } from "@/components/ui";
import { fillTemplate, inDays, missingPlaceholders, waDigits, waLink } from "@/lib/outreach";

type P = { d: any; reload: () => void };
const LANGS: [string, string][] = [["en", "English"], ["fr", "French"], ["de", "German"]];
const STEPS: [string, string][] = [["first", "First message"], ["follow_up", "Follow-up"]];

export function OutreachTab({ d, reload }: P) {
  const id = d.opportunity.id;
  const info = useLoad(() => api(`/opportunities/${id}/whatsapp`), [id]);
  if (d.opportunity.erased_at) return <Empty>This prospect was erased.</Empty>;
  if (info.loading && !info.data) return <Loading />;
  if (info.error) return <ErrorBox error={info.error} onRetry={info.reload} />;
  return <div className="stack"><WhatsAppCard d={d} i={info.data} reload={reload} onInfo={(x) => info.setData(x)} /></div>;
}

// ------------------------------------------------------------------ WhatsApp
function WhatsAppCard({ d, i, reload, onInfo }: P & { i: any; onInfo: (x: any) => void }) {
  const tpl = useLoad(() => api("/message-templates"), []);
  const list: any[] = (tpl.data as any[]) || [];
  const blocked = !!d.opportunity.do_not_contact_at || i.do_not_contact;
  const sentBefore = (d.contact_logs || []).some((l: any) => l.channel === "whatsapp" && l.direction === "outbound");
  const lang = i.language;
  const [link, setLink] = useState(i.example_link || "");
  const [tid, setTid] = useState("");
  const [text, setText] = useState("");
  const [number, setNumber] = useState(i.whatsapp ? "+" + i.whatsapp : "");
  const [follow, setFollow] = useState(inDays(3));
  const [manage, setManage] = useState(false);

  const values = useMemo(() => ({ business: d.location.trading_name, city: d.location.locality || "",
    example_link: i.example_link || "", my_name: i.my_name || "" }), [d, i]);
  const pick = (t: any) => { setTid(t?.id || ""); setText(t ? fillTemplate(t.body, values) : ""); };

  // Choose the template for this language and step once the list arrives (or when it changes).
  useEffect(() => {
    if (!list.length || list.some((t) => t.id === tid)) return;
    const step = sentBefore ? "follow_up" : "first";
    pick(list.find((t) => t.language === lang && t.step === step) || list.find((t) => t.language === lang) || list[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tpl.data]);
  useEffect(() => { const t = list.find((x) => x.id === tid); if (t) setText(fillTemplate(t.body, values)); /* saved link or name changed */
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [values]);

  const digits = waDigits(number);
  const missing = missingPlaceholders(text);
  const current = list.find((t) => t.id === tid);

  return (
    <Card title="WhatsApp message" actions={<button className="btn small" onClick={() => setManage(!manage)}>{manage ? "Close templates" : "Edit templates"}</button>}>
      {blocked ? <div className="notice">This business asked not to be contacted. No message can be prepared or recorded.</div> : <>
        <p className="muted small">
          Write to one business at a time, never in bulk. The app does not send anything: <strong>Open in WhatsApp</strong> opens
          your own WhatsApp with the text ready; read it, send it yourself, then press <strong>Record as sent</strong>.
        </p>
        {!i.my_name && <div className="notice">Your name is not set, so <code>{"{my_name}"}</code> stays empty. Add a From name under Setup → Sender identity.</div>}
        {!i.whatsapp && <div className="notice">No mobile number recorded for this business. A landline usually has no WhatsApp: check the number before writing.</div>}
        {tpl.error && <ErrorBox error={tpl.error} onRetry={tpl.reload} />}
        <div className="form wa-link">
          <Field label="Link to the example site you made" hint={i.example_link ? "Saved: used as {example_link} in every message to this business" : "Paste it once it is online (https://…); it fills {example_link}"}>
            <input type="url" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://" /></Field>
          <ActionButton disabled={link.trim() === (i.example_link || "")} onAction={async () => {
            onInfo(await api(`/opportunities/${d.opportunity.id}/example-link`, { method: "PUT", json: { example_link: link.trim() || null } }));
          }}>Save link</ActionButton>
        </div>
        <div className="form wa-form">
          <Field label="Template"><select value={tid} onChange={(e) => pick(list.find((t) => t.id === e.target.value))}>
            {list.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
          <Field label="WhatsApp number" hint={digits ? `wa.me/${digits}` : "International format, e.g. +33 6 12 34 56 78"}>
            <input value={number} onChange={(e) => setNumber(e.target.value)} inputMode="tel" /></Field>
          <Field label="Follow up on" hint="Adds a task on the Overview for that day"><input type="date" value={follow} onChange={(e) => setFollow(e.target.value)} /></Field>
          <Field label="Message" hint={missing.length ? <span className="warn-text">Still to fill: {missing.map((m) => `{${m}}`).join(", ")}</span> : `${text.length} characters`}>
            <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        </div>
        <div className="row">
          <a className={`btn primary ${!digits || !text.trim() ? "disabled" : ""}`} aria-disabled={!digits || !text.trim()}
            href={digits && text.trim() ? waLink(digits, text) : undefined} target="_blank" rel="noopener">Open in WhatsApp</a>
          <ActionButton disabled={!text.trim()} confirmText="Record that you sent this WhatsApp message yourself?" onAction={async () => {
            await api(`/opportunities/${d.opportunity.id}/contact-logs`, { method: "POST", json: {
              channel: "whatsapp", direction: "outbound", outcome: "left_message", follow_up_on: follow || null,
              note: `WhatsApp${current ? ` (${current.name})` : ""} to +${digits || number}:\n${text}`.slice(0, 2000) } });
            reload();
          }}>Record as sent</ActionButton>
        </div>
        {sentBefore && <p className="muted small">A WhatsApp message was already recorded for this business (Calls &amp; visits). If they did not answer, one follow-up is enough; if they say no, record it there.</p>}
      </>}
      {manage && <Templates list={list} reload={tpl.reload} />}
    </Card>
  );
}

function Templates({ list, reload }: { list: any[]; reload: () => void }) {
  const blank = { id: "", name: "", language: "en", step: "first", body: "" };
  const [v, setV] = useState<any>(null);
  const set = (k: string) => (e: any) => setV({ ...v, [k]: e.target.value });
  return (
    <div className="tpl-manage">
      <h3>Templates</h3>
      <p className="muted small">Placeholders: <code>{"{business}"}</code> <code>{"{city}"}</code> <code>{"{example_link}"}</code> <code>{"{my_name}"}</code>. Always offer a simple way to say no.</p>
      {list.length === 0 ? <Empty>No templates.</Empty> : (
        <table>
          <thead><tr><th>Name</th><th>Language</th><th>Step</th><th /></tr></thead>
          <tbody>{list.map((t) => (
            <tr key={t.id}>
              <td>{t.name}</td><td>{LANGS.find((l) => l[0] === t.language)?.[1]}</td><td>{STEPS.find((s) => s[0] === t.step)?.[1]}</td>
              <td className="nowrap right">
                <button className="btn small" onClick={() => setV({ ...t })}>Edit</button>{" "}
                <ActionButton small tone="danger" confirmText={`Remove the template "${t.name}"?`} onAction={async () => {
                  await api(`/message-templates/${t.id}`, { method: "DELETE" }); reload(); }}>Remove</ActionButton>
              </td>
            </tr>))}</tbody>
        </table>
      )}
      {!v && <div className="row"><button className="btn small" onClick={() => setV(blank)}>New template</button></div>}
      {v && <div className="form cols">
        <Field label="Name"><input value={v.name} maxLength={80} onChange={set("name")} /></Field>
        <Field label="Language"><select value={v.language} onChange={set("language")}>{LANGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Step"><select value={v.step} onChange={set("step")}>{STEPS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Message" hint={`${v.body.length} / 1000`}><textarea rows={6} maxLength={1000} value={v.body} onChange={set("body")} /></Field>
        <div className="row">
          <ActionButton tone="primary" onAction={async () => {
            const json = { name: v.name, language: v.language, step: v.step, body: v.body };
            await api(v.id ? `/message-templates/${v.id}` : "/message-templates", { method: v.id ? "PUT" : "POST", json });
            setV(null);
            reload();
          }}>Save template</ActionButton>
          <button className="btn" onClick={() => setV(null)}>Cancel</button>
        </div>
      </div>}
    </div>
  );
}
