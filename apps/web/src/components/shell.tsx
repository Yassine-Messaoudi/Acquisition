"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Badge, Loading } from "@/components/ui";
import { TimerBar } from "@/components/timer";

type Me = { email: string; display_name: string; app_env: string };
type Transport = { mode: string; paused: boolean; ready: boolean; problems: string[]; label: string };

const ShellCtx = createContext<{ refreshMail: () => void }>({ refreshMail: () => {} });
export const useShell = () => useContext(ShellCtx);

const NAV = [
  ["/", "nav.overview"], ["/prospects", "nav.prospects"], ["/imports", "nav.imports"], ["/sources", "nav.sources"],
  ["/campaigns", "nav.campaigns"], ["/outbox", "nav.outbox"], ["/inbox", "nav.inbox"], ["/projects", "nav.projects"], ["/payments", "nav.payments"],
  ["/reports", "nav.reports"], ["/data", "nav.data"], ["/setup", "nav.setup"], ["/mail", "nav.mail"], ["/diagnostics", "nav.diagnostics"],
] as const;

export function MailMode({ t, onChange }: { t: Transport | null; onChange: () => void }) {
  const { t: tr } = useI18n();
  if (!t) return null;
  const tone = t.paused ? "warn" : t.mode === "local_demo" ? "info" : t.ready ? "good" : "bad";
  const label = t.paused ? "Mail paused" : t.mode === "local_demo" ? "Local demonstration mail" : t.ready ? "Live mail" : "Live mail not configured";
  return (
    <span className="mail-mode">
      <Badge tone={tone} title={t.label + (t.problems.length ? " — " + t.problems.join(" ") : "")}>{label}</Badge>
      <button
        className={`btn small ${t.paused ? "primary" : "danger"}`}
        onClick={async () => {
          await api("/setup/mail-pause", { method: "POST", json: { paused: !t.paused } });
          onChange();
        }}
      >
        {t.paused ? tr("mail.resume") : tr("mail.pause")}
      </button>
    </span>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const { t, lang, setLang } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [mail, setMail] = useState<Transport | null>(null);

  const refreshMail = () => api<{ transport: Transport }>("/setup").then((s) => setMail(s.transport)).catch(() => {});
  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => {});
    refreshMail();
  }, []);

  if (!me) return <main style={{ padding: 24 }}><Loading /></main>;
  return (
    <ShellCtx.Provider value={{ refreshMail }}>
      <div className="shell">
        <nav className="sidebar" aria-label="Main">
          <div className="brand">Acquisition Workspace</div>
          {NAV.map(([href, key]) => (
            <Link key={href} href={href} className={(href === "/" ? path === "/" : path.startsWith(href)) ? "active" : ""}>
              {t(key)}
            </Link>
          ))}
          <div className="spacer" />
          <button className="link" onClick={() => setLang(lang === "en" ? "fr" : "en")}>{lang === "en" ? "Français" : "English"}</button>
          <button
            className="link"
            onClick={async () => {
              await api("/auth/logout", { method: "POST" });
              window.location.href = "/login";
            }}
          >
            {t("action.signout")}
          </button>
        </nav>
        <div className="main">
          <div className="topbar">
            <MailMode t={mail} onChange={refreshMail} />
            <TimerBar />
            <span className="muted">
              {me.display_name} · {me.app_env}
            </span>
          </div>
          {children}
        </div>
      </div>
    </ShellCtx.Provider>
  );
}
