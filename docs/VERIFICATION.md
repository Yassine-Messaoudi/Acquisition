# Verification

Run on 2026-12-03 (Phases 0–3) and 2026-12-04 (Phase 4), Windows 11, Docker Desktop 29.9, Python 3.12, Node 24.

## Automated tests (`apps/api`, `pytest -q`): 145 passed

The map search added `test_osm.py` (4 tests). The contact log added `test_contactlog.py` (4 tests). The website check added `test_sitecheck.py` (15 tests). Phase 4 added `test_phase4.py` (18 tests). Phase 3 added `test_phase3.py` (20 tests); Phase 2 added `test_phase2.py` (26); the 58 Phase 0–1 tests still pass unchanged. Phase 3 tests use fakes for the provider SMTP, IMAP and DNS: no network, no real provider.

Against a real PostgreSQL 17 (`caw_test`, recreated per run).

| File | What it proves |
|---|---|
| `test_e2e_journey.py::test_main_journey` | Section 9 journey through the HTTP API: setup, import, research, eligibility, quote 975.00, send through the worker, reply, proposal acceptance requiring evidence, partial then full deposit with fees, time and expense, balance invoice, completion, contribution 951.00 and hourly figure; "not yet collected" equals the full contract before any payment and 0.00 at the end |
| `test_pricing_and_finance.py` (12) | Floor formula on unrounded Decimal, invalid denominator, budget below floor, discount below floor needs a decision, floats refused, turnover/scenarios never change the quote, turnover shape and perimeter constraints, invoice needs verified readiness, partial deposit with recipient fee, over-allocation/currency mismatch/refund, completion blocked while money is outstanding |
| `test_eligibility.py` (9) | DE public email alone blocked, consent works, withdrawal blocks; legitimate-interest style basis rejected in DE; FR missing relevance or notice; unknown jurisdiction research-only; US postal address; CH introduction allows one message only; source rights independent of permission; suppression beats everything; missing time zone |
| `test_outbox.py` (13) | Idempotent send reaches the transport once; uncertain outcome not retried; retryable backoff; hard bounce suppresses and policy block pauses the sender; opt-out cancels a queued follow-up and survives reimport; reply pauses a follow-up before transport and creates a task; edit after approval needs new review; global pause; competing workers cannot claim the same intent; lease recovery after transmission is uncertain; send window across a weekend and DST; real SMTP protocol (accepted, and connection dropped after DATA → unknown) |
| `test_phase2.py` (26) | **Scenarios**: toy service-capacity case gives 65205.00 / 115920.00 / 181125.00; a blank or absent price is `insufficient_inputs` with null outputs (never zero); reviews + headcount alone abstain (no turnover, no scenario created, preview insufficient); unknown tax basis blocks, tax-inclusive price needs an explicit VAT rate and then gives the same figures; unordered bundles are `invalid` and not re-sorted, and cannot be saved; inputs need evidence or a reason; working weeks cannot exceed the period; a half-year is not annualized; saved scenarios are immutable (SQL update rejected) and a revision supersedes. **Quote** identical with and without a scenario and a reported figure (same inputs). **Reported financials** keep entity, period, perimeter and origin; group total ÷ branches refused, same filing at another perimeter refused without a stated page/field; confidential accounts block filings but accept an owner statement; assumptions/benchmarks refused; reposts share an origin, independent disagreeing figures are both `conflicting` and nothing is averaged; partial year, unknown tax basis and stale period are flagged without changing the amount. **Evidence**: a contradicted problem earns 0 points until the contradiction is rejected, both kept; phone conflicts detected automatically, manual conflicts via the API; 200-day-old evidence flagged for recheck. **Qualification override** needs a reason and range, survives recalculation, keeps the computed value, is audited. **Scale** state needs a description. **Imports**: normalized-name and normalized-address duplicates flagged, not merged; registry id under another legal name flagged; in-file duplicates flagged; resolution requires a reason, link fills empty fields only, decisions audited and final; mapping profile reapplied by header set; `allowed_fields` drops unlisted columns; overdue source review warned. **Pricing** (`quote-calc-2`): fee base multiplier enters the floor denominator; warnings for no acquisition time, tax not configured, margin below target, zero hours; break-even job count. **Proposal versions**: v1 content unchanged after a price-book change and v2; SQL updates to proposal content or quote calculation rejected |
| `test_phase3.py` (20) | **Credentials**: passwords encrypted at rest, never in API output, blank keeps the stored value; unencrypted transport refused for a non-local host, and for the local fixture in production. **TLS**: a server without STARTTLS fails the SMTP probe and receives neither `AUTH` nor `MAIL FROM` (real socket). **Live gate** (production simulated): not configured → refused; all checks pass → ready but not enabled; owner enables → live; a connection change switches live off and invalidates every check; checks older than 30 days and consumer-mailbox senders block; fictional contacts are refused in production. **Readiness test**: sent only to the controlled recipient with both unsubscribe headers; Authentication-Results pass, DKIM `h=` not covering the unsubscribe headers fails, DMARC fail fails; the received copy completes the pending check and is never shown as a prospect reply; pasted headers must match the pending Message-ID. **DNS** with a fake resolver: pass, two SPF records, `+all`, more than 10 lookups, `p=none` warns, revoked DKIM, no selector unknown, lookup timeout unknown. **Parsing**: DSN hard/soft/policy, ARF, auto-reply vs human reply. **IMAP sync** (fake server): read-only commands only; reply, hard bounce, forged unmatched bounce, complaint, auto-reply and objection reply produce the right events and effects; the unmatched report suppresses nothing; transmission state unchanged; a second sync adds nothing; a UIDVALIDITY change with renumbered UIDs rescans without duplicating and the objection survives. **Effects**: one soft bounce does nothing, two pause the recipient (liftable with a reason), hard bounce is not liftable, policy bounce pauses the sender; a bounce naming another recipient is untrusted; a complaint cancels a queued follow-up to the same recipient before transport (race) and pauses the sender at the threshold. **Limits**: per-domain limit reschedules instead of sending, minimum interval holds the next message, provider limit caps policy. **Campaigns**: duplicate approve request returns the same result and 3 intents; daily cap spreads the third message to the next day; frozen set refuses added drafts; pause sends nothing, resume sends, cancel cancels the rest; unready drafts block approval with nothing partially scheduled; duplicate draft refused; cap above the sender limit refused; editing a draft after approval holds that message (`needs_review`) while the other is sent |
| `test_osm.py` (4) | OpenStreetMap faked (no network). Website classes: none, social/booking (Facebook, Instagram, Booksy…), listed. Search returns named places only (unnamed skipped), with way centres, street-first addresses in CH, counts and attribution; the query contains only the fixed category filter and the rectangle. A category outside the fixed list and an area larger than a city are refused **before any request**. Adding re-reads the places from the source (not from the browser), creates company, location (position, `osm_ref`, phone, time zone, website status), an **unverified** "no website" observation, a contact for a published email (primary), and one "OpenStreetMap (map search)" source with prospecting rights left *unknown*; adding again creates nothing; later searches link to the prospect; the prospects-on-map query colours them; malformed references refused. One search per 5 s per workspace. |
| `test_contactlog.py` (4) | Calls and visits: no answer moves *qualified* to *contacted* and sets the first-contact time; *call back* requires a date and creates a dated follow-up task; a later visit marks that task done; *interested* requires a note and moves to *replied*. Validation: unknown channel, a contact in the future, a past follow-up date, a contact belonging to another business. *Not interested* requires a reason and closes as lost. *Asked not to be contacted*: closes as lost, open follow-ups become not applicable (not done), the shop's email is suppressed, further outbound logs are refused while a contact they start is still recorded, and a **new address found later for the same shop is blocked** by email eligibility (`DO_NOT_CONTACT`). Erasure clears the note and the name of the person spoken to. |
| `test_sitecheck.py` (15) | A local HTTP server stands in for sites; fictional names resolve through an injected resolver and an injected dialer **asserts every connection goes to a vetted address**. Observations: redirect, title, contact page first among probes, email/phone links counted without storing the address, form counted (never submitted), `.pdf` and external links skipped, `/old` reported 404, 5 requests. Every request lacks Cookie/Authorization, sends `Accept-Encoding: identity`, and `HTTP(S)_PROXY` is ignored. **Every redirect hop re-checked**: metadata IP, private and IPv4-mapped loopback answers, port 8080, `file:`, embedded credentials, `metadata.google.internal` are all refused with only the first request made. **DNS rebinding**: a host that turns private between requests is refused on the second. Redirect loop stops after 3; body cap; gzip not decoded; non-HTML not parsed; timeout and unknown host reported as "not proof". **TLS**: an untrusted certificate and a certificate for another name on the same pinned address both fail verification; a trusted one succeeds. Requests refused while disabled, without a URL, for a blocked URL, for a source forbidding enrichment, and twice within 24 h. Worker runs the queue only when enabled; API, prospect detail and diagnostics; erasure deletes results |
| `test_phase4.py` (18) | **Reconciliation**: partial deposit with fees, refund, then reversal of a verified receipt. Settled drops to 237.50, the project returns to `planned`, the reconciliation is balanced (net cash 227.50) and the reversed entry is counted separately; an invoice with verified money cannot be voided; a voided issued invoice keeps its number. **Change request**: acceptance needs evidence; agreed total 1125.00; `change` draft invoice; the balance invoice stays 487.50; the contract total never changes. **Content**: logo needs a use basis, "not needed" needs a reason, and a refused edit does not consume the version; ready only when all required items pass. **Revisions**: one open round; round 3 refused, an unaccepted change request refused, an accepted one or an absorb reason allowed. **Milestones and handover**: order enforced; content, acceptance and final-payment gates; Acceptance cannot be skipped; 6 handover items listed; a care-plan decision without an active plan refused; completion ticks the milestone. **Care plan**: terms required; drafts never invoice; activation needs evidence; 3 periods give 3 draft invoices, idempotent on rerun; care invoices are outside the contract figures; an overage creates one task, needs an amount to bill, creates `care_extra` and closes the task; active terms frozen. **Timer**: single timer, pause accumulates, stop logs 30 min. **Expenses**: a prospect-only expense is counted once in economics. **Cohorts**: 13.00 h including the unconverted prospect's research, the double-linked entry counted once, contribution 480.00 = 36.92/h, too-small flag, invalid dimension refused. **Exports**: provenance and suppressions present, no secrets; CSV formula neutralized; a no-export source withheld; worker builds the job, download authenticated, another workspace gets 404; a stale lease is requeued. **Retention**: erasure keeps only the suppression and refuses clients; a policy needs a basis and erases only lost/archived prospects past the period; suppressions untouched; suppression import into another workspace adds, never weakens, and is idempotent. **API round trip** for project detail, milestone gate over HTTP, reconciliation, cohorts, retention (Idempotency-Key required), timer and backup diagnostics |
| `test_security_and_imports.py` (23) | URL guard on metadata, loopback, private, IPv6, mapped IPv6, schemes, credentials, ports, internal names, every resolved address and redirect hop; template escaping and header injection; missing facts never invented; auth and CSRF; workspace isolation; stale version conflict; login rate limit; unsubscribe GET safe / POST idempotent; import preview/commit/reimport/duplicates; prohibited source; email key keeps dots and plus tags; unknown stays unknown in the API; demo seed refuses to run twice |

## Frontend

- `npx tsc --noEmit`: no errors.
- `next build` (inside `docker compose build web`): succeeded.
- `npm run e2e` (Playwright 1.65, installed Microsoft Edge, headless, against the compose stack): **7 passed**, 3 opt-in skipped (the third is the live map search). `map.spec.ts`: the Map link, a Leaflet map with OpenStreetMap tiles, Switzerland selected, search disabled at country zoom ("Zoom in to a city"), enabled after jumping to Zürich, legend and filters, Moroccan cities offered. **Live map search (2026-12-05, `E2E_MAP_LIVE=1`)**: real OpenStreetMap data for central Zürich, 347 hairdressers & barbers (193 no website listed, 1 social only, 153 website listed) drawn in colour; one shop with no website listed added from the details panel, opened as a prospect, with the unverified OpenStreetMap observation on Evidence. The first live attempt failed because the public server answered "at capacity" (HTTP 502), which was then classified as busy with fallback to two other public instances; one later attempt found all unreachable and the page showed the "try again later" message; the next run passed. Earlier count: **6 passed** (including the full journey, see Release review, and `barbers.spec.ts`: three fictional barber shops with no website and no email imported from CSV, found with the *no link in source* filter, tap-to-call number shown, no answer → contacted, call back with a date, visit → interested → replied, quote and English proposal with no language selector, a dated follow-up with the shop name on the Overview, and a shop that asks not to be contacted: closed as lost, outbound logging locked to "they contacted me", a contact they start still recorded, no French switch), 2 skipped by design (review sweep and enabled website check, both run separately). Website tab: states that automated checks are off and offers no check button. The skipped `sitecheck.spec.ts` was run separately against the stack with `WEBSITE_CHECKS_ENABLED=true` and **passed**: a metadata-service URL is refused before queueing, and a fictional `.example` host is checked by the worker and shown as "host not found … not proof the site is absent". Its four test results were then deleted, the demo URL restored, and the stack set back to off. A race that let the Phase 4 spec skip itself (counting rows before the list loaded) was fixed. Phase 4 spec: the project page shows content, milestones, handover and care panels; the timer starts, appears in the top bar and is discarded; reconciliation and cohorts render; a suppressions export is built by the worker and offered for download; backup status is shown. Phase 3 spec: the Mail transport page shows the readiness checklist and the development notice and offers no live switch; on the Outbox, a fixture auto-reply goes through Mailpit and the IMAP fixture and appears as an `auto reply` event on the message; the Campaigns page loads. Phase 2 spec: It signs in, creates a fictional source and prospect, checks the empty calculator shows *insufficient inputs*, calculates quote v1, enters the toy scenario and sees 65205.00 / 115920.00 / 181125.00 with the planning label, saves it, records a legal-entity filing (shown as "not any single location's figure"), calculates quote v2 with an identical price, and checks that a qualification override without a reason is refused.

## Backup and restore (2026-12-04)

- `docker compose run --rm backup backup`: dump `caw-20261204-131510.dump`, 266,958 bytes. Counts: 2 suppressions, 7 source policies, 22 companies, 30 evidence, 105 audit events, schema `0005`.
- `docker compose run --rm backup verify caw-20261204-131510.dump`: ok. Restored into a fresh scratch database; counts and the suppression-key hash match. The same dump with a tampered counts file was refused ("restored counts differ").
- Fresh installation: a new `postgres:17-alpine` container on its own network, `restore … --yes-replace-database`, then the API image against it. `alembic current` = `0005 (head)`; the owner signed in with the original password; suppressions 2; evidence rows keeping their source policy 24. Both containers were then removed.

## Release review (spec §15), 2026-12-04

**Main demonstration in the browser** (`journey.spec.ts`, passed on the dev stack and on a fresh installation):
- Import a fictional CSV under the demo source; verify a dated observation; set the website status and research inputs; recalculate the qualification; record a FR permission basis.
- Quote the pilot site (975.00 EUR); compose, preview and send. The worker submits to Mailpit and the page shows *accepted by transport*.
- Ingest a synthetic reply; classify it *interested* in the Inbox; create a proposal, mark it sent, record acceptance with evidence.
- Issue the deposit; record a 200.00 receipt with a 4.00 fee, verify and allocate: 287.50 still owed, project *planned*. Record the rest: deposit met.
- Accept the content items (logo and images with a use basis); start the project; log 600 min.
- Draft, issue and settle the balance: nothing outstanding; economics 975.00 collected, 12.00 fees.
- After a reload every step is still there, including the sent message and the reply.

**Fresh installation**:
- A copy of the working tree with no `.env`, virtualenv, `node_modules` or data. `.env` comes from `.env.example` (only `PUBLIC_BASE_URL` changed to the other port).
- Started as compose project `caw-clean` on ports 18080/18025 beside the dev stack: migrations to `0006`, every service healthy in about 30 s (images partly from the local build cache, so not a cold download).
- `seed-demo`; then all browser specs passed (journey, Phase 2, 3, 4, website tab), and the review sweep found nothing beyond the two intentional 404s.
- The throwaway stack and its volumes were removed.

**Review sweep** (`review.spec.ts`, every page plus every prospect tab, at 1280 px and 375 px): no page overflow, no unlabelled controls, no console errors except the deliberate 404 checks, a visible focus on every keyboard stop, the proposal print view without app chrome, and "not found" messages for missing records. Fixed along the way:
- **Diagnostics crashed** (React error #31): Phase 4 had changed `backups` into an object, which the page still rendered as text. It now shows last backup, last restore check, pending exports and warnings.
- **After Send, the Messages tab stayed on "scheduled"** until a manual reload, although the worker had already submitted the message. The tab now refreshes while a send is due or in progress.
- Ten form controls without accessible names, some repeated on every row (price-book editor, outbox filter, quote quantities, proposal language, synthetic reply, allocation amount).
- Cards in grids misaligned by 16 px; cards directly after a grid touched it.
- Handover checkboxes took a full row, appearing above their labels; date inputs showed no keyboard focus.
- Qualification reasons cut off on phones; invoice numbers and dates broken across lines.
- Mail-problem tasks were labelled "reply needed". New ones are `mail_review`; existing rows keep their old label.
- Empty revision panel on finished projects; missing site icon (404 on every page); the Inbox still said IMAP sync was "not configured yet (Phase 3)".

Seen and left as is:
- The starter tax text ("Not yet configured: confirm VAT…") is English and appears in French proposals until the owner replaces it in Setup. The accepted demo proposal is frozen with it.
- Older demo projects marked completed before milestones existed still show every milestone as *todo*.

## Manual browser checks, Phase 4 (built-in browser, through the proxy)

- **Project page** (an older project with no checklist): the "no checklist" notice shows (fixed: it first said "0 outstanding"). Adding a logo request works; accepting it without a use basis shows the error inline. Marking "Build" done before earlier milestones shows the order error. The timer started, appeared in the top bar with a running clock, and "Stop and log" logged 1 min and refreshed the page.
- **Reports**: the cohort table shows 23 prospects with "small sample" and rates; the tabs switch dimension.
- **Data & backups**: "Prepare" on the full bundle → worker built it (273 rows, 42 tables). The download is an attachment and contains no `password_hash`, `token_hash` or `smtp_password_enc`. The retention table and the real backup and restore-check status are shown.
- **Payments**: the EUR reconciliation is balanced on the dev data.
- **Mobile width (375 px)**: no page-level horizontal overflow; wide tables scroll inside their frame.
- Layout fix after review: content intake and change requests now use the full width (the half-width table was cramped).

## Compose stack (Phase 3 rebuild)

- `docker compose up -d --build`: `migrate` exited 0, database at revision `0004`; `imap-fixture` running; worker synchronizing every 30 s.

## Manual browser checks, Phase 3 (built-in browser, through the proxy, local sink and fixture only)

- Outbox → Local test mail → Reply: delivered to Mailpit, synchronized over IMAP, shown as `human reply` on the message.
- Soft bounce twice → recipient paused (`repeated_soft_bounce`, `paused`); a complaint then made it permanent (`complaint`, `all_marketing`) and paused the sender (threshold 1).
- `docker compose restart imap-fixture` (new UIDVALIDITY) → Sync now: 4 messages, all `duplicate_after_rescan`; rescans 1; nothing reprocessed.
- Provider fields pointed at `mailpit`/`imap-fixture`: Check SMTP and Check IMAP pass (summaries say "no TLS: local fixture only"); the readiness test reached the fixture mailbox and completed as **fail** (no Authentication-Results), which is the correct local result. A non-local host with security `none` was refused (`tls_required`). No password appeared in any response.
- Campaign with 3 drafts: the suppressed recipient showed as Blocked with its reason and Approve was disabled; after "Remove drafts that are not ready" and approval, the uncertain-delivery fixture recipient became `delivery_unknown` (not retried) and the next message waited for the 120 s minimum interval.

Defects found and fixed during Phase 3 verification: a new transport row had no security defaults before its first flush (422); development DSN/ARF fixtures used a `text/` report part that the parser ignored; polite objections ("Please remove me…") were classified as human replies; plaintext IMAP was refused for the local fixture; the probe summary claimed TLS and login when neither happened.

## Compose stack (Phase 2 rebuild)

- `docker compose up -d --build`: `migrate` exited 0 and the database is at revision `0003`; `/api/health` ok.

## Compose stack (Phase 0–1)

- `docker compose up -d --build` with a fresh `.env`: db, mailpit, api (healthy), worker, web, proxy running; `migrate` exited 0.
- `GET /api/health` → `{"status":"ok","env":"development"}`; `/login` → 200 through the proxy.
- `docker compose down` then `up -d`: 16 prospects before and after (volume persists).
- `docker compose run … -e APP_ENV=production api python -c "from app.main import create_app; create_app()"` → `RuntimeError: Refusing to start in production: SECRET_KEY must be … PUBLIC_BASE_URL must use https://…`.

## Manual browser run (built-in browser, through the proxy)

Signed in as the development owner, ran `seed-demo`, then:

1. Uploaded the fixture CSV → preview: 4 new, 0 conflicts → committed.
2. Garage Martin (fictif): research inputs saved, observation added and verified, website status "search found none"; qualification showed concrete problem 0/40 until evidence was verified (correct abstention).
3. Recorded the FR relevant-B2B basis → contact eligible.
4. Quote: pilot site → 975.00 EUR (list 750.00 below floor; floor used, margin 26.7 %).
5. Draft blocked with "Needs information" until facts were filled; then "Ready to send"; Send → message captured by Mailpit with `List-Unsubscribe` and `List-Unsubscribe-Post`.
6. Synthetic reply ingested → human reply, automation paused; classified interested.
7. Proposal v1 → v2 (v1 superseded), print view, marked sent, accepted with evidence → project *planned* with deposit invoice draft.
8. Deposit issued; 200.00 (fee 4.00) recorded, verified, allocated → project stays *planned*; 287.50 (fee 4.00) → deposit met → *ready*.
9. Active; 1,200 min logged; 12.00 expense; client review; balance invoice issued; allocation to the already-paid deposit invoice refused ("exceeds the invoice's outstanding amount"); allocated to the balance invoice; completed.
10. Realized economics: net sale 975.00, fees 12.00, expenses 12.00, **contribution 951.00 EUR, 20.00 h, 47.55 EUR/h**. Reports showed the funnel with the small-sample warning.
11. `GET /u/<token>` returned 200 and created no suppression.
12. Prospect and project pages at 375 px width: no horizontal overflow.

Defects found during the run and fixed: sent drafts still showed "Ready to send" with an editable preview; the client proposal listed internal list prices above a different total; "outstanding" ignored draft invoices; allocation defaulted to a fully paid invoice; wide tables overflowed the page; diagnostics mail badge was empty and old worker heartbeats accumulated; signature repeated the business name.

## Manual browser checks, Phase 2 (built-in browser, through the proxy)

1. Imports: a fictional CSV with `GARAGE MARTIN (FICTIF)` (same normalized name as an existing record) and `3 av. Fictive` (same normalized address as an existing record) → preview 2 conflicting + 1 new, each with the existing candidate shown. After commit: "Same as existing" with a reason → *linked existing*; "Ignore row" → *ignored*. An older batch reopened from the history shows its unresolved rows.
2. Prospect → Commercial: the reported 2024 figure shows *stale* with "Historical value for 2024; stale for current use. The reported amount is not changed or inflated."; the calculator lists every missing input; the saved scenario row shows its outputs and "Planning scenario based on listed assumptions".

Defect found and fixed: after committing an import, the page crashed (the commit response lacks the mapping-card fields). The response is now merged into the preview, and the mapping card only renders when its data is present.

## Production rehearsal (2026-12-04, local HTTPS, nothing sent)

Separate Compose project `caw-prod` with `docker-compose.prod.yml`, a generated env file (random secrets, never printed), `CAW_DOMAIN=caw.localhost`, `PUBLIC_BASE_URL=https://caw.localhost:18443`, bound to 127.0.0.1. Torn down with `down -v` and the env file deleted afterwards.

| Check | Result |
|---|---|
| `docker compose config` with an empty `SECRET_KEY` | refused by Compose |
| Services started | only `db`, `migrate`, `api`, `worker`, `web`, `proxy` (no Mailpit, no IMAP fixture) |
| Certificate | Caddy issued one from its internal CA for `caw.localhost` |
| `GET /api/health` over HTTPS | `{"status":"ok","env":"production"}` |
| Response headers | HSTS, Content-Security-Policy (frame-ancestors none), Permissions-Policy, X-Frame-Options, no `Server` |
| Plain HTTP | 308 to HTTPS |
| `/api/docs`, `/api/openapi.json` | 404 |
| `python -m app.cli seed-demo` | refused in production |
| `create-owner` then sign in | works; cookies `HttpOnly; Secure; SameSite=lax`. First attempt failed: the password piped from a Windows file kept a trailing CR. Fixed in `cli.py`, stack recreated, passed. |
| Diagnostics / Mail transport | production, mail paused, readiness lists the missing identity, SMTP, IMAP, DNS and test items |
| `SECRET_KEY=short` | API and worker both exit 1 with the refusal message |
| `E2E_REVIEW=1 E2E_IGNORE_HTTPS_ERRORS=1 E2E_BASE_URL=https://caw.localhost:18443` review sweep | 1 passed; only the two deliberate 404 console errors |

Not covered: a public ACME certificate, a real domain and DNS, a real mail provider, the readiness test, firewall rules, scheduled backups.

## Not verified (production dependencies)

- **Any real provider.** SMTP submission, IMAP login and TLS certificates of a real provider; real DNS lookups for a real domain; real Authentication-Results and DKIM signing of the unsubscribe headers; real DSN/ARF formats from major providers (fixtures follow the RFCs); deliverability. Phase 3 is not production-certified until the owner authorizes a readiness test to a controlled recipient on the deployed instance.
- The live gate was exercised with production settings simulated in tests, not on a deployed production instance.
- HTTPS deployment, real domain, secure cookies over TLS.
- Scheduled backups and off-site encrypted copies: the operator runs them; nothing on the host schedules them.
- Retention periods for research data in a real deployment: unset by design until the owner decides them.
- Website checks against **real** websites: none was fetched; only a local server and a fictional host. Real TLS chains, real redirects and real page markup are unverified.
- Egress firewall for the worker: not configured by the compose file; the operator's job if checks are enabled on a server.
- Behaviour under other browsers than Edge/Chromium.
- Accessibility audit and screen-reader pass.
- Legal accuracy of the rule packs: they are summaries to be reviewed by a competent adviser, not legal advice.
