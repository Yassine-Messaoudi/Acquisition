import { expect, test, type Page } from "@playwright/test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// The main demonstration journey (spec §6) through the real interface, against a local stack after `seed-demo`:
// import fictional records, inspect and verify evidence, qualify, quote, send to the local mail sink, ingest a
// synthetic reply, prepare and accept a proposal, record a partial then completed deposit, log delivery work,
// record the final balance, inspect the economics, and check that a reload preserves every step.
// Each run imports one new fictional garage (.example domain, unique name), so it can be repeated.
test.setTimeout(300_000);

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

const card = (page: Page, title: string | RegExp) => page.locator(".card", { has: page.getByRole("heading", { name: title }) });

test("main demonstration journey, end to end in the browser", async ({ page }) => {
  page.on("dialog", (d) => d.accept("E2E journey reason"));
  await login(page);
  const stamp = String(Date.now()).slice(-8);
  const name = `Garage Parcours ${stamp}`;
  const email = `contact@garage-parcours-${stamp}.example`;

  // 1. Import fictional records from a CSV, under the fictional demo source.
  const dir = mkdtempSync(join(tmpdir(), "caw-e2e-"));
  const csv = join(dir, `parcours-${stamp}.csv`);
  writeFileSync(csv, "raison_sociale;enseigne;siren;siret;adresse;code_postal;ville;departement;activite;telephone;email;fonction;fuseau;langue;pays\n"
    + `${name} SARL;${name};;;${Number(stamp.slice(-3))} rue du Parcours ${stamp};26000;Valence;Drôme;Réparation automobile;+33 4 ${stamp.slice(0, 2)} ${stamp.slice(2, 4)} ${stamp.slice(4, 6)} ${stamp.slice(6, 8)};${email};Gérant;Europe/Paris;fr;FR\n`);
  await page.goto("/imports");
  await page.getByLabel("CSV file").setInputFiles(csv);
  const srcSelect = page.getByLabel("Source policy");
  const srcValue = await srcSelect.locator("option", { hasText: /^Fictional demo dataset \(/ }).first().getAttribute("value");
  await srcSelect.selectOption(srcValue!);
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await page.getByRole("button", { name: "Commit this preview" }).click();
  await expect(card(page, "3. Dry-run result")).toContainText(/committed/i);

  // 2. Open the prospect; record research inputs.
  await page.goto("/prospects");
  await page.getByRole("textbox", { name: "Search" }).fill(name);
  await page.getByRole("link", { name, exact: true }).first().click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  const oppId = page.url().split("/prospects/")[1].split(/[?#]/)[0];

  // 3. Evidence: add a dated observation and verify it.
  await page.getByRole("tab", { name: "Evidence" }).click();
  const add = card(page, "Add evidence");
  await add.getByLabel("Claim type").selectOption("no_independent_website");
  await add.getByLabel("What you observed (dated, specific)").fill(`Searched name + town on ${new Date().toISOString().slice(0, 10)}: only directory listings, no independent website.`);
  await add.getByRole("button", { name: "Add evidence" }).click();
  await page.getByRole("button", { name: "Verify" }).first().click();
  await expect(page.getByText("verified").first()).toBeVisible();

  // 4. Website status and research inputs, then qualify.
  await page.getByRole("tab", { name: "Website" }).click();
  await page.getByLabel("Status").selectOption("search_found_none");
  await page.getByRole("button", { name: "Save observation" }).click();
  await page.getByRole("tab", { name: "Overview" }).click();
  await page.getByLabel("Research state").selectOption("sufficient");
  await page.getByLabel("Playbook").selectOption("no_independent_website");
  await page.getByLabel("Observed problem (your judgment, linked to evidence)").fill("No independent website; only directory listings.");
  await card(page, "Research and qualification inputs").getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("button", { name: "Recalculate" }).click();
  await expect(page.getByText(/internal prioritization points/)).toBeVisible();

  // 5. Permission basis for the contact (FR, relevant B2B rule).
  await page.getByRole("button", { name: "Record permission basis" }).first().click();
  await page.getByRole("combobox", { name: "Basis", exact: true }).selectOption("relevant_b2b_rule");
  await page.getByLabel("Professional role").fill("Gérant");
  await page.getByLabel("Why the offer is relevant to that role").fill("The manager decides on the garage's website.");
  await page.getByLabel("Data-origin notice version").fill("notice-v1");
  await page.getByRole("button", { name: "Save and evaluate" }).click();
  await expect(page.getByText("relevant b2b rule").first()).toBeVisible();

  // 6. Quote from the price book: one pilot site.
  await page.getByRole("tab", { name: "Commercial" }).click();
  await page.locator("tr", { hasText: "Pilot site" }).first().locator("input").fill("1");
  await page.getByRole("button", { name: "Calculate and save quote" }).click();
  await expect(page.locator(".card", { hasText: "Quote v1" }).last()).toContainText("975.00");

  // 7. Compose, preview and send to the local sink.
  await page.getByRole("tab", { name: "Messages" }).click();
  await page.getByRole("button", { name: "Create draft" }).click();
  const composer = page.locator(".card", { has: page.getByRole("button", { name: "Save draft" }) }).first();
  await composer.getByRole("combobox", { name: /^Supporting evidence/ }).selectOption({ index: 1 });
  await composer.getByRole("textbox", { name: /^observation/ }).fill("je n'ai trouvé que des annuaires, pas de site propre au garage");
  await composer.getByRole("textbox", { name: /^hypothesis/ }).fill("un site simple pourrait aider vos clients à vous trouver");
  await composer.getByRole("textbox", { name: /^offer scope/ }).fill("un site de trois pages");
  await composer.getByRole("textbox", { name: /^next step/ }).fill("un appel de dix minutes cette semaine");
  await composer.getByRole("textbox", { name: /^greeting name/ }).fill("Bonjour");
  await composer.getByRole("button", { name: "Save draft" }).click();
  await expect(composer.getByText("Ready to send")).toBeVisible();
  await composer.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/accepted by transport/).first()).toBeVisible({ timeout: 30_000 });

  // 8. Synthetic inbound reply (development mechanism), then classify it in the Inbox.
  const thread = page.locator(".card", { hasText: "Conversation:" }).first();
  await thread.getByText("Development: simulate an inbound reply").click();
  await thread.getByLabel("Synthetic reply text").fill("Bonjour, oui ça m'intéresse, envoyez-moi une proposition.");
  await thread.getByRole("button", { name: "Ingest synthetic reply" }).click();
  await expect(thread.getByText(/From .*garage-parcours/)).toBeVisible();
  await page.goto("/inbox");
  await page.locator("tr", { hasText: name }).getByRole("button").first().click();
  await page.getByRole("button", { name: "interested", exact: true }).first().click();
  await expect(page.getByText("interested").first()).toBeVisible();

  // 9. Proposal: create, print view exists, mark sent, record acceptance with evidence.
  await page.goto(`/prospects/${oppId}#proposals`);
  await page.getByRole("tab", { name: "Proposals" }).click();
  await page.getByRole("button", { name: "Create proposal version" }).click();
  await page.getByRole("button", { name: "Mark as sent to the client" }).click();
  await page.getByLabel("Evidence", { exact: true }).fill("Written reply accepting proposal v1 (fictional)");
  await page.getByRole("button", { name: "Record acceptance" }).click();
  await expect(page.getByText("accepted").first()).toBeVisible();
  const project = await (await page.request.get(`/api/v1/opportunities/${oppId}`)).json();
  const projectId = project.project.id as string;

  // 10. Deposit: issue, record a partial payment (with fee), verify, allocate → still planned; complete it → ready.
  await page.goto(`/projects/${projectId}`);
  const invoices = card(page, "Invoices");
  await invoices.getByRole("button", { name: "Issue" }).first().click();
  const ledger = card(page, "Payment ledger");
  const pay = async (gross: string, fee: string, ref: string) => {
    await ledger.getByLabel(/Gross/).fill(gross);
    await ledger.getByLabel("Fee withheld").fill(fee);
    await ledger.getByLabel("Transaction reference").fill(ref);
    await ledger.getByLabel("Evidence checked").fill("bank statement line (fictional)");
    await ledger.getByRole("button", { name: "Record (unverified)" }).click();
    const row = ledger.locator("tr", { hasText: ref });
    await row.getByRole("button", { name: "Verify" }).click();
    await row.getByRole("button", { name: "Allocate" }).click();
    await expect(row.locator("td.num").last()).toHaveText("0.00");
  };
  await pay("200.00", "4.00", `E2E-${stamp}-1`);
  await expect(page.getByText(/287.50 EUR remaining/)).toBeVisible();
  await expect(page.locator(".page-head, header").getByText("planned").first()).toBeVisible();
  await pay("287.50", "4.00", `E2E-${stamp}-2`);
  await expect(card(page, "Deposit").getByText("met")).toBeVisible();

  // 11. Content intake: accept the required items (record a use basis for images and logo), then start.
  const intake = card(page, /Content intake/);
  const pending = intake.locator("tbody tr", { has: page.getByRole("button", { name: "Accept", exact: true }) });
  for (let n = await pending.count(); n > 0; n = await pending.count()) {
    const row = pending.first();
    const label = (await row.locator("td").first().innerText()).split(String.fromCharCode(10))[0].replace(/optional$/, "").trim();
    const basis = row.getByRole("combobox", { name: /^Use basis/ });
    if (await basis.count()) await basis.selectOption("client_owned");
    await row.getByRole("button", { name: "Accept", exact: true }).click();
    await expect(intake.locator("tbody tr", { hasText: label }).getByRole("button", { name: "Accept", exact: true })).toHaveCount(0);
  }
  await page.getByRole("button", { name: "active", exact: true }).click();
  await expect(page.getByText("active", { exact: true }).first()).toBeVisible();

  // 12. Log delivery work and a direct expense.
  const time = card(page, "Time and direct costs (actual)");
  await time.getByLabel("Minutes").fill("600");
  await time.getByLabel("Note").fill("Build of the pilot site (fictional)");
  await time.getByRole("button", { name: "Log time" }).click();
  await expect(time.getByText("600 min")).toBeVisible();

  // 13. Balance: draft, issue, record, verify, allocate the final payment.
  await invoices.getByRole("button", { name: "Draft balance invoice" }).click();
  await invoices.getByRole("button", { name: "Issue" }).first().click();
  await pay("487.50", "4.00", `E2E-${stamp}-3`);
  await expect(card(page, "Not yet collected").getByText("0.00 EUR")).toBeVisible();

  // 14. Economics, then a reload preserves every step.
  const econ = card(page, "Realized economics");
  await expect(econ.locator("tr", { hasText: "EUR" })).toContainText("975.00");
  await expect(econ.locator("tr", { hasText: "EUR" })).toContainText("12.00");
  await page.reload();
  await expect(card(page, "Realized economics").locator("tr", { hasText: "EUR" })).toContainText("975.00");
  await expect(card(page, "Payment ledger").getByText(`E2E-${stamp}-3`)).toBeVisible();
  await page.goto(`/prospects/${oppId}`);
  await page.getByRole("tab", { name: "Messages" }).click();
  await expect(page.getByText(/accepted by transport/).first()).toBeVisible();
  await expect(page.getByText(/From .*garage-parcours/).first()).toBeVisible();
});
