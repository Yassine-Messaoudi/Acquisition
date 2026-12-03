import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Local development credentials only: from E2E_EMAIL/E2E_PASSWORD or the repository's .env (OWNER_EMAIL/OWNER_PASSWORD).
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

async function apiPost(page: Page, path: string, data: unknown) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "caw_csrf")?.value || "";
  const r = await page.request.post(`/api/v1${path}`, { data, headers: { "X-CSRF-Token": csrf } });
  expect(r.ok(), await r.text()).toBeTruthy();
  return r.json();
}

test("Phase 2: scenarios abstain, compute the toy case, stay out of the quote; reported figure keeps its perimeter", async ({ page }) => {
  await login(page);
  const stamp = Date.now();
  const src = await apiPost(page, "/sources", {
    name: `E2E manual research ${stamp}`, source_type: "manual", status: "approved", perm_retention: "yes", perm_enrichment: "yes",
    perm_export: "no", perm_prospecting: "yes", explanation: "Own observation of a fictional business (end-to-end test).",
  });
  const opp = await apiPost(page, "/opportunities", {
    legal_name: `Garage Playwright ${stamp} SARL (fictif)`, trading_name: `Garage Playwright ${stamp}`, country: "FR",
    locality: "Valence", postal_code: "26000", source_policy_id: src.id,
  });

  await page.goto(`/prospects/${opp.id}#commercial`);
  await expect(page.getByRole("heading", { name: "Scenario calculator" })).toBeVisible();

  // Nothing entered: unknown, not zero.
  await expect(page.getByText("insufficient inputs").first()).toBeVisible();
  await expect(page.getByText("No result: inputs are missing.")).toBeVisible();

  // Quote before any scenario.
  await page.locator("tr", { hasText: "pilot" }).first().locator("input").fill("1");
  await page.getByRole("button", { name: "Calculate and save quote" }).click();
  const v1 = page.locator(".card", { hasText: "Quote v1" }).last();
  await expect(v1).toBeVisible();
  const price1 = (await v1.locator("tr", { hasText: "Quoted price" }).innerText()).trim();

  // Toy scenario (Section 10): 65205 / 115920 / 181125.
  const rows: [string, string[], string][] = [
    ["Billable worker FTE", ["1.5", "2", "2.5"], "two mechanics seen"],
    ["Workable hours per week", ["35", "35", "35"], "legal week"],
    ["Working weeks", ["46", "46", "46"], "closures and leave"],
    ["Billable utilization", ["0.6", "0.72", "0.75"], "workshop norm"],
    ["Realized hourly price", ["45", "50", "60"], "posted rate"],
  ];
  for (const [name, vals, why] of rows) {
    const tr = page.locator("tr", { hasText: name }).first();
    const inputs = tr.locator("input[inputmode=decimal]");
    for (let i = 0; i < 3; i++) await inputs.nth(i).fill(vals[i]);
    await tr.getByLabel("Why this assumption").fill(why);
  }
  await expect(page.getByText("65205.00 EUR")).toBeVisible();
  await expect(page.getByText("115920.00 EUR")).toBeVisible();
  await expect(page.getByText("181125.00 EUR")).toBeVisible();
  await expect(page.getByText("Planning scenario based on listed assumptions.").first()).toBeVisible();
  await page.getByRole("button", { name: "Save scenario" }).click();
  await expect(page.getByRole("heading", { name: "Saved scenarios" })).toBeVisible();

  // Reported figure at legal-entity level.
  await page.getByRole("button", { name: "Record a reported figure…" }).click();
  await page.getByLabel("Period start").first().fill("2024-01-01");
  await page.getByLabel("Period end").first().fill("2024-12-31");
  await page.getByLabel("Amount").fill("480000");
  await page.getByLabel("Original source reference").fill(`filing-${stamp}`);
  await page.getByRole("button", { name: "Record reported figure" }).click();
  await expect(page.getByText("480000.00 EUR")).toBeVisible();
  await expect(page.getByText("Legal entity (whole company) — not any single location's figure")).toBeVisible();

  // Same scope after the scenario and the reported figure: same price.
  await page.getByRole("button", { name: "Calculate and save quote" }).click();
  const v2 = page.locator(".card", { hasText: "Quote v2" }).last();
  await expect(v2).toBeVisible();
  expect((await v2.locator("tr", { hasText: "Quoted price" }).innerText()).trim()).toBe(price1);

  // Qualification override without a reason is refused.
  await page.getByRole("tab", { name: "Overview" }).click();
  await page.getByRole("button", { name: "Recalculate" }).click();
  await page.locator("tr", { hasText: "offer fit" }).getByRole("button", { name: "Adjust" }).click();
  await page.getByLabel("Points (0–25)").fill("10");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText("A manual score change needs an explanation.")).toBeVisible();
});
