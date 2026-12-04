# Verification

Run on 2026-12-03 (Phases 0–3) and 2026-12-04 (Phase 4), Windows 11, Docker Desktop 29.9, Python 3.12, Node 24.

## Automated tests (`apps/api`, `pytest -q`): 122 passed

Phase 4 added `test_phase4.py` (18 tests). Phase 3 added `test_phase3.py` (20 tests); Phase 2 added `test_phase2.py` (26); the 58 Phase 0–1 tests still pass unchanged. Phase 3 tests use fakes for the provider SMTP, IMAP and DNS: no network, no real provider.

Against a real PostgreSQL 17 (`caw_test`, recreated per run).

| File | What it proves |
|---|---|
| `test_e2e_journey.py::test_main_journey` | Section 9 journey through the HTTP API: setup, import, research, eligibility, quote 975.00, send through the worker, reply, proposal acceptance requiring evidence, partial then full deposit with fees, time and expense, balance invoice, completion, contribution 951.00 and hourly figure; "not yet collected" equals the full contract before any payment and 0.00 at the end |
| `test_pricing_and_finance.py` (12) | Floor formula on unrounded Decimal, invalid denominator, budget below floor, discount below floor needs a decision, floats refused, turnover/scenarios never change the quote, turnover shape and perimeter constraints, invoice needs verified readiness, partial deposit with recipient fee, over-allocation/currency mismatch/refund, completion blocked while money is outstanding |
| `test_eligibility.py` (9) | DE public email alone blocked, consent works, withdrawal blocks; legitimate-interest style basis rejected in DE; FR missing relevance or notice; unknown jurisdiction research-only; US postal address; CH introduction allows one message only; source rights independent of permission; suppression beats everything; missing time zone |
| `test_outbox.py` (13) | Idempotent send reaches the transport once; uncertain outcome not retried; retryable backoff; hard bounce suppresses and policy block pauses the sender; opt-out cancels a queued follow-up and survives reimport; reply pauses a follow-up before transport and creates a task; edit after approval needs new review; global pause; competing workers cannot claim the same intent; lease recovery after transmission is uncertain; send window across a weekend and DST; real SMTP protocol (accepted, and connection dropped after DATA → unknown) |
| `test_phase2.py` (26) | **Scenarios**: toy service-capacity case gives 65205.00 / 115920.00 / 181125.00; a blank or absent price is `insufficient_inputs` with null outputs (never zero); reviews + headcount alone abstain (no turnover, no scenario created, preview insufficient); unknown tax basis blocks, tax-inclusive price needs an explicit VAT rate and then gives the same figures; unordered bundles are `invalid` and not re-sorted, and cannot be saved; inputs need evidence or a reason; working weeks cannot exceed the period; a half-year is not annualized; saved scenarios are immutable (SQL update rejected) and a revision supersedes. **Quote** identical with and without a scenario and a reported figure (same inputs). **Reported financials** keep entity, period, perimeter and origin; group total ÷ branches refused, same filing at another perimeter refused without a stated page/field; confidential accounts block filings but accept an owner statement; assumptions/benchmarks refused; reposts share an origin, independent disagreeing figures are both `conflicting` and nothing is averaged; partial year, unknown tax basis and stale period are flagged without changing the amount. **Evidence**: a contradicted problem earns 0 points until the contradiction is rejected, both kept; phone conflicts detected automatically, manual conflicts via the API; 200-day-old evidence flagged for recheck. **Qualification override** needs a reason and range, survives recalculation, keeps the computed value, is audited. **Scale** state needs a description. **Imports**: normalized-name and normalized-address duplicates flagged, not merged; registry id under another legal name flagged; in-file duplicates flagged; resolution requires a reason, link fills empty fields only, decisions audited and final; mapping profile reapplied by header set; `allowed_fields` drops unlisted columns; overdue source review warned. **Pricing** (`quote-calc-2`): fee base multiplier enters the floor denominator; warnings for no acquisition time, tax not configured, margin below target, zero hours; break-even job count. **Proposal versions**: v1 content unchanged after a price-book change and v2; SQL updates to proposal content or quote calculation rejected |
| `test_phase3.py` (20) | **Credentials**: passwords encrypted at rest, never in API output, blank keeps the stored value; unencrypted transport refused for a non-local host, and for the local fixture in production. **TLS**: a server without STARTTLS fails the SMTP probe and receives neither `AUTH` nor `MAIL FROM` (real socket). **Live gate** (production simulated): not configured → refused; all checks pass → ready but not enabled; owner enables → live; a connection change switches live off and invalidates every check; checks older than 30 days and consumer-mailbox senders block; fictional contacts are refused in production. **Readiness test**: sent only to the controlled recipient with both unsubscribe headers; Authentication-Results pass, DKIM `h=` not covering the unsubscribe headers fails, DMARC fail fails; the received copy completes the pending check and is never shown as a prospect reply; pasted headers must match the pending Message-ID. **DNS** with a fake resolver: pass, two SPF records, `+all`, more than 10 lookups, `p=none` warns, revoked DKIM, no selector unknown, lookup timeout unknown. **Parsing**: DSN hard/soft/policy, ARF, auto-reply vs human reply. **IMAP sync** (fake server): read-only commands only; reply, hard bounce, forged unmatched bounce, complaint, auto-reply and objection reply produce the right events and effects; the unmatched report suppresses nothing; transmission state unchanged; a second sync adds nothing; a UIDVALIDITY change with renumbered UIDs rescans without duplicating and the objection survives. **Effects**: one soft bounce does nothing, two pause the recipient (liftable with a reason), hard bounce is not liftable, policy bounce pauses the sender; a bounce naming another recipient is untrusted; a complaint cancels a queued follow-up to the same recipient before transport (race) and pauses the sender at the threshold. **Limits**: per-domain limit reschedules instead of sending, minimum interval holds the next message, provider limit caps policy. **Campaigns**: duplicate approve request returns the same result and 3 intents; daily cap spreads the third message to the next day; frozen set refuses added drafts; pause sends nothing, resume sends, cancel cancels the rest; unready drafts block approval with nothing partially scheduled; duplicate draft refused; cap above the sender limit refused; editing a draft after approval holds that message (`needs_review`) while the other is sent |
| `test_phase4.py` (18) | **Reconciliation**: partial deposit with fees, refund, then reversal of a verified receipt. Settled drops to 237.50, the project returns to `planned`, the reconciliation is balanced (net cash 227.50) and the reversed entry is counted separately; an invoice with verified money cannot be voided; a voided issued invoice keeps its number. **Change request**: acceptance needs evidence; agreed total 1125.00; `change` draft invoice; the balance invoice stays 487.50; the contract total never changes. **Content**: logo needs a use basis, "not needed" needs a reason, and a refused edit does not consume the version; ready only when all required items pass. **Revisions**: one open round; round 3 refused, an unaccepted change request refused, an accepted one or an absorb reason allowed. **Milestones and handover**: order enforced; content, acceptance and final-payment gates; Acceptance cannot be skipped; 6 handover items listed; a care-plan decision without an active plan refused; completion ticks the milestone. **Care plan**: terms required; drafts never invoice; activation needs evidence; 3 periods give 3 draft invoices, idempotent on rerun; care invoices are outside the contract figures; an overage creates one task, needs an amount to bill, creates `care_extra` and closes the task; active terms frozen. **Timer**: single timer, pause accumulates, stop logs 30 min. **Expenses**: a prospect-only expense is counted once in economics. **Cohorts**: 13.00 h including the unconverted prospect's research, the double-linked entry counted once, contribution 480.00 = 36.92/h, too-small flag, invalid dimension refused. **Exports**: provenance and suppressions present, no secrets; CSV formula neutralized; a no-export source withheld; worker builds the job, download authenticated, another workspace gets 404; a stale lease is requeued. **Retention**: erasure keeps only the suppression and refuses clients; a policy needs a basis and erases only lost/archived prospects past the period; suppressions untouched; suppression import into another workspace adds, never weakens, and is idempotent. **API round trip** for project detail, milestone gate over HTTP, reconciliation, cohorts, retention (Idempotency-Key required), timer and backup diagnostics |
| `test_security_and_imports.py` (23) | URL guard on metadata, loopback, private, IPv6, mapped IPv6, schemes, credentials, ports, internal names, every resolved address and redirect hop; template escaping and header injection; missing facts never invented; auth and CSRF; workspace isolation; stale version conflict; login rate limit; unsubscribe GET safe / POST idempotent; import preview/commit/reimport/duplicates; prohibited source; email key keeps dots and plus tags; unknown stays unknown in the API; demo seed refuses to run twice |

## Frontend

- `npx tsc --noEmit`: no errors.
- `next build` (inside `docker compose build web`): succeeded.
- `npm run e2e` (Playwright 1.65, installed Microsoft Edge, headless, against the compose stack): **3 passed**. Phase 4 spec: the project page shows content, milestones, handover and care panels; the timer starts, appears in the top bar and is discarded; reconciliation and cohorts render; a suppressions export is built by the worker and offered for download; backup status is shown. Phase 3 spec: the Mail transport page shows the readiness checklist and the development notice and offers no live switch; on the Outbox, a fixture auto-reply goes through Mailpit and the IMAP fixture and appears as an `auto reply` event on the message; the Campaigns page loads. Phase 2 spec: It signs in, creates a fictional source and prospect, checks the empty calculator shows *insufficient inputs*, calculates quote v1, enters the toy scenario and sees 65205.00 / 115920.00 / 181125.00 with the planning label, saves it, records a legal-entity filing (shown as "not any single location's figure"), calculates quote v2 with an identical price, and checks that a qualification override without a reason is refused.

## Backup and restore (2026-12-04)

- `docker compose run --rm backup backup`: dump `caw-20261204-131510.dump`, 266,958 bytes. Counts: 2 suppressions, 7 source policies, 22 companies, 30 evidence, 105 audit events, schema `0005`.
- `docker compose run --rm backup verify caw-20261204-131510.dump`: ok. Restored into a fresh scratch database; counts and the suppression-key hash match. The same dump with a tampered counts file was refused ("restored counts differ").
- Fresh installation: a new `postgres:17-alpine` container on its own network, `restore … --yes-replace-database`, then the API image against it. `alembic current` = `0005 (head)`; the owner signed in with the original password; suppressions 2; evidence rows keeping their source policy 24. Both containers were then removed.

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

## Not verified (production dependencies)

- **Any real provider.** SMTP submission, IMAP login and TLS certificates of a real provider; real DNS lookups for a real domain; real Authentication-Results and DKIM signing of the unsubscribe headers; real DSN/ARF formats from major providers (fixtures follow the RFCs); deliverability. Phase 3 is not production-certified until the owner authorizes a readiness test to a controlled recipient on the deployed instance.
- The live gate was exercised with production settings simulated in tests, not on a deployed production instance.
- HTTPS deployment, real domain, secure cookies over TLS.
- Scheduled backups and off-site encrypted copies: the operator runs them; nothing on the host schedules them.
- Retention periods for research data in a real deployment: unset by design until the owner decides them.
- Website inspection: not built (optional in Phase 4).
- An automated browser test of the **full** Phase 1 journey (send, reply, proposal, payments). The Playwright test covers the Phase 2 commercial path only; the full journey is covered at API level and was run manually.
- Behaviour under other browsers than Edge/Chromium.
- Accessibility audit and screen-reader pass.
- Legal accuracy of the rule packs: they are summaries to be reviewed by a competent adviser, not legal advice.
