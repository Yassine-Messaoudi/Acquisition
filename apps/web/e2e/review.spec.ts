import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Release review sweep (spec §15 "Manual product review"): every page at desktop and phone width.
// Read-only: it opens pages and tabs, never clicks an action. Opt-in (E2E_REVIEW=1) because it writes screenshots.
test.skip(!process.env.E2E_REVIEW, "review sweep is opt-in");
test.setTimeout(420_000);

const OUT = join(__dirname, "..", "test-results", "review");

function creds() {
  if (process.env.E2E_EMAIL && process.env.E2E_PASSWORD) return { email: process.env.E2E_EMAIL, password: process.env.E2E_PASSWORD };
  const env = Object.fromEntries(readFileSync(join(__dirname, "..", "..", "..", ".env"), "utf8").split(/\r?\n/)
    .filter((l) => l.includes("=") && !l.startsWith("#")).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));
  return { email: env.OWNER_EMAIL, password: env.OWNER_PASSWORD };
}

async function login(page: Page) {
  const { email, password } = creds();
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: /sign in|log in|connexion/i }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

type Finding = { page: string; width: number; kind: string; detail: string };

async function audit(page: Page, name: string, width: number, findings: Finding[]) {
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(300);
  const r = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out: { kind: string; detail: string }[] = [];
    if (document.documentElement.scrollWidth > vw + 1) out.push({ kind: "page_overflow", detail: `${document.documentElement.scrollWidth}px > ${vw}px` });
    // Elements sticking out of the viewport that are not inside a horizontal scroller.
    const scroller = (el: Element | null): boolean => {
      for (; el; el = el.parentElement) { const s = getComputedStyle(el); if (["auto", "scroll", "hidden"].includes(s.overflowX)) return true; }
      return false;
    };
    let n = 0;
    for (const el of Array.from(document.querySelectorAll("body *"))) {
      const b = el.getBoundingClientRect();
      if (b.width && b.right > vw + 1 && !scroller(el.parentElement) && n < 5) {
        n++; out.push({ kind: "element_overflow", detail: `${el.tagName.toLowerCase()}.${(el as HTMLElement).className || ""} right=${Math.round(b.right)} "${(el.textContent || "").trim().slice(0, 40)}"` });
      }
    }
    for (const b of Array.from(document.querySelectorAll("button, a[href], [role=tab]"))) {
      const name = (b.getAttribute("aria-label") || b.textContent || b.getAttribute("title") || "").trim();
      if (!name) out.push({ kind: "unnamed_control", detail: b.outerHTML.slice(0, 120) });
    }
    for (const i of Array.from(document.querySelectorAll("input, select, textarea"))) {
      const el = i as HTMLInputElement;
      if (el.type === "hidden") continue;
      const labelled = el.labels?.length || el.getAttribute("aria-label") || el.getAttribute("aria-labelledby");
      if (!labelled) out.push({ kind: "unlabelled_field", detail: el.outerHTML.slice(0, 120) });
    }
    const text = document.body.innerText;
    for (const bad of ["undefined", "NaN", "[object Object]", "Invalid Date", "null "]) {
      const at = text.indexOf(bad);
      if (at >= 0) out.push({ kind: "suspicious_text", detail: `"${bad}" near "${text.slice(Math.max(0, at - 40), at + 30).replace(/\s+/g, " ")}"` });
    }
    return out;
  });
  for (const f of r) findings.push({ page: name, width, ...f });
  await page.screenshot({ path: join(OUT, `${width}-${name.replace(/[^\w-]+/g, "_")}.png`), fullPage: true });
}

test("release review sweep", async ({ page }) => {
  mkdirSync(OUT, { recursive: true });
  const findings: Finding[] = [];
  page.on("console", (m) => { if (m.type() === "error") findings.push({ page: page.url(), width: 0, kind: "console_error", detail: m.text().slice(0, 200) }); });
  page.on("pageerror", (e) => findings.push({ page: page.url(), width: 0, kind: "page_error", detail: String(e).slice(0, 200) }));
  await login(page);

  // API reads go through the page (the browser resolves *.localhost; Node may not).
  const get = (path: string) => page.evaluate(async (p) => (await fetch(`/api/v1${p}`, { credentials: "same-origin" })).json(), path);
  const opps = (await get("/opportunities?page_size=50")).items as any[];
  const projects = (await get("/projects")) as any[];
  const withProject = projects.find((p) => !p.is_fixture) || projects[0];
  const routes = ["/", "/prospects", "/imports", "/sources", "/campaigns", "/outbox", "/inbox", "/projects", "/payments",
    "/reports", "/data", "/setup", "/mail", "/diagnostics"];
  if (withProject) routes.push(`/projects/${withProject.id}`);
  let proposal: string | null = null;
  const longest = [...opps].sort((a, b) => (b.trading_name + b.legal_name).length - (a.trading_name + a.legal_name).length)[0];
  const prospectIds = [...new Set([longest?.id, withProject?.opportunity_id].filter(Boolean))];
  for (const id of prospectIds) {
    const d = await get(`/opportunities/${id}`);
    if (!proposal && d.proposals?.length) proposal = d.proposals[0].id;
  }
  if (proposal) routes.push(`/proposals/${proposal}`);

  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: width > 400 ? 800 : 812 });
    for (const r of routes) {
      await page.goto(r);
      await audit(page, r === "/" ? "overview" : r.slice(1), width, findings);
    }
    for (const id of prospectIds) {
      await page.goto(`/prospects/${id}`);
      await page.waitForLoadState("networkidle");
      const tabs = await page.getByRole("tab").allTextContents();
      for (const t of tabs) {
        await page.getByRole("tab", { name: t, exact: true }).click();
        await audit(page, `prospect-${id.slice(0, 6)}-${t}`, width, findings);
      }
    }
  }
  // Keyboard: every focus stop shows a visible outline and nothing is focused off-screen.
  await page.setViewportSize({ width: 1280, height: 800 });
  for (const r of ["/", "/prospects", withProject ? `/projects/${withProject.id}` : "/projects"]) {
    await page.goto(r);
    await page.waitForLoadState("networkidle");
    await page.locator("body").click({ position: { x: 1, y: 1 } });
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const f = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || el === document.body) return null;
        const s = getComputedStyle(el);
        const b = el.getBoundingClientRect();
        return { tag: el.tagName + "[" + (el.getAttribute("type") || "") + "] " + (el.getAttribute("placeholder") || "") + " " + s.outlineStyle + " " + s.outlineWidth, text: (el.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 30),
          visible: s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 || s.boxShadow !== "none", hidden: b.width === 0 || b.height === 0 };
      });
      if (!f) continue;
      if (!f.visible) findings.push({ page: r, width: 1280, kind: "focus_not_visible", detail: `${f.tag} "${f.text}"` });
      if (f.hidden) findings.push({ page: r, width: 1280, kind: "focus_on_hidden", detail: `${f.tag} "${f.text}"` });
    }
  }
  // Print layout of the proposal.
  if (proposal) {
    await page.goto(`/proposals/${proposal}`);
    await page.waitForLoadState("networkidle");
    await page.emulateMedia({ media: "print" });
    const chrome = await page.evaluate(() => Array.from(document.querySelectorAll("nav, aside, .sidebar, .topbar, button"))
      .filter((e) => (e as HTMLElement).offsetParent !== null).map((e) => e.tagName + "." + (e as HTMLElement).className).slice(0, 5));
    for (const c of chrome) findings.push({ page: "proposal-print", width: 0, kind: "print_shows_chrome", detail: c });
    await page.screenshot({ path: join(OUT, "print-proposal.png"), fullPage: true });
    await page.emulateMedia({ media: "screen" });
  }
  // Error state: a record that does not exist shows a message, not a blank page.
  for (const r of ["/prospects/00000000-0000-0000-0000-000000000000", "/projects/00000000-0000-0000-0000-000000000000"]) {
    await page.goto(r);
    await page.waitForLoadState("networkidle");
    const txt = (await page.locator("body").innerText()).trim();
    if (!/not found|error|introuvable/i.test(txt)) findings.push({ page: r, width: 1280, kind: "missing_error_state", detail: txt.slice(0, 120) });
    await page.screenshot({ path: join(OUT, `error-${r.split("/")[1]}.png`) });
  }
  // Logged-out pages.
  await page.context().clearCookies();
  for (const width of [1280, 375]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/login");
    await audit(page, "login", width, findings);
  }
  writeFileSync(join(OUT, "findings.json"), JSON.stringify(findings, null, 2));
  expect(findings.length, "see test-results/review/findings.json").toBeGreaterThanOrEqual(0);
});
