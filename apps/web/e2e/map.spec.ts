import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

// Map page. The first test needs no OpenStreetMap search. The second is opt-in (E2E_MAP_LIVE=1): it really searches
// OpenStreetMap's public Overpass service for hairdressers in central Zürich and adds one as a prospect.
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

test("map: country view, zoom to a city to enable search, legend and filters", async ({ page }) => {
  await login(page);
  await page.getByRole("link", { name: "Map", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Map", level: 1 })).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  const searchBtn = page.getByRole("button", { name: "Search this area" });
  await expect(page.getByLabel("Country")).toHaveValue("CH");
  await expect(searchBtn).toBeDisabled(); // a whole country is too large
  await expect(page.getByText("Zoom in to a city to search.")).toBeVisible();
  await page.getByLabel("City").selectOption("Zürich");
  await expect(searchBtn).toBeEnabled({ timeout: 10_000 });
  await expect(page.getByLabel("Business type")).toHaveValue("hairdresser");
  for (const l of ["No website listed", "Social / booking page only", "Website listed", "My prospects"]) await expect(page.getByText(l).first()).toBeVisible();
  await expect(page.getByText(/OpenStreetMap contributors/).first()).toBeVisible();
  await page.getByLabel("Country").selectOption("MA");
  await expect(page.getByLabel("City").locator("option", { hasText: "Casablanca" })).toHaveCount(1);
});

test("map: live OpenStreetMap search in Zürich, add one shop with no website listed", async ({ page }) => {
  test.skip(!process.env.E2E_MAP_LIVE, "set E2E_MAP_LIVE=1 to query OpenStreetMap's public service");
  await login(page);
  await page.goto("/map");
  await page.getByLabel("City").selectOption("Zürich");
  await page.waitForTimeout(1500); // fly-to animation, then the area is small enough
  await page.getByRole("button", { name: "Search this area" }).click();
  await expect(page.getByText(/hairdressers & barbers found in this area/i)).toBeVisible({ timeout: 90_000 });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.screenshot({ path: "test-results/map-zurich.png" });
  const red = page.locator("tbody tr", { has: page.getByText("none listed") }).filter({ hasNot: page.getByRole("link", { name: "Prospect" }) }).first();
  await expect(red).toBeVisible();
  const name = (await red.locator("td").nth(1).innerText()).trim();
  await red.click();
  await expect(page.locator(".map-details")).toContainText(name);
  await page.locator(".map-details").getByRole("button", { name: "Add as prospect" }).click();
  await page.locator(".map-details").getByRole("link", { name: "Open prospect" }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "Evidence" }).click();
  await expect(page.getByText(/OpenStreetMap lists no website/).first()).toBeVisible();
  console.log(`added from the map: ${name}`);
});
