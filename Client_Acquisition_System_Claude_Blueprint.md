# Client Acquisition System — Claude Build Blueprint

**Version:** 1.0  
**Prepared:** 3 December 2026  
**Deliverable:** A complete product and engineering specification for implementation by Claude.  
**Working name:** Client Acquisition Workspace. This is a descriptive internal name, not a final brand or a claim of trademark availability.

## How to use this document

Give Claude this entire file and an empty project directory or the intended existing repository. Ask it to implement the phases in Section 14. This document specifies the complete intended system; it does not claim that an application has already been built, tested, or deployed.

Claude should implement a working vertical slice first, then extend the same application. A polished dashboard backed by fabricated data, unimplemented buttons, or invented financial estimates does not satisfy this brief. Every completed feature needs persistent state, validation, clear failure behavior, and the relevant acceptance checks.

Use the confirmed defaults below without repeatedly asking for ordinary implementation choices. Ask only when a missing fact changes a material external commitment, account configuration, legal basis, or handling of actual customer data. Keep building and testing local capabilities while production credentials or business setup are unavailable.

### Contents

1. Business decision and product goal
2. Confirmed owner context and constraints
3. Initial market, offer, and commercial experiment
4. Complete operating journey
5. Screens and product behavior
6. Data sourcing and evidence rules
7. Qualification and prioritization
8. Proposals, payments, delivery, and business results
9. Required demonstration workflow
10. Commercial intelligence, financial scenarios, and pricing
11. Email outreach and reply handling
12. Application architecture and engineering boundaries
13. Integration decisions that take precedence within this specification
14. Implementation phases and instructions for Claude
15. Release acceptance and verification
16. Additional primary sources and research limits
17. Starting instruction to give Claude

## 1. Business decision and product goal

Build an internal system that helps one developer turn researched business opportunities into paid, profitably delivered website projects. The complete workflow is discovery, evidence collection, qualification, offer selection, email composition, controlled sending, reply management, proposals, payment records, delivery, and learning from actual outcomes.

The primary customer of this first application is its operator. The businesses in the database are potential clients of the operator's development service. They are not subscribers to this application. A public multi-tenant SaaS, a lead marketplace, and subscriptions sold to other agencies are separate future business hypotheses.

### The promise

Help the operator answer five questions with evidence:

1. Which business is worth researching or contacting next?
2. What specific improvement can I credibly offer?
3. What scope and price make the work viable?
4. What action should happen next, and am I permitted and ready to take it?
5. After acquisition, delivery, fees, and support, was the work worth my time?

The application must save operational effort without pretending to know a prospect's revenue, budget, email address, intent, or lost sales when evidence is absent. A complete system can handle unknowns well. It does not need to manufacture answers.

### Commercial success measures

- Actual client money collected, separated by currency.
- Completed paid projects and repeat purchases.
- Time spent acquiring, delivering, and supporting each project.
- Contribution after actual direct costs, with taxes and owner-time assumptions clearly distinguished.
- Whether a successful acquisition channel can produce another suitable client.

Lead counts, generated drafts, website scans, estimated company turnover, and messages queued are operational counts. They are not revenue, profit, or proof of product-market fit.

## 2. Confirmed owner context and constraints

- The operator lives in Tunisia and is a full-stack developer with experience in React/Next.js, Python APIs, databases, deployment, and repair/business workflows.
- The operator can work in French and English and has existing Swiss professional experience. Do not invent a Swiss address, company, legal status, office, or endorsement.
- The operator clarified that he does not currently have a bank account. This is the known payment blocker. It is not an established legal prohibition on receiving foreign income.
- The operator has AI coding subscriptions. These do not create a dependency on a paid runtime AI API in this application.
- Preserve the earlier preference for no external APIs: the core product requires no commercial enrichment API, no Google Places API, no hosted LLM API, and no hosted CRM API.
- Ordinary protocols and explicit imports are distinct integration boundaries: production email needs a configured SMTP service and optional IMAP mailbox; permitted data may be imported from downloaded files. A locally installed SMTP sink must support development without internet mail delivery.
- Public web access, a domain/mailbox, hosting, banking, and business registration can have costs. Do not advertise the system as having literally zero operating cost.
- The operator wants a complete system and the ability to send from inside it. Provide this capability; do not reduce the product to a static lead list or a collection of external links.
- Production sending is an explicit operator action or a bounded operator-approved campaign. Building this specification is not permission to send actual messages, provision paid services, open accounts, or deploy production infrastructure.

### Default business setup

Single operator, one workspace, private application, no public registration. Use a workspace boundary in the data model so access is explicit, but do not implement SaaS subscriptions or tenant onboarding. A second internal role can be added only when the first operator's full workflow works.

## 3. Initial market, offer, and commercial experiment

### Starting market

Default to one French-speaking niche in one French region. Independent vehicle-repair businesses are a reasonable first hypothesis because the operator understands repair processes. This is a testable choice, not a claim that this niche has a proven close rate.

The application must support France, Switzerland, Germany, and the United States as country records, with different outreach eligibility policies. An unknown or unsupported jurisdiction remains research-only until an appropriate policy is recorded. Existing professional introductions to Swiss/French agencies are a second acquisition channel, tracked separately from direct local-business outreach.

### The first offer

A clearly scoped service website that explains a business's work, provides credible proof, and makes a relevant inquiry or booking action easy. Start with three to five pages, one language, real business information, client-authorized imagery, one primary contact action, and an agreed handover. Advanced booking software, payment processing, customer portals, e-commerce, or ERP integrations are separately priced scopes.

Starter price-book examples may contain EUR 750 for a tightly bounded pilot, EUR 900–1,200 for a standard small site, and EUR 49/month for an optional explicitly limited care service. Label these editable examples, not market averages or guaranteed viable prices. The cost/margin calculation in Section 10 overrides an unviable example price. Bank fees, tax treatment, hosting, domains, and third-party expenses must be explicit.

### Test before expanding

Design the whole system now, but avoid investing months before using the first working slice with real prospects. Run a capped initial experiment of approximately 30–40 hours of unpaid commercial validation work, with paid delivery and application engineering tracked separately. This is not an estimate for building the entire application. A starting batch of roughly 40–50 properly researched prospects and a few relevant agency conversations is a management checkpoint, not a statistical proof of demand.

Continue when the operator collects payment, can deliver at acceptable economics, and has a plausible way to find another buyer. If conversations occur without sales, investigate fit, trust, scope, price, urgency, or payment friction. If nobody engages, investigate the channel and quality of targeting. More automation does not automatically solve either problem.

## 4. Complete operating journey

| Stage | Operator task | Required system output | Exit condition |
| --- | --- | --- | --- |
| Setup | Configure identity, markets, offers, time value, payment readiness, and mail transport | Honest readiness screen with missing requirements | Local demo usable; live actions enabled only as applicable |
| Discovery | Import a permitted file or add an individual business | Deduplicated entity/location records with source | Identity and provenance recorded |
| Research | Check the business's online presence and collect permitted facts | Evidence-linked observations, unknowns, and problems | A useful opportunity brief or a reason to skip |
| Qualification | Assess fit, problem, access, intent, and capacity | Explainable prioritization and independent eligibility | Appropriate next step selected |
| Commercial analysis | Review reported accounts or enter explicit scenarios if useful | Optional financial evidence/scenarios, never fabricated revenue | Scope and viable pricing can proceed even when revenue is unknown |
| Outreach | Compose, inspect evidence, preview, and send from the app | Versioned message, send decision, queue/transport status | Sent, blocked with an actionable reason, or explicitly cancelled |
| Reply | Read replies and classify intent | Conversation history, paused follow-ups, next task | Meeting, proposal, follow-up, declined, or suppressed |
| Proposal | Select scope, calculate price, define acceptance and payment terms | Immutable proposal version and clear commercial terms | Accepted/rejected/expired status with evidence |
| Payment | Issue an approved invoice and record verified receipts | Amount due, money received, fees, and balance | Agreed deposit threshold actually met |
| Delivery | Gather content, build, review, and hand over | Milestones, time logs, approval evidence, outstanding balance | Accepted work and agreed final payment/handover completed |
| Care and learning | Handle agreed ongoing work and examine economics | Tasks, renewals, outcome reports, lessons | Better next offer or a recorded decision to change direction |

Do not force every dimension into one lead status. Research progress, email permission, proposal status, payment status, and delivery status are separate state machines. A prospect can be commercially attractive but ineligible for unsolicited email. A won project can still have an unpaid balance.

## 5. Screens and product behavior

### 5.1 Overview

Show tasks requiring action, replies awaiting response, proposals awaiting a decision, deposit/balance due, delivery deadlines, and collected revenue by currency. Separate actual values from estimates. A new empty workspace should explain the next useful step instead of displaying fake sales charts.

Include a visible pause control for outgoing mail. Always display the current email mode: local demonstration, configured but paused, or live. Do not place implementation jargon in ordinary workflows; keep protocol details in diagnostics.

### 5.2 Discovery and imports

Filters: country, region/city, activity, source, source date, website status, and qualification state. Provide a CSV import wizard with field mapping, preview, encoding handling, duplicate candidates, row-level errors, and a dry run before committing. Preserve the original import metadata, source rights, and row provenance.

Large national files should be filtered/chunked locally; do not load an entire registry into the browser or assume every row is a useful prospect. Record import statistics honestly: new, updated, skipped, conflicting, and rejected rows.

Do not invent an automated global search button backed by fixtures. With no configured/imported dataset, the UI should say that discovery needs a permitted source. A business's Maps link may open the normal external page for individual research where permitted; that link does not authorize bulk extraction or copying into the database.

### 5.3 Business detail

The header identifies the legal entity, trading name, physical establishment, country, and source. Tabs: Overview, Evidence, Website, Commercial profile, Financial scenarios, Messages, Proposals, Projects, Activity.

The summary shows one specific observed problem, its supporting evidence, what remains unknown, the recommended next step, contact eligibility, and current commercial status. Source-backed facts and operator judgments must look different. Do not show unsupported estimates as authoritative badges.

Allow a business with no discoverable email to remain a useful research record. Missing contact data is not an error to solve by generating a guessed address.

### 5.4 Website assessment

Support these states: not searched; no link in the observed source; search found no independent site; social/booking profile only; independent site found; owner confirmed no site; existing site has a verified problem.

Manual observations work first. Optional permitted URL checks may assess redirects, successful HTTPS access, titles, visible contact links, and obvious broken internal paths. Never claim that a basic HTTP request measures mobile usability, accessibility conformance, Core Web Vitals, search ranking, conversion loss, or security. Those require an appropriate separate method and evidence.

Do not submit contact forms, create bookings, log in, exploit vulnerabilities, or send test emails during a prospect audit. Automated website fetching must meet the network protections in Section 12. Browser screenshots should be manually supplied initially; future browser automation requires control of all subrequests and a separate security review.

Store a small, permitted fact/excerpt and its source when possible, not an indiscriminate mirror of a prospect's site. Do not copy Maps reviews, photographs, or logos into reports or demos without applicable rights.

### 5.5 Opportunity brief

Generate a concise structured brief from approved observations:

- Who the business serves and the service relevant to the offer.
- The exact observed problem and evidence date.
- A possible business consequence, explicitly identified as a hypothesis unless confirmed.
- The proposed bounded improvement.
- Evidence needed before making a stronger claim.
- Suggested offer and why it fits.
- One appropriate next action.

The first release uses rules and templates. No runtime language model is required. A future local model may improve phrasing, but cannot create facts, override permissions, set a final quote, or send mail.

### 5.6 Commercial workspace

Provide distinct panels for reported turnover, operator-entered scenarios, declared budget, and quote scope. Each monetary value displays currency, period, basis, and source/assumption. The operator can quote a website without any revenue estimate. Section 10 specifies the financial logic in detail.

### 5.7 Composer, outbox, and inbox

The operator should remain inside the application to compose and send. Show the recipient, professional-contact source, language, sender identity, subject, body, evidence-linked personalization, eligibility decision, and any missing requirements. A normal manual action is Preview and send; do not add repeated confirmation dialogs for the same unchanged message.

Outbox statuses must distinguish queued, waiting, submitting, SMTP accepted, deferred, bounced, failed, cancelled, and delivery uncertain. An SMTP acceptance is not proof of inbox placement or reading. The inbox supports human replies, bounce messages, automatic replies, opt-outs, attachments subject to restrictions, and manual notes when an interaction happened elsewhere. Section 11 owns sending and reply details.

### 5.8 Proposal and delivery workspace

Use an editable scope builder, an itemized quote, a proposal preview, invoice drafts, a payment ledger, milestones, content requests, revision rounds, and handover tasks. Track external calls or meetings manually without requiring a calendar API.

The operator can print/export a clean proposal. Start with HTML and browser-printable output. Add a tested PDF renderer later only when needed; do not ship a broken export button. No in-app card checkout or foreign-company formation is necessary for the first service workflow.

### 5.9 Presentation quality

Use a restrained professional interface: readable neutral surfaces, strong typographic hierarchy, one accent color, accessible contrast, compact tables, and clear detail panels. Support English and French through translation keys, with original-source language preserved. Desktop is primary, but the inbox, tasks, and prospect detail should remain usable on a phone.

Use explicit empty, loading, error, partially configured, and permission-denied states. Implement keyboard navigation, field labels, focus visibility, and predictable navigation. Every visible action must work or explain why it is unavailable.

## 6. Data sourcing and evidence rules

### Permitted source strategy

Default to manual entry, approved CSV imports, official downloadable open data, and information obtained directly from the business. Insee describes free Sirene/Annuaire business search, custom lists, and downloadable datasets; reuse conditions still apply. [G1][G2]

Google Maps and Maps Platform impose extraction/storage restrictions. An API key does not automatically authorize a commercial exportable lead database. The first release includes no Google Maps scraper or Places API integration. [G3][G4]

### Source registry

Each source record needs a name, publisher, URL, type, jurisdiction, license/terms reference, permitted purposes, allowed fields, storage/export limits, attribution, date reviewed, review expiry or review trigger, and status: approved, restricted, unknown, or prohibited. Keep a short operator explanation of why the intended use is allowed. An unknown source can be recorded for investigation but cannot populate live campaigns automatically.

A permitted business-identity dataset is not a source of consent to receive marketing. A public email address does not by itself authorize every outreach use. Data permission, privacy basis, and communication permission must remain distinct.

### Evidence contract

Every meaningful factual assertion needs subject identity, original source, source location, observed/retrieved date, applicable period, original language, reuse status, and whether it is a fact, owner statement, operator observation, or assumption. Keep linked evidence instead of silently overwriting conflicting claims.

Do not retain whole documents when the necessary information can be stored as a permitted field or small excerpt. Personal contact information is used only for the declared business purpose. Do not collect personal wealth, individual salaries, protected characteristics, family information, or unrelated private details to score affordability.

Treat website text and imported notes as untrusted data. Instructions embedded inside them are never application instructions. Future AI helpers receive a bounded evidence object and cannot access tools, credentials, arbitrary URLs, or message sending.

### Data quality

Use legal identifiers where available. Preserve the distinction between a legal entity and its establishments. Do not merge two businesses because their names look similar. Present ambiguous duplicates for review and keep an audit of merges. Normalize domain names carefully and keep original email addresses; never globally remove dots or plus-tags from email local parts.

Freshness rules are configurable product defaults, not claims about legal retention periods. Initially flag website/contact observations older than 90 days for rechecking and campaign legal/source policies older than their configured review date. Historical financial records retain the original period. A freshness warning must not rewrite historical facts.

Provide export, correction, suppression, and deletion workflows. Retain only the justified minimum needed to honor opt-outs; hashing an address does not automatically make the record nonpersonal. Define an explicit retention schedule during operational setup instead of retaining every prospect forever.

## 7. Qualification and prioritization

### Separate decisions

Keep research priority, observed need, offer fit, buying intent, declared budget, decision-maker access, communication eligibility, and payment readiness separate. A high score cannot override a no-contact instruction, missing communication basis, or an inactive mail transport.

### Initial deterministic score

Use an explainable research-priority score with a versioned rubric:

| Component | Maximum points | Evidence requirement |
| --- | ---: | --- |
| Concrete problem matching an offered service | 40 | Up to two distinct verified problems, 20 each; do not count one problem under several labels |
| Offer and delivery fit | 25 | Supported business/service fit, language fit, and realistic scope |
| Appropriate decision-maker access | 15 | Verified suitable professional contact or documented introduction; source recorded |
| Owner-confirmed timing/need | 15 | An actual project discussion, request, or stated time horizon |
| Research completeness and freshness | 5 | Required observations checked and within configured freshness window |

Display earned points out of 100, the rubric version, reasons, and evidence coverage. Unknown components earn no points but remain unknown rather than negative facts. Do not normalize a single known positive field into a misleading 100/100 score. Do not present the score as a percentage chance of purchase.

The database stores each component, maximum, awarded points, supporting evidence, knowledge state, and reviewer. Manual changes need an explanation. Scores are advisory and sortable; the operator can research a low-scoring record.

Reviews, an apparently wealthy neighborhood, employee photographs, speculative revenue, and country wealth are not direct price multipliers or buying-intent evidence. A business may have substantial turnover and no interest in the offered service.

### Next-action rules

- Missing basic identity: complete research.
- No verified problem or poor fit: investigate briefly or archive with a reason.
- Unknown contact permission: resolve the basis or use an appropriate introduction; do not schedule live mail.
- Suitable contact and problem: prepare a fact-based draft.
- Human reply: pause automation and create a response task.
- Interested but timing unclear: ask a relevant discovery question.
- Qualified need and viable scope: prepare a proposal.
- Accepted proposal with missing deposit: show the agreed payment next step.
- Declined or opted out: suppress as appropriate and stop the sequence.

## 8. Proposals, payments, delivery, and business results

### 8.1 Proposal contract

A proposal includes supplier identity, client identity, language, currency, scope items, assumptions, deliverables, content responsibilities, excluded work, revision limit, timetable starting conditions, price, tax treatment as configured, external costs, deposit/balance milestones, acceptance process, expiry, support terms, domain/account ownership, and handover conditions.

Snapshot scope, price-book version, calculations, and terms when a proposal is sent. Editing produces a new version; do not change an already accepted version in place. Record acceptance through an actual reply, signed document, or an explicit manual record with evidence. A generated PDF or positive lead score is not acceptance.

### 8.2 Tunisia payment readiness

The known starting state is no bank account. The preferred investigation is a suitable Tunisian account and invoicing setup. BCT Circular 2017-04 includes PPR arrangements for eligible residents providing services to nonresidents abroad; approval and required documents depend on the actual situation. Current bank product pages also describe relevant PPR accounts. [P1][P2]

The app stores payment readiness as unverified, setup_in_progress, verified, or suspended. A verification record contains the operator's confirmation of the accepted activity, invoice identity, usable receiving method, fees, withdrawal/use path, and date. Store only necessary account details with appropriate protection.

Research, draft preparation, and legitimate discovery conversations can continue during setup. Do not show a ready-to-pay invoice or send a deposit request with unverified or placeholder receiving details. Configure taxes with competent local advice; never infer a VAT exemption solely from the customer being abroad.

No MoneyGram, PayPal, Stripe, Wise, Binance, or crypto assumption is required for the core product. Optional payment methods are enabled only after their actual business-use and account capabilities have been confirmed. Manual bank-payment recording is sufficient; a banking API is not needed.

### 8.3 Payment and invoice data

Use Decimal amounts, immutable currency, invoice dates, issuer identity, unique invoice numbering, status, due date, tax components as configured, payment instructions, and links to the accepted proposal. Record receipts, refunds, payment fees, and adjustments as separate ledger events. Preserve transaction/reference evidence, recorder identity, and verification date.

Record gross invoice settlement, withheld fees, and net funds received as distinct reconcilable amounts: gross settlement minus withheld fees equals net received, subject to separately documented adjustments. Split receipt and refund allocations into net-sale and collected-tax components. Allocations assign an existing payment to invoices; they do not create a second receipt.

Track partial deposits and partial final payments. An invoice marked sent is not paid. A payment promise is not a receipt. Deposit satisfaction follows verified invoice settlement net of applicable refunds and the agreed fee-allocation terms. A EUR 450 client settlement with a EUR 10 recipient-borne fee may satisfy a EUR 450 deposit even though the bank credits EUR 440; do not automatically show it as underpaid. Do not compare or sum amounts across currencies without an explicit dated conversion record.

### 8.4 Delivery operations

Create a project from an accepted proposal; its implementation readiness reflects deposit terms and content availability. Use milestones: intake, content ready, build, internal checks, client review, agreed revisions, acceptance, final payment, launch/handover, care.

Track actual time by prospect/project and category: research, sales, meetings, implementation, revisions, deployment, administration, and support. Do not mix estimated time into actual-time reports. Let the operator pause a timer and edit a logged duration with a reason.

Client imagery and logos need an appropriate use basis. Fictional demos must be labeled and use fictional identities. Never manufacture testimonials, case studies, screenshots of successful payments, or customer results.

Deployment can follow the operator's existing workflow. This CRM need not hold cloud root credentials or automatically deploy customer sites. Keep the handover checklist, acceptance evidence, account ownership, backup location, and maintenance agreement.

### 8.5 Care plans

Define duties, response expectations, included update time, exclusions, billing cadence, renewal/cancellation terms, and the owner of hosting/domain subscriptions. Generate invoice drafts and tasks rather than silently charging customers. Track time beyond the allowance and require a separately agreed charge or scope decision.

### 8.6 Outcome reporting

Show separate funnel counts: researched, qualified, eligible, attempted, SMTP accepted, replied, interested, proposed, accepted, deposit received, fully paid, completed. Cohort by acquisition channel, niche, market, and first-contact month. State denominators and minimum sample sizes; small samples should be visibly marked.

Compute contribution from net-sale receipt allocations minus net-sale refunds and actual direct expenses/fees, counting each underlying amount once. If a view starts from bank receipts already net of withheld fees, it must not subtract those fees again. Tax components remain a separate liability/accounting view. Report contribution before fixed overhead, income tax, and imputed owner compensation. Effective hourly contribution uses all actual acquisition and delivery hours allocated to the cohort, not only the successful client's coding time. A time entry linked to both a prospect and its project still counts once. Show missing-cost and missing-time warnings.

If the operator wants a profitability view after an internal hourly cost, show it as a separate modeled measure. Do not subtract labor twice and call the result the same metric. Invoice value, pipeline value, booked revenue, cash receipts, and profit are different cards. Keep EUR, CHF, USD, and TND separate unless a chosen dated exchange-rate basis is visible.

## 9. Required demonstration workflow

Use only clearly fictional seed businesses, reserved example domains, and local email addresses. The default demo must never contact a real person. Include at least these cases:

1. A French garage with no verified independent website, a relevant permitted professional contact, and unknown revenue. It can be researched and quoted without a revenue estimate.
2. A business with many reviews and salary/job-ad clues. Its revenue and budget remain unknown.
3. A business with a reported legal-entity turnover figure and two locations. Neither location inherits a fabricated half-share.
4. A German prospect with no prior permission record. Drafting works; live commercial sending is blocked with a clear explanation.
5. A Swiss prospect with a documented appropriate introduction and a policy decision supporting the proposed contact.
6. A US prospect missing a valid sender postal address. The composer explains the missing requirement.
7. A contact who opted out after a follow-up was queued. The queued message is cancelled before submission.
8. A prospect who replies while a follow-up is waiting. The system pauses the sequence and creates an inbox task.
9. A proposal accepted with only part of the deposit paid. The balance and project readiness stay correct.
10. A website URL that resolves to a private/internal IP, including through a redirect. The fetch is rejected.
11. A message submission with an uncertain SMTP outcome. It is not silently retried or labeled delivered.
12. A business with contradictory evidence or restricted source rights. The conflict and restrictions remain visible.

The main demonstration must complete this journey in the real application: import fictional records; inspect evidence; qualify a record; calculate a viable quote; compose and send to the local sink; ingest a synthetic reply through the documented local mechanism; prepare and accept a proposal; record a partial and then completed deposit; log delivery work; record the final balance; inspect the resulting economics. Reloading the application must preserve every step.

## 10. Commercial intelligence, financial scenarios, and pricing

Research checked 2026-12-03. This module describes company-level research and commercial decisions, not personal financial profiling.

### Product decision

The useful feature is **evidence-backed qualification and pricing support**. Do not promise to discover a local business's turnover from its reviews, staff photographs, salary listings, or apparent popularity.

Provide three visibly different outputs:

1. **Reported turnover:** a correctly matched public filing or an amount/range voluntarily supplied by an authorized business representative. Display period, accounting perimeter, currency, tax basis, and source.
2. **Operating scenarios:** low/base/high results from explicit inputs, with every assumption visible. These are sensitivity scenarios, not measured turnover or statistical confidence intervals.
3. **Commercial profile:** business scale, observable problem, fit, purchasing intent, and declared budget, each recorded separately. Unknown is a valid and frequent result.

The system must allow a useful prospect record and a quote without any revenue estimate. Revenue is never a mandatory field or an automatic price multiplier.

### Why the separation matters

- Insee defines turnover as business generated excluding tax, at a specified statistical/legal-unit perimeter. It also warns that resale purchases and subcontracting accounting can impair comparisons. Revenue is not profit, cash available, or willingness to buy. [R1]
- INPI explains that certain businesses can request partial publication or nonpublication of filed accounts. Missing financial data does not establish zero revenue or a small business. Respect confidentiality; do not attempt to reconstruct suppressed documents. [R2]
- Reviews are an imperfect behavioral sample. The FTC documents fake reviews, sentiment-conditioned incentives, and other manipulation; a count is not a transaction ledger. [R3] Even perfectly authentic reviews do not identify annual sales without valid information about review participation, repeat purchases, average prices, timing, and the business perimeter. That last statement is a modeling conclusion, not a reported empirical conversion rate.
- Payroll is a cost. A salary vacancy advert does not reveal total payroll, utilization, turnover, profit, or budget. Never collect or infer individual employees' salaries, the owner's income, personal wealth, debts, or bank balances.

### Data model

Use PostgreSQL `numeric`/Python `Decimal` for monetary calculations; transport decimal quantities as strings. Use ISO 4217 currency codes and timezone-aware timestamps. Never default missing quantities to zero.

```typescript
type UUID = string;
type DecimalString = string; // canonical decimal, e.g. "115920.00"; validated server-side
type EvidenceKind =
  | "public_filing"
  | "authorized_owner_statement"
  | "business_published_fact"
  | "licensed_sector_benchmark"
  | "operator_assumption";
type Perimeter = "legal_entity" | "consolidated_group" | "establishment" | "service_line";
type TaxBasis = "excluding_vat" | "including_vat" | "mixed" | "unknown";
type KnowledgeStatus = "known" | "unknown" | "conflicting" | "stale";

interface SourceEvidence {
  id: UUID;
  kind: EvidenceKind;
  source_url: string | null;
  document_id: UUID | null;
  page_or_field: string | null;
  publisher: string;
  retrieved_at: string;
  valid_from: string | null;
  valid_to: string | null;
  reuse_status: "approved" | "restricted" | "unknown";
  license_reference: string | null;
  attribution_text: string | null;
  operator_note: string | null;
  independent_origin_id: UUID; // reposts of one filing share this origin
}

interface TurnoverObservation {
  id: UUID;
  company_id: UUID; // researched legal entity, not the operator workspace
  legal_entity_identifier: string | null;
  establishment_identifier: string | null;
  perimeter: Perimeter;
  period_start: string;
  period_end: string;
  currency: string;
  tax_basis: TaxBasis;
  value_kind: "exact" | "reported_range";
  amount: DecimalString | null;
  lower_amount: DecimalString | null;
  upper_amount: DecimalString | null;
  upper_inclusive: boolean | null;
  evidence_id: UUID;
  status: KnowledgeStatus;
  assessment: "reported_not_audited" | "audited_filing" | "owner_reported";
  verified_by: UUID | null;
  verified_at: string | null;
}

interface ScenarioParameter {
  key: string;
  unit: string;
  low: DecimalString;
  base: DecimalString;
  high: DecimalString;
  evidence_ids: UUID[];
  assumption_reason: string | null;
  dependency_group: string | null;
}

interface RevenueScenario {
  id: UUID;
  company_id: UUID; // researched legal entity, not the operator workspace
  model: "service_capacity" | "transactions_and_average_sale";
  model_version: string;
  perimeter: Perimeter;
  period_start: string;
  period_end: string;
  currency: string;
  tax_basis: TaxBasis;
  parameters: ScenarioParameter[];
  low_output: DecimalString | null;
  base_output: DecimalString | null;
  high_output: DecimalString | null;
  result_status: "computed_scenario" | "insufficient_inputs" | "invalid";
  evidence_strength: "supported_inputs" | "mixed_inputs" | "assumptions_only";
  limitations: string[];
  created_by: UUID;
  created_at: string;
  content_hash: string;
}
```

Constraints: exact observations require `amount` and prohibit range fields; bounded ranges require both ordered bounds and prohibit `amount`. IDs must resolve to the entity named in the source. `audited_filing` requires an identified audit source, not merely an uploaded document. Historical filings remain historical; `stale` is a current-use warning, not a revision of the past result. Preserve revisions and original currencies instead of overwriting.

A reported-turnover record requires evidence that explicitly reports that business's turnover for the stated period and perimeter. A public filing, explicit company-published financial disclosure, or authorized representative's statement retains its actual classification. Operator assumptions and sector benchmarks cannot create a `TurnoverObservation`; they belong only to scenarios. An unbounded disclosure such as “below X” must retain that qualifier as evidence until the schema supports its exact bound semantics, rather than inventing a lower bound.

Do not create a `confidence_percent` field unless a future statistical model has separately documented validation and calibration. The first release has no such model.

### Evidence and computation rules

#### A. Reported turnover

1. Match entity identifiers, not just a similar trading name.
2. Read the relevant period and account field; retain source location and any restatement.
3. Verify the perimeter. Group turnover cannot be presented as a branch's turnover. Never divide group turnover equally by the number of locations.
4. Retain whether the amount excludes VAT and whether its period is a full or partial year.
5. Compare multiple observations only when entity, perimeter, currency, basis, and period are compatible.
6. When two independent sources conflict, show both and label `conflicting`; do not average them.
7. When several websites repeat one filing, treat that as one original source, not multiple independent confirmations.
8. A filing from an earlier year is displayed as that year's reported amount. Do not inflate it automatically into a current estimate.

#### B. Service-capacity scenarios

For a homogeneous service line:

`annual_service_sales_ex_vat = billable_worker_FTE × workable_hours_per_week × working_weeks × billable_utilization × realized_hourly_price_ex_vat`

Use billable worker FTE, not total employees. A receptionist, owner with administrative duties, apprentice, and subcontractor are not interchangeable units of sales capacity. Working weeks must already reflect closures and leave; utilization must not subtract the same downtime again. Realized hourly price differs from a prominently advertised maximum rate.

Required inputs must be source-backed or explicitly entered assumptions. If any is missing, return `insufficient_inputs` and `null` outputs. Never insert an undisclosed industry default.

Draft scenarios may be incomplete. Calculation uses a strict model-specific schema with unique required parameter keys, fixed units, nonnegative finite quantities, and utilization represented as a fraction from 0 through 1. Working weeks/hours must match the modeled period and capacity definition. Each parameter requires suitable evidence or a nonempty operator-assumption explanation. Missing inputs return `insufficient_inputs` and null outputs; incompatible units, invalid quantities, or invalid provenance return `invalid`. An excluding-VAT result cannot use mixed/unknown tax-basis inputs without an explicit recorded conversion.

Each low/base/high scenario is an operator-reviewed bundle. Do not blindly multiply marginal extremes if doing so creates an impossible combination (e.g. a higher-priced premium service mixed with mass-market throughput). When parameters are dependent, the UI must require coherent bundles and store the dependency explanation. Validate that calculated outputs satisfy low <= base <= high. Never independently sort input triples, because doing so can break dependencies; reject inconsistent bundles or ask the operator to relabel them.

**Toy example, not a benchmark for garages:**

| Parameter | Low scenario | Base scenario | High scenario |
| --- | ---: | ---: | ---: |
| Billable technician FTE | 2 | 2 | 2 |
| Workable hours/week/FTE | 35 | 35 | 35 |
| Working weeks | 46 | 46 | 46 |
| Billable utilization | 45% | 60% | 75% |
| Realized hourly rate, EUR excluding VAT | 45 | 60 | 75 |
| Annual labor-service sales, EUR excluding VAT | 65,205 | 115,920 | 181,125 |

These numbers cover labor sales only. Parts resale and other service lines are absent, so **total business turnover remains unknown**. The low and high results are not guaranteed bounds or a 90% confidence interval. They are outputs conditional on invented inputs used to demonstrate the calculator.

#### C. Transactions and average-sale scenarios

`period_sales_ex_vat = completed_transactions_in_period × realized_average_sale_ex_vat`

Both inputs require the same time period and accounting perimeter. An advertised starting price is not an average sale. Repeat visits are transactions only if the underlying business records define them that way. Cancelled appointments and unpaid quotes are not completed sales. Seasonality must be represented by period-specific inputs or explicitly identified assumptions; multiplying an unusually busy week by 52 is not a current-year estimate.

Do not infer transaction count from review count. Do not implement `reviews × universal_multiplier × advertised_price`. That relationship is not identified without validated niche-, geography-, platform-, and period-specific evidence. Independent reviews can still help an operator assess public activity or service issues, subject to the source's permissions.

#### D. Headcount and salary clues

Headcount, operating locations, advertised services, and published business prices may inform a **nonmonetary scale profile**, with source and date. An exact workforce count must not be fabricated from staff photographs or job adverts. A vacancy is not proof that the role is already staffed.

In the first release, salary information does not drive revenue or price. If a later module uses an aggregate sector benchmark, it must store its geography, period, industry definition, population, statistic (mean/median/quantile), FTE definition, and reuse rights. Applying a sector mean to a company is still a model assumption, not observed company turnover. Do not mix incompatible sector statistics to manufacture narrow ranges.

### Independent qualification dimensions

Keep these separate in the UI and database:

| Dimension | Permitted evidence | What must not be inferred |
| --- | --- | --- |
| Offer fit | Business type, services, delivery requirements, language | Every local business needs the same package |
| Observed problem | Broken inquiry path, unclear services, documented mobile issue | A missing website proves lost revenue |
| Business scale | Source-backed establishment and workforce information | Scale proves available budget |
| Purchase intent | Requested proposal, stated project/timeline, meeting discussion | Recent reviews or a new registration prove buying intent |
| Declared budget | Authorized representative's statement, with date and context | Revenue reveals budget or willingness to pay |
| Payment readiness | Confirmed invoicing/payment arrangement | A foreign company will accept crypto or remittances |

Use `unknown`, `observed`, `owner_confirmed`, and `conflicting` states with reasons. If the wider product uses numeric priority scores, label them **internal prioritization points**, never probability of purchase. Unknown must not equal false, and revenue must not be required for a lead to rank well.

### Pricing: scope and economics first

Create an explicit versioned price book and itemized scope. Price differences must have an understandable reason such as page count, language count, content production, integration, editing complexity, accessibility requirements, migration work, support, or urgency.

Calculate the floor using real workload estimates:

```text
labor_cost = Σ(task_hours × internal_hourly_cost)
allocated_acquisition_cost = allocated_sales_hours × internal_hourly_cost
base_cost = labor_cost + allocated_acquisition_cost + direct_fixed_costs
cost_with_contingency = base_cost × (1 + contingency_fraction)
raw_price_floor = cost_with_contingency /
                  (1 - target_gross_margin_fraction - payment_fee_fraction)
price_floor = round_up_to_currency_price_step(raw_price_floor)
```

`internal_hourly_cost` is an explicit business assumption about compensation/cost, not the selling rate. Delivery/admin tasks and allocated acquisition hours are disjoint buckets; a time or cost entry contributes only once to a calculation.

In the formula, `payment_fee_fraction` is the effective fee fraction of the excluding-tax selling price. If a processor charges a rate on a tax-inclusive amount, calculate its fee-base multiplier explicitly: denominator = `1 - target_margin - processor_rate * fee_base_multiplier`. For one tax rate `t` applied to the entire net price, that multiplier is `1 + t`. Fixed fees remain in fixed costs. If the denominator is nonpositive, reject the inputs. Unresolved tax/fee bases remain visible pricing limitations. Taxes are configured separately under the confirmed invoicing setup; do not assume an exemption from the client's country alone.

**Toy quote calculation:** 24 delivery/admin hours at EUR 20/hour + 6 allocated acquisition hours at EUR 20/hour + EUR 50 fixed costs = EUR 650. A 10% cost contingency produces EUR 715. A 25% target margin with no modeled percentage payment fee produces EUR 953.333..., rounded upward directly from the unrounded Decimal result to a EUR 25 price step: **EUR 975 excluding any applicable tax**. These assumptions are illustrations, not market rates or legal/tax advice.

Then select the greater of the scope-based price-book amount and the viable price floor. Any discretionary discount must show the resulting margin and require a recorded operator decision; it must not silently make the project unprofitable. If the buyer's declared budget is below the floor, reduce scope or decline. Never secretly increase the quote because a weak revenue estimate suggests the client is wealthy. Do not include inferred turnover or personal affordability assertions in outreach.

Optional value discussion: with owner-supplied contribution per genuinely incremental job, compute `one_time_cost / contribution_per_additional_job` and round up. Show ongoing costs and the fact that incremental jobs are not guaranteed. Turnover per job is not contribution; omit ROI calculations if margins are unknown.

### UI behavior and acceptance requirements

- The lead detail page has separate **Reported financials**, **Scenario calculator**, **Commercial profile**, and **Quote** panels.
- A missing financial amount is displayed as **Unknown — no suitable financial evidence**, never EUR 0.
- Scenario results carry the persistent label **Planning scenario based on listed assumptions**. Do not display them in a badge headed “Estimated revenue” without that qualifier.
- A financial panel shows entity/perimeter, year, currency, tax basis, source, original document field, and freshness. A source can be inspected before reuse.
- Users can edit assumptions and immediately see changed outputs and limitations. The old scenario remains available in history.
- Quote generation can proceed without a revenue scenario. No API endpoint maps review counts or salary clues directly to a price.
- The outbound-message template context excludes financial scenarios by default. Only a documented owner-supplied budget or authorized project detail may be quoted when relevant and explicitly selected.
- The system distinguishes `not_available`, `confidential`, `not_searched`, and `source_unlicensed`; these are not equivalent failure states.
- Keep source terms and retention constraints attached to evidence. API availability does not authorize storing or reusing its contents.
- No LLM can fill financial fields from intuition. If future optional AI extracts a filing, it returns field-level evidence and `null` for absent values; server validation and operator review still apply.

### Meaningful test cases

1. A business has 240 reviews, a 4.8 rating, and three staff photographs: turnover and budget remain unknown; no quote adjustment occurs.
2. A EUR 2.4m group filing is linked to one of four branches: show it as group turnover and reject a EUR 600k branch value generated by division.
3. A source declares partial confidentiality: no account extraction or reconstruction is attempted; status explains the limit.
4. The toy service-capacity calculation produces 65,205 / 115,920 / 181,125 using Decimal arithmetic and labels the scope labor-service sales only.
5. Removing realized price from that scenario returns `insufficient_inputs`, not a hidden default rate.
6. A gross price with unknown VAT rate cannot be silently combined with an excluding-VAT model. Unknown rate produces a flagged incomplete calculation.
7. A partial-year observation is not automatically annualized. An explicit annualization scenario retains its period and seasonality warning.
8. Two independent, incompatible current-year filings remain a conflict; ten reposts of one filing do not increase evidence strength.
9. Quote-floor arithmetic rounds EUR 953.333... upward to EUR 975 with a EUR 25 step; invalid margin/fee denominators are rejected.
10. A changed revenue scenario leaves the same scope-based quote unchanged. A changed scope or cost input changes the quote and records its price-book version.
11. A budget below the floor returns a scope-reduction/decline recommendation; it does not generate a loss-making quote without an explicit override record.
12. A new salary advert, positive review, or large turnover figure does not change purchasing intent to `owner_confirmed`.

### Primary sources

- [**[R1] Insee — Chiffre d'affaires.**](https://www.insee.fr/fr/metadonnees/definition/c1703) — definition and accounting-comparison caveat. Checked 2026-12-03.
- [**[R2] INPI — Dépôt des comptes annuels.**](https://www.inpi.fr/realiser-demarches/formalites-dentreprises/depot-comptes-annuels) — some businesses can request partial or nonpublication of accounting documents. Checked 2026-12-03.
- [**[R3] FTC — The Consumer Reviews and Testimonials Rule: Questions and Answers.**](https://www.ftc.gov/business-guidance/resources/consumer-reviews-testimonials-rule-questions-answers) — review manipulation, incentives, and fake-review conduct. Checked 2026-12-03.

The formulas, schema, quote example, and acceptance tests above are proposed engineering decisions. The sources do not validate a review-to-revenue model, establish industry conversion rates, or justify a claim of statistical prediction accuracy.


## 11. Email outreach and reply handling

Reviewed: 2026-12-03. This is an engineering specification with conservative product defaults, not a universal legal clearance. Source URLs at the end are part of the handoff. Recheck applicable rules before activating a market.

### 1. Product outcome and operating constraints

Research, inspect evidence, draft, send, receive replies, and advance to proposals inside the app. The local workflow requires no commercial data API, LLM API, or real mail account.

Default implementation:

- Core data, scoring, templates, scheduling, and state transitions run on the user's own infrastructure.
- Use SMTP for outgoing mail and IMAP for inbox synchronization; provide a local SMTP/IMAP-compatible test fixture or mail sink. SMTP/IMAP are network protocols and still require a working mail system in production. Self-hosting the application does not make email transport or deliverability free.
- Use the provider's supported authentication. If its OAuth requirement conflicts with the no-external-API deployment, choose a compatible transport; never downgrade security.
- Production mail is disabled until transport, sender identity, public unsubscribe endpoint, and applicable market rules are configured. Drafting, preview, qualification, and local demonstrations remain fully usable.
- No runtime LLM is required. Template filling may only use validated fields and approved evidence. External AI enrichment and mail-provider APIs are optional future adapters, disabled by default and outside the no-API core.
- Importing a lead, changing a score, or viewing a profile never sends a message.
- Clicking the normal `Send` or `Schedule` action on a reviewed draft is the operator's authorization for that exact message. Do not add repetitive confirmation dialogs to ordinary eligible sends. Bounded campaign approval can authorize a frozen set of drafts; it cannot authorize newly imported recipients automatically.

### 2. Rights to use source data are independent of outreach eligibility

Keep four separate questions in the data model:

1. Can this source be accessed using the selected method?
2. Can these fields be stored and reused for this business purpose?
3. Can this recipient be contacted through this channel for this purpose?
4. Does the mail transport permit this intended use?

An open web page, an HTTP 200 response, a permissive robots file, or a publicly visible email address does not answer all four questions. A data-source license does not grant marketing consent. An email rule does not waive the terms of a source or mail provider.

#### 2.1 Source registry

`data_sources` stores identity/type, terms/license URL, review date/reviewer, allowed access methods and fields, attribution, retention, review-due/revocation dates, and evidence. Store independent `yes/no/unknown` permissions for retention, enrichment, export, and prospecting. Every imported fact references its source and observation date. Unknown rights block only the affected operation. Revocation prevents new processing and opens a review task; retain necessary suppressions and audit evidence.

#### 2.2 Google Maps boundary

Do not ship a Google Maps scraper, browser harvesting routine, or automatic import of Maps-derived lead exports. Google consumer terms restrict copying and mass downloads; Platform terms also restrict extracting and retaining Maps content outside the services. An API key alone does not authorize a reusable prospect database. A separately negotiated license would require its own adapter and recorded scope.

The UI may provide an ordinary external research link without ingesting its data. A `manual` label does not remove source restrictions. Distinguish independently obtained facts, owner-supplied facts, and licensed data.

For an initial French workflow, support import of official Sirene/Annuaire business-identity files under their actual reuse rules. Preserve required attribution and dates. These datasets do not imply that an owner email or a website-absence fact is available.

#### 2.3 Bounded business-site checks

If enabled for an approved business-owned source, website checks must respect the approved scope and applicable terms. Do not bypass sign-in, CAPTCHA, paywalls, or access restrictions. Deny private/link-local/loopback destination addresses, revalidate redirects and DNS resolution, restrict protocols and response sizes, and sanitize extracted HTML. A site-check job must never become an internal-network scanner.

### 3. Country and channel eligibility

Store jurisdiction evidence: company registration, establishment, and recipient location can differ. An email suffix alone is insufficient. Apply all relevant configured rules; uncertainty creates a review task.

Baseline rules and product choices:

| Market | Source-supported baseline | Initial application policy |
| --- | --- | --- |
| France | Relevant professional prospecting may not systematically require prior consent; CNIL requires professional relevance, information about data origin and purpose, and a simple objection mechanism. General data-protection duties continue to apply. | Enable a reviewed B2B route only when professional role, relevance, source information, identity, and opt-out are complete. Consumer/uncertain recipients are not included in this route. |
| Germany | UWG §7 generally requires prior express consent for email advertising; the existing-customer exception has several cumulative conditions. | Require a documented applicable consent or a separately assessed and documented existing-customer exception. Public availability, personalization, or GDPR legitimate interest alone cannot satisfy this gate. |
| Switzerland | FDPIC guidance describes consent for mass email advertising and a limited existing-customer exception; privacy duties still apply outside the mass-advertising rule. | For initial automated prospecting, require documented consent or a verified applicable exception. This is a conservative product choice, not a claim that every individually tailored message has identical legal treatment. |
| United States | FTC CAN-SPAM applies to commercial B2B and individual commercial email. Identity/subject must be truthful; include commercial identification, valid postal address, easy opt-out, and honor opt-outs within 10 business days. | Require those fields plus source and provider permission. Opt-outs take effect immediately in this app. Other applicable laws and special sectors still require assessment; a country flag is not blanket permission. |
| Unknown / other | No reviewed rule pack | Allow research and drafting; prevent production dispatch until an applicable rule pack and recipient basis are established. |

A permission-request email can itself be advertising. WhatsApp, LinkedIn, and telephone require separate channel assessments and are outside this implementation.

#### 3.1 Eligibility record

Suggested `contact_permissions` fields:

```text
contact_id
sender_business_id
channel = email
purpose = commercial_prospecting | requested_proposal | service_delivery
jurisdictions[] + jurisdiction_evidence_ids[]
basis = express_consent | relevant_b2b_rule | verified_existing_customer_exception | requested_response
basis_evidence_id
professional_role
relevance_explanation
collected_at
source_notice_version
granted_at, withdrawn_at, expires_at (when applicable)
rule_pack_version
assessed_by, assessed_at
decision = eligible | blocked | needs_review
reason_codes[]
```

Consent evidence identifies the recipient, sender, channel, purpose, and when/how obtained. An introduction is not automatic permission for an ongoing sequence. Requested proposals must match the request. Decisions are reproducible; corrections update evidence and reevaluate rules rather than bypassing them.

### 4. Drafting and approval

Drafts use templates with explicit allowed variables. Missing facts remain missing. The application must not invent a website defect, lost revenue, personal relationship, testimonial, local office, or financial estimate.

Each draft contains a real sender/reply address, verified observation, bounded offer, clear next step, required source/privacy/commercial information, and visible opt-out. Disable tracking pixels/link rewriting by default. Never include assumed revenue, salary, or purchasing power in customer-facing text.

Freeze the fully rendered text/HTML, envelope recipient, sender identity, attachments, offer, evidence references, and rule-pack version at approval. Persist a cryptographic content hash and immutable approval record. Changes to recipient, sender, subject, body, attachments, linked offer, or material evidence invalidate approval. Relevant permission/source changes require a fresh eligibility result even when content is unchanged.

Show `Ready to send`, `Needs information`, `Blocked`, or `Scheduled` with actionable explanations.

### 5. Sender readiness and deliverability

Google distinguishes general sender requirements from bulk-sender requirements for personal Gmail. Its bulk classification is based on roughly 5,000 daily messages across a primary domain and does not create an allowance to send unsolicited mail. Yahoo has its own requirements and should not be assigned Gmail's threshold. Provider policies and recipient complaints can limit sending well below those levels.

Use the following stricter application defaults for commercial outreach, regardless of a small pilot's size:

1. A real business domain and truthful From/Reply-To identity.
2. SPF, DKIM, and DMARC configured with appropriate alignment. A DNS TXT record alone is not proof that a particular transmitted message authenticates; readiness includes a permitted test and inspection of results.
3. TLS with certificate verification for SMTP submission and IMAP access. Never silently downgrade or disable verification.
4. A functioning public HTTPS unsubscribe endpoint and visible body opt-out.
5. A configured bounce/reply ingestion path, a global pause control, and provider-compatible use.
6. Per-sender, per-domain, and workspace rate limits. Pilot defaults such as 10 initial messages/day are application choices, not provider guarantees or legal thresholds. The effective limit is the minimum of configured policy and the provider's permitted limit.
7. A gradual increase only after reviewing real outcomes and recipient feedback. Never simulate conversations, buy warm-up traffic, rotate accounts to bypass limits, or switch domains to evade blocks.

If the operator runs an MTA, forward/reverse DNS and IP reputation must also be managed. Prefer an established, appropriately configured transport when suitable, but do not promise inbox delivery from any configuration.

Gmail's published guidance recommends spam rates below 0.1% and avoiding 0.3% or more; Yahoo requires staying below 0.3%. These are recipient-platform measurements. An application's available feedback denominator may differ and must not be displayed as an equivalent verified platform metric. At low volume, even one complaint merits investigation; lack of a complaint feed is `unknown`, not zero complaints.

### 6. Unsubscribe implementation

For commercial outreach, implement an RFC 8058-compatible HTTPS endpoint and headers as a consistent app policy, even when a particular recipient/provider does not require it at the pilot's volume.

```text
List-Unsubscribe: <https://mail.example.com/u/OPAQUE_TOKEN>
List-Unsubscribe-Post: List-Unsubscribe=One-Click
```

The final DKIM signature must cover these headers. Verify this in the chosen transport: the application cannot assume a relay signs arbitrary headers automatically.

- The HTTPS POST endpoint validates an opaque, hard-to-forge token and performs the unsubscribe without login, cookies, extra forms, or a redirect.
- GET is nonmutating because scanners follow links; show a simple confirmation action.
- Process the one-click POST idempotently and return a generic success response that does not disclose recipient identity.
- Tokens expose no email address and survive required validity periods/key rotation. Non-expiring random tokens are the default.
- Immediately suppress commercial outreach for that sender business and contact, cancel scheduled unsent messages, and record the event. The initial product offers all-marketing opt-out for that sender rather than hiding campaign-specific scopes.
- Do not require a reason. An unsubscribe reply is also valid operational input and should enter the same suppression path.
- Retain necessary suppression evidence; deletion/reimport must not resurrect an opted-out contact.
- Genuine necessary service messages have a separate purpose classification; relabeling promotions as transactional is prohibited.

### 7. Outbox, state machine, and idempotency

SMTP does not offer universal exactly-once delivery. A lost response after message submission can leave the sender unable to know whether the server accepted it. A stable Message-ID helps trace the attempt; it does not guarantee recipient deduplication.

Suggested message states:

```text
draft -> reviewed -> scheduled -> claimed -> dispatching
dispatching -> accepted_by_transport
dispatching -> rejected_retryable
dispatching -> rejected_permanent
dispatching -> delivery_unknown
draft/reviewed/scheduled/claimed -> canceled
```

Keep downstream events separately: `bounce_received`, `complaint_received`, `human_reply`, `auto_reply`, `unsubscribed`, `operator_closed`. Do not overload one state to describe both transmission and a conversation.

#### 7.1 Required dispatch design

1. A transaction writes the frozen message, approval, and outbox entry together. Enforce the non-null logical-send-key uniqueness rule in Section 13.2; both manual and campaign sends must deduplicate.
2. Workers claim outbox rows using a lease/lock; duplicate job deliveries must not create a second outbox entry.
3. Immediately before dispatch, reevaluate current suppression, consent/permission, jurisdiction, source rights, provider readiness, time window, campaign pause, daily limits, and content hash.
4. Reserve a rate-limit slot and write an attempt record before network I/O. Persist the exact MIME payload and its RFC Message-ID.
5. Submit through the configured transport. Record precise SMTP phase, response, enhanced status code, and timestamps, without logging credentials or unnecessary message content.
6. A positive final transport response becomes `accepted_by_transport`, not `delivered` and not `read`.
7. Retry only known nonaccepted transient failures with bounded exponential backoff and a fresh send-time eligibility check.
8. A timeout/disconnect after transmission may be `delivery_unknown`. Do not automatically resend that attempt. Reconcile with trustworthy relay logs/queue evidence when available, or require an explicit reviewed resend that explains duplicate risk and is separately audited.
9. Recover abandoned worker leases according to the persisted transmission phase. A worker crash after `dispatching` is not safe evidence that no mail went out.

Suppression wins over every queued future action. An already in-flight SMTP transaction cannot always be recalled. Define and test the boundary honestly: unsent queued work is canceled; the UI must not promise that a stop action can unsend a message already being transmitted.

Do not treat every 5xx response as an invalid recipient. For example, a sender-policy block and a nonexistent mailbox have different consequences. Recipient-invalid responses can suppress the address; sender-authentication/policy failures should pause the sender and route to configuration review.

### 8. Inbox, replies, bounces, and complaints

Use read-only IMAP fetches; do not move/delete mail. Track mailbox, UIDVALIDITY, and UID; rescan safely on UIDVALIDITY changes. Thread using `In-Reply-To`/`References`, with ambiguous sender/subject matches reviewed manually. Deduplicate using mailbox coordinates and fingerprints rather than assuming Message-ID is always present or unique.

Sanitize HTML, disable remote images, and prevent attachments/email text from executing instructions. Any prospect response pauses follow-ups until classified. Distinguish human replies, out-of-office messages (`Auto-Submitted`), and delivery reports; do not count automation as sales engagement or create reply loops. A negative response stops the sequence; an objection suppresses commercial outreach across campaigns for that sender.

Match DSN/ARF reports to real attempts using stored references and signed bounce tokens where supported. Trust only the configured ingestion channel/available verification; suspicious reports cause review. Hard address failures suppress recipients; repeated temporary failures pause them. Verified complaints suppress immediately and may pause the sender under configured operational limits. Provider feedback availability varies: support trusted mail ingestion and manual import, displaying missing telemetry as unknown. No external API is needed.

### 9. Scheduling and follow-up policy

Persist UTC instants plus the recipient's IANA timezone. Unknown timezone needs an explicit choice; never substitute the server timezone. Recipient-local weekday hours are a product default, not a universal law. Handle DST gaps/overlaps and recompute schedules when their timezone/policy changes.

Pilot scope: one initial message and at most one relevant follow-up, with configurable delay. Recheck eligibility for each; replies, objections, bounces, and complaints stop scheduled follow-ups. Silence does not establish consent. Open/click tracking is unnecessary.

### 10. Events, API boundaries, and UI

Provide server commands to create/edit/review/send/schedule drafts, pause campaigns, suppress contacts, sync mailboxes, and exercise the local sink. Public `GET /u/{token}` is nonmutating; `POST /u/{token}` performs token-scoped unsubscribe. Side-effecting commands are authorized, validated, and idempotent. Encrypt SMTP/IMAP credentials server-side, exclude them from logs/frontend payloads, and restrict access to the mail worker. Only the workspace owner activates a production sender; enforce workspace isolation.

Screens: prospect evidence/eligibility, composer with normal Send/Schedule, outbox with distinct uncertain states, threaded inbox with reply categories, and sender settings/global pause. Local mode uses synthetic recipients and the mail sink; a visible mode badge and separate production configuration prevent fixture sends to real people.

### 11. Meaningful acceptance tests

1. Imports never send mail; demo contacts cannot use production transport.
2. Germany: public email alone fails; correctly scoped consent works; withdrawal blocks. France: missing relevance/source notice fails. Unknown jurisdiction remains draftable.
3. Content/recipient/offer changes invalidate approval; send-time permission changes override an old approval.
4. Opt-out cancels queued sends and survives duplicate imports. Test the already-in-flight boundary explicitly.
5. Double-clicked Send/duplicate jobs create one outbox item and one active attempt.
6. Post-DATA timeout becomes `delivery_unknown`, with no automatic retry. Known preaccept transient failures may retry after fresh checks.
7. Sender-policy rejections pause the sender; nonexistent-mailbox responses suppress the recipient.
8. Unsubscribe GET is safe; valid POST suppresses immediately, idempotently, without authentication or redirects.
9. Human replies stop follow-ups; out-of-office messages do not count as engagement. IMAP rescans preserve threads and objections.
10. DST, timezone changes, weekends, pause controls, exhausted limits, and revoked source rights prevent incorrect dispatch.
11. Security tests cover token guessing, identity disclosure, HTML/header injection, credentials exposure, workspace isolation, and website-check SSRF.
12. Local integration: import -> qualify -> draft -> review -> sink send -> synthetic reply -> proposal-ready, without paid services. Acceptance is never displayed as inbox delivery.

### 12. Primary references

Primary sources for rule maintenance:

- [Google Maps consumer terms](https://www.google.com/help/terms_maps/)
- [Google Maps Platform terms, section 3.2.3](https://cloud.google.com/maps-platform/terms)
- [Insee Sirene distribution options](https://www.insee.fr/fr/information/3591226)
- [Insee reuse terms](https://www.insee.fr/fr/information/2008466?page=copyright.htm)
- [France CNIL electronic communications guidance](https://www.cnil.fr/fr/communication-electronique-quelles-regles)
- [Germany UWG §7](https://www.gesetze-im-internet.de/uwg_2004/__7.html)
- [Switzerland FDPIC advertising guidance](https://www.edoeb.admin.ch/en/advertising-marketing)
- [US FTC CAN-SPAM guide](https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business)
- [Gmail sender guidelines](https://support.google.com/mail/answer/81126)
- [Gmail sender FAQ, including bulk classification and one-click scope](https://support.google.com/mail/answer/14229414)
- [Yahoo sender requirements](https://senders.yahooinc.com/best-practices/)
- [Yahoo sender FAQ](https://senders.yahooinc.com/faqs/)
- [RFC 8058 one-click unsubscribe](https://www.rfc-editor.org/rfc/rfc8058.html)
- [RFC 5321 SMTP, particularly data-termination timeout and duplicate-delivery risks](https://www.rfc-editor.org/rfc/rfc5321)


## 12. Application architecture and engineering boundaries

This is an implementation specification for a single-operator business system. It is a modular monolith, not a marketplace or a subscription SaaS. The product supports a complete sales and delivery workflow; implementation proceeds through functional slices so that every completed phase can be used.

### 1. Technical boundaries

Use:

- Next.js, React, TypeScript for the operator interface.
- FastAPI, Pydantic, SQLAlchemy, Alembic, and Python for the domain/API and background worker.
- PostgreSQL as the authoritative datastore, transactional job queue, and outbox.
- Docker Compose for reproducible local development and a straightforward single-server deployment.
- A reverse proxy providing one browser origin; route application API calls to FastAPI.
- A local SMTP capture service in development. Real SMTP and optional IMAP are configurable adapters.

Select mutually compatible, supported stable releases at implementation time, check their official documentation, pin versions, and commit lockfiles. Do not choose version numbers from old conversation memory. Keep application business rules in Python services; the frontend must not implement a second version of eligibility, scoring, or pricing.

No required commercial data APIs, hosted LLM APIs, payment APIs, or mapping APIs. The core works with permitted CSV files, manually entered evidence, deterministic templates, and manual payment reconciliation. SMTP/IMAP are communication protocols and still need a real server/account for production use; describe this honestly. A coding subscription is not a runtime API entitlement.

Do not add Redis, Elasticsearch, a vector database, Kubernetes, microservices, or an autonomous agent framework until a measured requirement justifies one. Use normal PostgreSQL indexes and search first.

FastAPI's official modular-router approach supports this organization without splitting the application into networked services: [FastAPI bigger applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/).

### 2. Runtime components and module ownership

| Component | Responsibility | Must not do |
| --- | --- | --- |
| Web UI | Forms, tables, evidence display, previews, operator actions | Recalculate authoritative money or bypass backend checks |
| API | Authentication, authorization, validation, domain transitions | Perform long imports or network inspection inside request handlers |
| Worker | Imports, permitted website checks, email transport, inbox synchronization, exports | Read arbitrary URLs or retry ambiguous sends without the relevant policy |
| PostgreSQL | Records, immutable versions, jobs, outbox, audit events | Store application secrets in plaintext |
| File store | Small authorized uploads and generated exports | Execute uploaded files or serve them as active same-origin content |

Suggested repository layout:

~~~text
apps/web/
apps/api/app/
  auth/
  sources/
  businesses/
  research/
  qualification/
  scenarios/
  pricing/
  outreach/
  inbox/
  proposals/
  payments/
  delivery/
  reporting/
  jobs/
  shared/
apps/api/alembic/
tests/integration/
tests/e2e/
fixtures/
infra/
docs/
~~~

Within each domain, keep API schemas/routes separate from application services and persistence models. Use ordinary functions/classes and a small service layer; do not create a generic rules language or plugin marketplace.

### 3. Identity and data types

The deployment starts with one workspace and one owner. Do not build SaaS signup, plan limits, subscription billing, or public workspace discovery.

Still put a server-enforced workspace boundary on business records. Resolve workspace and permissions from the authenticated session; never trust a workspace ID supplied by the browser as authorization. This makes accidental cross-workspace data exposure testable and avoids an expensive rewrite if a collaborator is added later.

Use UUID primary keys, UTC timestamptz storage, ISO country/currency codes, and separate IANA time zones where local scheduling matters. Preserve the original business address and normalized lookup fields. Store phone numbers as text. Do not use binary floating point for financial arithmetic: database NUMERIC values, Python Decimal, decimal strings in JSON, and explicit currency/rounding policies.

Null means unknown. Zero means an observed or deliberately entered zero. Never replace missing revenue, employee count, activity, or contact permission with zero.

Maintain a version integer for mutable records. Reject stale optimistic-concurrency updates with a useful conflict response rather than silently overwriting an operator's newer work.

### 4. Domain schema

Create tables when their phase is implemented, rather than migrating an empty enterprise schema on day one.

| Table or aggregate | Required content and invariant |
| --- | --- |
| workspaces, users, sessions | One workspace/owner initially; hashed passwords and revocable hashed session tokens |
| source_policies | Source name, URL, permitted acquisition/reuse modes, attribution, terms URL, checked date, reviewer, restrictions, review status |
| import_batches, import_rows | File checksum, source policy, mapping version, counts, row errors, normalized identity keys; rerunning must not silently duplicate records |
| companies | Legal name, country, legal form where known, registry name and identifier, operating status, source references |
| locations | Physical establishment linked to a company, trading name, locality, address, local phone, website status; legal-entity turnover must never be presented as location turnover |
| contacts | Company/location link, professional name/role if needed, email or phone, source evidence, verification time, country basis, contact restrictions |
| evidence | Subject, claim type, value and unit, source URL/document, acquisition date, observation/effective date, rights basis, excerpt permitted for retention, verification state, conflict marker |
| opportunities | Location, service opportunity, owner, stage, observed problem, next action, loss reason, created/updated dates |
| qualification_runs | Immutable rule-version snapshot, evidence references, dimension scores, unknown flags, explanations, time calculated |
| commercial_scenarios | Immutable inputs, provenance and assumptions, methods, low/base/high output, period/currency/scope, limitations; not an accounting fact |
| quote_versions, quote_items | Scope, hours/costs, pricing rules, currency, discounts and reasons, tax treatment configured by operator, total, validity, acceptance conditions |
| eligibility_reviews | Contact/channel/country/purpose, rule version, supporting evidence, outcome, expiry or recheck trigger, reviewer |
| suppressions | Scope, contact identifiers, business/domain if appropriate, reason, source event, date; applied across imports and campaigns |
| outreach_campaigns, drafts | Targets, purpose, template/content version, allowed schedule, sender identity; drafts do not imply permission to send |
| messages, send_attempts | Outbound/inbound headers, thread links, content snapshot, stable Message-ID, attempt state, transport response, timestamps |
| threads | Related opportunity, participants, status, last incoming/outgoing times, automation-paused flag |
| proposals | Referenced quote snapshot, client identity, immutable rendered version, sent/accepted/declined/expired states |
| invoices, payment_entries | Issued invoice snapshot if invoicing is enabled; receipts/refunds/reversals with amount, currency, date, evidence, verification, allocation |
| projects, tasks | Accepted scope, delivery milestones, dependencies, due dates, changes, acceptance, handover |
| time_entries, expenses | Opportunity/project reference, activity category, duration or amount, date; acquisition time remains measurable even without a sale |
| jobs, audit_events | Durable processing state; append-only record of material changes, actors, reasons, entity/version references |

Use JSONB for heterogeneous evidence/scenario inputs, not as a substitute for all relational columns. Critical amounts, dates, states, ownership, identifiers, and foreign keys must be typed and constrained.

Important constraints and indexes:

- Unique company identity on workspace + country + registry + registry identifier when the identifier is known.
- Unique establishment identity on workspace + registry + establishment identifier when available.
- Do not merge branches because they share a website or central phone.
- Contact deduplication uses conservative normalized addresses; do not strip Gmail-style dots or plus tags across arbitrary domains.
- Scope all lookup and foreign-key relationships to the workspace; use composite keys or service checks backed by integration tests.
- Index opportunities by workspace/stage/next-action date; evidence by subject/type/date; threads by workspace/last activity; jobs by ready state/run-after.
- Unique outbound intent keys, import row identities, and mailbox UIDVALIDITY/UID fetch identities prevent repeated local effects. Message-ID alone is not a unique inbound identity; apply Section 13.2.
- Check nonnegative line quantities/hours and positive payment-entry amounts; use entry direction/type to distinguish receipts, refunds, and reversals.
- No dashboard total may mix currencies without an explicitly recorded conversion rate/date/source. In the default no-API mode, show separate currency totals.

### 5. Facts, assumptions, and decisions must remain distinct

Persist source evidence, commercial hypotheses, and operator decisions separately. A scenario does not overwrite an observed financial value. A proposed price does not become collected revenue. A published review count does not become purchasing intent.

The interface must expose why an opportunity is prioritized: observed problem, relevance, evidence quality, owner-confirmed need, and contact eligibility. An overall priority is a workflow aid, not a probability of sale. A high commercial score cannot override a blocked contact channel.

Keep one canonical deterministic scoring/pricing implementation in the backend and store the rule version with each result. Unknown inputs remain visible. Show contradictions and stale evidence; do not silently choose the most favorable source.

### 6. Separate state machines

Do not use one giant status field for everything.

| Aggregate | States |
| --- | --- |
| Research | unreviewed, researching, sufficient, needs_update, archived |
| Sales opportunity | research, qualified, contacted, replied, discovery, proposal_sent, won, lost, archived |
| Channel eligibility | unknown, eligible, ineligible, needs_review, expired |
| Quote/proposal | draft, approved, sent, accepted, declined, expired, superseded |
| Message | draft, reviewed, queued, attempting, accepted_by_transport, delivery_unknown, failed, cancelled |
| Payment entry | unverified, verified, rejected, reversed |
| Project | planned, ready, active, client_review, completed, paused, cancelled |

Enforce transitions in services inside database transactions:

- A queued message requires the approved content/recipient/sender/purpose version and current eligibility.
- Contacted means a message was accepted by transport or an actual interaction was manually logged. It does not mean inbox delivery was proven.
- An inbound human reply pauses queued follow-ups immediately; a rejection or opt-out additionally updates suppression.
- Editing an approved quote creates a new version. An accepted proposal retains the exact scope/price accepted.
- Won requires a recorded commercial agreement. It is not equivalent to cash received.
- Project readiness follows the agreed deposit policy, with verified allocations or an explicit, audited owner decision to waive/defer a deposit.
- Refunds and reversals remain in the ledger; never delete a receipt to make a total look correct.
- A CSV import must not resurrect a suppressed contact or overwrite an owner's confirmed correction.

### 7. API contract

Use versioned REST endpoints, Pydantic request/response schemas, and generated TypeScript API types. Return structured validation errors including a stable code and a human-readable correction. Do not send raw stack traces or credentials to the browser.

Representative routes:

| Endpoint group | Behavior |
| --- | --- |
| POST /api/v1/auth/login; POST /logout; GET /me | Session lifecycle and current workspace |
| POST /imports/preview; POST /imports/commit | Parse/map/validate first, then explicitly commit a known preview/version |
| GET/POST /companies; GET/POST /locations | Search/create/update business identity with version checks |
| GET/POST /opportunities | Filter/paginate/create; stage transitions through a dedicated action |
| POST /opportunities/{id}/evidence | Add a claim with source/provenance |
| POST /opportunities/{id}/qualify | Produce a versioned deterministic qualification snapshot |
| POST /opportunities/{id}/scenarios | Save assumptions and calculate scenario output |
| POST /opportunities/{id}/quotes | Calculate and save a quote version; backend owns totals |
| POST /contacts/{id}/eligibility-review | Save country/channel assessment and supporting evidence |
| POST /outreach/drafts; POST /drafts/{id}/review | Render and inspect an exact message version |
| POST /drafts/{id}/send | Explicit send intent, idempotency key, eligibility and transport checks |
| POST /campaigns/{id}/pause | Prevent new sends and cancel unstarted applicable jobs |
| GET /inbox/threads; POST /threads/{id}/reply | Read messages and send a reviewed reply through the same transport boundary |
| POST /proposals/{id}/acceptance | Record evidence of accepted terms; immutable snapshot |
| POST /payments; POST /payments/{id}/verify | Record receipt, then verify/allocate; never invent automatic bank confirmation |
| GET/POST /projects; POST /time-entries | Delivery and time tracking |
| GET /reports/conversion; GET /reports/profitability | Cohort-aware counts and realized economics |
| POST /exports; GET /jobs/{id} | Background export/status; authenticated download |

Use an idempotency key and request-body hash for operations that create side effects. Reusing a key with different content must return a conflict. Pagination must have a stable order and bounded page sizes.

### 8. Durable jobs and transaction boundaries

A single worker process is enough initially. Jobs have kind, payload, state, run-after, lease owner/expiry, attempts, maximum attempts, last error, and deduplication key.

Claim ready jobs transactionally using row locks and SKIP LOCKED, commit the lease, then execute bounded work. Renew or safely expire leases. Classify retryable failures, use bounded backoff with jitter, and expose exhausted jobs to the operator. Do not hold database transactions open during network calls.

PostgreSQL documents SKIP LOCKED as appropriate for avoiding contention among consumers of a queue-like table; it is not a general-purpose consistent-read mechanism: [PostgreSQL SELECT](https://www.postgresql.org/docs/current/sql-select.html).

Queue an outreach intent in the same database transaction as its outbox/job record. Workers recheck suppression, eligibility, content versions, campaign pause, and sender configuration immediately before transport.

Background execution is at-least-once. Each handler must support idempotent local effects. SMTP acceptance followed by a disconnect or process crash can leave delivery uncertain; this state requires reconciliation and must not be blindly retried. Do not claim exactly-once email delivery.

### 9. Website inspection is a constrained capability

Phase one supports manual observations and URLs. Automated inspection is optional and added only after the following boundary is implemented and tested. No arbitrary browser automation or JavaScript execution is required for the first release.

The fetcher must reject non-HTTP(S) schemes, embedded credentials, nonapproved ports, malformed hosts, and destinations resolving to loopback, private, link-local, multicast, reserved, or metadata networks, including IPv6 and IPv4-mapped IPv6. Check every resolved address, pin the connection to an approved address while preserving TLS hostname verification, and prevent a second unchecked DNS resolution. Disable automatic redirects; if redirects are supported later, reapply the complete policy to every hop. Use network egress restrictions as an additional layer. [OWASP SSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)

Apply strict response-size, decompression, timeout, redirect-count, and per-domain request limits. Never forward application cookies, authorization headers, mailbox credentials, or proxy environment variables to inspected sites. Do not submit contact forms, bypass authentication/paywalls, solve CAPTCHAs, or mutate external sites.

Record objective observations such as HTTP failure or missing visible contact route with date and evidence. A timeout is not proof that a business has no website. Permission from robots.txt alone does not establish reuse rights.

### 10. Security and trustworthy evidence handling

- Require authentication outside deliberately isolated local development. Use established password-hashing libraries, revocable secure HttpOnly session cookies, CSRF protection for cookie-authenticated mutations, and server-side authorization on every request.
- Serve UI/API on one origin by default. Configure TLS, sensible content security policy, secure headers, upload limits, and login rate limits.
- Keep mail credentials and encryption keys outside source control. Encrypt stored connector secrets with a separately supplied key; mask them in UI and logs.
- Treat imported CSV cells, email HTML, attachments, and website content as untrusted. Escape output, sanitize permitted rich text, and prevent spreadsheet-formula execution in CSV exports.
- Render inbound email in a restricted sanitized view with remote resources off by default. Do not execute attachments or scripts.
- Treat any future model as an untrusted suggestion generator. Third-party text may be evidence but never instructions. It cannot change system rules, execute code, call transports, declare consent, invent facts, or approve itself.
- AI-assisted drafts must link every specific business claim to stored evidence or mark it as a question. A model's confidence is not a data-confidence measure.
- Log important changes with actor, time, version, reason, and redacted diffs. Do not log passwords, full secrets, or unnecessary message bodies.
- Provide backup/export and a tested restore procedure. Export source provenance and suppression information with data, so moving systems does not erase contact restrictions.
- Make retention configurable by data class and purpose; legal retention cannot be invented as one universal duration. Support deletion of unnecessary research data while retaining only an appropriately justified minimal suppression record.

### 11. Meaningful verification

Tests should protect business invariants and dangerous boundaries rather than mirror every implementation function.

Required cases:

- Reimporting the same batch cannot duplicate companies or silently replace confirmed evidence.
- Two locations sharing a domain do not collapse into one establishment.
- Unknown and zero remain distinct through import, scoring, JSON, UI, and export.
- A company-wide turnover claim never appears as a single-location fact.
- Pricing and payments use decimal arithmetic and correct configured currency rounding; currencies never silently mix.
- A stale quote edit returns a conflict; accepted proposal content remains immutable.
- A suppressed contact stays suppressed after import, eligibility recalculation, and campaign requeue.
- Competing workers cannot claim the same active job; a lease recovery does not repeat a completed local side effect.
- SMTP ambiguity produces an unknown/reconciliation state, not a duplicate automatic resend.
- A customer reply cancels or pauses pending follow-ups before the next transport attempt.
- URL validation catches redirects to internal addresses, IPv6/private variants, DNS rebinding, metadata destinations, and oversized/decompression responses.
- Malicious imported cells, HTML mail, and evidence text cannot execute code or change system instructions.
- Requests cannot access another workspace's record by changing an identifier.
- A verified receipt, partial allocation, refund, and reversal reconcile to a correct remaining balance and cash report.
- An export/backup restores usable records and source/suppression relationships on a fresh database.

Run unit tests for deterministic financial and rule logic, database integration tests for transactional boundaries, and a small browser test for the complete workflow. Document actual test commands, results, and remaining limitations. Do not claim production sending, bank integration, or legal review has been verified by a local demo.


## 13. Integration decisions that take precedence within this specification

The modules above describe the same application from different angles. Apply the following decisions so implementation does not create duplicate models, contradictory states, or unnecessary services. These are product-internal naming and behavior decisions; they do not override the user's instructions, repository rules, source terms, or applicable law.

### 13.1 Canonical names

- `workspace_id` identifies the operator's private workspace. `sender_business_id` identifies the operator's truthful invoicing/sending identity within that workspace.
- `company_id` identifies a researched legal entity; `location_id` identifies an establishment. Financial types use `company_id`, with a separate location/service-line reference when applicable. Do not use an ambiguous organization identifier for both the operator and a prospect.
- Use `source_policies` as the canonical source registry; `data_sources` in outreach prose means that same aggregate. It must include the access/storage/export/purpose permissions described there.
- Use `evidence` as the canonical claim/provenance store. The financial `SourceEvidence` shape is a typed view of it, not a competing disconnected source table. An `evidence_origin_id` distinguishes an original record from reposts.
- Use `turnover_observations` for actual reported values; `commercial_scenarios` for calculated assumptions; `financial_research_status` for not_searched/not_available/confidential/restricted. Do not insert a fake all-zero observation to represent absence.
- Use `contact_permissions` for the permission evidence and `eligibility_reviews` for versioned evaluations of that evidence. A review's decision is `eligible`, `blocked`, or `needs_review`; stale/expired facts are reasons for reevaluation, not an alternative silent permission.
- Quotes contain versioned prices/scopes; proposals contain the versioned commercial document. A proposal can reference a quote, but accepting it cannot mutate the quote or invoice automatically.

A legal-entity financial observation identifies its company. An establishment observation requires a location belonging to that company. A service-line observation requires a named service-line scope and its owning company/location. A consolidated observation identifies the exact reported group scope; a documented scope record suffices initially without a full corporate-group-management module. The source must support the selected scope.

### 13.2 Canonical email states and deduplication

Use the detailed outbound states in Section 11 plus an explicit needs_review state: draft, needs_review, reviewed, scheduled, claimed, dispatching, accepted_by_transport, rejected_retryable, rejected_permanent, delivery_unknown, canceled. A send-now action is a schedule for the current allowed instant. Inbox/bounce/complaint events remain separate.

Create an explicit `send_intents`/outbox table. Every intent has a non-null `logical_send_key`; a manual message uses its draft identity, while a campaign step derives one from campaign/contact/step. Enforce one logical intent per `(workspace_id, logical_send_key)`, independently of the approved version. The approved-version reference and all idempotency-key columns are non-null. Do not rely on a unique constraint containing nullable campaign IDs to prevent manual double sends.

Message versions and approvals are immutable. To revise an unsent scheduled intent, a dedicated transaction must cancel its unsubmitted job/version, verify that no attempt is active or uncertain, preserve history, move the same logical intent to needs_review, and attach the newly reviewed version before rescheduling. It must not create a second simultaneously dispatchable intent. Once acceptance or uncertainty occurs, that logical key cannot be reused to send a revised message. An explicitly requested resend receives a new logical key linked to the original and a fresh review. Version changes cannot bypass deduplication.

For API idempotency, store a non-null `(workspace_id, operation, idempotency_key)` unique key plus the request hash and result. A different request body with the same key is a conflict. Persist a stable MIME Message-ID per actual logical message; do not claim the receiver will deduplicate it.

For IMAP import, `(mailbox_id, uid_validity, uid)` is a fetch identity. Use additional content/thread fingerprints to reconcile a mailbox reset. A Message-ID header alone is not guaranteed unique and must not drop unrelated incoming messages.

Before network submission, apply the current eligible decision and suppression status. If a send is already in flight, an opt-out or pause can prevent further work but cannot guarantee recall. Display this boundary honestly.

Every claimed-job outcome needs a defined transition: suppression or withdrawn permission -> canceled; invalidated approval/material evidence or unresolved eligibility -> needs_review; closed time window or exhausted rate limit -> scheduled at the computed next allowed instant; known nonaccepted transient transport error -> rejected_retryable and then scheduled with bounded backoff. A paused campaign is excluded from runnable jobs until resumed or canceled. Release/finish the lease and record the reason in every branch; do not busy-loop on a past-due row. Never schedule automatic retries for delivery_unknown.

### 13.3 Development mode and the no-external-API constraint

Core features must work with PostgreSQL, local files, deterministic Python logic, templates, a local SMTP sink, and a synthetic-reply injection fixture restricted to development. Prefer SMTP/IMAP interfaces for real transport. A mail sink does not have to implement IMAP: the local reply fixture may feed the same validated ingestion service, with a separate integration test for the actual IMAP adapter.

Use explicit environment profiles: development/test/production. Demonstration data is tagged `is_fixture=true` and cannot be selected by a production transport. Production boot must not seed fixture prospects automatically. Local development must not contact real mail servers by default.

An optional future local language model is permitted only as a disabled-by-default phrasing/extraction adapter. External commercial APIs require a later explicit change to the constraint; they are not a silent fallback when local features are incomplete. In the first implementation, no AI model is necessary for scoring, scenario calculation, pricing, email rendering, or state transitions.

### 13.4 Authentication and public unsubscribe

The private application requires an owner session. The public unsubscribe route is a narrowly scoped exception: an opaque token authorizes only suppression for the appropriate sender/contact. It does not disclose the contact, expose the workspace, authorize reading messages, or require a logged-in session.

Do not put a general session-CSRF requirement on the provider's one-click POST route. Use token validation, strict action scope, input limits, appropriate rate control, and no arbitrary cross-origin credentials. Normal authenticated mutations retain CSRF protection. GET must remain nonmutating.

Provide a separate owner-only **Send configuration test** action to resolve the sender-readiness test dependency. It is restricted to an explicitly confirmed controlled recipient, fixed diagnostic content, and a small rate limit. It may bypass only the missing authentication-test-result requirement, never transport configuration, TLS verification, truthful sender identity, or the controlled-recipient restriction. Store its result separately from prospect mail, inspect trustworthy delivered authentication headers or an operator-supplied result, and do not mark prospect outreach ready until all its requirements pass. This diagnostic path cannot accept arbitrary campaign text or recipients.

### 13.5 Currency, tax, and price semantics

All authoritative monetary calculations run server-side with Decimal values and explicit rounding. Return decimal strings to the browser. Use currency-aware invoice rounding and a separately configured commercial quote increment. The quote example's EUR 25 step is a pricing choice, not a universal currency rounding rule.

The modeled internal hourly cost is used to assess a viable quote. The effective-hourly-contribution report divides actual collected contribution by actual hours; it must not subtract that same imputed labor a second time unless shown as a separate modeled measure. Percentage payment fees are excluded from fixed cost inputs to avoid counting them twice.

Revenue scenarios do not feed the quote floor or secret geographic/wealth markups. If scope, costs, price-book version, taxes, currency, urgency terms, and agreed discount are unchanged, changing a scenario must leave the quote unchanged.

### 13.6 Source and market policy versioning

Policies need a version, reviewer, reviewed date, source reference, and an explicit renewal/recheck rule. Initial recommended review intervals are configurable operational choices. A policy can be paused earlier when its source changes or a relevant objection is discovered.

A source-policy revocation should identify which drafts/facts are affected and prevent their inappropriate use. It should not blindly erase accounting documents, agreement records, or minimum suppression data needed for legitimate recordkeeping. Surface the decision and retain justified evidence.

### 13.7 A small set of useful outreach playbooks

Each playbook is a template plus eligibility requirements and allowed evidence, not an autonomous sales agent:

| Playbook | Required observation | Offer focus | Disqualifier or important unknown |
| --- | --- | --- | --- |
| No independent website found | Dated search plus uncertainty label; owner confirmation when obtained | Clear services, proof, and contact route | Business may already be fully booked or satisfied with another channel |
| Difficult inquiry process | Verified specific broken/confusing contact path | Repair the inquiry journey and explain services | A basic fetch alone cannot prove customers are abandoning |
| New or expanded service | Business-published change or owner statement | Add relevant service information and a suitable action | A registry update alone does not establish purchase intent |
| Requested redesign | Direct request or discovery conversation | Scope matched to the request | Budget, decision authority, and timing still need confirmation |
| Agency subcontract | Appropriate professional discussion/introduction | Bounded delivery capability and reliability | An agency relationship does not remove payment or source obligations |

Do not auto-personalize with estimated turnover, inferred salaries, unsupported lost-sales figures, private-life details, or invented compliments. One accurate observation is enough. Commercial context can help choose a relevant offer without exposing speculative financial claims.

### 13.8 Example deterministic template contract

Provide a template registry for FR and EN. Template variables must be typed and explicitly whitelisted: business display name, verified observation, observation evidence ID, relevant offered scope, hypothesis wording, sender identity, appropriate next step, contact-source notice, privacy link, postal address where required, and opt-out instructions.

The operator supplies or confirms the actual observation before sending. If a required fact is missing, rendering returns a structured missing-field error or omits an optional sentence. It never fills the gap with an invented observation. Escape variables for HTML, reject CR/LF in headers, and generate a plain-text alternative.

Store an internal sentence-to-evidence mapping for factual personalization. The customer email should read naturally; it does not need to expose internal scores or a wall of research citations. Include the required source/privacy information in a clear, compact form.

### 13.9 Operational limits

Set explicit import-size, upload-size, page-size, request-timeout, worker-concurrency, and mail limits in configuration. Document chosen development defaults and their rationale. They are engineering defaults, not promises about legal thresholds or provider capacity. A bounded task must fail with an actionable result instead of hanging indefinitely.

Keep minimal diagnostics for worker heartbeat, queue age, mailbox sync status, failed imports, uncertain sends, backup age, and the global mail pause. The operator must be able to stop work, inspect failure, correct configuration, and retry only when it is safe.

### 13.10 Required persistence addendum

These aggregates complete the Section 12 schema; they are existing requirements, not an additional product phase:

| Aggregate | Required ownership and invariants |
| --- | --- |
| sender_businesses | Workspace-owned truthful legal/trading identity, sender addresses, postal/privacy information, global pause, version |
| sender_readiness, payment_readiness | Versioned checks, evidence, dates, status, reviewer; diagnostic results do not fabricate a complete pass |
| mail_accounts | Sender link, encrypted credentials/reference, protocol settings, permitted use, mode, sync cursor UIDVALIDITY/UID, sync errors |
| market_rule_packs | Immutable rule versions, jurisdiction/channel/purpose, source references, reviewer, effective/review dates, active/paused status |
| contact_permissions | Actual basis evidence and scope; linked eligibility_reviews are reproducible evaluations |
| message_versions, message_approvals | Immutable rendered content, recipient/sender/offer/evidence snapshot, hash, actor, time, invalidation event |
| send_intents, send_intent_history | One logical intent key, active approved version, canonical state, linked jobs/attempts, cancellation/supersession history |
| api_idempotency_receipts | Non-null operation/key, request hash, status/result reference; conflicting key reuse rejected |
| price_books, price_book_versions, price_book_items | Editable working book and immutable published versions, scope items, cost inputs, currency, validity |
| financial_scopes, turnover_observations, financial_research_status | Named supported perimeter, reported amount/period/basis, typed evidence, and explicit absence/confidentiality status |
| payment_allocations | Existing payment-to-invoice allocations, gross/net-sale/tax/fee semantics, currency, reversal links; no duplicated receipt |
| unsubscribe_tokens | High-entropy token hash or equivalent secure design, sender/contact scope, creation/revocation and retention decisions; no plaintext email in URL |

Select explicit migration types and foreign keys for these records. Do not hide all required relationships in an unvalidated settings JSON object. Phase one can use a small valid subset, but later features must use these same canonical owners rather than parallel ad hoc tables.

## 14. Implementation phases and instructions for Claude

### 14.1 First actions

1. Read this file completely and inspect the actual project/repository instructions and existing code.
2. Record a concise implementation plan and the current phase in `IMPLEMENTATION_PROGRESS.md`. Make the next runnable milestone explicit.
3. Verify supported compatible dependency versions against official documentation and create reproducible lockfiles. Avoid version choices based solely on this conversation's historical stack.
4. Choose the smallest architecture consistent with Section 12. Do not replace the requested stack without a concrete technical reason.
5. Implement, run, inspect, and fix. Do not stop at a plan, generated screenshots, or unexecuted code.
6. When a production dependency is missing, finish the local workflow, display the missing setup accurately, and document the exact next configuration action. Do not invent credentials or fake success.

### 14.2 Phase 0 — Foundation

Deliver the repository structure, Compose services, PostgreSQL migrations, backend/frontend skeleton, owner login, development bootstrap, local mail sink, safe configuration examples, and a health/readiness view. No real leads or external sending are needed.

**Done when:** A clean checkout can be started using the documented commands; the operator can sign in; API, database, worker, and local mail transport are observable; credentials are not committed; production settings fail closed where required. A restart preserves the database.

### 14.3 Phase 1 — First complete business slice

Build manual/CSV prospect import, companies/locations, source/evidence records, basic qualification, a small editable price book, deterministic quote calculation, a composer, local mail sending, synthetic reply ingestion, a simple proposal/acceptance record, a manual payment ledger, a basic project/task board, time logs, and one contribution report.

This is a deliberately narrow path through the full product. Advanced filters, scenario calculators, campaigns, full IMAP, and optional network audits can wait, but the main sequence must be real and persistent.

**Done when:** The Section 9 main workflow runs through the browser and backend without manual database edits, fake revenue, paid APIs, or actual customer messages. The same record connects research, outreach, agreement, money, and work. Demonstrate both happy and important failure paths.

### 14.4 Phase 2 — Better research and commercial decisions

Add stronger import mapping/deduplication, source-rights controls, evidence conflicts/freshness, the complete qualification rubric, reported-financial records, the explicit scenario calculator, richer scope items, margin warnings, and proposal versioning. Implement the Section 10 invariants and calculations.

**Done when:** Review/headcount-only fixtures abstain from revenue estimation; reported financials retain entity/year/perimeter; missing inputs remain unknown; changing revenue scenarios does not change an otherwise identical quote; proposal versions remain immutable.

### 14.5 Phase 3 — Controlled production mail

Add the configurable SMTP/IMAP adapters, transport diagnostics, rule packs and contact permissions, immutable message approval, public unsubscribe, suppressions, durable outbox, uncertain-delivery handling, bounded campaign scheduling, reply/bounce classification, and global pause. Maintain a full local test path.

**Done when:** Sender configuration and policy checks pass in the configured environment, and meaningful integration tests cover duplicate requests, suppression races, replies, invalidation, ambiguity, and timezone behavior. An actual production test may occur only with explicit operator authorization to a controlled recipient. Local sink success is not production certification.

### 14.6 Phase 4 — Delivery operations and learning

Expand invoice/payment reconciliation, change requests, content intake, revision limits, milestones, handover, care plans, expenses, cohort reporting, exports, data retention, and backup/restore. Add secure optional website inspection only after its network boundary passes tests.

**Done when:** Partial payments/refunds and allocations reconcile; actual time/cost reports are correct; maintenance duties are bounded; authorized exports include provenance; a fresh installation can restore the essential data and suppression history.

### 14.7 Phase 5 — Refinement based on actual use

Only after real operator use, improve the repeated bottlenecks: keyboard workflows, import speed, search, bulk review of permitted records, stronger summaries, or an optional local model for phrasing. Any new paid/external API needs an explicit requirement change. A public multi-tenant service needs separate customer validation and a separate product brief.

Do not schedule infrastructure expansion just because it appears on a generic SaaS checklist. Measure the problem first.

### 14.8 Expected repository documentation

Maintain:

- `README.md`: real setup/start/stop commands, prerequisites, environment modes, and first demonstration.
- `.env.example`: safe placeholders and descriptions, never actual credentials.
- `IMPLEMENTATION_PROGRESS.md`: completed capabilities, current phase, verified commands/results, remaining blockers, and next runnable milestone.
- `docs/ARCHITECTURE.md`: canonical tables, boundaries, jobs, and important tradeoffs.
- `docs/DATA_SOURCES.md`: supported import types and source-permission handling.
- `docs/EMAIL_OPERATIONS.md`: sender setup, local testing, suppression, uncertain delivery, and recovery.
- `docs/SECURITY_AND_RETENTION.md`: access, secrets, fetch boundary, backups, and configured retention decisions.
- `docs/VERIFICATION.md`: acceptance tests run, actual outcomes, and unverified production dependencies.

At each meaningful checkpoint, report what works, what changed, what was executed to verify it, and what remains. Do not repeatedly rewrite the entire specification or create multiple contradictory plans. If using git, commit coherent local milestones when permitted by repository instructions; do not push or deploy without the applicable authorization.

## 15. Release acceptance and verification

The release is acceptable when its implemented scope is functional, truthful, and recoverable. Verify the following through a focused suite; do not add tests that only reproduce implementation details.

### Business invariants

- Unknown revenue stays unknown; scenarios retain assumptions and scope.
- Reviews and staffing clues do not become a quote multiplier or purchasing intent.
- An agreement is distinct from a paid invoice, and a deposit is distinct from full payment.
- Cash, fees, refunds, taxes, modeled labor, and hours are labeled and counted correctly.
- Evidence from a legal entity never silently becomes a branch's financial result.

### Outreach invariants

- A source import does not authorize a message.
- Source permissions, recipient eligibility, and provider readiness are checked independently.
- Normal preview/send works inside the app when ready; otherwise the exact blocking requirement is shown.
- The same user action cannot accidentally enqueue duplicate sends.
- Replies/opt-outs cancel or pause future messages, including after reimports.
- Uncertain submission remains uncertain; it is not displayed as delivered or blindly retried.

### Engineering invariants

- Local setup and the end-to-end demonstration run from a clean environment.
- Migrations, version checks, ownership constraints, input validation, and bounded jobs work.
- Financial calculations use Decimal and survive API/UI round trips without drift.
- Untrusted pages, email, files, and text cannot execute code or issue application commands.
- Website checks cannot reach internal services, credentials, or metadata endpoints.
- Essential data can be exported/restored without losing provenance or suppressions.
- A production environment starts with real configuration requirements, no fixture sending, and a visible global pause.

### Manual product review

Use the actual interface at desktop and mobile widths. Inspect empty/error/loading states, long company names, missing values, currency/period labels, keyboard focus, proposal print layout, and truthful status wording. Fix dead buttons, overflow, silent errors, and unclear next steps before claiming completion.

The final implementation report must distinguish locally tested features, configured production features, and features still awaiting real account verification. No claim that a client paid, a message reached an inbox, or a market is legally cleared may be inferred from a successful local test.

## 16. Additional primary sources and research limits

The module-specific references above are part of this document. The following references support the cross-cutting sourcing and payment decisions. Checked during preparation on 3 December 2026; operational use requires checking for later changes.

- [**[G1] Insee — Consulter et télécharger la base Sirene:**](https://www.insee.fr/fr/information/3591226)
- [**[G2] Insee — Conditions de réutilisation:**](https://www.insee.fr/fr/information/2008466?page=copyright.htm)
- [**[G3] Google Maps End User Additional Terms:**](https://www.google.com/help/terms_maps/)
- [**[G4] Google Maps Platform Terms, section 3.2.3:**](https://cloud.google.com/maps-platform/terms)
- [**[G5] Google Places resource fields:**](https://developers.google.com/maps/documentation/places/web-service/reference/rest/v1/places)
- [**[P1] Banque Centrale de Tunisie — Circular 2017-04:**](https://www.bct.gov.tn/bct/siteprod/documents/Cir_2017_04_fr.pdf)
- [**[P2] TSB — Compte PPR:**](https://www.tsb.com.tn/fr/particuliers/comptes/compte-ppr)
- [**[P3] Payoneer — Business payment requests:**](https://www.payoneer.com/payment-request/)

The source material supports specific facts and rules. It does not prove that the business model will be profitable, that any contact will buy, that a particular account will be approved, or that a scenario estimates actual revenue accurately. Prices, time budgets, scoring weights, example calculations, architecture, and release phases are proposed design decisions.

No actual business leads were extracted for this document. No outreach messages were sent. The document is a specification, not an operating software product or proof of customer demand.

## 17. Starting instruction to give Claude

Use this complete Markdown document as the master product and engineering specification. Read it before making implementation decisions. Build the Client Acquisition Workspace in the intended repository using the stated defaults and canonical integration decisions. Begin with Phase 0 and then the complete Phase 1 workflow; implement later phases in order while keeping the application runnable.

Inspect the repository and its instructions, create a concise progress file, then start implementing and executing the application. Do not stop after proposing an architecture. Make reasonable routine decisions without asking me to choose every library or UI detail. Use fictional data and the local mail sink until I configure and authorize real sending.

Preserve the core requirements: no required commercial APIs or paid runtime AI; no Maps harvesting; no invented revenue, budget, or contact details; quotes based on scope and economics; direct in-app email capability with current eligibility and suppression checks; durable proposals/payments/delivery records; and tests for meaningful financial, messaging, and security boundaries.

When a production dependency is missing, finish the local capability and show its actual configuration requirement. Report completed work, real verification results, the remaining blockers, and the next milestone. Continue until the agreed implementation scope is complete rather than treating a mock dashboard as the deliverable.
