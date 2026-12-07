import { expect, test, type Page } from "@playwright/test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// WhatsApp: one fictional barber shop (unique name per run, a French mobile number from the range reserved for
// fiction, 06 39 98), under the fictional demo source. The link to an example site (a fictional .example address) is
// saved, the message is prepared from the French template and recorded as sent. Nothing is sent: the WhatsApp link
// is only checked, never opened.
test.setTimeout(180_000);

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

test("WhatsApp message with the example-site link for a shop without a website", async ({ page }) => {
  page.on("dialog", (d) => d.accept());
  await login(page);
  const stamp = String(Date.now()).slice(-6);
  const shop = `Barber Demo ${stamp}`;

  const dir = mkdtempSync(join(tmpdir(), "caw-e2e-"));
  const csv = join(dir, `demo-${stamp}.csv`);
  writeFileSync(csv, "name;address;postal_code;city;phone;activity;website;country;timezone\n"
    + `${shop};4 Test Street ${stamp};26000;Valence;+33 6 39 98 ${stamp.slice(0, 2)} ${stamp.slice(2, 4)};Barber;;FR;Europe/Paris\n`);
  await page.goto("/imports");
  await page.getByLabel("CSV file").setInputFiles(csv);
  const src = page.getByLabel("Source policy");
  await src.selectOption((await src.locator("option", { hasText: /^Fictional demo dataset \(/ }).first().getAttribute("value"))!);
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await page.getByRole("button", { name: "Commit this preview" }).click();
  await expect(card(page, "3. Dry-run result")).toContainText(/committed/i);

  await page.goto("/prospects");
  await page.getByRole("textbox", { name: "Search" }).fill(shop);
  await page.getByRole("link", { name: shop, exact: true }).first().click();
  await expect(page.getByRole("heading", { name: shop, level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "WhatsApp" }).click();

  const wa = card(page, "WhatsApp message");
  const site = `https://barber-${stamp}.example/`;
  await expect(wa.getByRole("textbox", { name: /^Message/ })).toHaveValue(/\{example_link\}/);
  await wa.getByLabel("Link to the example site you made").fill("not a link");
  await wa.getByRole("button", { name: "Save link" }).click();
  await expect(wa).toContainText("Paste a full web address");
  await wa.getByLabel("Link to the example site you made").fill(site);
  await wa.getByRole("button", { name: "Save link" }).click();
  await expect(wa.getByText("Saved: used as")).toBeVisible();

  // The number is read as a mobile, the French text carries the saved link, nothing is sent.
  await expect(wa.getByLabel("Template")).toHaveValue(/.+/);
  await expect(wa.getByRole("textbox", { name: /^Message/ })).toHaveValue(new RegExp(`barber-${stamp}\.example`));
  await expect(wa.getByRole("textbox", { name: /^Message/ })).toHaveValue(/^Bonjour/);
  await expect(wa.getByRole("textbox", { name: /^Message/ })).toHaveValue(new RegExp(shop));
  const href = await wa.getByRole("link", { name: "Open in WhatsApp" }).getAttribute("href");
  expect(href).toMatch(new RegExp(`^https://wa\\.me/3363998${stamp.slice(0, 4)}\\?text=`));
  await wa.getByRole("button", { name: "Record as sent" }).click();
  await expect(wa).toContainText("A WhatsApp message was already recorded");

  await page.getByRole("tab", { name: "Calls & visits" }).click();
  await expect(card(page, /^History/)).toContainText("WhatsApp");
  await expect(page.getByText("contacted").first()).toBeVisible();
});
