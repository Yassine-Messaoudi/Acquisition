# Clientward

Clientward (formerly the working name "Client Acquisition Workspace") is a private, local tool to find small businesses without a website and win them as clients.

A private, single-operator workspace for finding small businesses that may need a website, recording what was actually observed, deciding whether and how to contact them, pricing the work, and following the agreement through deposit, delivery, final payment and realized economics.

Current state: **Phases 0–3 done locally** (foundation, first business slice, research and commercial decisions, controlled production mail). Everything runs locally with fictional data, a local mail sink and a local read-only IMAP fixture. Nothing is sent to real recipients; a real provider has not been tested. See [IMPLEMENTATION_PROGRESS.md](IMPLEMENTATION_PROGRESS.md) for what works and what does not yet.

## Prerequisites

- Docker Desktop (or Docker Engine) with Compose v2
- For running the tests or the apps outside Docker: Python 3.12 and Node.js 24

## Start

```powershell
Copy-Item .env.example .env
```

```powershell
docker compose up -d --build
```

Open http://localhost:8080 and sign in with `OWNER_EMAIL` / `OWNER_PASSWORD` from your `.env` (development only: the owner is created on first start when no user exists).

Services: `db` (PostgreSQL 17, data in the `pgdata` volume), `migrate` (runs `alembic upgrade head` once, then exits), `api` (FastAPI), `worker` (outbox dispatch, lease recovery, heartbeat), `web` (Next.js), `proxy` (Caddy, the only published app port, 127.0.0.1:8080), `mailpit` (local mail capture, UI on http://localhost:8025), `imap-fixture` (read-only IMAP view of Mailpit for the local reply/bounce path; not published on the host).

## First demonstration

Load the fictional demonstration cases (development only; refuses to run twice):

```powershell
docker compose exec api python -m app.cli seed-demo
```

Then follow the main workflow in the browser:

1. **Imports** → upload `fixtures/demo_import_fr_garages.csv`, choose the source "Fictional demo dataset", preview, commit.
2. **Prospects** → open a garage → set research inputs, add and verify an observation on **Evidence**, record the website status on **Website**, recalculate the qualification.
3. On the contact, **Record permission basis** (e.g. relevant B2B rule for FR) → the contact becomes eligible.
4. **Commercial** → select scope from the price book → "Calculate and save quote" (the pilot site gives 975.00 EUR from the floor formula).
5. **Emails** → create a draft, fill the facts in your own words, preview, **Send**. The worker submits it to Mailpit; check http://localhost:8025.
6. In the conversation, open "Development: simulate an inbound reply", ingest a fictional reply, classify it as interested in **Inbox**.
7. **Proposals** → create a version, print view, mark as sent, record acceptance with evidence → a project is created.
8. **Projects** → issue the deposit invoice, record a partial payment (gross + fee), verify, allocate; the project stays *planned* until the deposit is met, then becomes *ready*.
9. Accept the content items (images and logos need a recorded right to use them), activate, log time and expenses, draft and issue the balance invoice, record and allocate the final payment, mark completed. **Reports** shows the realized contribution.

**Map** (rail → Map): in the command bar at the top, type a city, town or postcode (or open the field and click a city), check the country and business type (hairdressers & barbers, restaurants, bakeries, tradesmen…) and press **Discover**. Businesses come from OpenStreetMap (free open data, © OpenStreetMap contributors, ODbL): **red** = no website listed, **orange** = only a social or booking page, **green** = website listed, **grey** = not checked; your own prospects show with a dark ring. Click a point to open the inspector (phone, address, hours, presence, source), then **Add as prospect**; open **Show table** in the results dock at the bottom to tick several and add them together (50 at a time). Added places keep their map position, phone, address and website status, plus an *unverified* "no website" observation: OpenStreetMap is volunteer data, so search the name yourself and verify or reject it before relying on it. Searches go to OpenStreetMap's public Overpass servers (only the map rectangle and the business type are sent; one search every 5 seconds; if the servers are busy, wait a minute). Searching needs the area zoomed in to about a city. Results are sorted by **contact priority** (0–100, from simple rules: no website, a mobile number likely on WhatsApp, an email, opening hours, a full address); **Top 20** shows only the 20 to contact first, and the inspector lists why each business scored what it did. It ranks who to check first, not who will buy. The base map is OpenFreeMap vector tiles (no key, no cost, no usage limit, but no service guarantee: it can be self-hosted or swapped by changing the style URL in `apps/web/src/components/mapview.tsx`).

**WhatsApp** (tab on each prospect): paste the link to the example website you made for the business and **Save link**; pick a template (first message or follow-up, in English, French or German; the language is suggested from the country) and it is filled with `{business}`, `{city}`, `{example_link}` and `{my_name}` (your name is the From name under Setup → Sender identity). The number comes from the business's mobile when one is recorded. **Open in WhatsApp** opens your own WhatsApp with the text ready: the app sends nothing. Send it yourself, then **Record as sent** (a WhatsApp entry in Calls & visits, the prospect becomes *contacted*, and a follow-up task appears on the Overview). Write to one business at a time. A business that asked not to be contacted gets no message. Six templates are created the first time; **Edit templates** changes them.

**Interface**: light by default, with a dark theme (moon/sun button at the foot of the navigation rail); the rail expands with the arrow button and remembers it; a command palette on **Ctrl+K** (Cmd+K on a Mac) jumps to any page. Fonts are Geist Sans and Geist Mono, bundled with the app.

**Shops reached by phone or in person** (most local businesses without a website publish no email): import them with name, address, phone and activity, filter **Prospects** by website status *no link in source*, and on each prospect use **Calls & visits** to record every call, visit or text message. The outcome moves the prospect: an attempt makes it *contacted*, *Interested* makes it *replied* (then quote and proposal as above), *Not interested* closes it as lost, and a follow-up date puts a dated task, with the shop's name, on the Overview. *Asked not to be contacted* is permanent: the prospect is closed, every email to that shop is blocked, and only a contact they start can still be recorded.

The interface and all new messages and proposals are in English. (The API still accepts `language: "fr"` for templates and proposals; nothing in the interface offers it.)

The seeded cases cover the failure paths: opted-out contact, reply pausing a follow-up, uncertain SMTP outcome, internal URL rejected, restricted source, conflicting duplicate, DE/CH/US permission rules, partial deposit.

## Stop, restart, reset

```powershell
docker compose down
```

`down` keeps the database volume; `up -d` brings everything back with the same data. To delete all local data:

```powershell
docker compose down -v
```

## Environment modes

- `APP_ENV=development` (default): local mail sink, dev owner bootstrap, fault injection and the synthetic-reply form are available.
- `APP_ENV=production`: the API refuses to start with the development secret, a non-https `PUBLIC_BASE_URL`, `OWNER_PASSWORD` set, or dev fault injection. It also requires `MAIL_CREDENTIALS_KEY` (a Fernet key). Live sending stays off until every item on the Mail transport page passes (SMTP, IMAP, DNS, an authenticated test message to your own mailbox) **and** the owner switches it on. Create the owner with `python -m app.cli create-owner --email you@yourdomain`. To change the owner's password later (development or production), run `python -m app.cli set-owner-password --email you@yourdomain`: it asks for the new password and signs out every session. `OWNER_PASSWORD` in `.env` is only used to create the development owner when no account exists yet; changing it afterwards does not change the password. See [docs/EMAIL_OPERATIONS.md](docs/EMAIL_OPERATIONS.md).
- **Deploying to a server**: `docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.production up -d --build`. Production HTTPS through Caddy, no mail sink or fixtures, and secrets are required. Follow [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) step by step.
- `WEBSITE_CHECKS_ENABLED=true` (off by default, in any mode): the Website tab of a prospect offers **Check the saved URL now**. The worker then makes at most 7 GET requests to that site behind the destination policy (see [docs/SECURITY_AND_RETENTION.md](docs/SECURITY_AND_RETENTION.md#fetch-boundary)), one check per site per day. If you turn it on outside your own machine, also firewall the worker's outbound traffic to ports 80/443 on public addresses.

## Tests

The backend tests need a PostgreSQL reachable at `TEST_DATABASE_URL` (defaults to `postgresql+psycopg://caw:caw@localhost:5432/caw_test`; the test database is dropped and recreated on every run, so never point it at real data). One way:

```powershell
docker run -d --name caw-dev-db -e POSTGRES_USER=caw -e POSTGRES_PASSWORD=caw -e POSTGRES_DB=caw -p 5432:5432 postgres:17-alpine
```

```powershell
cd apps/api; python -m venv .venv; .venv\Scripts\pip install -r requirements-dev.lock; .venv\Scripts\python -m pytest -q
```

Frontend type check and build:

```powershell
cd apps/web; npm ci; npm run typecheck; npm run build
```

Browser test (Playwright with the installed Microsoft Edge, no browser download). It needs the compose stack running on `http://127.0.0.1:8080` and signs in with `OWNER_EMAIL`/`OWNER_PASSWORD` from `.env` (or `E2E_EMAIL`/`E2E_PASSWORD`). It creates a fictional prospect each run, and the Phase 3 spec sends one fixture auto-reply through Mailpit and the IMAP fixture:

```powershell
cd apps/web; npm run e2e
```

`map.spec.ts` checks the Map page without searching; its live part (`E2E_MAP_LIVE=1`) really searches OpenStreetMap in Zürich and adds one shop. `outreach.spec.ts` saves an example-site link for one new fictional barber shop, prepares the WhatsApp message (the link is checked, never opened) and records it as sent. `barbers.spec.ts` runs the phone-and-visit workflow on three new fictional barber shops per run (no website, no email): calls, a visit, a follow-up on the Overview, a quote and an English proposal, and a shop that asks not to be contacted. `journey.spec.ts` runs the main demonstration (steps 1–9 above) through the interface on one new fictional garage per run, after `seed-demo`. Two specs are opt-in: the release review sweep (`E2E_REVIEW=1`: every page at 1280 px and 375 px, overflow, unlabelled controls, console errors, keyboard focus, proposal print view, error states; screenshots in `test-results/review/`) and the enabled website check.

To rehearse a fresh installation beside a running one, use another project name and ports, e.g. `$env:CAW_HTTP_PORT="18080"; $env:CAW_MAIL_UI_PORT="18025"; docker compose -p caw-clean up -d --build` (with `PUBLIC_BASE_URL` matching in that copy's `.env`), then point the tests at it with `E2E_BASE_URL`. Against a local HTTPS rehearsal with Caddy's internal certificate, also set `E2E_IGNORE_HTTPS_ERRORS=1`.

The enabled website check has its own spec, skipped by default. Start the stack with checks on, then run it with `E2E_SITECHECKS` set. It uses a fictional `.example` host, so no real site is contacted.

```powershell
$env:WEBSITE_CHECKS_ENABLED="true"; docker compose up -d api worker; cd apps/web; $env:E2E_SITECHECKS="1"; npx playwright test e2e/sitecheck.spec.ts
```

## Backup and restore

The `backup` tool service (postgres image, `tools` profile) writes dumps to `./backups` (git-ignored: dumps contain personal data). Each run is recorded and shown on **Data & backups** and **Diagnostics**.

```powershell
docker compose run --rm backup backup
```

The command prints the file name (`caw-YYYYMMDD-HHMMSS.dump`) and writes a `.sha256` file and a `.counts.json` file next to it. Then rehearse the restore: the dump is restored into a fresh scratch database, and the row counts of the key tables plus a hash of every suppression key must match.

```powershell
docker compose run --rm backup verify caw-YYYYMMDD-HHMMSS.dump
```

To restore onto a fresh installation, first stop the writers (`docker compose stop api worker`), then run the restore, which replaces the database:

```powershell
docker compose run --rm backup restore caw-YYYYMMDD-HHMMSS.dump --yes-replace-database
```

Then start the writers again (`docker compose up -d api worker`). Copy dumps off the machine, encrypted. When moving to another system instead, export the **Full data bundle** on Data & backups and import its suppressions first:

```powershell
docker compose exec api python -m app.cli import-suppressions /path/to/caw-full-json.json
```

## Repository layout

```
apps/api     FastAPI app, SQLAlchemy models, Alembic migrations, worker, CLI, tests
apps/web     Next.js App Router frontend
infra        Caddyfile, imap-fixture (local read-only IMAP server, development only)
fixtures     Fictional import file
docs         Architecture, data sources, email operations, security, verification
```
