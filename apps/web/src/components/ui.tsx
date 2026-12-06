"use client";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api";
import { Skeleton, useIndicator } from "@/motion";

export function useLoad<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const ref = useRef(loader);
  ref.current = loader;
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await ref.current());
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "error", String(e)));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export function PageHeader({ title, sub, actions }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {sub && <p className="muted">{sub}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </header>
  );
}

export function Card({ title, children, actions, className }: { title?: ReactNode; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={`card ${className || ""}`}>
      {(title || actions) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {actions && <div className="row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Loading({ label = "Loading…", rows = 4 }: { label?: string; rows?: number }) {
  return <div aria-label={label}><Skeleton rows={rows} /></div>;
}

export function ErrorBox({ error, onRetry }: { error: ApiError | Error | null | undefined; onRetry?: () => void }) {
  if (!error) return null;
  const details = (error as ApiError).details as any;
  return (
    <div className="error" role="alert">
      <strong>{error.message}</strong>
      {details?.fields && (
        <ul>
          {details.fields.map((f: any, i: number) => (
            <li key={i}>
              {f.field}: {f.message}
            </li>
          ))}
        </ul>
      )}
      {details?.missing && <p>Missing: {details.missing.join(", ")}</p>}
      {onRetry && (
        <button className="btn small" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Badge({ tone = "neutral", children, title }: { tone?: "neutral" | "good" | "warn" | "bad" | "info" | "accent"; children: ReactNode; title?: string }) {
  return (
    <span className={`badge ${tone}`} title={title}>
      {children}
    </span>
  );
}

const STATE_TONES: Record<string, "neutral" | "good" | "warn" | "bad" | "info" | "accent"> = {
  accepted_by_transport: "good", scheduled: "info", claimed: "info", dispatching: "info", needs_review: "warn",
  rejected_retryable: "warn", rejected_permanent: "bad", delivery_unknown: "bad", canceled: "neutral",
  eligible: "good", blocked: "bad", draft: "neutral", sent: "info", accepted: "good", declined: "bad", superseded: "neutral",
  verified: "good", unverified: "warn", rejected: "bad", planned: "warn", ready: "good", active: "info", completed: "good",
  issued: "info", won: "good", lost: "bad", replied: "accent", contacted: "info", human_reply: "accent", interested: "good",
  opt_out: "bad", auto_reply: "neutral", bounce: "bad", needs_matching: "warn", approved: "good", restricted: "warn",
  prohibited: "bad", unknown: "warn", complaint: "bad", paused: "warn", local_demo: "info", live: "good", not_configured: "bad",
  ready_not_enabled: "warn", "Ready to send": "good", "Needs information": "warn", Blocked: "bad", Scheduled: "info",
};

export function StateBadge({ state }: { state: string | null | undefined }) {
  if (!state) return <Badge>—</Badge>;
  return <Badge tone={STATE_TONES[state] || "neutral"}>{state.replaceAll("_", " ")}</Badge>;
}

export function Fixture({ on }: { on?: boolean }) {
  return on ? <Badge tone="neutral" title="Fictional demonstration record">demo</Badge> : null;
}

export function ActionButton({
  onAction, children, tone = "default", disabled, small, confirmText,
}: {
  onAction: () => Promise<unknown>; children: ReactNode; tone?: "default" | "primary" | "danger"; disabled?: boolean;
  small?: boolean; confirmText?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Error | null>(null);
  return (
    <span className="action">
      <button
        className={`btn ${tone} ${small ? "small" : ""}`}
        disabled={disabled || busy}
        aria-busy={busy}
        onClick={async () => {
          if (confirmText && !window.confirm(confirmText)) return;
          setBusy(true);
          setErr(null);
          try {
            await onAction();
          } catch (e) {
            setErr(e as Error);
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? <><span className="spin" aria-hidden="true" />Working…</> : children}
      </button>
      {err && <ErrorBox error={err} />}
    </span>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

export function Money({ amount, currency }: { amount: string | null | undefined; currency?: string | null }) {
  if (amount === null || amount === undefined) return <span className="unknown">Unknown</span>;
  return (
    <span className="num">
      {amount} {currency}
    </span>
  );
}

export function Dt({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="muted">—</span>;
  const d = new Date(value);
  return <time dateTime={value} title={value}>{isNaN(d.getTime()) ? value : d.toLocaleString()}</time>;
}

export function Tabs({ tabs, active, onChange }: { tabs: { key: string; label: string }[]; active: string; onChange: (k: string) => void }) {
  const { box, rect } = useIndicator<HTMLDivElement>("button.active", [active, tabs.length]);
  return (
    <div className="tabs" role="tablist" ref={box}
      onKeyDown={(e) => {
        const i = tabs.findIndex((t) => t.key === active);
        const next = e.key === "ArrowRight" ? tabs[(i + 1) % tabs.length] : e.key === "ArrowLeft" ? tabs[(i - 1 + tabs.length) % tabs.length] : null;
        if (next) { e.preventDefault(); onChange(next.key); requestAnimationFrame(() => box.current?.querySelector<HTMLElement>("button.active")?.focus()); }
      }}>
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={active === t.key} tabIndex={active === t.key ? 0 : -1}
          className={active === t.key ? "active" : ""} onClick={() => onChange(t.key)}>
          {t.label}
        </button>
      ))}
      <span className="tab-ink" aria-hidden="true" style={rect ? { transform: `translateX(${rect.x}px)`, width: rect.w } : undefined} />
    </div>
  );
}

/** Wraps a tab's content so switching tabs fades the new content in without moving the page. */
export function TabPanel({ k, children }: { k: string; children: ReactNode }) {
  return <div key={k} role="tabpanel" className="tab-panel">{children}</div>;
}
