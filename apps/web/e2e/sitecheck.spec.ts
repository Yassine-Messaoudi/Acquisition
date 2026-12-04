import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Runs only against a local stack started with WEBSITE_CHECKS_ENABLED=true (set E2E_SITECHECKS=1).
// Uses a fictional .example host, which never resolves: no request reaches any real site.
test.skip(!process.env.E2E_SITECHECKS, "website checks are off in the default stack");

function creds() {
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

test("enabled website check: policy refusal shown, worker result rendered", async ({ page }) => {
  await login(page);
  await page.goto("/prospects?q=Garage%20Interne");
  await page.getByRole("link", { name: "Garage Interne" }).first().click();
  await page.getByRole("tab", { name: "Website" }).click();
  await expect(page.getByText("An optional automated check can look at the saved URL once")).toBeVisible();

  // A cloud metadata-service URL is refused before anything is queued.
  await page.getByLabel("URL").fill("http://169.254.169.254/latest/meta-data/");
  await page.getByRole("button", { name: "Save observation" }).click();
  await page.getByRole("button", { name: "Check the saved URL now" }).click();
  await expect(page.getByText(/resolves to a .* address|is refused/).first()).toBeVisible();

  // A fictional host: queued, run by the worker, recorded as "host not found" (not as "no website").
  const host = `garage-interne-${Date.now()}.example`;
  await page.getByLabel("URL").fill(`http://${host}/`);
  await page.getByRole("button", { name: "Save observation" }).click();
  await page.getByRole("button", { name: "Check the saved URL now" }).click();
  const card = page.locator(".card.inset", { hasText: host });
  await expect(card).toContainText("host not found", { timeout: 20_000 });
  await expect(card).toContainText("not proof the site is absent");
  await page.screenshot({ path: "test-results/sitecheck-enabled.png", fullPage: true });
});
