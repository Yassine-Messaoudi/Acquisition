import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Local development stack only: Mailpit sink + read-only IMAP fixture. Nothing leaves the machine.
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

test("Phase 3: readiness is explicit and local; a fixture auto-reply travels sink → IMAP → outbox event", async ({ page }) => {
  await login(page);

  await page.goto("/mail");
  await expect(page.getByRole("heading", { name: "Mail transport and sender readiness" })).toBeVisible();
  await expect(page.getByText("Test message authenticated and aligned")).toBeVisible();
  await expect(page.getByText(/messages always go to the local capture sink/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Switch live sending on/ })).toHaveCount(0); // never offered outside production

  await page.goto("/outbox");
  await expect(page.locator("table, .empty").first()).toBeVisible();
  const row = page.locator("tr", { has: page.getByText("accepted by transport", { exact: true }) }).first();
  test.skip((await row.count()) === 0, "no accepted message in this local database");
  const before = await row.getByText("auto reply").count();
  await row.getByText("Local test mail").click();
  await row.getByLabel("Fixture kind").selectOption("auto_reply");
  await row.getByRole("button", { name: "Send to sender mailbox and sync" }).click();
  await expect(row.getByText(/Delivered to the local sink; sync ok/)).toBeVisible({ timeout: 20_000 });
  await expect(row.getByText("auto reply")).toHaveCount(before + 1);

  await page.goto("/campaigns");
  await expect(page.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Create campaign \(0\)/ })).toBeDisabled();
});
