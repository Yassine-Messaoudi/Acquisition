"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Badge } from "@/components/ui";
import { TimerBar } from "@/components/timer";
import { BrandMark, Icon } from "@/components/icons";
import { Skeleton, useIndicator } from "@/motion";

type Me = { email: string; display_name: string; app_env: string };
type Transport = { mode: string; paused: boolean; ready: boolean; problems: string[]; label: string };

const ShellCtx = createContext<{ refreshMail: () => void }>({ refreshMail: () => {} });
export const useShell = () => useContext(ShellCtx);

type NavItem = { href: string; key: string; icon: string };
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Find", items: [{ href: "/", key: "nav.overview", icon: "overview" }, { href: "/map", key: "nav.map", icon: "map" },
    { href: "/prospects", key: "nav.prospects", icon: "prospects" }, { href: "/imports", key: "nav.imports", icon: "imports" },
    { href: "/sources", key: "nav.sources", icon: "sources" }] },
  { group: "Reach", items: [{ href: "/campaigns", key: "nav.campaigns", icon: "campaigns" }, { href: "/outbox", key: "nav.outbox", icon: "outbox" },
    { href: "/inbox", key: "nav.inbox", icon: "inbox" }] },
  { group: "Deliver", items: [{ href: "/projects", key: "nav.projects", icon: "projects" }, { href: "/payments", key: "nav.payments", icon: "payments" },
    { href: "/reports", key: "nav.reports", icon: "reports" }] },
  { group: "Settings", items: [{ href: "/setup", key: "nav.setup", icon: "setup" }, { href: "/mail", key: "nav.mail", icon: "mail" },
    { href: "/data", key: "nav.data", icon: "data" }, { href: "/diagnostics", key: "nav.diagnostics", icon: "diagnostics" }] },
];
const isActive = (href: string, path: string) => (href === "/" ? path === "/" : path === href || path.startsWith(href + "/"));
// Pages reached from a list keep their section in the breadcrumb.
const SECTION_OF: Record<string, string> = { "/proposals": "/prospects" };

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

function useTheme() {
  const [theme, setThemeState] = useState<"light" | "dark">("light");
  useEffect(() => { setThemeState(document.documentElement.dataset.theme === "dark" ? "dark" : "light"); }, []);
  const setTheme = useCallback((next: "light" | "dark") => {
    const root = document.documentElement;
    root.classList.add("theme-switching");
    root.dataset.theme = next;
    try { localStorage.setItem("caw_theme", next); } catch { /* private mode */ }
    setThemeState(next);
    window.setTimeout(() => root.classList.remove("theme-switching"), 340);
  }, []);
  return { theme, setTheme, toggle: () => setTheme(theme === "dark" ? "light" : "dark") };
}

type Command = { id: string; label: string; group: string; icon: string; hint?: string; run: () => void };

function CommandPalette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Command[] }) {
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const back = useRef<Element | null>(null);
  useEffect(() => {
    if (!open) return;
    back.current = document.activeElement;
    setQ(""); setIdx(0);
    input.current?.focus();
    return () => { (back.current as HTMLElement | null)?.focus?.(); };
  }, [open]);
  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s ? commands.filter((c) => (c.label + " " + c.group).toLowerCase().includes(s)) : commands;
  }, [q, commands]);
  useEffect(() => { setIdx(0); }, [q]);
  useEffect(() => { list.current?.querySelector(`[data-i="${idx}"]`)?.scrollIntoView({ block: "nearest" }); }, [idx]);
  if (!open) return null;
  const run = (c?: Command) => { if (!c) return; onClose(); c.run(); };
  let lastGroup = "";
  return (
    <div className="cmdk-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="cmdk" role="dialog" aria-modal="true" aria-label="Command palette"
        onKeyDown={(e) => {
          if (e.key === "Escape") { e.preventDefault(); onClose(); }
          else if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(shown.length - 1, i + 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(0, i - 1)); }
          else if (e.key === "Enter") { e.preventDefault(); run(shown[idx]); }
          else if (e.key === "Tab") { e.preventDefault(); }
        }}>
        <div className="cmdk-input">
          <Icon name="search" size={17} />
          <input ref={input} autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Go to a page or run a command…"
            aria-label="Search commands" role="combobox" aria-expanded="true" aria-controls="cmdk-list"
            aria-activedescendant={shown[idx] ? `cmdk-${shown[idx].id}` : undefined} />
        </div>
        <div className="cmdk-list" id="cmdk-list" role="listbox" ref={list}>
          {shown.length === 0 && <div className="cmdk-empty">No command matches “{q}”.</div>}
          {shown.map((c, i) => {
            const head = c.group !== lastGroup ? <div className="cmdk-group" key={`g-${c.group}`}>{c.group}</div> : null;
            lastGroup = c.group;
            return [head,
              <button key={c.id} id={`cmdk-${c.id}`} data-i={i} role="option" aria-selected={i === idx} className="cmdk-item"
                onMouseMove={() => setIdx(i)} onClick={() => run(c)}>
                <Icon name={c.icon} size={16} /><span>{c.label}</span>{c.hint && <span className="hint">{c.hint}</span>}
              </button>];
          })}
        </div>
        <div className="cmdk-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Esc</kbd> close</span></div>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { t } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [mail, setMail] = useState<Transport | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const [tip, setTip] = useState<{ label: string; x: number; y: number } | null>(null);
  const { theme, toggle: toggleTheme } = useTheme();

  const refreshMail = () => api<{ transport: Transport }>("/setup").then((s) => setMail(s.transport)).catch(() => {});
  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => {});
    refreshMail();
    setCollapsed(document.documentElement.dataset.sidebar === "collapsed");
  }, []);
  useEffect(() => { setNavOpen(false); setTip(null); }, [path]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const setCollapse = (c: boolean) => {
    setCollapsed(c); setTip(null);
    document.documentElement.dataset.sidebar = c ? "collapsed" : "";
    try { localStorage.setItem("caw_sidebar", c ? "collapsed" : "expanded"); } catch { /* private mode */ }
  };

  const section = SECTION_OF["/" + path.split("/")[1]] || path;
  const current = NAV.flatMap((g) => g.items.map((i) => ({ ...i, group: g.group }))).find((i) => isActive(i.href, section));
  const { box: navBox, rect: ind } = useIndicator<HTMLDivElement>(".nav-item.active", [section, collapsed, !!me]);

  const commands: Command[] = useMemo(() => [
    ...NAV.flatMap((g) => g.items.map((i) => ({ id: i.href, label: t(i.key), group: `Go to · ${g.group}`, icon: i.icon, run: () => router.push(i.href) }))),
    { id: "find-map", label: "Find businesses on the map", group: "Actions", icon: "target", run: () => router.push("/map") },
    { id: "add-manual", label: "Add a business manually", group: "Actions", icon: "plus", run: () => router.push("/prospects") },
    { id: "import-csv", label: "Import a CSV file", group: "Actions", icon: "imports", run: () => router.push("/imports") },
    { id: "theme", label: theme === "dark" ? "Switch to light theme" : "Switch to dark theme", group: "Workspace", icon: theme === "dark" ? "sun" : "moon", run: toggleTheme },
    { id: "sidebar", label: collapsed ? "Expand the sidebar" : "Collapse the sidebar", group: "Workspace", icon: "panel", run: () => setCollapse(!collapsed) },
  ], [t, router, theme, collapsed]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!me) return <main style={{ padding: 32, maxWidth: 720 }}><Skeleton rows={5} blocks={1} /></main>;
  const showTip = (label: string) => (e: React.MouseEvent<HTMLElement>) => {
    if (!collapsed) return;
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ label, x: r.right + 10, y: r.top + r.height / 2 - 13 });
  };
  const isMap = path === "/map";

  return (
    <ShellCtx.Provider value={{ refreshMail }}>
      <div className={`shell${collapsed ? " collapsed" : ""}${navOpen ? " nav-open" : ""}`} onClick={(e) => { if (navOpen && e.target === e.currentTarget) setNavOpen(false); }}>
        <nav className="sidebar" aria-label="Main">
          <div className="sb-head">
            <Link href="/" className="brand" aria-label="Acquisition Workspace, overview">
              <span className="brand-mark"><BrandMark /></span>
              <span className="brand-text"><strong>Acquisition</strong><span>Workspace</span></span>
            </Link>
            <button className="sb-collapse" onClick={() => setCollapse(!collapsed)} aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
              aria-expanded={!collapsed} title={collapsed ? "Expand" : "Collapse"}>
              <Icon name="chevronLeft" size={16} />
            </button>
          </div>
          <div className="sb-nav" ref={navBox}>
            <span className={`nav-indicator${ind ? " on" : ""}`} aria-hidden="true"
              style={ind ? { transform: `translateY(${ind.y}px)`, height: ind.h } : undefined} />
            {NAV.map((g) => (
              <div key={g.group} className={`nav-group${g.group === "Settings" ? " settings" : ""}`}>
                <div className="nav-title">{g.group}</div>
                {g.items.map((i) => {
                  const active = isActive(i.href, section);
                  return (
                    <Link key={i.href} href={i.href} className={`nav-item${active ? " active" : ""}`} aria-current={active ? "page" : undefined}
                      aria-label={collapsed ? t(i.key) : undefined}
                      onMouseEnter={showTip(t(i.key))} onMouseLeave={() => setTip(null)} onFocus={showTip(t(i.key)) as any} onBlur={() => setTip(null)}>
                      <Icon name={i.icon} size={17} /><span className="nav-label">{t(i.key)}</span>
                    </Link>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="sb-foot">
            <div className="me" onMouseEnter={showTip(`${me.display_name} · ${me.app_env}`)} onMouseLeave={() => setTip(null)}>
              <span className="avatar" aria-hidden="true">{(me.display_name || me.email || "?").slice(0, 1).toUpperCase()}</span>
              <span className="me-text"><strong>{me.display_name}</strong><span>{me.app_env}</span></span>
            </div>
            <button className="nav-item as-button" onMouseEnter={showTip(t("action.signout"))} onMouseLeave={() => setTip(null)}
              aria-label={collapsed ? t("action.signout") : undefined}
              onClick={async () => {
                await api("/auth/logout", { method: "POST" });
                window.location.href = "/login";
              }}>
              <Icon name="signout" size={17} /><span className="nav-label">{t("action.signout")}</span>
            </button>
          </div>
        </nav>
        {tip && <div className="tip-bubble" style={{ left: tip.x, top: tip.y }} role="tooltip">{tip.label}</div>}

        <div className="main">
          <header className="topbar">
            <button className="icon-btn menu-btn" onClick={() => setNavOpen(true)} aria-label="Open navigation"><Icon name="menu" size={18} /></button>
            <nav className="crumbs" aria-label="Breadcrumb">
              {current && <><span className="crumb-group">{current.group}</span><span className="sep">/</span><strong>{t(current.key)}</strong></>}
            </nav>
            <div className="topbar-space" />
            <span className="status-cluster">
              <MailMode t={mail} onChange={refreshMail} />
              <TimerBar />
            </span>
            <button className="cmdk-trigger" onClick={() => setPalette(true)} aria-label="Open the command palette (Ctrl+K)">
              <Icon name="search" size={15} /><span className="grow">Search or jump to…</span><kbd>Ctrl K</kbd>
            </button>
            <button className="icon-btn" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Light theme" : "Dark theme"}>
              <Icon name={theme === "dark" ? "sun" : "moon"} size={17} />
            </button>
            <span className={`env-pill ${me.app_env}`} title={me.app_env === "production" ? "Production" : "Local development: nothing here is a live service"}>
              {me.app_env === "production" ? "Production" : <>Local<span className="long">&nbsp;(development)</span></>}
            </span>
          </header>
          <main key={isMap ? "map" : section} className={isMap ? "page flush" : "page page-enter"}>{children}</main>
        </div>
        <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} />
      </div>
    </ShellCtx.Provider>
  );
}
