# Email operations

## Modes

| Mode | When | What happens |
|---|---|---|
| Local demonstration | `APP_ENV` is not `production` | Every message goes over SMTP to Mailpit (`SMTP_HOST=mailpit`, port 1025), whatever provider is configured on the Mail transport page. Read them at http://localhost:8025. Nothing leaves the machine. |
| Live mail not ready | production, a readiness item is not passing | Sending is refused at approval and again at dispatch. The banner and the Mail transport page list what is missing. |
| Live mail ready, not enabled | production, every readiness item passes | Still no sending until the owner presses "Switch live sending on". |
| Live | production, all items pass and the owner switched it on | The worker submits through the provider configured on the Mail transport page. Fictional demonstration records are refused. |
| Paused | the "Pause mail" button, or automatically after a policy bounce or complaints | Intents stay scheduled; nothing is submitted until you resume. |

Changing any connection setting (hosts, ports, security, usernames, passwords, mailbox, DKIM selector) switches live sending off and invalidates every readiness check. Changing the sender address also invalidates the checks, so dispatch holds messages (`needs_review`) until they pass again.

## Sender setup

**Setup page**: legal name, trading name, country, from-name, from-address, reply-to, postal address (required for US recipients) and privacy URL. These feed the footer of every commercial message.

**Mail transport page** (`/mail`):

- **Provider settings.** SMTP host/port/security/username/password, IMAP host/port/security/username/password/mailbox, DKIM selector, and a *controlled test recipient*: a mailbox you own, the only address the readiness test is sent to.
  - Passwords are encrypted on the server with `MAIL_CREDENTIALS_KEY` (Fernet). They are write-only: the API returns only "stored / not set", and they never appear in logs.
  - Security is STARTTLS or implicit TLS, with certificate verification (TLS 1.2 minimum). A server that does not offer STARTTLS fails; the connection is never downgraded.
  - `none` (no TLS) is accepted only for the local fixtures (`mailpit`, `imap-fixture`, localhost) outside production.
- **Limits.** Sender per day, per recipient domain per day, workspace per day, minimum seconds between messages, optional provider daily limit, and the complaint count that pauses sending. The effective limit is the lowest of policy and provider. Without a saved configuration the old `MAIL_DAILY_LIMIT` applies.
- **Readiness checklist.** Every item must pass in production:
  1. Truthful sender identity: legal name, postal address, and a business domain (consumer mailboxes such as gmail.com are refused).
  2. `MAIL_CREDENTIALS_KEY` set.
  3. Public HTTPS unsubscribe endpoint (`PUBLIC_BASE_URL` must be https).
  4. **Check SMTP**: connect, TLS, login, `NOOP`. No `MAIL FROM` is ever issued, so no message is sent.
  5. **Check IMAP**: connect, TLS, login, `EXAMINE` (read-only).
  6. **Check DNS**: SPF (single record, no `+all`, at most 10 lookup terms), DKIM key at `<selector>._domainkey`, DMARC policy, and MX. A lookup failure is `unknown`, never a pass. `p=none` is a warning.
  7. **Send readiness test**: one message through the provider to the controlled test recipient, carrying the same `List-Unsubscribe` headers as outreach. When the received copy arrives in the synchronized mailbox (or you paste its headers), the topmost `Authentication-Results` must show DMARC pass with an aligned DKIM pass. The DKIM signature's `h=` list must cover `List-Unsubscribe` and `List-Unsubscribe-Post`. Records alone are not proof.
  8. Sending limits greater than zero.

  Each result is tied to a fingerprint of the configuration it ran against and expires after 30 days.

## From draft to transport

1. **Draft** from a playbook template. The operator writes the facts; missing facts block the draft and are never invented.
2. **Preview** shows recipient, eligibility, transport mode and the exact text.
3. **Send** (one message) or **Approve a campaign** (a frozen set). Either way:
   - an immutable message version is frozen and the approval recorded;
   - an unsubscribe token is created;
   - a send intent is created with the logical key `draft:<id>`, under an `Idempotency-Key`.
4. The **worker** claims the intent and rechecks at send time:
   - sender pause, campaign status, production refusal of fixture records, thread paused by a reply;
   - approval still valid for the current content, recipient unchanged;
   - eligibility: suppression, permission, jurisdiction rule pack, source rights;
   - transport readiness (production);
   - recipient-local window (`SEND_WINDOW`).

   It then takes the per-workspace slot lock (`pg_advisory_xact_lock`) and checks sender, workspace, per-domain and campaign daily limits and the minimum interval. A full limit reschedules the message; it never drops or rushes it.
5. **Outcomes** are recorded per phase:
   - accepted → `accepted_by_transport` (not proof of inbox delivery);
   - temporary failure before data → retried with backoff;
   - failure or lost lease after data → `delivery_unknown`, never retried automatically;
   - permanent `5.1.x` → recipient suppressed;
   - `5.7.x` → sender paused;
   - a transport configuration error → `permanent_sender`, nothing sent.

Headers on every commercial message: `Message-ID`, `List-Unsubscribe: <https://…/u/<token>>`, `List-Unsubscribe-Post: List-Unsubscribe=One-Click`.

## Campaigns (`/campaigns`)

- A campaign is an explicit list of unscheduled first-contact or follow-up drafts (replies are excluded), at most one per recipient, with a daily cap.
- **Approval** requires every draft to be "Ready to send", and the cap must not exceed the sender's daily limit. It schedules exactly those drafts, `daily_cap` per day; later days get a `not_before`. Nothing is partially scheduled if any draft fails. The set is then frozen (`frozen_hash`); drafts cannot be added, and new imports are never included.
- **Pause** keeps unsent messages scheduled but unclaimable. **Resume** releases them. **Cancel** cancels every unsent message.
- Editing a draft after approval invalidates that message's approval (`needs_review`); the rest of the campaign continues.
- A campaign shows `completed` once nothing is pending.

## Replies, bounces and complaints (read-only IMAP)

The worker synchronizes the configured mailbox every `IMAP_SYNC_SECONDS`; you can also use "Sync now" on the Mail transport page.

- **Read-only access.** `EXAMINE` and `UID FETCH (BODY.PEEK[])` only: nothing is moved, deleted or marked as read.
- **Progress** is tracked per account, mailbox, `UIDVALIDITY` and UID.
  - If `UIDVALIDITY` changes, the mailbox is rescanned from the start. Messages already stored (same Message-ID and content fingerprint) are skipped, so threads and objections are never duplicated or lost.
  - A message that fails to parse creates a task and does not block the mailbox.
- **Classification and effects.** Each event is stored as a delivery event, separate from the transmission state.

| Inbound | Matched how | Effect |
|---|---|---|
| Human reply | `In-Reply-To`/`References`, then a unique sender address | Thread follow-ups pause (`needs_review`), task created |
| Opt-out reply (e.g. "Stop", "Please remove me", "Désinscrivez-moi") | same | Address suppressed, pending messages canceled |
| Auto-reply (`Auto-Submitted`, `X-Autoreply`, `Precedence`, auto-reply subjects) | same | Recorded only; never counts as engagement |
| DSN hard failure (`5.1.x`) | original Message-ID of a real attempt **and** the same recipient | Recipient suppressed (`hard_bounce`), thread paused |
| DSN temporary (`4.x.x`, delayed, `5.2.2`) | same | Recorded; 2 within 14 days → recipient paused (`scope=paused`) |
| DSN policy (`5.7.x`) | same | Sender paused, task created |
| Other permanent DSN | same | Task for review; no suppression |
| ARF complaint | same | Recipient suppressed (`complaint`), thread paused; reaching the complaint threshold within 30 days pauses the sender |
| Report that matches no real attempt, or names another recipient | — | `unmatched_report` event and a review task. **No automatic effect.** |
| The readiness test message | its Message-ID | Completes the auth test; never shown as a prospect reply |

## Suppression

- Keyed by normalized email.
- Sources: unsubscribe POST, opt-out reply, hard bounce, complaint, repeated soft bounces (`paused`), manual.
- Suppression beats eligibility, reimport, retries, follow-ups and campaigns.
- `all_marketing` is permanent. A temporary `paused` row can be lifted on the Mail transport page with a written reason (audited); a later permanent reason upgrades it.
- The public page `/u/<token>`: GET only shows a confirmation button; POST suppresses, idempotently.

## Recovery

- **Worker died mid-send**: expired leases are recovered. Before transmission the intent is rescheduled; during transmission it becomes `delivery_unknown`.
- **Duplicate click or network retry**: the logical key and the idempotency receipt return the existing intent or campaign.
- **Bad batch going out**: "Pause mail", or pause or cancel the campaign.
- **Mailbox renumbered**: the `UIDVALIDITY` rescan is automatic; the Mail transport page shows the rescan count.
- **Lost or rotated `MAIL_CREDENTIALS_KEY`**: stored passwords become unreadable. Checks and dispatch fail safe (`credentials_unreadable`, nothing sent). Enter the passwords again.

## Local test path (no external mailbox)

- `imap-fixture` (compose service, `infra/imap-fixture/server.py`, standard library only) serves the Mailpit messages addressed to the logged-in user as a read-only IMAP mailbox.
  - Without a provider IMAP configuration, the sync logs in as the sender address.
  - Restarting the fixture changes `UIDVALIDITY` and exercises the rescan.
- On the Outbox, an accepted message offers **Local test mail** (development only): reply, auto-reply, objection reply, hard, soft or policy bounce, or complaint. Each is delivered through Mailpit to the sender mailbox, then synchronized through the normal IMAP path.
- `DEV_FAULT_UNCERTAIN_RECIPIENTS=uncertain@garage-incertain.example` makes the development transport abort after the data is sent (seeded case 11, `delivery_unknown`). Production refuses to start with this setting.
- With the provider fields pointed at `mailpit`/`imap-fixture` (security `none`), every check and the readiness test run locally. The auth test then **fails**, correctly: Mailpit adds no `Authentication-Results`.

**Local sink success is not production certification.** A production test may only happen with explicit operator authorization, to a controlled recipient, using the readiness test.
