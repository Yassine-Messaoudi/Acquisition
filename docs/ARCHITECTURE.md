# Architecture

## Shape

One operator, one workspace, one origin.

```
browser ──► proxy (Caddy :8080) ──► /api/*, /u/*  ──► api (FastAPI :8000) ──► db (PostgreSQL)
                                └─► everything else ─► web (Next.js :3000)
worker (python -m app.worker) ──► db, SMTP (Mailpit in development)
```

- **api** is the only component that writes business data. Every write goes through a domain function in `apps/api/app/*.py`, records an audit event and commits once.
- **worker** is a loop: heartbeat, recover expired leases, claim one due send intent with `FOR UPDATE SKIP LOCKED`, run send-time checks, submit, record the outcome. It sleeps 2 s after work and 5 s when idle. Several workers can run; claims cannot overlap.
- **web** is a client-rendered App Router app. It never holds secrets; it calls `/api/v1` with the session cookie and echoes the CSRF cookie in `X-CSRF-Token`.
- **migrate** runs `alembic upgrade head` and the development owner bootstrap, then exits; `api` and `worker` start only after it succeeds.

## Modules (apps/api/app)

| Module | Responsibility |
|---|---|
| `config.py` | Settings; `production_problems()` stops a production boot |
| `db.py`, `models.py` | Engine/session; 45 tables, UUID keys, `version` columns for optimistic concurrency |
| `auth.py` | Owner account, Argon2, sessions, CSRF, login rate limit |
| `shared.py` | Domain errors, audit, Decimal helpers (floats refused), currency list, email key, header-break guard |
| `imports.py` | CSV decode/parse/map/normalize, mapping profiles, preview (dry run), commit, normalized-name/address and registry duplicate planning, audited conflict resolution, allowed-field enforcement |
| `evidence.py` | Evidence freshness (90-day recheck window) and conflict detection (single-valued claims, opposing claims, operator-marked groups) |
| `financials.py` | Reported-turnover rules: allowed sources, derived values refused, confidential accounts, origin/repost handling, conflicts, warnings |
| `scenarios.py` | Planning-scenario models, validation (unknown ≠ zero, ordered outputs, explicit VAT conversion) and immutable saved versions |
| `qualification.py` | Rubric 2 (contradicted evidence earns nothing; overrides need a reason and keep the computed value) and next-action rules |
| `pricing.py` | Viable-floor formula (`quote-calc-2`: fee base multiplier), rounding, discount and below-floor rules, margin/hours/tax warnings, optional break-even |
| `eligibility.py` | Rule packs, permission bases, the eligibility decision, transport status |
| `templates.py` | Playbook templates, footer, rendering with escaping; missing fields raise instead of being invented |
| `outreach.py` | Drafts, composer state, approval/freeze, send intents, cancel, suppression, thread pause |
| `dispatch.py` | SMTP transport with phases, claim/prepare/submit/record outcome, lease recovery |
| `inbox.py` | Inbound sanitize, classify, match to thread, effects (pause, suppress, task) |
| `commerce.py` | Price book versions, quotes, proposals, projects, invoices, payments, allocations, time, expenses, economics |
| `url_guard.py` | Destination policy for any future website fetch (no fetching exists) |
| `api.py`, `main.py` | HTTP layer, error mapping, security headers, public unsubscribe |
| `bootstrap.py`, `cli.py`, `worker.py` | Workspace init, starter price book, demo seed, CLI, worker loop |

## Canonical tables (grouped)

- **Access**: `workspaces`, `users`, `sessions`, `login_attempts`, `audit_events`, `api_idempotency_receipts`, `worker_heartbeats`.
- **Setup**: `sender_businesses`, `payment_readiness`, `market_rule_packs`, `price_books`, `price_book_versions`, `price_book_items`.
- **Sources and research**: `source_policies`, `import_batches`, `import_rows`, `import_mapping_profiles`, `companies` (legal entity), `locations` (establishment), `contacts`, `evidence`, `turnover_observations`, `revenue_scenarios`, `opportunities`, `qualification_runs`.
- **Commercial**: `quote_versions`, `quote_items`, `proposals`, `projects`, `invoices`, `payment_entries`, `payment_allocations`, `tasks`, `time_entries`, `expenses`.
- **Outreach**: `contact_permissions`, `eligibility_reviews`, `suppressions`, `unsubscribe_tokens`, `threads`, `drafts`, `message_versions`, `message_approvals`, `send_intents`, `send_intent_history`, `send_attempts`, `inbound_messages`.

Every business table carries `workspace_id`; every query filters by the principal's workspace, and `get_owned()` turns another workspace's id into 404.

## State machines (separate on purpose)

- Opportunity research state, sales stage and website status are independent fields.
- Send intent: `needs_review → scheduled → claimed → dispatching → accepted_by_transport | delivery_unknown | rejected_retryable → (scheduled) | rejected_permanent | canceled`.
- Proposal: `draft → sent → accepted | declined | expired`, older versions `superseded`.
- Project: `planned → ready → active → client_review → completed`, with `paused` and `cancelled`; `planned → ready` happens only when the deposit is settled or waived with a reason.
- Invoice: `draft → issued → void`; "paid" is derived from allocations, never stored.
- Payment entry: `unverified → verified | rejected`.

## Important tradeoffs

- **Synchronous SQLAlchemy** rather than async: one operator, simple transactions, and `SKIP LOCKED` claims are easier to reason about.
- **Outbox in PostgreSQL** rather than a queue service: one durable source of truth for what was approved, attempted and accepted.
- **No ORM-level soft magic**: money is `Numeric` + `Decimal` end to end; the API serializes money as strings.
- **Frontend types are hand-written `any` at the edges for now**; `npm run gen:api` can generate types from `/api/openapi.json` when the API stabilizes.
- **Forward-only migrations**: `0001` (Phases 0–1), `0002` (Phase 2 tables and columns), `0003` (immutability triggers).
- **Immutability in the database, not only in code**: triggers reject any update to a saved revenue scenario, to a proposal's content (snapshot, rendered HTML, hash, totals, version) and to a quote's calculation (inputs, breakdown, floor, final price, calc version). Status changes remain possible.
