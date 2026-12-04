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

No component fetches prospect websites in Phases 0–1. `url_guard.py` defines the policy for any future fetcher and is tested now: http/https only, no credentials in URLs, ports 80/443 only, no internal hostnames (`localhost`, `*.internal`, metadata names), and every resolved address of every redirect hop must be public (loopback, private, link-local incl. 169.254.169.254, IPv4-mapped IPv6 and unique-local are rejected). The Diagnostics page offers a check that makes no request.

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
