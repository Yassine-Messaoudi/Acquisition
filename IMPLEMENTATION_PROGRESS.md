# Implementation progress

Last updated: 2026-12-03.

## Current phase

**Phases 0–3 are done locally.** Phase 3 (controlled production mail) passes every local check; it is **not production-certified**: no real provider, DNS or authentication result has been tested. Next runnable milestone: **Phase 4** (see the end of this file).

## Completed capabilities

### Phase 0 — Foundation
- Monorepo: `apps/api` (FastAPI 0.165, SQLAlchemy 2.1, Alembic 1.20, psycopg 3, Python 3.12), `apps/web` (Next.js 16.5, React 19.3, TypeScript 5.9), `infra/Caddyfile`, `docker-compose.yml`.
- Lockfiles: `apps/api/requirements.lock`, `apps/api/requirements-dev.lock`, `apps/web/package-lock.json`.
- One migration (`0001_phase_0_1_schema`) for the ~45 canonical tables.
- Single-owner login: Argon2 password hashing, server-side sessions, HttpOnly session cookie, CSRF header check on every non-GET, login rate limit.
- Development owner bootstrap from `.env`; production owner via `python -m app.cli create-owner`.
- Health endpoint, Diagnostics page (DB, worker heartbeats, mail mode, outbox states, limits, what is not configured).
- Production fails closed on insecure configuration; live sending stays disabled in production until Phase 3.

### Phase 1 — First complete business slice
- CSV import with dry-run preview, automatic column mapping (FR/EN aliases), UTF-8/Windows-1252, `;`/`,`, duplicate and conflict detection (no merge on name alone), fill-empty-only updates, source-policy gate.
- Companies, establishments, contacts, evidence with verification, website status, turnover observations with shape/perimeter constraints (unknown stays unknown).
- Qualification rubric 1 with per-component explanation; it is labelled as internal prioritization, never a probability.
- Editable, versioned price book; deterministic Decimal quote with the viable-floor formula, rounding step, discount reasons and explicit below-floor decision.
- Market rule packs FR/DE/CH/US, contact permission bases, eligibility evaluated independently from source rights and transport readiness; suppression wins.
- Composer with the four playbook templates (FR/EN), missing facts never invented, status Ready to send / Needs information / Blocked / Scheduled / Sent / Delivery unknown.
- Durable outbox: idempotent send (logical key + Idempotency-Key), leases with SKIP LOCKED, send-window by recipient time zone (DST/weekends), retry with backoff, `delivery_unknown` never auto-retried, hard bounce suppresses, policy block pauses the sender, global pause.
- Real SMTP submission to Mailpit with `List-Unsubscribe` and `List-Unsubscribe-Post` (RFC 8058); public unsubscribe page (GET shows, POST suppresses).
- Synthetic inbound replies (development), classification, a reply pauses all queued non-reply messages on the thread and creates a task; opt-out suppresses and cancels.
- Immutable proposal versions with print view, sent/accepted/declined with evidence, acceptance creates the project, milestones and the deposit invoice.
- Invoices (deposit/balance) issuable only when payment readiness is verified; payment ledger with gross/fee/net, verification, allocation, refunds, over-allocation refusal; deposit gating (planned → ready).
- Project states, deposit waiver with audited reason, completion blocked while money is outstanding unless a reason is recorded.
- Time entries (with audited edits), direct expenses, realized contribution per currency and per actual hour; funnel report labelled as operational counts.
- Fictional demonstration seed with 12 cases covering the failure paths.

### Phase 3 — Controlled production mail (local verification only)
- Mail transport page: per-sender provider SMTP/IMAP settings, passwords encrypted with `MAIL_CREDENTIALS_KEY` and write-only, TLS 1.2+ with verification, STARTTLS never downgraded, plaintext only for local fixtures outside production.
- Diagnostics without sending: SMTP probe (no `MAIL FROM`), IMAP `EXAMINE`, SPF/DKIM/DMARC/MX checks; readiness test message to the operator's controlled recipient, evaluated from Authentication-Results and DKIM `h=` coverage of the unsubscribe headers (from the synchronized mailbox or pasted headers).
- Readiness checklist tied to a configuration fingerprint and a 30-day validity; production dispatch needs every item to pass and the owner's live switch; any connection change switches live off. Development always uses the sink.
- Limits: per sender, per recipient domain, per workspace and per campaign, minimum interval, provider limit as a ceiling; reserved under a PostgreSQL advisory lock; full limits reschedule.
- Campaigns: frozen draft sets, readiness precheck for all, daily-cap spreading, pause/resume/cancel, idempotent approval.
- Read-only IMAP sync in the worker: UIDVALIDITY/UID tracking with safe rescans; replies, auto-replies, objections, DSN (hard/soft/policy/other) and ARF complaints matched to real attempts and recipients; effects (suppress, pause recipient, pause sender, tasks); unmatched or forged reports go to review with no effect; delivery events kept apart from transmission state; liftable temporary pauses.
- Local test path: `imap-fixture` compose service (read-only IMAP over Mailpit) and Outbox "Local test mail" fixtures (reply, auto-reply, objection, hard/soft/policy bounce, complaint).
- Migration `0004`.

### Phase 2 — Better research and commercial decisions
- Imports: saved mapping profiles reapplied by header set; normalized name/address and registry-id duplicate detection; in-file duplicates; audited per-row resolution (separate / same as existing / ignore) with reasons; `allowed_fields` per source; overdue source review warned on import and in eligibility; past batches reopenable.
- Evidence: freshness (90-day recheck) and automatic or operator-marked conflicts, shown on the Evidence tab; contradicted evidence earns no qualification points.
- Reported financials (`financials.py`): only filings, authorized owner statements and published figures; derived values refused; confidential accounts protected; reposts vs independent sources; conflicts shown side by side; partial/stale/unknown-tax warnings; UI form with all fields.
- Planning scenarios (`scenarios.py`): two explicit models, low/base/high with evidence or reasons per input, unknown ≠ zero, ordered outputs, explicit VAT conversion, live preview, immutable saved versions with revision history.
- Qualification rubric 2: operator overrides with required reason, computed value kept, audited; commercial profile with scale state.
- Pricing `quote-calc-2`: payment-fee base multiplier, warnings (margin below target, zero hours, no acquisition time, tax not configured), optional break-even; price-book editor can add/remove items with a price reason.
- Migrations `0002` (schema) and `0003` (database immutability for scenarios, proposal content and quote calculations).
- Playwright test of the Phase 2 commercial path with the installed Edge.

## Verified commands and results — Phase 3 (2026-12-03)

| Command | Result |
|---|---|
| `apps/api: .venv\Scripts\python -m pytest -q` | 104 passed (84 existing + 20 Phase 3) |
| `alembic upgrade` / `downgrade -1` / `upgrade`, then `alembic check` | clean |
| `apps/web: tsc --noEmit` | no errors |
| `docker compose up -d --build` | migrate exited 0; DB at revision 0004; imap-fixture running |
| `apps/web: npm run e2e` | 2 passed (Phase 2 path; Phase 3 readiness page and fixture auto-reply through Mailpit → IMAP → outbox event) |
| Browser: reply, soft bounces, complaint, UIDVALIDITY restart, local readiness test, campaign approval | as expected; 5 defects found and fixed (see docs/VERIFICATION.md) |

Phase 3 completion criteria, locally: sender configuration and policy checks pass against the local fixtures and fail where they must (the auth test fails without Authentication-Results; production refuses without every item). Integration tests cover duplicate requests (`test_campaign_freezes…`, Phase 1 idempotency), suppression races (`test_complaint_suppresses_and_reaching_threshold…`), replies and rescans (`test_imap_sync_…`), invalidation (`test_invalidated_approval_inside_campaign…`, `test_live_gate…`), ambiguity (unmatched and mismatched reports, `delivery_unknown`) and timezone behaviour (`test_send_window_skips_weekend_and_handles_dst`, campaign day spreading). **The "configured environment" criterion is not met**: no real provider has been configured or tested.

## Verified commands and results — Phase 2 (2026-12-03)

| Command | Result |
|---|---|
| `apps/api: .venv\Scripts\python -m pytest -q` | 84 passed (58 existing + 26 Phase 2) |
| `apps/web: npx tsc --noEmit` | no errors |
| `docker compose up -d --build` | migrate exited 0; DB at revision 0003; web build succeeded |
| `apps/web: npm run e2e` | 1 passed (toy scenario 65205.00/115920.00/181125.00 in the UI, identical quote before/after, override needs a reason) |
| Import duplicate review in the browser | flagged, linked and ignored as chosen; one crash found and fixed |

Phase 2 completion criteria: review/headcount fixtures abstain (`test_reviews_and_headcount_abstain`); reported financials keep entity, year and perimeter (`test_reported_financials_retain_entity_year_and_perimeter`); missing inputs stay unknown (`test_missing_price_stays_unknown_not_zero`); a scenario does not change an otherwise identical quote (`test_quote_unchanged_by_scenarios_and_reported_turnover`, and the Playwright test); proposal versions stay immutable (`test_proposal_versions_stay_immutable`).

## Verified commands and results — Phases 0–1 (2026-12-03)

| Command | Result |
|---|---|
| `apps/api: .venv\Scripts\python -m pytest -q` | 58 passed |
| `apps/web: npx tsc --noEmit` | no errors |
| `apps/web: npx next build` | build succeeded, 16 routes |
| `docker compose up -d --build` from a fresh `.env` | all services healthy; migrate exited 0 |
| `docker compose exec api python -m app.cli seed-demo` | 12 cases created |
| Main workflow in the browser (import → research → eligibility → quote → send → reply → proposal → partial/full deposit → time/expense → balance → completion → report) | completed; contribution 951.00 EUR, 20.00 h, 47.55 EUR/h |
| Mail in Mailpit with `List-Unsubscribe` + `List-Unsubscribe-Post` | present |
| `GET /u/<token>` | 200, no suppression created |
| `docker compose down` then `up -d` | 16 prospects before and after |
| API start with `APP_ENV=production` and dev secrets | refused with the listed problems |
| Mobile width (375 px) prospect and project pages | no horizontal overflow |

Details: [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Remaining blockers and known gaps

- **Production mail not certified.** The adapters, checks and gate exist and pass locally, but no real provider, real DNS, real TLS certificate or real Authentication-Results has been exercised. Certification needs the owner's explicit authorization for one readiness test to a controlled recipient on a deployed instance. Local Mailpit success is not production certification.
- DSN/ARF parsing follows the RFCs and was tested with fixtures; real provider formats (non-standard bounces) may land in review rather than being classified.
- The opt-out reply detector recognises common English and French phrasings at the start of a reply; anything else is a human reply for the operator to reclassify.
- **Browser automation covers the Phase 2 commercial path only.** The full Phase 1 journey is covered at API level by `test_main_journey` and was run manually in a browser.
- **Backups/restore** are manual (`pg_dump`) until Phase 4; restore has not been rehearsed.
- Scenario models are limited to two (service capacity, transactions × average sale); others need their own validated model.
- Mapping profiles match on the exact header set; a renamed column needs a new profile.
- Many secondary UI strings in the new panels are English-only.
- **Exports, retention jobs, change requests, care plans**: Phase 4.
- Website checks perform no network requests; only URL safety validation exists.
- Some secondary UI strings are English-only; the FR/EN switch covers the navigation and shell.

## Next runnable milestone: Phase 4

Delivery operations and learning (spec §14.6): reconciliation of partial payments and refunds, change requests, content intake, revision limits, milestones, handover, care plans, cohort reporting, exports with provenance, data retention, and backup/restore proven on a fresh installation (including suppression history).

Before relying on live mail, independently of Phase 4: deploy over HTTPS, set `MAIL_CREDENTIALS_KEY`, configure the provider on the Mail transport page, run the checks, and — only with the owner's explicit authorization — send the readiness test to a controlled recipient.
