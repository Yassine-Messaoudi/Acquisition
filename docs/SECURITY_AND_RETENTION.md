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

Manual until Phase 4:

```powershell
docker compose exec -T db pg_dump -U caw -d caw -Fc > caw-backup.dump
```

Store the dump encrypted outside the machine. Restore has not been rehearsed yet; Phase 4 adds a documented and tested restore, including suppression history.

## Retention decisions (current)

| Data | Current behaviour | Decision still needed |
|---|---|---|
| Prospects that never replied | kept | review period before deletion (Phase 4 job) |
| Suppressions | kept indefinitely (needed to honour opt-outs) | none |
| Inbound messages (replies, bounces, complaints) | kept with the thread or as review items | retention period |
| Delivery events, readiness checks, mailbox sync state | kept | retention period |
| Audit events | kept | retention period |
| Import files | only parsed rows are stored, not the raw file | none |
| Sessions, login attempts | expire by time; rows not yet purged | purge job (Phase 4) |

No retention job runs yet; nothing is deleted automatically.
