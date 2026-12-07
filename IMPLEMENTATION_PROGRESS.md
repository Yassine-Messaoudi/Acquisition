# Implementation progress

Last updated: 2026-12-07.

## Current phase

**Phases 0–4 are done locally.** Phase 3 (controlled production mail) passes every local check, but it is **not production-certified**: no real provider, DNS or authentication result has been tested. Phase 4 adds delivery operations and learning; its backup was restored onto a fresh PostgreSQL server. Optional website inspection is built, **off by default**, and has been tested only against a local server. Phase 5 starts only after real operator use.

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

### Phase 4 — Delivery operations and learning

- **Reconciliation**:
  - A verified entry can be **reversed** with a reason (e.g. a returned transfer). It stays in the ledger, and its allocations stop counting toward settlement and contribution.
  - Draft invoices, and issued invoices with no verified money, can be **voided** with a reason. The invoice number stays used.
  - The Payments page has a per-currency reconciliation: gross − withheld fees = net received, refunds, allocations, and invoice settlement. It shows a "balanced" check (receipts allocated − refunds allocated = invoices settled), unallocated money and overdue invoices. Currencies are never summed.
- **Change requests**:
  - Proposed → accepted (with acceptance evidence), declined or withdrawn.
  - Agreed total = proposal contract + accepted changes; the accepted proposal is never modified.
  - A priced acceptance drafts a `change` invoice and a task. The balance invoice covers the proposal only.
- **Content intake**:
  - Five default items are seeded when a proposal is accepted.
  - Images and logos need a recorded use basis before acceptance; "not needed" needs a reason.
  - `ready → active` needs content ready or an audited reason to start anyway.
- **Revision limits**: the allowance comes from the proposal snapshot. One open round at a time. A round beyond the limit needs an accepted, unused change request or an absorb reason.
- **Milestones**:
  - Done in order; `not_applicable` needs a reason. "Acceptance" and "Final payment" cannot be skipped.
  - Gates: Content ready (content), Acceptance (the client's acceptance evidence), Final payment (nothing left to collect), Launch / handover (handover completed), Care (maintenance decision).
  - Project tasks and due dates.
- **Handover**:
  - Checklist: domain and hosting owner, access confirmed, backup location, guide delivered, client acceptance, and the care decision (a care plan must be active).
  - Completing it ticks the "Launch / handover" milestone.
- **Care plans**:
  - Written duties, response expectation, included minutes, exclusions, cadence, price, renewal and cancellation terms, and who owns the subscriptions. Activation needs agreement evidence; active terms are frozen.
  - The worker (hourly, idempotent) drafts one invoice per period plus a review task, never charging anything.
  - Support time over the allowance creates a decision task. The decision is bill separately (draft `care_extra` invoice), absorb, or scope change, always with a reason.
  - Care invoices are kept out of the build-contract figures.
- **Timer**:
  - One server-side timer per user: start from a project or prospect, then pause, resume, stop (logs an actual time entry) or discard.
  - It is shown in the top bar on every page and survives reloads.
- **Expenses**: categories and evidence notes. A prospect-only expense is an acquisition cost and is counted once in project economics and cohorts.
- **Cohort report** (Reports page):
  - By acquisition channel, niche, market or first-contact month: per-prospect funnel counts with their denominator; "too small for rates" under 10 and "small sample" under 30.
  - Contribution per currency. Hours include unconverted prospects, and a time entry linked to both prospect and project counts once.
  - Missing time and cost warnings; demo records can be excluded.
- **Exports**:
  - Background jobs (worker, `SKIP LOCKED`, lease, 3 attempts), with an authenticated download and SHA-256.
  - Full JSON bundle (`caw-export/1`) with source policies, provenance columns, every suppression and the schema revision. No password hashes, sessions, mail credentials or unsubscribe token hashes.
  - Prospects CSV: withholds rows whose source forbids export and states the export permission of the rest.
  - Suppressions CSV and ledger CSV. CSV cells are neutralized against spreadsheet formulas.
  - CLI `import-suppressions` brings a bundle's suppressions into another workspace and never weakens an existing one.
- **Retention**:
  - Per data class; every class is off until the owner sets a period **and** a basis. Two technical defaults apply: export files after 7 days, security logs after 90 days.
  - Preview, apply now (idempotent request), and a daily scheduled run.
  - **Prospect erasure** (also manual, from the prospect page) removes contact identities, evidence values, addresses, notes and message bodies, and keeps anonymous funnel counts. It can add a suppression. Clients (anything with a project) are refused.
  - Suppressions, audit trail and financial records are never removed.
- **Backup and restore**:
  - `docker compose run --rm backup backup | verify | restore`: pg_dump custom format, SHA-256, key-table counts plus a hash of every suppression key.
  - `verify` restores into a fresh scratch database and compares; `restore` refuses without `--yes-replace-database`.
  - Runs are recorded in `backup_runs`; Diagnostics and Data & backups warn when there is no backup, it is older than 7 days, it has not been checked, or the last check failed.
- **Website check** (optional, `WEBSITE_CHECKS_ENABLED`, off by default):
  - The worker checks the saved URL once: HTTP answer, redirects (up to 3, each one re-vetted), HTTPS with a verified certificate, page title, visible contact routes (contact page, number of email and phone links, forms) and up to 3 internal links tested for 404/410.
  - At most 7 GET requests, a 512 KB uncompressed body cap, a 30 s deadline, and one check per site per day.
  - The connection goes to the address the policy approved (no second DNS lookup) while TLS still checks the host name. No cookies, authorization or proxy settings are sent, and forms are never submitted.
  - Refused for sources that forbid enrichment. Email addresses found on the page are counted, not stored.
  - Results are dated observations with their limits stated; a timeout or unknown host is "not proof the site is absent". Erasing a prospect deletes its check results.
- **UI**:
  - Project page panels: content, milestones, revisions, change requests, invoices (void), payments (reverse), acceptance and handover, care plans, and expense categories.
  - New **Data & backups** page; reconciliation on Payments; cohorts on Reports; timer bar; erase and timer on the prospect page.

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

## Map with OpenStreetMap search (2026-12-05)

- **Map page** (Leaflet, OpenStreetMap tiles): country and city pickers (CH, FR, DE, AT, BE, NL, LU, IT, ES, PT, GB, IE, MA, TN, DZ), 13 fixed business types, *Search this area* when zoomed to about a city. Red = no website listed, orange = social/booking page only, green = website listed, grey = not checked; own prospects drawn with a dark ring. Filters per colour, hide already added; details panel (phone, address, hours, website, link to OpenStreetMap); add one or up to 50 at a time; results list sorted red first.
- **Backend** (`osm.py`, migration `0008`: `locations.latitude/longitude/osm_ref`, unique per workspace): Overpass queries built only from a fixed filter and the rectangle; area and result caps; one search per 5 s; busy public servers skipped in order; adding re-reads the places from OpenStreetMap and stores an unverified "no website" observation and an "OpenStreetMap (map search)" source (ODbL, prospecting rights left for the owner to decide).
- Verified: pytest 145 passed (4 new in `test_osm.py`), `tsc` clean, `npm run e2e` 7 passed / 3 opt-in skipped; live search in Zürich passed (see VERIFICATION.md).
- Limits: OpenStreetMap coverage varies by country and town (dense in Switzerland and Germany, thinner in some places); "no website listed" is a lead, not proof; the public Overpass servers are shared and sometimes busy. Manually added and CSV-imported prospects have no map position.

## Map redesign and new look (2026-12-06)

- **Map**: full-height map with a right-hand panel (can be hidden): place search box (any city, town or postcode in the chosen country, via OpenStreetMap Nominatim, 1 request/s, `GET /map/place`), then collapsible sections *Selected shop*, *Find businesses*, *Show on the map* (counts per colour), *My list*, *Results*. Nearby shops are grouped into numbered circles whose ring shows the red/orange/green/grey share; clicking one zooms in. *Clean* (muted) or *Colour* map style. Repeat searches of the same or a smaller area are answered from a 30-minute cache.
- **Whole app**: new theme (white sticky sidebar grouped Find / Reach / Deliver / Settings with icons, sticky top bar, cards with shadows, restyled tables, forms, buttons, badges and tabs); on phones the sidebar becomes a scrolling strip.
- Verified: pytest 147 passed, `tsc` clean, pages checked by hand in the browser at 1440 px and 375 px (Overview, Prospects, prospect detail, Map, Projects, Setup; no sideways overflow). **Not run**: `npm run e2e` (the specs sign in with `OWNER_PASSWORD` from `.env`, which no longer matches the account).

## Premium interface and motion (2026-12-06)

Frontend only: no API, model, rule or security change.
- **Design system** (`globals.css`): light and dark themes (saved per browser, system default, no flash on load), neutral palette with one accent, 4 px spacing, 6–12 px radii, tabular figures, motion tokens (`--d-*`, `--ease-*`); every animation honours `prefers-reduced-motion`.
- **Motion primitives** (`src/motion`): counting numbers, sliding indicators (sidebar, tabs), skeletons that only appear when loading lasts, entrance helpers. CSS and two small hooks; no animation library added.
- **Shell**: collapsible sidebar (remembered, tooltips when collapsed) with a sliding active marker; breadcrumb top bar with mail mode, timer, theme switch and environment; command palette (Ctrl+K / Cmd+K) for pages and a few workspace actions; off-canvas navigation on phones; page entrance transitions.
- **Map**: full-screen map with a floating discovery dock, a status bar showing real elapsed time, a business inspector (digital presence with the "lead, not proof" note, contact, research, source, actions) and a sortable results drawer that only draws the rows in view. Discovery sequence: eased camera move (interrupted by any drag; markers hidden during long flights), dashed outline of the exact searched area while OpenStreetMap answers, markers emerging outward from the centre, an animated summary of the real counts. Selecting pulses the marker once; saving a business (after the server confirms) settles a ring on it, updates the counts and offers Open prospect. Phones: bottom sheets, the search sheet steps aside after results.
- **Map points**: leads (no website, social page only) are larger shadowed dots drawn on top; businesses with a website or unchecked are small and slightly see-through. Groups are white bubbles with the total, a ring showing the mix and a red tab counting businesses without a website; groups without any lead are dimmed. Saved prospects that overlap when zoomed out share one dark numbered marker (names on hover, click to zoom). Clean map: OpenStreetMap tiles softened to near-grey (light theme) or inverted into a dark map (dark theme), still the same tiles and attribution, no other tile provider. The Clean filter is applied tile by tile and the half-pixel tile overlap only on fractional screen scaling, which removes the faint grid lines.
- **Overview**: key figures, the acquisition pipeline from `/reports/funnel` (operational counts, percentages of prospects recorded), follow-ups and tasks, proposals, money due, mail needing attention, delivery deadlines.
- Verified: pytest 148 passed, `tsc` clean, production build in Docker; every page checked at 1440 px for its heading, overflow and errors; map layout checked for overlapping panels at 1920×1080, 1440×900, 1280×800, 1024×768, 768×1024 and 390×844; discovery, selection, save and filter flows exercised in the browser with fictional search replies (no OpenStreetMap or database writes); one real Zürich search (425 results). **Not run**: `npm run e2e` (fails at sign-in: `OWNER_PASSWORD` in `.env` does not match the account); its map checks were replayed by hand in the signed-in browser. Most visual checks were made with the browser pane in the background, so motion smoothness and frame rate were not measured.
- Not done: self-hosted Geist/Inter font files (the stack falls back to Segoe UI Variable on Windows), opportunity scores inside the map inspector (the map endpoints do not return them).

## WhatsApp messages (2026-12-07)

- **What**: a new prospect tab *WhatsApp*. The owner saves the link to the example website they built for the business, picks a template (first message or follow-up; English, French or German, suggested from the country), and the text is filled with the business name, town, that link and the owner's name. *Open in WhatsApp* opens the owner's own WhatsApp (`wa.me`) with the text; *Record as sent* adds a WhatsApp entry to the contact log with a follow-up date. Nothing is sent by the app.
- **Decision**: the app does not generate websites. A demo-page generator was built and removed the same day at the owner's request (they build the sites themselves); it was never committed.
- **API**: `GET /opportunities/{id}/whatsapp` (mobile number, suggested language, owner name, saved link, objection), `PUT /opportunities/{id}/example-link` (http/https only, ≤ 500 characters), `GET/POST/PUT/DELETE /message-templates` (6 defaults seeded once per workspace; unknown placeholders refused; delete archives). Audited.
- **Data**: migration 0009: `message_templates`, `opportunities.example_link`, `locations.mobile` and `locations.opening_hours` (now stored when a map result is added). Erasure clears all three fields.
- Verified: pytest **156 passed** (6 new in `test_whatsapp.py`; the map add test now checks mobile and hours); `npm run test:unit` 11 passed (4 new for the message helpers); `tsc` clean; `npm run e2e` **8 passed, 3 opt-in skipped** (new `outreach.spec.ts` on a fictional shop). The tab was checked in the browser at desktop width.
- **Not verified**: a real WhatsApp chat (the link was checked, never opened).

## Contact priority on the map (2026-12-07)

- **What**: every business in a map search gets a contact priority from 0 to 100, from plain rules over the facts OpenStreetMap lists (`apps/web/src/lib/leadscore.ts`). No AI, no API key, computed in the browser. It says who to check first, not who will buy.
- **Rules**: no website or only a social/booking page +40 (not checked +15); mobile number +25 (landline only +10); email +15; opening hours +12; street address with postcode or town +8. A business with a website listed keeps a quarter of its other points (at most 15). Mobile numbers are recognised per country (the 15 countries the map offers) after normalising `0…`, `00…` and `+…` forms; a number with another country's code is read with that country's rules.
- **Where**: results sorted by priority by default (saved prospects last); Priority column with a WhatsApp mark for mobiles; *Top 20* in the results dock and in Filters (the 20 unsaved businesses to contact first, also on the map); inspector section *Contact priority* listing each rule that counted; *WhatsApp* button (opens a chat with `wa.me`, sends nothing) when the number is a mobile.
- **Backend**: map search results also return a separate `mobile` number when OpenStreetMap tags one besides the main phone (`osm.py`); additive field, no migration.
- **Owner password**: new operator command `python -m app.cli set-owner-password --email …` (asks for the password, never takes it as an argument; 12-character minimum; signs out every open session). `OWNER_PASSWORD` in `.env` only creates the development owner when no account exists.
- Verified: `npm run test:unit` 7 passed (new, Node's built-in test runner, no dependency); pytest 150 passed (1 new for the mobile field, 1 for the password command); `tsc` clean; `npm run e2e` **7 passed, 3 opt-in skipped**, the first full run since the redesign (it includes the new map, Overview and priority checks). Real Zürich search in the browser: 393 results, ranking, Top 20 (20 rows), inspector breakdown and WhatsApp link checked.
- Limits: the score only sees what OpenStreetMap lists; it cannot know reviews, how busy a shop is, or whether a "mobile" really uses WhatsApp.

## Clientward redesign: light-first, map-centred (2026-12-06)

Frontend only: no API, model, rule, security or mail change. Three structurally different concepts were drawn first (editorial rail, floating command bar with contextual inspector, split workspace) and compared at 1440 px; the command-bar concept was built.
- **Direction**: light-first architectural palette (ivory `#F5F4EF`, white surfaces, charcoal `#17191D`, one blue accent `#155DFC`, muted `#68707C`, hairline `#E3E4E0`) with a designed dark theme. Light is now the default; dark is kept per browser. Typography: Geist Sans and Geist Mono from the `geist` npm package (served by Next.js with the app, no request to a font CDN).
- **Shell**: 68 px charcoal navigation rail (expands to 232 px and remembers it), tooltips when collapsed, sliding active marker, grouped sections; the top bar is hidden on the map page (shown on phones); off-canvas rail on phones.
- **Map engine**: Leaflet replaced by **MapLibre GL JS 5** with **OpenFreeMap** vector tiles (Positron style). Reason: a properly styled light and dark map without CSS inversion or filters, sharp at any zoom, GPU clustering. OpenFreeMap needs no key or account, has no usage limits or fees and allows commercial use; it has **no SLA and may stop at any time** (it can be self-hosted, or another vector style URL can be set in `mapview.tsx`). Attribution shown on the map: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors (compact on narrow screens). Both themes recolour the style's layers (`setPaintProperty`), no image filter.
- **Map layout**: one floating command bar (place, country, business type, Filters, Discover); places and filters open as popovers; an inspector appears only when a business is selected (identity, digital presence with the "lead, not proof" note, contact, opportunity record from `/opportunities/{id}` for saved prospects: points, coverage, next action, stage, evidence/contact counts; source; actions); a results dock with collapsed, medium and expanded states, synchronised with the markers. The status chips step below the bar when the map is too narrow for both.
- **Motion**: discovery (camera move, outline of the searched area while the server answers, markers growing in once, counted totals), marker selection (one halo), saving (a ring settles only after the server confirms). Nothing animates continuously; counts and timings are real; `prefers-reduced-motion` removes the movement.
- **Overview**: editorial briefing (one sentence from real counts, five figures, tasks beside the pipeline, then proposals, money, mail and deadlines in ruled columns). **Prospects**: one "ledger" surface (filter toolbar, table with the map's colour dots for website status and a points meter, range footer); other list tables share its row style. **Reports**: funnel drawn as proportional bars (counts, not rates).
- **Robustness**: an unexpected `/opportunities/{id}` reply no longer breaks the map page; app pages have an error boundary with Try again / Reload.
- Dependencies: added `maplibre-gl` 5 (BSD-3-Clause) and `geist` (SIL OFL 1.1); removed `leaflet` and `@types/leaflet`.
- Verified: pytest 148 passed; `tsc` clean; production build (`next build` in the Docker image) compiled; all 15 pages checked at 1920, 1440, 1280, 1024, 768 and 390 px for a heading, no sideways page overflow and no error box (wide tables scroll inside their card on phones); map flows exercised in the browser with fictional search replies faked in the page (no OpenStreetMap request, no database write): city pick, discovery, clusters, real-click selection, inspector, add as prospect, dock states, filters, dark theme, phone bottom sheet. **Not run**: `npm run e2e` (sign-in uses `OWNER_PASSWORD` from `.env`, which does not match the account; at the end of this session Docker Desktop had also stopped, so the stack was down). The e2e specs were updated for the new map and Overview structure but have not passed a run.
- Not measured: animation frame rate (most checks ran with the browser pane in the background).

## Calls & visits, English only (2026-12-05)

For the owner's own first use: local shops (barbers and similar) with no website, mostly without a published email, reached by phone or in person.
- **Contact log** (`contactlog.py`, migration `0007`, prospect tab *Calls & visits*): channel (phone, visit, text, WhatsApp, social, other), who started it, outcome, person spoken to, note, follow-up date. Outcomes move the pipeline (attempt → contacted, interested → replied, not interested → lost with the reason); follow-ups become dated tasks shown on the Overview with the shop's name and an overdue mark. *Asked not to be contacted* is permanent: lost, open follow-ups not applicable, email suppressed, email eligibility blocks any address of that shop (`DO_NOT_CONTACT`), and only inbound contacts can be logged. Included in exports; erasure clears notes.
- **English only**: the French switch is removed; drafts, follow-ups, replies and proposals are created in English with no language selector; API defaults are English. The messaging tab is now *Emails*.
- Fix: the Overview task list showed "not applicable" tasks; it now shows only open ones.
- Verified: pytest 141 passed (4 new in `test_contactlog.py`), `tsc` clean, `npm run e2e` 6 passed / 2 opt-in skipped (new `barbers.spec.ts`). The rebuilt dev stack migrated to `0007`.

## Deployment prepared (2026-12-04, not deployed)

- `docker-compose.prod.yml` (production override: required secrets, no mail sink or fixture, migrate before start, ports 80/443), `infra/Caddyfile.prod` (automatic HTTPS, HSTS, CSP, 10 MB body limit), `.env.production.example`, `docs/DEPLOYMENT.md` (server to first readiness test, backups, updates, rollback).
- The worker now refuses weak production settings like the API; the API schema/docs are not served in production; `create-owner` strips a trailing CR from a piped password.
- Rehearsed locally over HTTPS on `caw.localhost` (see docs/VERIFICATION.md → Production rehearsal). After it: pytest 137 passed, `tsc` clean, `npm run e2e` 5 passed / 2 opt-in skipped on the rebuilt dev stack.
- Not done, needs the owner: a server, domain, DNS, public certificate, mail provider, the readiness test, host firewall and scheduled off-site backups.

## Verified commands and results — Phase 4 (2026-12-04)

Release review (same day, spec §15): see docs/VERIFICATION.md → Release review.

| Command | Result |
|---|---|
| `npx playwright test e2e/journey.spec.ts` | **passed** on the dev stack and on a fresh installation (compose project `caw-clean`, ports 18080/18025) |
| `npm run e2e` | **5 passed**, 2 opt-in skipped |
| `E2E_REVIEW=1 npx playwright test e2e/review.spec.ts` | no findings at 1280/375 px; fixes listed in VERIFICATION (Diagnostics crash, Messages refresh after Send, unlabelled controls, layout and focus) |
| `.venv/Scripts/python -m pytest -q` | **137 passed** |

Website check addition (same day):

| Command | Result |
|---|---|
| `alembic upgrade head` / `downgrade 0005` / `upgrade head` / `alembic check` on a scratch database | clean; `0006` adds `website_checks` |
| `.venv/Scripts/python -m pytest -q` | **137 passed** (15 new in `test_sitecheck.py`) |
| `npm run e2e` (checks off, the default) | **4 passed**, 1 skipped (the enabled-check spec) |
| `E2E_SITECHECKS=1` spec against the stack with `WEBSITE_CHECKS_ENABLED=true` | **passed**: the metadata-service URL is refused before queueing; a fictional `.example` host is checked by the worker and shown as "host not found … not proof the site is absent". The stack was then switched back to the default (off) |

| Command | Result |
|---|---|
| `alembic upgrade head` / `downgrade 0004` / `upgrade head` / `alembic check` on a scratch database | round trip clean; no model drift |
| `.venv/Scripts/python -m pytest -q` (apps/api) | **122 passed** (18 new in `test_phase4.py`; journey test now performs content intake) |
| `node node_modules/typescript/bin/tsc --noEmit -p .` (apps/web) | no errors |
| `npm run e2e` (apps/web, Edge) | **3 passed** (new `phase4.spec.ts`) |
| `docker compose up -d --build` | `migrate` → revision `0005`; worker runs exports, care periods, retention |
| `docker compose run --rm backup backup` | 266,958-byte dump, SHA-256 and counts recorded |
| `docker compose run --rm backup verify <dump>` | restore check ok: counts and suppression-key hash match; a tampered counts file was reported as a mismatch |
| Restore of that dump onto a **new PostgreSQL 17 container** + the API image | `alembic current` = `0005 (head)`; owner login ok; 2 suppressions, 7 source policies, 24 evidence rows with their source policy |
| Browser (built-in, through the proxy) | see docs/VERIFICATION.md |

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
- Browser automation covers the main demonstration journey (`journey.spec.ts`), the Phase 2 commercial path and Phase 4 screens; the release-review sweep is opt-in (`E2E_REVIEW=1`).
- **Backups are operator-run** (no scheduler on the host); the app warns when they are missing or stale. Encryption and off-site copy of the dump are the operator's job.
- **Website checks** have only been tested against a local server and a fictional host; no real website has been fetched. When enabled on a server, an egress firewall for the worker is still the operator's job: the compose file does not restrict outbound traffic.
- **Retention periods** for research data, inbound bodies and import rows are deliberately unset: they need the owner's purpose and, where relevant, advice. Financial-record retention is not automated at all.
- Care-plan periods are generated for at most the 12 latest periods; a voided period invoice is not recreated automatically.
- Cohort "niche" uses the location's activity text as recorded (lower-cased); inconsistent spellings make separate cohorts.
- Scenario models are limited to two (service capacity, transactions × average sale); others need their own validated model.
- Mapping profiles match on the exact header set; a renamed column needs a new profile.
- The interface is English only by decision (2026-12-05). The French dictionary and French templates remain in the code but are not offered.
- Phone and in-person contact is recorded, not regulated: the app applies its email rules (permission, suppression) only to email. Check your local rules for business calls and visits yourself.

## Next runnable milestone

Phase 5 (spec §14.7) is driven by real operator use: measure bottlenecks first. Nothing of Phases 0–4 remains to build.

Before relying on live mail: deploy over HTTPS, set `MAIL_CREDENTIALS_KEY`, configure the provider on the Mail transport page, run the checks, and — only with the owner's explicit authorization — send the readiness test to a controlled recipient.
