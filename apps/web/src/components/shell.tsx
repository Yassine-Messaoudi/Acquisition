"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Badge, Loading } from "@/components/ui";
import { TimerBar } from "@/components/timer";
import { Icon } from "@/components/icons";

type Me = { email: string; display_name: string; app_env: string };
type Transport = { mode: string; paused: boolean; ready: boolean; problems: string[]; label: string };

const ShellCtx = createContext<{ refreshMail: () => void }>({ refreshMail: () => {} });
export const useShell = () => useContext(ShellCtx);

const NAV: { group: string; items: [string, string, string][] }[] = [
  { group: "Find", items: [["/", "nav.overview", "overview"], ["/map", "nav.map", "map"], ["/prospects", "nav.prospects", "prospects"],
    ["/imports", "nav.imports", "imports"], ["/sources", "nav.sources", "sources"]] },
  { group: "Reach", items: [["/campaigns", "nav.campaigns", "campaigns"], ["/outbox", "nav.outbox", "outbox"], ["/inbox", "nav.inbox", "inbox"]] },
  { group: "Deliver", items: [["/projects", "nav.projects", "projects"], ["/payments", "nav.payments", "payments"], ["/reports", "nav.reports", "reports"]] },
  { group: "Settings", items: [["/setup", "nav.setup", "setup"], ["/mail", "nav.mail", "mail"], ["/data", "nav.data", "data"],
    ["/diagnostics", "nav.diagnostics", "diagnostics"]] },
];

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
  const { t } = useI18n();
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
          <Link href="/" className="brand"><span className="brand-mark">AW</span><span>Acquisition<br />Workspace</span></Link>
          <div className="nav-groups">
            {NAV.map((g) => (
              <div key={g.group} className="nav-group">
                <div className="nav-title">{g.group}</div>
                {g.items.map(([href, key, icon]) => {
                  const active = href === "/" ? path === "/" : path.startsWith(href);
                  return (
                    <Link key={href} href={href} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
                      <Icon name={icon} /><span>{t(key)}</span>
                    </Link>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="spacer" />
          <div className="me">
            <span className="avatar" aria-hidden="true">{(me.display_name || me.email || "?").slice(0, 1).toUpperCase()}</span>
            <span className="me-text"><strong>{me.display_name}</strong><span>{me.app_env}</span></span>
          </div>
          <button
            className="link"
            onClick={async () => {
              await api("/auth/logout", { method: "POST" });
              window.location.href = "/login";
            }}
          >
            <Icon name="signout" /><span>{t("action.signout")}</span>
          </button>
        </nav>
        <div className="main">
          <div className="topbar">
            <MailMode t={mail} onChange={refreshMail} />
            <TimerBar />
            <span className={`env-pill ${me.app_env}`}>{me.app_env === "production" ? "Production" : "Local (development)"}</span>
          </div>
          {children}
        </div>
      </div>
    </ShellCtx.Provider>
  );
}
