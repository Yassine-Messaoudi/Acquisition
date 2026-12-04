"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ui";

type Timer = { id: string; category: string; note: string | null; running: boolean; elapsed_seconds: number; project_id: string | null; opportunity_id: string | null };
const EVENT = "caw-timer";
export const CATEGORIES = ["research", "sales", "meetings", "implementation", "revisions", "deployment", "administration", "support"];

function fmt(s: number) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

/** The open timer, shown in the top bar on every page. The server keeps the time; reloading never loses it. */
export function TimerBar() {
  const [t, setT] = useState<Timer | null>(null);
  const [base, setBase] = useState(0);
  const [now, setNow] = useState(Date.now());
  const load = () => api<{ timer: Timer | null }>("/timer").then((r) => { setT(r.timer); setBase(Date.now()); }).catch(() => {});
  useEffect(() => {
    load();
    const tick = setInterval(() => setNow(Date.now()), 1000);
    const poll = setInterval(load, 30_000);
    window.addEventListener(EVENT, load);
    return () => { clearInterval(tick); clearInterval(poll); window.removeEventListener(EVENT, load); };
  }, []);
  if (!t) return null;
  const elapsed = t.elapsed_seconds + (t.running ? Math.max(0, Math.floor((now - base) / 1000)) : 0);
  const act = (a: string) => async () => { await api(`/timer/${a}`, { method: "POST", json: {} }); load(); window.dispatchEvent(new Event("caw-time-logged")); };
  const href = t.project_id ? `/projects/${t.project_id}` : `/prospects/${t.opportunity_id}`;
  return (
    <span className="timer-bar" role="timer" aria-label="Open timer">
      <span className={`dot ${t.running ? "on" : ""}`} aria-hidden />
      <Link href={href}>{t.category}</Link>
      <strong className="num">{fmt(elapsed)}</strong>
      {t.running ? <ActionButton small onAction={act("pause")}>Pause</ActionButton> : <ActionButton small onAction={act("resume")}>Resume</ActionButton>}
      <ActionButton small tone="primary" onAction={act("stop")}>Stop and log</ActionButton>
      <ActionButton small tone="danger" confirmText="Discard this timer without logging time?" onAction={act("discard")}>Discard</ActionButton>
    </span>
  );
}

export function StartTimer({ projectId, opportunityId, defaultCategory = "implementation" }: { projectId?: string; opportunityId?: string; defaultCategory?: string }) {
  const [cat, setCat] = useState(defaultCategory);
  return (
    <span className="row">
      <select aria-label="Timer category" style={{ width: "auto" }} value={cat} onChange={(e) => setCat(e.target.value)}>
        {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
      </select>
      <ActionButton small onAction={async () => {
        await api("/timer/start", { method: "POST", json: { project_id: projectId || null, opportunity_id: opportunityId || null, category: cat } });
        window.dispatchEvent(new Event(EVENT));
      }}>Start timer</ActionButton>
    </span>
  );
}
