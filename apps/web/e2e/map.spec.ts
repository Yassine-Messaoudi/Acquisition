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

test("map: country hint, picking a city searches by itself, colours, details", async ({ page }) => {
  await login(page);
  // The search reply is faked in the browser: this test never contacts OpenStreetMap.
  let searches = 0;
  await page.route("**/api/v1/map/search?**", async (route) => {
    searches++;
    const at = (lat: number, lon: number) => ({ lat, lon });
    const place = (ref: string, name: string, cls: string, pos: { lat: number; lon: number }, extra = {}) => ({
      osm_ref: ref, name, ...pos, address: null, postal_code: null, city: "Zürich", country: "CH", phone: null, email: null,
      website: cls === "listed" ? "https://example.test" : null, website_class: cls, opening_hours: null, activity: "hairdresser",
      prospect_id: null, ...extra });
    await route.fulfill({ json: { places: [
      place("node/1", "Fictional Red Cuts", "none", at(47.3769, 8.5417), { phone: "+41 44 000 00 00" }),
      place("node/2", "Fictional Orange Salon", "social", at(47.378, 8.54)),
      place("node/3", "Fictional Green Barber", "listed", at(47.375, 8.545)),
    ], truncated: false, counts: { none: 1, social: 1, listed: 1 }, category: "hairdresser", cached: false,
      attribution: "© OpenStreetMap contributors (ODbL)" } });
  });
  await page.getByRole("link", { name: "Map", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Map", level: 1 })).toBeVisible();
  await expect(page.locator(".leaflet-container")).toBeVisible();
  await expect(page.getByLabel("Country")).toHaveValue("CH");
  await expect(page.getByRole("button", { name: "Search this area" })).toBeDisabled(); // a whole country is too large
  await expect(page.getByText("Choose a city above, or zoom in on the map, to see the shops.")).toBeVisible();

  await page.getByLabel("City").selectOption("Zürich"); // no button press: it searches once the map arrives
  await expect(page.getByText("3 hairdressers & barbers found in this area")).toBeVisible({ timeout: 15_000 });
  expect(searches).toBe(1);
  await expect(page.getByText("No website listed (1)")).toBeVisible();
  await expect(page.getByText("Website listed (1)")).toBeVisible();
  await expect(page.locator("tbody tr").first()).toContainText("Fictional Red Cuts"); // red first

  await page.locator("tbody tr", { hasText: "Fictional Red Cuts" }).click();
  const details = page.locator(".map-details");
  await expect(details).toContainText("Fictional Red Cuts");
  await expect(details.getByRole("link", { name: "+41 44 000 00 00" })).toBeVisible();
  await expect(details.getByRole("button", { name: "Add as prospect" })).toBeVisible();

  await page.getByLabel("Website listed").uncheck();
  await expect(page.locator("tbody tr", { hasText: "Fictional Green Barber" })).toHaveCount(0);
  await expect(page.getByText(/OpenStreetMap contributors/).first()).toBeVisible();
  await page.getByLabel("Country").selectOption("MA");
  await expect(page.getByLabel("City").locator("option", { hasText: "Casablanca" })).toHaveCount(1);
});

test("map: live OpenStreetMap search in Zürich, add one shop with no website listed", async ({ page }) => {
  test.skip(!process.env.E2E_MAP_LIVE, "set E2E_MAP_LIVE=1 to query OpenStreetMap's public service");
  await login(page);
  await page.goto("/map");
  await page.getByLabel("City").selectOption("Zürich"); // searches by itself once the map has moved
  await expect(page.getByText(/hairdressers & barbers found in this area/i)).toBeVisible({ timeout: 150_000 });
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
