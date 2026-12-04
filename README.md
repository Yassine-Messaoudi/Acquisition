# Client Acquisition Workspace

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
5. **Messages** → create a draft, fill the facts in your own words, preview, **Send**. The worker submits it to Mailpit; check http://localhost:8025.
6. In the conversation, open "Development: simulate an inbound reply", ingest a fictional reply, classify it as interested in **Inbox**.
7. **Proposals** → create a version, print view, mark as sent, record acceptance with evidence → a project is created.
8. **Projects** → issue the deposit invoice, record a partial payment (gross + fee), verify, allocate; the project stays *planned* until the deposit is met, then becomes *ready*.
9. Activate, log time and expenses, draft and issue the balance invoice, record and allocate the final payment, mark completed. **Reports** shows the realized contribution.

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
- `APP_ENV=production`: the API refuses to start with the development secret, a non-https `PUBLIC_BASE_URL`, `OWNER_PASSWORD` set, or dev fault injection. It also requires `MAIL_CREDENTIALS_KEY` (a Fernet key). Live sending stays off until every item on the Mail transport page passes (SMTP, IMAP, DNS, an authenticated test message to your own mailbox) **and** the owner switches it on. Create the owner with `python -m app.cli create-owner --email you@yourdomain`. See [docs/EMAIL_OPERATIONS.md](docs/EMAIL_OPERATIONS.md).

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
