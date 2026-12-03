# Verification

Run on 2026-12-03, Windows 11, Docker Desktop 29.9, Python 3.12, Node 24.

## Automated tests (`apps/api`, `pytest -q`): 84 passed

Phase 2 added `test_phase2.py` (26 tests); the 58 Phase 0–1 tests still pass unchanged.

Against a real PostgreSQL 17 (`caw_test`, recreated per run).

| File | What it proves |
|---|---|
| `test_e2e_journey.py::test_main_journey` | Section 9 journey through the HTTP API: setup, import, research, eligibility, quote 975.00, send through the worker, reply, proposal acceptance requiring evidence, partial then full deposit with fees, time and expense, balance invoice, completion, contribution 951.00 and hourly figure; "not yet collected" equals the full contract before any payment and 0.00 at the end |
| `test_pricing_and_finance.py` (12) | Floor formula on unrounded Decimal, invalid denominator, budget below floor, discount below floor needs a decision, floats refused, turnover/scenarios never change the quote, turnover shape and perimeter constraints, invoice needs verified readiness, partial deposit with recipient fee, over-allocation/currency mismatch/refund, completion blocked while money is outstanding |
| `test_eligibility.py` (9) | DE public email alone blocked, consent works, withdrawal blocks; legitimate-interest style basis rejected in DE; FR missing relevance or notice; unknown jurisdiction research-only; US postal address; CH introduction allows one message only; source rights independent of permission; suppression beats everything; missing time zone |
| `test_outbox.py` (13) | Idempotent send reaches the transport once; uncertain outcome not retried; retryable backoff; hard bounce suppresses and policy block pauses the sender; opt-out cancels a queued follow-up and survives reimport; reply pauses a follow-up before transport and creates a task; edit after approval needs new review; global pause; competing workers cannot claim the same intent; lease recovery after transmission is uncertain; send window across a weekend and DST; real SMTP protocol (accepted, and connection dropped after DATA → unknown) |
| `test_phase2.py` (26) | **Scenarios**: toy service-capacity case gives 65205.00 / 115920.00 / 181125.00; a blank or absent price is `insufficient_inputs` with null outputs (never zero); reviews + headcount alone abstain (no turnover, no scenario created, preview insufficient); unknown tax basis blocks, tax-inclusive price needs an explicit VAT rate and then gives the same figures; unordered bundles are `invalid` and not re-sorted, and cannot be saved; inputs need evidence or a reason; working weeks cannot exceed the period; a half-year is not annualized; saved scenarios are immutable (SQL update rejected) and a revision supersedes. **Quote** identical with and without a scenario and a reported figure (same inputs). **Reported financials** keep entity, period, perimeter and origin; group total ÷ branches refused, same filing at another perimeter refused without a stated page/field; confidential accounts block filings but accept an owner statement; assumptions/benchmarks refused; reposts share an origin, independent disagreeing figures are both `conflicting` and nothing is averaged; partial year, unknown tax basis and stale period are flagged without changing the amount. **Evidence**: a contradicted problem earns 0 points until the contradiction is rejected, both kept; phone conflicts detected automatically, manual conflicts via the API; 200-day-old evidence flagged for recheck. **Qualification override** needs a reason and range, survives recalculation, keeps the computed value, is audited. **Scale** state needs a description. **Imports**: normalized-name and normalized-address duplicates flagged, not merged; registry id under another legal name flagged; in-file duplicates flagged; resolution requires a reason, link fills empty fields only, decisions audited and final; mapping profile reapplied by header set; `allowed_fields` drops unlisted columns; overdue source review warned. **Pricing** (`quote-calc-2`): fee base multiplier enters the floor denominator; warnings for no acquisition time, tax not configured, margin below target, zero hours; break-even job count. **Proposal versions**: v1 content unchanged after a price-book change and v2; SQL updates to proposal content or quote calculation rejected |
| `test_security_and_imports.py` (23) | URL guard on metadata, loopback, private, IPv6, mapped IPv6, schemes, credentials, ports, internal names, every resolved address and redirect hop; template escaping and header injection; missing facts never invented; auth and CSRF; workspace isolation; stale version conflict; login rate limit; unsubscribe GET safe / POST idempotent; import preview/commit/reimport/duplicates; prohibited source; email key keeps dots and plus tags; unknown stays unknown in the API; demo seed refuses to run twice |

## Frontend

- `npx tsc --noEmit`: no errors.
- `next build` (inside `docker compose build web`): succeeded.
- `npm run e2e` (Playwright 1.65, installed Microsoft Edge, headless, against the compose stack): **1 passed**. It signs in, creates a fictional source and prospect, checks the empty calculator shows *insufficient inputs*, calculates quote v1, enters the toy scenario and sees 65205.00 / 115920.00 / 181125.00 with the planning label, saves it, records a legal-entity filing (shown as "not any single location's figure"), calculates quote v2 with an identical price, and checks that a qualification override without a reason is refused.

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

- Submission through a real mail provider, SPF/DKIM/DMARC alignment, deliverability, provider bounces (Phase 3).
- IMAP reply ingestion (Phase 3); replies were simulated.
- HTTPS deployment, real domain, secure cookies over TLS.
- Backup restore into a fresh installation (Phase 4).
- An automated browser test of the **full** Phase 1 journey (send, reply, proposal, payments). The Playwright test covers the Phase 2 commercial path only; the full journey is covered at API level and was run manually.
- Behaviour under other browsers than Edge/Chromium.
- Accessibility audit and screen-reader pass.
- Legal accuracy of the rule packs: they are summaries to be reviewed by a competent adviser, not legal advice.
