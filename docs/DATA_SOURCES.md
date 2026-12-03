# Data sources

## What is supported

- **CSV upload** (Imports page): UTF-8 (with or without BOM) or Windows-1252, separated by `;` or `,`. Limits: 5 MB and 20,000 rows by default (`IMPORT_MAX_BYTES`, `IMPORT_MAX_ROWS`); filter large registry extracts locally first.
- **Manual entry**: "Add a business manually" on Prospects, contacts and evidence on the prospect page.

Not supported and not planned without an explicit requirement change: Google Maps or any map/review scraping, paid enrichment APIs, buying lists, automated website crawling.

## Source policies

Every import and every piece of evidence names a source policy (Sources page). A policy records the publisher, terms URL, status and four separate permissions:

| Field | Meaning |
|---|---|
| `status` | `approved`, `restricted`, `unknown` or `prohibited` |
| `perm_retention` | may the data be stored at all |
| `perm_enrichment` | may it be combined with other data |
| `perm_export` | may it leave the workspace |
| `perm_prospecting` | may it be used to select contacts for outreach |

Rules enforced in code:

- A `prohibited` source, or one with `perm_retention = no`, cannot be imported (`source_prohibited`).
- Importing does **not** authorize a message. Outreach eligibility separately requires a recorded permission basis for the contact under the market rule pack, and checks `perm_prospecting` of the contact's source: `no`/prohibited blocks, `unknown` and `restricted` without explicit `yes` need review.
- Evidence from a non-approved source is stored with `reuse_status = unknown`.
- `allowed_fields` (optional) limits which import fields a source may populate. Identity fields (legal name, trading name, country) are always kept; other mapped columns are dropped at preview, before anything is stored.
- A source whose `review_due` date has passed is flagged on the import preview and on the Sources page, and contacts from it get `needs_review` eligibility until the review is renewed.

## Import flow

1. **Preview (dry run)**: the file is decoded and parsed, columns are mapped by alias (French and English headers such as `raison_sociale`, `siren`, `code_postal`, `ville`, `email`, `fuseau`), each row is normalized and classified as `new`, `updated`, `skipped`, `conflicting` or `rejected` with messages. Nothing is written to business tables.
2. **Commit** applies exactly the previewed plan. Updates only fill empty fields; they never overwrite existing values. Conflicting duplicates are left for manual review.
3. **Reimport** of the same rows is idempotent; suppressed addresses stay suppressed.
4. **Review conflicts**: each conflicting row shows the existing candidate. The operator chooses *Separate business* (creates it; reason required), *Same as existing* (fills only empty fields of the candidate; reason required) or *Ignore row*. Each decision is stored on the row and audited (`import.duplicate_resolved`). Past batches can be reopened from the import history.

Matching uses registry identifiers (SIREN/SIRET or equivalent) and email keys. Businesses are never merged automatically on name or address. A row is flagged `conflicting` when:

- the same postal code has a business whose name matches after normalization (accents, case, punctuation and legal forms such as SARL/SAS/GmbH removed);
- the same postal code has a business at the same normalized address (`av.` = `avenue`, `bd` = `boulevard`, …);
- its registry id is already recorded under a different legal name;
- it repeats an earlier row of the same file.

Values starting with a spreadsheet formula character (`= + - @`) are stored as text and flagged.

**Mapping profiles**: after a preview, the mapping can be saved under a name. A later file with the same set of column headers gets that profile automatically (or one chosen explicitly); the preview says which profile was applied.

## Inbound mail

Replies, delivery reports and complaints come only from the sender's own mailbox, read-only over IMAP. They are data about messages the workspace sent, never a prospect source: an unknown sender in the mailbox is not turned into a prospect or contact.

## Fixtures

`fixtures/demo_import_fr_garages.csv` contains four fictional French garages with `.example` domains and SIREN numbers in an unassigned test range. Seeded demo records are marked `is_fixture` and shown with a "demo" badge; production refuses to send to fixture records.

## Financial information

### Reported financials

Only what a source explicitly reports is recorded: a public filing, an authorized owner statement or a figure the business published. Each record keeps the legal entity, the exact period, the perimeter (legal entity, consolidated group, establishment, service line), currency, tax basis, shape (exact figure or reported range), assessment (reported, audited filing, owner reported), publisher and the original source reference.

Rules enforced by `financials.py`:

- Assumptions, benchmarks and operator observations are refused as reported turnover (`not_reported_turnover`); they belong in a planning scenario.
- A value derived by arithmetic, such as a group total divided by its branches, is refused (`derived_value`). Recording the same original source at another perimeter requires the exact page or field where the source states that figure.
- If the company's accounts are marked **confidential**, filings are not recorded or reconstructed (`accounts_confidential`); only an authorized owner statement can be.
- Reposts of one filing share an origin (the normalized original source reference) and count as one independent source.
- Two independent figures for the same entity, perimeter, period, currency and tax basis that disagree are both marked `conflicting` and shown side by side. Nothing is averaged.
- A partial or non-annual period is flagged and never annualized. An unknown or mixed tax basis is flagged as not comparable. More than about 18 months after the period end, the figure is flagged *stale for current use*; the amount itself is never changed or inflated.

### Planning scenarios

The scenario calculator (`scenarios.py`) produces **low/base/high outputs from explicit inputs**, labelled "Planning scenario based on listed assumptions". Models:

- `service_capacity`: billable worker FTE × workable hours/week × working weeks × billable utilization × realized hourly price (one homogeneous service line).
- `transactions_and_average_sale`: completed transactions × realized average sale.

Each input links to evidence of this business or carries a written reason. A blank input is **unknown, not zero**: the result is `insufficient_inputs` with no figures. Bundles are never re-sorted; if they produce unordered outputs the scenario is `invalid`. A tax-inclusive price needs an explicit VAT-rate input for conversion; an unknown tax basis blocks the result. Working weeks cannot exceed the modeled period, and a partial period is not annualized. Saved scenarios are immutable (database trigger); a revision is a new row that supersedes the previous one.

Reviews, headcount, photos, job adverts and popularity never produce a figure on their own. **Neither reported turnover nor scenarios are inputs to pricing**; tests prove the quote is identical with and without them.
