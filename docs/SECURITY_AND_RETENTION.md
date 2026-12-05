# Security and retention

## Access

- One owner account per installation. Passwords: Argon2id, minimum 12 characters.
- Sessions are server-side rows; the browser holds an HttpOnly `caw_session` cookie (SameSite=Lax, Secure in production) valid 12 h (`SESSION_HOURS`).
- CSRF: a separate readable `caw_csrf` cookie must be echoed in `X-CSRF-Token` on every non-GET request.
- Login rate limit: 5 failed attempts per email address in 15 minutes (`LOGIN_MAX_FAILURES`).
- Workspace isolation on every query; another workspace's id returns 404.
- Optimistic concurrency: edits carry `version`; a stale version returns 409 instead of overwriting.
- Database triggers make saved revenue scenarios, proposal content and quote calculations immutable; a direct SQL update is rejected.
- Import conflict decisions, qualification overrides, manual evidence conflicts and scenario saves are audited with the operator's reason.
- Security headers: `X-Content-Type-Options`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`; Caddy drops the `Server` header.
- Only the proxy (127.0.0.1:8080) and Mailpit UI (127.0.0.1:8025) are published, both on loopback.

## Secrets

- `.env` is git-ignored; `.env.example` contains placeholders only.
- Production refuses to start when `SECRET_KEY` is the development value or shorter than 32 characters, `PUBLIC_BASE_URL` is not https, `OWNER_PASSWORD` is set, `MAIL_CREDENTIALS_KEY` is missing, or development fault injection is configured.
- Provider SMTP/IMAP passwords are stored encrypted with `MAIL_CREDENTIALS_KEY` (Fernet, AES-128-CBC + HMAC). Outside production a key is derived from `SECRET_KEY`. They are write-only in the API (only a stored/not-set flag is returned), never logged, and an unreadable value fails safe (nothing is sent).
- Mail connections use TLS 1.2+ with certificate verification; STARTTLS is never downgraded; credentials are never sent without TLS. Unencrypted connections are accepted only for the local fixtures outside production.
- Only the owner can switch live sending on; any connection change switches it off. Readiness checks never issue `MAIL FROM`; the only message sent outside the outbox is the operator-triggered readiness test to the operator's own controlled recipient.

## Untrusted content

- Imported text, inbound mail and operator input are stored as text. Templates escape HTML; header fields reject line breaks (header injection).
- Inbound mail bodies are sanitized before display; links are not followed; attachments are never opened.
- The mailbox is read with `EXAMINE` and `BODY.PEEK[]` only: nothing is moved, deleted or marked as read.
- Delivery reports and complaints act only when they reference a Message-ID the workspace really sent **to the same recipient**. Forged or unmatched reports are kept for review with no effect, so a third party cannot suppress or pause arbitrary addresses.
- Spreadsheet formula prefixes in imports are flagged and stored as text.
- Proposal HTML is rendered server-side from a frozen snapshot with every value escaped.

## Fetch boundary

Website checks are **off** unless `WEBSITE_CHECKS_ENABLED=true`. When off, nothing fetches prospect sites (the worker skips the queue and the API refuses requests).

The policy (`url_guard.py`): http/https only, no credentials in URLs, ports 80/443 only, no internal host names (`localhost`, `*.internal`, metadata names), and every resolved address must be public. Loopback, private, link-local (including 169.254.169.254), multicast, reserved, IPv4-mapped IPv6 and unique-local addresses are rejected.

The fetcher (`sitecheck.py`), run only by the worker:
- **Pinned connection**: connects to an address the policy just approved, so there is no second, unchecked DNS lookup. TLS still verifies the certificate against the host name.
- **Redirects**: followed by hand, at most 3; every hop and every probed internal link goes through the full policy again, so a DNS answer that changes between requests is caught.
- **Bounds**: GET only, at most 7 requests per check, 1 s apart; 10 s per operation and 30 s per check; 512 KB body; compressed bodies are never decoded; one check per host per 24 h (`WEBSITE_CHECK_MIN_HOURS_PER_HOST`).
- **Nothing forwarded**: a fixed set of headers. No cookies, authorization or proxy variables (`http.client` ignores `*_PROXY`; tested). No form submission, no sign-in, no JavaScript.
- **What is stored**: the outcome, status, redirect chain, title (≤ 200 characters), contact routes as kinds and counts (email addresses are not stored), and the probed paths with their status. Results are deleted when the prospect is erased.
- **Permissions**: refused when the company's source is prohibited or forbids enrichment.

Not done by the application: network egress filtering. If checks are enabled on a server, firewall the worker to outbound TCP 80/443 on public addresses as a second layer.

The Diagnostics page still offers a URL check that makes no request.

### Map search (OpenStreetMap)

The API calls configured public Overpass endpoints (`OSM_OVERPASS_URL`, HTTPS, fixed) with a query built only from a fixed category filter and the map rectangle: no workspace data, names or contacts are sent. The browser loads map tiles from `tile.openstreetmap.org`, which sees the viewed area and the user's IP address. Results are open data (ODbL) and are stored only when the owner adds a place; a missing website tag is recorded as an unverified observation, never as a verified fact.

## Backups

`docker compose run --rm backup backup | verify <file> | restore <file> --yes-replace-database` (see README). Dumps go to `./backups` (git-ignored) with a SHA-256 file and key-table counts, including a hash of every suppression key. `verify` restores into a fresh scratch database and refuses a mismatch. A restore onto a new PostgreSQL server was rehearsed on 2026-12-04: owner login, suppressions and source provenance were intact.

Dumps contain personal data and the password hash of the owner: encrypt them and keep them off the machine. The app shows the backup age and the last restore check; it cannot run a backup itself.

## Exports

- Built by the worker; downloadable only by the signed-in owner of the workspace (another workspace gets 404). Every download is audited.
- Never exported: password hashes, sessions, encrypted mail credentials, unsubscribe token hashes, idempotency receipts, raw inbound message bodies.
- The prospects CSV withholds rows whose source policy says `perm_export = no` and labels the rest with their permission.
- CSV cells starting with `= + - @`, tab or carriage return are prefixed with `'` (plain negative numbers are left alone).

## Retention (Data & backups page)

Each class runs only when the owner sets a period and records the basis; the worker applies it daily, and "Apply now" runs it on demand. Every run is recorded with its counts.

| Data class | Default | Effect |
|---|---|---|
| Prospects that did not become clients (lost/archived, no project) | off | erasure: contact identities, evidence values/excerpts, address, phone, notes, message bodies and draft fields removed; funnel counts kept |
| Bodies of received emails | off | body replaced by a removal note; sender, date, classification kept |
| Raw CSV rows from imports | off | raw row cleared; identity key kept so reimports still deduplicate |
| Login attempts and ended sessions | 90 days (engineering default) | deleted |
| Generated export files | 7 days (engineering default) | file content deleted; job record kept |

Never removed by retention: **suppressions** (the minimal record that keeps a person from being contacted again), the **audit trail**, and **financial records** (proposals, invoices, payments, contracts: configure their retention with an adviser).

**Erasure on request**: the prospect page offers *Erase…* with a reason. It can keep a suppression for the address (recommended for a removal request), refuses while messages are pending, and refuses for clients (contract and payment records must stay).

Still undecided (no default on purpose): periods for research data, inbound bodies, delivery events, readiness checks and the audit trail.
