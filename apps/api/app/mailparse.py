"""Parsing of inbound mail: delivery status notifications (RFC 3464), feedback reports (RFC 5965),
automatic replies (RFC 3834 and common headers) and Authentication-Results (RFC 8601).

Everything here is pure: no database, no network. Inbound content is data and never instructions.
"""
from __future__ import annotations

import email
import re
from dataclasses import dataclass, field
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesHeaderParser, HeaderParser
from email.utils import getaddresses, parseaddr
from typing import Any

ID_RE = re.compile(r"<[^<>\s]+>")
AUTO_SUBJECT = re.compile(
    r"^\s*(auto(matic)?[ -]?(reply|response)|out of (the )?office|absence|absent|abwesenheit|r[ée]ponse automatique|"
    r"automatische antwort|on vacation|en cong[ée]s?)\b", re.IGNORECASE)


@dataclass
class DsnRecipient:
    final_recipient: str | None
    action: str | None
    status: str | None
    diagnostic: str | None


@dataclass
class Parsed:
    from_email: str
    to: list[str]
    subject: str
    message_id: str | None
    in_reply_to: str | None
    references: str | None
    body_text: str
    automation: str | None  # why the message is automated (None for a human message)
    report_type: str | None  # delivery-status|feedback-report|None
    dsn: list[DsnRecipient] = field(default_factory=list)
    feedback_type: str | None = None
    original_message_id: str | None = None
    original_recipient: str | None = None
    authentication_results: list[str] = field(default_factory=list)
    dkim_signatures: list[str] = field(default_factory=list)
    raw_headers: dict[str, str] = field(default_factory=dict)


def _addr(v: str | None) -> str:
    return (parseaddr(v or "")[1] or "").strip()


def _text_of(msg: Message) -> str:
    """Prefer text/plain; fall back to HTML with tags removed. Attachments are ignored, never opened."""
    plain, html = None, None
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = (part.get("Content-Disposition") or "").lower()
        if disp.startswith("attachment"):
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_content() if isinstance(part, EmailMessage) else part.get_payload(decode=True)
            text = payload if isinstance(payload, str) else (payload or b"").decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:  # noqa: BLE001 - malformed parts are skipped
            continue
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and html is None:
            html = text
    if plain is not None:
        return plain
    if html is not None:
        html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
        return re.sub(r"\s+\n", "\n", re.sub(r"<[^>]+>", " ", html))
    return ""


def automation_marker(msg: Message) -> str | None:
    auto = (msg.get("Auto-Submitted") or "").strip().lower()
    if auto and auto != "no":
        return f"Auto-Submitted: {auto}"
    for h in ("X-Autoreply", "X-Autorespond", "X-Auto-Response-Suppress"):
        if msg.get(h) and h != "X-Auto-Response-Suppress":
            return h
    prec = (msg.get("Precedence") or "").strip().lower()
    if prec in ("auto_reply", "bulk", "junk", "list"):
        return f"Precedence: {prec}"
    if msg.get("List-Id") or msg.get("List-Unsubscribe"):
        return "mailing list"
    if AUTO_SUBJECT.match(str(msg.get("Subject") or "")):
        return "automatic-reply subject"
    return None


def _fields_from(part: Message) -> list[dict[str, str]]:
    """message/delivery-status and message/feedback-report bodies: header-style field blocks."""
    payload = part.get_payload()
    blocks: list[dict[str, str]] = []
    if isinstance(payload, list):
        for sub in payload:
            blocks.append({k.lower(): str(v) for k, v in sub.items()})
        return blocks
    text = payload if isinstance(payload, str) else ""
    for chunk in re.split(r"\r?\n\r?\n", text.strip()):
        if chunk.strip():
            h = HeaderParser().parsestr(chunk)
            blocks.append({k.lower(): str(v) for k, v in h.items()})
    return blocks


def _original_headers(msg: Message) -> Message | None:
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype in ("message/rfc822", "message/rfc822-headers"):
            inner = part.get_payload()
            if isinstance(inner, list) and inner:
                return inner[0]
            if isinstance(inner, Message):
                return inner
        if ctype == "text/rfc822-headers":
            raw = part.get_payload(decode=True) or b""
            return BytesHeaderParser().parsebytes(raw)
    return None


def _value_after_semicolon(v: str | None) -> str | None:
    if not v:
        return None
    return v.split(";", 1)[-1].strip() or None


def parse(raw: bytes) -> Parsed:
    msg = email.message_from_bytes(raw, policy=policy.default)
    from_email = _addr(str(msg.get("From") or ""))
    to = [a for _, a in getaddresses([str(v) for v in (msg.get_all("To") or []) + (msg.get_all("Cc") or [])]) if a]
    p = Parsed(
        from_email=from_email, to=to, subject=str(msg.get("Subject") or ""),
        message_id=(ID_RE.findall(str(msg.get("Message-ID") or "")) or [None])[0],
        in_reply_to=str(msg.get("In-Reply-To") or "") or None, references=str(msg.get("References") or "") or None,
        body_text=_text_of(msg), automation=automation_marker(msg), report_type=None,
        authentication_results=[str(v) for v in msg.get_all("Authentication-Results") or []],
        dkim_signatures=[str(v) for v in msg.get_all("DKIM-Signature") or []],
        raw_headers={k: str(v)[:500] for k, v in list(msg.items())[:60]},
    )
    if msg.get_content_type() == "multipart/report":
        p.report_type = (msg.get_param("report-type") or "").lower() or "unknown"
        orig = _original_headers(msg)
        if orig is not None:
            p.original_message_id = (ID_RE.findall(str(orig.get("Message-ID") or "")) or [None])[0]
            p.original_recipient = _addr(str(orig.get("To") or "")) or None
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype in ("message/delivery-status", "text/delivery-status"):
                blocks = _fields_from(part)
                for b in blocks[1:] or blocks:
                    if "final-recipient" in b or "action" in b or "status" in b:
                        p.dsn.append(DsnRecipient(
                            final_recipient=_value_after_semicolon(b.get("final-recipient")) or _value_after_semicolon(b.get("original-recipient")),
                            action=(b.get("action") or "").strip().lower() or None,
                            status=(b.get("status") or "").strip() or None,
                            diagnostic=(b.get("diagnostic-code") or "").strip()[:500] or None))
            elif ctype in ("message/feedback-report", "text/feedback-report"):
                blocks = _fields_from(part)
                f = blocks[0] if blocks else {}
                p.feedback_type = (f.get("feedback-type") or "").strip().lower() or None
                p.original_recipient = p.original_recipient or _addr(f.get("original-rcpt-to"))
    elif msg.get_content_type() == "message/delivery-status":  # rare: bare DSN
        p.report_type = "delivery-status"
    return p


def bounce_kind(r: DsnRecipient) -> str:
    """hard (address does not exist), policy (sender/authentication), soft (temporary) or other."""
    status = r.status or ""
    if r.action == "delayed" or status.startswith("4."):
        return "soft"
    if r.action in ("delivered", "relayed", "expanded"):
        return "none"
    if status.startswith("5.1.") or (status in ("5.0.0", "") and re.search(r"(user|mailbox|recipient)\s+(unknown|not found|does not exist)|no such user",
                                                                         r.diagnostic or "", re.IGNORECASE)):
        return "hard"
    if status.startswith("5.7."):
        return "policy"
    if status.startswith("5.2.2"):  # mailbox full: temporary in practice
        return "soft"
    return "other" if status.startswith("5.") else "soft"


# --------------------------------------------------------------------------- Authentication-Results
def _ar_results(header: str) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {}
    for clause in header.split(";")[1:]:
        clause = re.sub(r"\([^)]*\)", " ", clause).strip()
        m = re.match(r"([a-z0-9-]+)\s*=\s*([a-z]+)(.*)$", clause, re.IGNORECASE | re.DOTALL)
        if not m:
            continue
        method, result, rest = m.group(1).lower(), m.group(2).lower(), m.group(3)
        props = {k.lower(): v.strip('"') for k, v in re.findall(r"([a-z]+\.[a-z0-9-]+)\s*=\s*(\S+)", rest, re.IGNORECASE)}
        out.setdefault(method, []).append({"result": result, **props})
    return out


def _aligned(d: str | None, from_domain: str) -> bool:
    if not d:
        return False
    d, f = d.lower().rstrip("."), from_domain.lower()
    return d == f or f.endswith("." + d) or d.endswith("." + f)


def evaluate_authentication(p: Parsed, from_domain: str) -> dict[str, Any]:
    """Judge the topmost Authentication-Results (added by the receiving mailbox provider)."""
    if not p.authentication_results:
        return {"status": "fail", "summary": "The received test message has no Authentication-Results header; the "
                                              "receiving mailbox did not report SPF/DKIM/DMARC results.", "results": {}}
    res = _ar_results(p.authentication_results[0])
    spf = (res.get("spf") or [{}])[0]
    dkims = res.get("dkim") or []
    dmarc = (res.get("dmarc") or [{}])[0]
    aligned_dkim = [d for d in dkims if d.get("result") == "pass" and _aligned(d.get("header.d") or d.get("header.i", "").split("@")[-1], from_domain)]
    covers_unsub = False
    for sig in p.dkim_signatures:
        tags = {k.strip().lower(): v.strip() for k, v in (t.split("=", 1) for t in sig.replace("\r\n", "").split(";") if "=" in t)}
        if _aligned(tags.get("d"), from_domain):
            signed = {h.strip().lower() for h in re.sub(r"\s+", "", tags.get("h", "")).split(":")}
            if {"list-unsubscribe", "list-unsubscribe-post"} <= signed:
                covers_unsub = True
    details = {"spf": spf.get("result"), "spf_domain": spf.get("smtp.mailfrom"), "dkim": [d.get("result") for d in dkims],
               "dkim_aligned": bool(aligned_dkim), "dmarc": dmarc.get("result"), "dmarc_from": dmarc.get("header.from"),
               "dkim_covers_list_unsubscribe": covers_unsub}
    problems = []
    if dmarc.get("result") != "pass":
        problems.append(f"DMARC result is {dmarc.get('result') or 'missing'}")
    if not aligned_dkim:
        problems.append(f"no passing DKIM signature aligned with {from_domain}")
    if spf.get("result") not in ("pass",):
        problems.append(f"SPF result is {spf.get('result') or 'missing'}")
    if problems and dmarc.get("result") != "pass":
        return {"status": "fail", "summary": "Test message did not authenticate: " + "; ".join(problems) + ".", "results": details}
    if not covers_unsub:
        return {"status": "fail", "summary": "Authenticated, but the DKIM signature does not cover List-Unsubscribe and "
                                              "List-Unsubscribe-Post. Configure the provider to sign them (RFC 8058).",
                "results": details}
    if problems:
        return {"status": "warn", "summary": "DMARC passed with aligned DKIM; " + "; ".join(problems) + ".", "results": details}
    return {"status": "pass", "summary": "SPF, aligned DKIM (covering the unsubscribe headers) and DMARC passed.",
            "results": details}
