"""Operator mail operations: the readiness test message and development-only fixture messages.

The readiness test is the one message the workspace sends outside the outbox. It goes only to the operator's own
controlled test recipient, only on an explicit operator action, and carries the same unsubscribe headers as real
outreach so the receiving mailbox's Authentication-Results and the DKIM `h=` list can be inspected.

Fixture builders produce replies, delivery status notifications (RFC 3464) and feedback reports (RFC 5965) for the
local test path. They are submitted to the local sink only, never to a provider.
"""
from __future__ import annotations

import uuid
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Any

from sqlalchemy.orm import Session

from . import dispatch, mailconfig
from .config import get_settings
from .db import utcnow
from .models import SenderBusiness
from .shared import DomainError


# --------------------------------------------------------------------------- readiness test message
def build_test_message(sender: SenderBusiness, recipient: str, message_id: str) -> str:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = f"{sender.from_name or sender.legal_name} <{sender.from_email}>" if (sender.from_name or sender.legal_name) else sender.from_email
    msg["To"] = recipient
    msg["Subject"] = "Sender readiness test (no action needed)"
    msg["Date"] = format_datetime(utcnow())
    msg["Message-ID"] = message_id
    msg["List-Unsubscribe"] = f"<{s.public_base_url}/u/readiness-test>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content("This message checks that mail from this sender authenticates (SPF, DKIM, DMARC) and that the DKIM "
                    "signature covers the unsubscribe headers. It was sent to your own controlled test mailbox.\n")
    return msg.as_string()


def send_readiness_test(db: Session, ws, actor, sender: SenderBusiness) -> dict[str, Any]:
    row = mailconfig.get_row(db, sender)
    if row is None or not row.smtp_host:
        raise DomainError("transport_not_configured", "Configure the provider SMTP first.", 409)
    if not row.controlled_test_recipient:
        raise DomainError("no_test_recipient", "Enter a controlled test recipient: a mailbox you own.", 422)
    if not sender.from_email:
        raise DomainError("no_sender", "Set the sender address first.", 422)
    if sender.global_pause:
        raise DomainError("mail_paused", "Mail is globally paused. Resume it to send the readiness test.", 409)
    cfg = mailconfig.provider_smtp(row)
    domain = sender.from_email.rsplit("@", 1)[-1]
    mid = make_msgid(domain=domain)
    mime = build_test_message(sender, row.controlled_test_recipient, mid)
    r = dispatch.transport().submit(mime, sender.from_email, row.controlled_test_recipient, lambda _p: None, cfg=cfg)
    if r.outcome != "accepted":
        result = {"status": "fail", "summary": f"The provider did not accept the test message ({r.outcome}"
                                                f"{', ' + str(r.code) if r.code else ''}): {(r.response or '')[:300]}",
                  "outcome": r.outcome}
        return {"check": mailconfig.record_check(db, ws, actor, sender, "auth_test", result), "accepted": False}
    result = {"status": "pending", "summary": f"Test message accepted for {row.controlled_test_recipient}. Waiting for it to "
                                              "arrive in the synchronized mailbox, or paste its headers.",
              "recipient": row.controlled_test_recipient, "smtp_code": r.code}
    return {"check": mailconfig.record_check(db, ws, actor, sender, "auth_test", result, test_message_id=mid), "accepted": True}


# --------------------------------------------------------------------------- local fixtures (never to a provider)
def fixture_reply(to_addr: str, from_addr: str, subject: str, body: str, in_reply_to: str | None,
                  auto_submitted: str | None = None) -> str:
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["Date"] = format_datetime(utcnow())
    msg["Message-ID"] = make_msgid(domain="fixture.invalid")
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    if auto_submitted:
        msg["Auto-Submitted"] = auto_submitted
    msg.set_content(body)
    return msg.as_string()



CRLF = "\r\n"


def _report(report_type: str, headers: dict[str, str], human: str, fields: list[str], original_message_id: str | None,
            original_to: str, original_from: str) -> str:
    """Hand-built multipart/report (the stdlib generator cannot emit message/delivery-status from text)."""
    b = "=_report_" + uuid.uuid4().hex
    head = [f"{k}: {v}" for k, v in headers.items()]
    head += ["MIME-Version: 1.0", f'Content-Type: multipart/report; report-type={report_type}; boundary="{b}"', ""]
    orig = [f"From: {original_from}", f"To: {original_to}", "Subject: (original message)"]
    if original_message_id:
        orig.append(f"Message-ID: {original_message_id}")
    lines = head + [f"--{b}", "Content-Type: text/plain; charset=us-ascii", "", human,
                    f"--{b}", f"Content-Type: message/{report_type}", "", *fields,
                    f"--{b}", "Content-Type: text/rfc822-headers", "", *orig, "",
                    f"--{b}--", ""]
    return CRLF.join(lines)


def fixture_dsn(to_addr: str, recipient: str, status: str, original_message_id: str | None, action: str = "failed",
                diagnostic: str | None = None, reporting_mta: str = "mx.fixture.invalid") -> str:
    """A multipart/report delivery status notification as a receiving MTA would generate it."""
    headers = {"From": f"Mail Delivery System <MAILER-DAEMON@{reporting_mta}>", "To": to_addr,
               "Subject": "Delivery Status Notification" + (" (Failure)" if action == "failed" else " (Delay)"),
               "Date": format_datetime(utcnow()), "Message-ID": make_msgid(domain=reporting_mta),
               "Auto-Submitted": "auto-replied"}
    diag = diagnostic or ("smtp; 550 5.1.1 user unknown" if status.startswith("5.1") else f"smtp; {status}")
    fields = [f"Reporting-MTA: dns; {reporting_mta}", "", f"Final-Recipient: rfc822; {recipient}", f"Action: {action}",
              f"Status: {status}", f"Diagnostic-Code: {diag}", ""]
    human = f"Delivery to {recipient} {'failed' if action == 'failed' else 'is delayed'}."
    return _report("delivery-status", headers, human, fields, original_message_id, recipient, to_addr)


def fixture_arf(to_addr: str, recipient: str, original_message_id: str | None, reporter: str = "fbl.fixture.invalid") -> str:
    headers = {"From": f"Feedback Loop <fbl@{reporter}>", "To": to_addr, "Subject": "Complaint about message",
               "Date": format_datetime(utcnow()), "Message-ID": make_msgid(domain=reporter)}
    fields = ["Feedback-Type: abuse", "User-Agent: fixture/1.0", "Version: 1", f"Original-Rcpt-To: {recipient}",
              f"Arrival-Date: {format_datetime(utcnow())}", ""]
    return _report("feedback-report", headers, "A recipient marked a message from you as spam.", fields,
                   original_message_id, recipient, to_addr)



def submit_fixture(mime: str, envelope_from: str, rcpt: str) -> None:
    """Deliver a fixture message to the local sink. Refused in production and for non-sink transports."""
    if get_settings().is_production:
        raise DomainError("not_available", "Fixture mail is disabled in production.", 404)
    cfg = mailconfig.sink_smtp()
    if cfg.kind != "local_sink":
        raise DomainError("not_available", "Fixture mail goes to the local sink only.", 409)
    r = dispatch.transport().submit(mime, envelope_from or "fixture@fixture.invalid", rcpt, lambda _p: None, cfg=cfg)
    if r.outcome != "accepted":
        raise DomainError("sink_rejected", f"The local mail sink did not accept the fixture ({r.outcome}).", 502)
