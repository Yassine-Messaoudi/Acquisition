import { expect, test, type Page } from "@playwright/test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// The operator's own use case: local shops with no website and no published email, reached by phone or in person.
// Fictional shops (unique names per run, phone numbers from the range reserved for fiction), under the fictional
// demo source. Calls and visits move the pipeline; one shop becomes a quote and an English proposal; one asks to be
// called back (an open follow-up on the Overview); one asks not to be contacted (permanent, blocks email too).
test.setTimeout(240_000);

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
  await page.getByRole("button", { name: /sign in/i }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

const card = (page: Page, title: string | RegExp) => page.locator(".card", { has: page.getByRole("heading", { name: title }) });
const iso = (days: number) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toLocaleDateString("en-CA"); };

async function open(page: Page, name: string) {
  await page.goto("/prospects");
  await page.getByRole("textbox", { name: "Search" }).fill(name);
  await page.getByRole("link", { name, exact: true }).first().click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "Calls & visits" }).click();
}

async function record(page: Page, v: { how?: string; outcome: string; note?: string; who?: string; followUp?: string }) {
  const form = card(page, "Record a call, visit or message");
  if (v.how) await form.getByLabel("How").selectOption({ label: v.how });
  await form.getByLabel("Outcome").selectOption({ label: v.outcome });
  if (v.who) await form.getByLabel("Spoke with (optional)").fill(v.who);
  if (v.followUp) await form.getByLabel(/Contact again on|Follow up on/).fill(v.followUp);
  if (v.note) await form.getByLabel("Note").fill(v.note);
  await form.getByRole("button", { name: "Save" }).click();
}

test("barber shops without websites: calls, visits, follow-ups, quote and proposal", async ({ page }) => {
  page.on("dialog", (d) => d.accept());
  await login(page);
  const stamp = String(Date.now()).slice(-6);
  const shops = [`Fade Room ${stamp}`, `Sharp Line ${stamp}`, `Old Town Cuts ${stamp}`];

  // 1. Import three shops: name, address, phone, activity; no website, no email.
  const dir = mkdtempSync(join(tmpdir(), "caw-e2e-"));
  const csv = join(dir, `barbers-${stamp}.csv`);
  writeFileSync(csv, "name;address;postal_code;city;phone;activity;website;country;timezone\n"
    + shops.map((s, i) => `${s};${i + 1} Test Street ${stamp};26000;Valence;+33 1 99 00 ${stamp.slice(0, 2)} ${String(10 + i)};Barber;;FR;Europe/Paris`).join("\n") + "\n");
  await page.goto("/imports");
  await page.getByLabel("CSV file").setInputFiles(csv);
  const src = page.getByLabel("Source policy");
  await src.selectOption((await src.locator("option", { hasText: /^Fictional demo dataset \(/ }).first().getAttribute("value"))!);
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await page.getByRole("button", { name: "Commit this preview" }).click();
  await expect(card(page, "3. Dry-run result")).toContainText(/committed/i);

  // 2. They show up when filtering for shops whose source had no website link.
  await page.goto("/prospects");
  await page.getByRole("textbox", { name: "Search" }).fill(stamp);
  await page.getByLabel("Website status").selectOption("no_link_in_source");
  for (const s of shops) await expect(page.getByRole("link", { name: s, exact: true })).toBeVisible();

  // 3. Shop 1: no answer, then asked to come back, then interested on a visit.
  await open(page, shops[0]);
  await expect(page.getByRole("link", { name: /\+33 1 99 00/ })).toBeVisible(); // tap-to-call
  await record(page, { outcome: "No answer" });
  await expect(page.locator(".page-head, header").getByText("contacted").first()).toBeVisible();
  await record(page, { outcome: "Asked me to come back later", who: "Barber on shift", note: "Owner is in on Saturday mornings", followUp: iso(2) });
  await expect(card(page, /History \(2\)/)).toContainText("Owner is in on Saturday mornings");
  await record(page, { how: "Visit to the shop", outcome: "Interested", who: "Owner", note: "Wants prices, opening hours and a booking button" });
  await expect(card(page, /History \(3\)/)).toContainText("Interested");
  await expect(page.getByText("replied").first()).toBeVisible();

  // Quote and an English proposal.
  await page.getByRole("tab", { name: "Commercial" }).click();
  await page.locator("tr", { hasText: "Pilot site" }).first().locator("input").fill("1");
  await page.getByRole("button", { name: "Calculate and save quote" }).click();
  await expect(page.locator(".card", { hasText: "Quote v1" }).last()).toBeVisible();
  await page.getByRole("tab", { name: "Proposals" }).click();
  await expect(page.getByRole("combobox", { name: "Proposal language" })).toHaveCount(0);
  await page.getByRole("button", { name: "Create proposal version" }).click();
  await expect(page.getByText("Valid until").first()).toBeVisible();

  // 4. Shop 2: left a message, call back on a date -> an open follow-up with the shop name on the Overview.
  await open(page, shops[1]);
  await record(page, { outcome: "Left a message", followUp: iso(1), note: "Call after 2pm" });
  await page.goto("/");
  const tasks = page.locator(".ov-sec", { has: page.getByRole("heading", { name: /Follow-ups and tasks/ }) });
  await expect(tasks.locator("li", { hasText: shops[1] })).toContainText("Call again: Call after 2pm");
  await tasks.screenshot({ path: "test-results/barbers-overview-tasks.png" });

  // 5. Shop 3: asked not to be contacted -> permanent; further outbound contact is refused.
  await open(page, shops[2]);
  await record(page, { how: "Visit to the shop", outcome: "Asked not to be contacted", note: "Owner said no thanks, do not come back" });
  await expect(page.getByText(/asked not to be contacted/i).first()).toBeVisible();
  const who = card(page, "Record a call, visit or message").getByLabel("Who started it");
  await expect(who).toBeDisabled();
  await expect(who).toHaveValue("inbound");
  await record(page, { outcome: "Other", note: "They phoned to ask for our card" }); // a contact they start is still recorded
  await expect(card(page, /History \(2\)/)).toContainText("(they started)");
  await expect(page.getByText("lost").first()).toBeVisible();

  // 6. The French switch is gone.
  await expect(page.getByRole("button", { name: "Français" })).toHaveCount(0);
  await page.screenshot({ path: "test-results/barbers-do-not-contact.png", fullPage: true });
});
