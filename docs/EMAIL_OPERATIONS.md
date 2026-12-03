# Email operations

## Modes

| Mode | When | What happens |
|---|---|---|
| Local demonstration | `APP_ENV=development` | Messages are submitted over SMTP to Mailpit (`SMTP_HOST=mailpit`, port 1025). Read them at http://localhost:8025. Nothing leaves the machine. |
| Paused | the "Pause mail" button, any mode | Intents stay scheduled; the worker submits nothing until you resume. |
| Live production | not available yet | Production shows "Live mail not configured" and keeps sending disabled until Phase 3 sender readiness (provider SMTP/IMAP, SPF/DKIM/DMARC checks) exists. |

## Sender setup (Setup page)

Legal name, trading name, country, from-name, from-address, reply-to, postal address (required for US recipients) and privacy URL. These feed the footer of every commercial message: who is writing, where the address came from, privacy link, opt-out by reply or link.

## From draft to transport

1. **Draft** from a playbook template. The operator writes the facts (observation linked to verified evidence, offer scope, next step). Missing facts block the draft; they are never invented.
2. **Preview** shows recipient, eligibility (rule pack, basis), transport mode and the exact text.
3. **Send** freezes an immutable message version, records the approval, creates one unsubscribe token for that version, and creates a send intent with a logical key `draft:<id>`. The request carries an `Idempotency-Key`; repeating it returns the same result.
4. The **worker** claims the intent, re-checks at send time (suppression, eligibility, thread paused by a reply, sender pause, daily limit `MAIL_DAILY_LIMIT`, recipient-local send window `SEND_WINDOW` on weekdays), then submits.
5. The **outcome** is recorded per phase (prepared, connecting, envelope, transmitting, completed):
   - accepted by the server → `accepted_by_transport` (shown as "not proof of inbox delivery");
   - failure before message data was sent and temporary → `rejected_retryable`, backoff 2^n minutes with jitter, at most 5 attempts;
   - failure after the data was transmitted, or a lost lease during transmission → `delivery_unknown`. **Never retried automatically.** The operator decides after checking the mailbox or the provider log;
   - permanent `5.1.x` → recipient suppressed; `5.7.x` policy block → sender paused.

Headers on every commercial message: `Message-ID`, `List-Unsubscribe: <https://…/u/<token>>`, `List-Unsubscribe-Post: List-Unsubscribe=One-Click`.

## Replies

In development, a conversation has "Development: simulate an inbound reply". Real IMAP ingestion is Phase 3. On ingestion the message is sanitized and classified (bounce, auto-reply, opt-out keywords, human reply). Any human reply pauses all queued non-reply messages on that thread (`needs_review`) and creates a task. Opt-out suppresses the address and cancels pending messages. The operator can reclassify (interested, declined, opt-out, auto-reply, bounce).

## Suppression

- Keyed by normalized email (dots and plus tags kept, because they can be different mailboxes).
- Sources: unsubscribe POST, opt-out reply, hard bounce, manual.
- Suppression beats everything: eligibility, reimport, retries and follow-ups.
- The public page `/u/<token>`: GET only displays a confirmation button and changes nothing (link scanners are harmless); POST suppresses, idempotently, with a generic response.

## Recovery

- **Worker died mid-send**: expired leases are recovered. If the intent had not started transmission it is rescheduled; if it was transmitting it becomes `delivery_unknown`.
- **Duplicate click or network retry**: the logical key and the idempotency receipt return the existing intent.
- **Bad batch going out**: press "Pause mail", then cancel scheduled intents from the Outbox.

## Testing uncertain delivery locally

`DEV_FAULT_UNCERTAIN_RECIPIENTS=uncertain@garage-incertain.example` makes the development transport abort after the message data is sent. The seeded case 11 demonstrates the resulting `delivery_unknown` state. Production refuses to start with this setting.
