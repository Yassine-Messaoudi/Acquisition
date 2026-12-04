# Deploying to a server

This guide takes the workspace from the local stack to one server on your own domain. The application side is prepared and rehearsed locally (see *What has been verified*). Everything that touches real accounts (server, domain, DNS, mail provider, the first real message) is done by you, and every step that sends or publishes something needs your explicit decision.

Nothing here sends mail. Live sending stays off until the Mail transport page shows every readiness item passing **and** you switch it on.

## 1. Before you start

- **A server** with Docker Engine and the Compose plugin (v2.24 or later, for `!override`), 2 GB RAM, 20 GB disk, a supported Linux. One owner account uses it; there is no multi-tenant mode.
- **A domain or sub-domain** you control, e.g. `caw.your-domain.example`, with a DNS `A` (and `AAAA` if you use IPv6) record pointing at the server.
- **Firewall**: inbound TCP 22 (SSH, preferably restricted to your IP), 80 and 443. Nothing else: the database, API and web containers are not published.
- **A mail provider** that offers authenticated SMTP submission and IMAP for the sending address, and lets you publish SPF, DKIM and DMARC for the sending domain. Decide this before going live; the app works without it (research, proposals, payments).
- **Somewhere off the server for encrypted backups** (another machine, or storage you control).

## 2. Configure

On the server, in a checkout of the repository:

```sh
cp .env.production.example .env.production
chmod 600 .env.production
```

Fill every value (the file explains how to generate each secret). Keep `MAIL_CREDENTIALS_KEY` with your backups: without it the stored mail passwords cannot be read, and the restored database will need them re-entered.

`.env.production` is ignored by git. Never commit it and never reuse the development `.env`.

## 3. Start

```sh
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.production up -d --build
```

What this does differently from development:

- `APP_ENV=production`. The API **and** the worker refuse to start with the development secret, a short `SECRET_KEY`, a non-https `PUBLIC_BASE_URL`, `OWNER_PASSWORD` set, a missing `MAIL_CREDENTIALS_KEY`, or development fault injection. Compose itself refuses when a required variable is empty.
- **HTTPS**: Caddy obtains and renews a certificate for `CAW_DOMAIN` (ports 80 and 443 must reach the server). It sends HSTS, forbids framing and limits request bodies to 10 MB. Cookies are `Secure`.
- **No mail sink, no IMAP fixture, no development owner, no demo seed**: `seed-demo` refuses in production, and fictional records can never be sent.
- The API documentation and schema (`/api/docs`, `/api/openapi.json`) are not served.
- New workspaces start with **sending globally paused**.

Check that everything is up:

```sh
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.production ps
curl -fsS https://caw.your-domain.example/api/health
```

To avoid repeating the three file arguments, define a shell alias (e.g. `alias cawc='docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.production'`). The commands below use `cawc`.

## 4. Create the owner

```sh
cawc exec api python -m app.cli create-owner --email you@your-domain.example
```

It asks for the password twice (at least 12 characters). Then sign in at `https://caw.your-domain.example`.

## 5. Set up the business (in the app)

1. **Setup → Sender identity**: legal name, trading name, postal address, From name and address. These appear in every message and proposal.
2. **Setup → Payment readiness**: how clients pay you; invoices with payment instructions cannot be issued until it is verified.
3. **Setup → Price book**: replace the starter values with yours. In particular, replace the starter **Tax treatment** text ("Not yet configured…"), which is English and is copied into every proposal.
4. **Sources**: record each data source and its permissions before importing anything. A source import never authorizes a message.

## 6. Connect the mail provider (no sending yet)

Follow [EMAIL_OPERATIONS.md](EMAIL_OPERATIONS.md) → *Sender setup*:

1. **Mail transport**: enter the provider SMTP and IMAP settings, the DKIM selector, and a **controlled test recipient**: a mailbox you own.
2. Publish SPF, DKIM and DMARC for the sending domain at your DNS host, then run the DNS check on the page.
3. Run the SMTP and IMAP connection checks.
4. **Send readiness test**: this sends **one real message** to your controlled test recipient only. Do it only when you have decided to. The app then needs the received copy's `Authentication-Results` (synchronized or pasted) to show DMARC pass with aligned DKIM covering the unsubscribe headers.
5. Only when every item passes does **Switch live sending on** become available. Switching it on is your decision; switching it off is always one click (and the global **Pause mail** in the top bar stops everything).

Start with a small daily limit (`MAIL_DAILY_LIMIT`, default 10) and the recipient-local send window.

## 7. Backups

The `backup` tool container writes dumps to `./backups` on the server:

```sh
cawc run --rm backup backup
cawc run --rm backup verify caw-YYYYMMDD-HHMMSS.dump
```

Schedule the backup on the host (the app cannot): for example a daily cron entry that runs the first command, then copies the dump, its `.sha256` and `.counts.json` **encrypted** off the server. Run `verify` regularly (weekly), and rehearse a restore on another machine at least once (see README → *Backup and restore*). Diagnostics and Data & backups warn when the last backup is older than 7 days or has never been verified.

Dumps contain personal data and the owner's password hash. Keep `MAIL_CREDENTIALS_KEY` and `.env.production` with them, separately encrypted.

## 8. Updates and rollback

```sh
cawc run --rm backup backup          # always first
git pull
cawc up -d --build                   # migrate runs before api/worker start
```

Migrations only move forward in normal operation. To roll back a failed update: check out the previous version, then restore the backup taken just before the update (`restore … --yes-replace-database`, with `api` and `worker` stopped), then start again.

## 9. Operating

- **Diagnostics** shows the worker heartbeat, queue states, mailbox synchronisation, backup age and the website-check mode.
- Logs: `cawc logs -f api worker proxy`.
- **Website checks** stay off (`WEBSITE_CHECKS_ENABLED=false`). If you enable them, first restrict the worker's outbound traffic to TCP 80/443 on public addresses at the host firewall.
- **Retention**: set the periods and their basis on Data & backups when you have decided them; nothing is deleted before that except expired export files and old security logs.

## What has been verified, and what has not

Verified locally on 2026-12-04: Compose validates the production override (only `db`, `migrate`, `api`, `worker`, `web` and `proxy`; production settings in every application container; ports bound as configured) and refuses to start when a required secret is missing. The worker now applies the same refuse-to-start checks as the API.

**Local production rehearsal** (separate Compose project, `CAW_DOMAIN=caw.localhost`, Caddy's internal certificate authority, generated secrets, torn down afterwards with its volumes): the stack starts with only the six production services; `/api/health` reports `production` over HTTPS; HSTS, CSP, Permissions-Policy and frame denial are sent; plain HTTP redirects to HTTPS; `/api/docs` and `/api/openapi.json` return 404; `seed-demo` refuses; `create-owner` works (a password piped from a Windows file no longer keeps a trailing carriage return, which the rehearsal caught); session cookies are `HttpOnly`, `Secure`, `SameSite=Lax`; mail starts paused and Mail transport lists exactly what is missing; a short `SECRET_KEY` makes both the API and the worker exit with the refusal message; the automated screen review (`review.spec.ts` with `E2E_IGNORE_HTTPS_ERRORS=1`) passed against it. Details in [VERIFICATION.md](VERIFICATION.md) → *Production rehearsal*.

Not verified, because it needs your accounts: a public certificate for a real domain, a real mail provider (SMTP, IMAP, DNS, DKIM/DMARC results), the readiness test and any real message, deliverability, the host firewall, scheduled backups and off-site copies, and behaviour under real data volumes.
