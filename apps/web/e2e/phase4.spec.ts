import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Local development stack only. Reads the dev owner from .env like the other specs.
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

test("Phase 4: delivery panels, timer, reconciliation, cohorts and a background export", async ({ page }) => {
  await login(page);

  await page.goto("/projects");
  const link = page.locator("table a[href^='/projects/']").first();
  await link.waitFor({ timeout: 10_000 }).catch(() => undefined);
  test.skip((await link.count()) === 0, "no project in this local database");
  await link.click();
  await expect(page.getByRole("heading", { name: /Content intake/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Milestones and tasks" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Acceptance and handover/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Care plan" })).toBeVisible();

  // Timer: start, visible in the top bar, discard (no time logged by the test).
  await page.getByRole("button", { name: "Start timer" }).click();
  const bar = page.getByRole("timer", { name: "Open timer" });
  await expect(bar).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await bar.getByRole("button", { name: "Discard" }).click();
  await expect(bar).toHaveCount(0);

  await page.goto("/payments");
  await expect(page.getByRole("heading", { name: "Reconciliation" })).toBeVisible();

  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "Cohorts" })).toBeVisible();
  await page.getByRole("tab", { name: "Market" }).click();
  await expect(page.locator("table.cohort")).toBeVisible();

  await page.goto("/data");
  await page.getByRole("button", { name: "Prepare" }).nth(2).click(); // suppressions CSV
  await expect(page.getByRole("link", { name: /Download/ }).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "Backups and restore checks" })).toBeVisible();
});

test("Website tab states that automated checks are off by default", async ({ page }) => {
  await login(page);
  await page.goto("/prospects");
  const link = page.locator("table a[href^='/prospects/']").first();
  await link.waitFor({ timeout: 10_000 }).catch(() => undefined);
  test.skip((await link.count()) === 0, "no prospect in this local database");
  await link.click();
  await page.getByRole("tab", { name: "Website" }).click();
  await expect(page.getByText("Automated website checks are off in this installation")).toBeVisible();
  await expect(page.getByRole("button", { name: "Check the saved URL now" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Check URL against the fetch policy" }).or(page.getByRole("button", { name: "Save observation" })).first()).toBeVisible();
});
