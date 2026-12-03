"""Sender mail transport: configuration, credential encryption, connection probes and the live-sending gate.

Section 11.5 / 11.10. Passwords are encrypted at rest (Fernet) and never returned by the API or logged.
TLS always verifies certificates; plaintext transport is accepted only for local fixtures outside production.
Probes never issue MAIL FROM: checking a connection sends no mail.
"""
from __future__ import annotations

import base64
import hashlib
import imaplib
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import MailTransport, ReadinessCheck, SenderBusiness
from .shared import DomainError, audit, canonical_hash, email_key

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "mailpit", "imap", "imap-fixture"}
CHECK_VALID_DAYS = 30
FREEMAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.fr", "hotmail.com", "hotmail.fr", "outlook.com",
            "outlook.fr", "live.com", "icloud.com", "gmx.de", "gmx.net", "web.de", "orange.fr", "free.fr", "laposte.net",
            "aol.com", "proton.me", "protonmail.com"}


# --------------------------------------------------------------------------- credentials
def _fernet() -> Fernet:
    s = get_settings()
    key = s.mail_credentials_key
    if not key:
        if s.is_production:
            raise DomainError("credentials_key_missing", "MAIL_CREDENTIALS_KEY is not configured.", 500)
        key = base64.urlsafe_b64encode(hashlib.sha256(("mail-credentials:" + s.secret_key).encode()).digest()).decode()
    try:
        return Fernet(key)
    except ValueError:
        raise DomainError("credentials_key_invalid", "MAIL_CREDENTIALS_KEY is not a valid Fernet key.", 500)


def encrypt(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        raise DomainError("credentials_unreadable",
                          "A stored mail password cannot be decrypted with the current key. Enter it again.", 409)


# --------------------------------------------------------------------------- configuration objects
@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    security: str
    username: str | None
    password: str | None
    timeout: float
    kind: str  # local_sink|provider

    @property
    def label(self) -> str:
        return f"{self.host}:{self.port} ({self.security})"


@dataclass(frozen=True)
class ImapConfig:
    host: str
    port: int
    security: str
    username: str | None
    password: str | None
    mailbox: str
    kind: str  # local_fixture|provider

    @property
    def account(self) -> str:
        return f"{self.username or ''}@{self.host}:{self.port}"


def get_row(db: Session, sender: SenderBusiness) -> MailTransport | None:
    return db.scalar(select(MailTransport).where(MailTransport.sender_business_id == sender.id))


def sink_smtp() -> SmtpConfig:
    s = get_settings()
    return SmtpConfig(s.smtp_host, s.smtp_port, s.smtp_security, s.smtp_username, s.smtp_password,
                      s.smtp_timeout_seconds, "local_sink" if not s.is_production else "provider")


def provider_smtp(row: MailTransport | None) -> SmtpConfig | None:
    if row is None or not row.smtp_host:
        return None
    return SmtpConfig(row.smtp_host, row.smtp_port, row.smtp_security, row.smtp_username, decrypt(row.smtp_password_enc),
                      get_settings().smtp_timeout_seconds, "provider")


def dispatch_smtp(db: Session, sender: SenderBusiness) -> SmtpConfig:
    """Outreach goes to the local sink outside production; production uses the verified provider only."""
    if not get_settings().is_production:
        return sink_smtp()
    cfg = provider_smtp(get_row(db, sender))
    if cfg is None:
        raise DomainError("transport_not_configured", "No provider SMTP is configured.", 409)
    return cfg


def provider_imap(row: MailTransport | None) -> ImapConfig | None:
    if row is None or not row.imap_host:
        return None
    return ImapConfig(row.imap_host, row.imap_port, row.imap_security, row.imap_username, decrypt(row.imap_password_enc),
                      row.imap_mailbox or "INBOX", "provider")


def sync_imap(db: Session, sender: SenderBusiness) -> ImapConfig | None:
    """Mailbox to synchronize: the provider mailbox when configured, otherwise the local fixture (development)."""
    cfg = provider_imap(get_row(db, sender))
    if cfg is not None:
        return cfg
    s = get_settings()
    if not s.is_production and s.imap_host:
        return ImapConfig(s.imap_host, s.imap_port, s.imap_security, s.imap_username or sender.from_email,
                          s.imap_password, s.imap_mailbox, "local_fixture")
    return None


def fingerprint(row: MailTransport | None, sender: SenderBusiness) -> str:
    """Readiness results are valid only for the configuration they were run against."""
    if row is None:
        return "none"
    return canonical_hash({
        "from": (sender.from_email or "").lower(), "smtp": [row.smtp_host, row.smtp_port, row.smtp_security, row.smtp_username],
        "imap": [row.imap_host, row.imap_port, row.imap_security, row.imap_username, row.imap_mailbox],
        "dkim": row.dkim_selector,
    })


# --------------------------------------------------------------------------- validation and save
HOST_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
FIELDS = ("smtp_host", "smtp_port", "smtp_security", "smtp_username", "imap_host", "imap_port", "imap_security",
          "imap_username", "imap_mailbox", "dkim_selector", "controlled_test_recipient", "provider_daily_limit",
          "sender_daily_limit", "domain_daily_limit", "workspace_daily_limit", "min_interval_seconds",
          "complaint_pause_threshold")
CONNECTION_FIELDS = {"smtp_host", "smtp_port", "smtp_security", "smtp_username", "imap_host", "imap_port", "imap_security",
                     "imap_username", "imap_mailbox", "dkim_selector"}


def _check_security(host: str | None, security: str, what: str) -> None:
    if security not in ("starttls", "tls", "none"):
        raise DomainError("invalid_security", f"{what} security must be starttls, tls or none.", 422)
    if security == "none" and host and (get_settings().is_production or host.lower() not in LOCAL_HOSTS):
        raise DomainError("tls_required",
                          f"{what} to {host} must use TLS with certificate verification. Unencrypted connections are "
                          "only accepted for local test fixtures in development.", 422)


def save(db: Session, ws, actor, sender: SenderBusiness, body: dict[str, Any]) -> MailTransport:
    row = get_row(db, sender)
    if row is None:
        row = MailTransport(workspace_id=ws, sender_business_id=sender.id, smtp_port=587, smtp_security="starttls",
                            imap_port=993, imap_security="tls", imap_mailbox="INBOX", sender_daily_limit=10,
                            domain_daily_limit=3, workspace_daily_limit=20, min_interval_seconds=120,
                            complaint_pause_threshold=1, live_enabled=False, version=0)
        db.add(row)
    elif body.get("version") is not None and int(body["version"]) != row.version:
        raise DomainError("stale_version", "The mail settings changed in another tab. Reload and try again.", 409)
    changed: list[str] = []
    for f in FIELDS:
        if f not in body:
            continue
        v = body[f]
        if isinstance(v, str):
            v = v.strip() or None
        if f in ("smtp_host", "imap_host") and v and not HOST_RE.match(v):
            raise DomainError("invalid_host", f"'{v}' is not a valid host name.", 422)
        if f in ("smtp_port", "imap_port"):
            v = int(v or (587 if f == "smtp_port" else 993))
            if not (1 <= v <= 65535):
                raise DomainError("invalid_port", "Ports are between 1 and 65535.", 422)
        if f.endswith("_limit") or f in ("min_interval_seconds", "complaint_pause_threshold"):
            if v is None and f == "provider_daily_limit":
                pass
            else:
                v = int(v if v is not None else 0)
                if v < 0 or (f == "complaint_pause_threshold" and v < 1):
                    raise DomainError("invalid_limit", f"{f.replace('_', ' ')} must be a positive number.", 422)
        if f == "controlled_test_recipient" and v and not email_key(v):
            raise DomainError("invalid_email", "The controlled test recipient must be a valid address you control.", 422)
        if f == "dkim_selector" and v and not re.fullmatch(r"[A-Za-z0-9._-]{1,63}", v):
            raise DomainError("invalid_selector", "A DKIM selector contains letters, digits, dots, dashes or underscores.", 422)
        if f == "imap_mailbox":
            v = v or "INBOX"
        if f in ("smtp_security", "imap_security"):
            v = v or ("starttls" if f == "smtp_security" else "tls")
        if getattr(row, f) != v:
            changed.append(f)
            setattr(row, f, v)
    _check_security(row.smtp_host, row.smtp_security, "SMTP")
    _check_security(row.imap_host, row.imap_security, "IMAP")
    for which in ("smtp", "imap"):
        pw = body.get(f"{which}_password")
        if pw:
            setattr(row, f"{which}_password_enc", encrypt(pw))
            changed.append(f"{which}_password")
        elif body.get(f"clear_{which}_password"):
            setattr(row, f"{which}_password_enc", None)
            changed.append(f"{which}_password")
    if row.live_enabled and (set(changed) & (CONNECTION_FIELDS | {"smtp_password", "imap_password"})):
        row.live_enabled = False
        audit(db, ws, actor, "mail.live_disabled_by_config_change", "mail_transport", row.id,
              details={"changed": sorted(set(changed) & (CONNECTION_FIELDS | {"smtp_password", "imap_password"}))})
    if changed:
        row.version = (row.version or 0) + 1
    db.flush()
    audit(db, ws, actor, "mail.transport_saved", "mail_transport", row.id, details={"changed": changed})
    return row


def transport_out(db: Session, sender: SenderBusiness, row: MailTransport | None) -> dict[str, Any]:
    if row is None:
        return {"configured": False}
    return {"configured": True, "id": str(row.id), "version": row.version,
            **{f: getattr(row, f) for f in FIELDS},
            "smtp_password_set": bool(row.smtp_password_enc), "imap_password_set": bool(row.imap_password_enc),
            "live_enabled": row.live_enabled, "live_enabled_at": row.live_enabled_at.isoformat() if row.live_enabled_at else None}


# --------------------------------------------------------------------------- probes (no mail is sent)
def tls_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()  # CERT_REQUIRED + hostname check
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _tls_info(sock) -> dict[str, Any]:
    try:
        cert = sock.getpeercert() or {}
        subject = dict(x[0] for x in cert.get("subject", ()))
        issuer = dict(x[0] for x in cert.get("issuer", ()))
        return {"version": sock.version(), "cipher": (sock.cipher() or [None])[0], "subject": subject.get("commonName"),
                "issuer": issuer.get("organizationName") or issuer.get("commonName"), "expires": cert.get("notAfter")}
    except Exception:  # noqa: BLE001 - informational only
        return {}


def probe_smtp(cfg: SmtpConfig) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    tls: dict[str, Any] = {}
    exts: list[str] = []

    def step(name: str, ok: bool, detail: str = "") -> None:
        steps.append({"step": name, "ok": ok, "detail": detail[:300]})

    try:
        if cfg.security == "tls":
            client = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=cfg.timeout, context=tls_context())
        else:
            client = smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout)
        step("connect", True, f"{cfg.host}:{cfg.port}")
        with client:
            code, resp = client.ehlo()
            step("ehlo", code == 250, f"{code}")
            if cfg.security == "starttls":
                if not client.has_extn("starttls"):
                    step("starttls", False, "The server does not offer STARTTLS; the connection was not downgraded.")
                    return _probe_result("smtp", steps, tls, exts)
                client.starttls(context=tls_context())
                client.ehlo()
                step("starttls", True, "certificate verified")
            if cfg.security in ("tls", "starttls"):
                tls = _tls_info(client.sock)
            exts = sorted(k.upper() for k in (client.esmtp_features or {}).keys())
            if cfg.username:
                if cfg.security == "none":
                    step("auth", False, "Credentials are never sent over an unencrypted connection.")
                    return _probe_result("smtp", steps, tls, exts)
                if not cfg.password:
                    step("auth", False, "No password stored.")
                    return _probe_result("smtp", steps, tls, exts)
                client.login(cfg.username, cfg.password)
                step("auth", True, f"authenticated as {cfg.username}")
            code, _ = client.noop()
            step("noop", code == 250, "no message was sent")
    except ssl.SSLCertVerificationError as e:
        step("tls", False, f"Certificate verification failed: {e.verify_message or e}")
    except smtplib.SMTPAuthenticationError as e:
        step("auth", False, f"{e.smtp_code} authentication rejected")
    except smtplib.SMTPException as e:
        step("smtp", False, f"{type(e).__name__}: {e}")
    except (socket.timeout, TimeoutError, OSError) as e:
        step("connect", False, f"{type(e).__name__}: {e}")
    return _probe_result("smtp", steps, tls, exts)


def _open_imap(cfg: ImapConfig):
    if cfg.security == "tls":
        conn = imaplib.IMAP4_SSL(cfg.host, cfg.port, ssl_context=tls_context(), timeout=get_settings().smtp_timeout_seconds)
    else:
        conn = imaplib.IMAP4(cfg.host, cfg.port, timeout=get_settings().smtp_timeout_seconds)
        if cfg.security == "starttls":
            conn.starttls(ssl_context=tls_context())
    return conn


def open_imap(cfg: ImapConfig):
    """Logged-in IMAP connection. Overridable in tests via set_imap_factory."""
    if _imap_factory is not None:
        return _imap_factory(cfg)
    conn = _open_imap(cfg)
    local_fixture = not get_settings().is_production and cfg.host.lower() in LOCAL_HOSTS
    if cfg.security == "none" and cfg.kind == "provider" and cfg.username and not local_fixture:
        conn.logout()
        raise DomainError("tls_required", "IMAP credentials are never sent over an unencrypted connection.", 409)
    conn.login(cfg.username or "", cfg.password or "")
    return conn


_imap_factory = None


def set_imap_factory(f) -> None:  # tests
    global _imap_factory
    _imap_factory = f


def probe_imap(cfg: ImapConfig) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    tls: dict[str, Any] = {}

    def step(name: str, ok: bool, detail: str = "") -> None:
        steps.append({"step": name, "ok": ok, "detail": detail[:300]})

    try:
        conn = open_imap(cfg)
        step("connect_and_login", True, f"{cfg.host}:{cfg.port} as {cfg.username}")
        try:
            if cfg.security in ("tls", "starttls") and hasattr(conn, "sock"):
                tls = _tls_info(conn.sock)
            typ, data = conn.select(_quote(cfg.mailbox), readonly=True)  # EXAMINE: read-only, flags untouched
            uidv = _resp_code(conn, "UIDVALIDITY")
            step("examine", typ == "OK", f"{cfg.mailbox}: {data[0].decode() if data and data[0] else '?'} messages, "
                                         f"UIDVALIDITY {uidv}")
        finally:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001
                pass
    except ssl.SSLCertVerificationError as e:
        step("tls", False, f"Certificate verification failed: {e.verify_message or e}")
    except imaplib.IMAP4.error as e:
        step("login", False, f"IMAP error: {e}")
    except DomainError as e:
        step("login", False, e.message)
    except (socket.timeout, TimeoutError, OSError) as e:
        step("connect", False, f"{type(e).__name__}: {e}")
    return _probe_result("imap", steps, tls, [])


def _quote(mailbox: str) -> str:
    return mailbox if re.fullmatch(r"[A-Za-z0-9._/-]+", mailbox) else '"' + mailbox.replace('"', '\\"') + '"'


def _resp_code(conn, name: str) -> int | None:
    try:
        typ, data = conn.response(name)
        if data and data[0] is not None:
            return int(data[0])
    except Exception:  # noqa: BLE001
        pass
    return None


def _probe_result(kind: str, steps, tls, exts) -> dict[str, Any]:
    ok = bool(steps) and all(s["ok"] for s in steps)
    failed = next((s for s in steps if not s["ok"]), None)
    return {"status": "pass" if ok else "fail", "steps": steps, "tls": tls, "extensions": exts,
            "summary": (f"{kind.upper()} connection" + (", verified TLS" if tls else " (no TLS: local fixture only)")
                        + (" and login" if any(s["step"] in ("auth", "connect_and_login") for s in steps) else "")
                        + " succeeded; no message was sent.") if ok
            else f"{kind.upper()} check failed at '{failed['step']}': {failed['detail']}"}


def record_check(db: Session, ws, actor, sender: SenderBusiness, kind: str, result: dict[str, Any],
                 test_message_id: str | None = None) -> ReadinessCheck:
    row = get_row(db, sender)
    c = ReadinessCheck(workspace_id=ws, sender_business_id=sender.id, kind=kind, status=result["status"],
                       summary=result["summary"][:2000], details={k: v for k, v in result.items() if k not in ("status", "summary")},
                       config_fingerprint=fingerprint(row, sender), test_message_id=test_message_id,
                       completed_at=None if result["status"] == "pending" else utcnow(), created_by=actor)
    db.add(c)
    db.flush()
    audit(db, ws, actor, f"mail.check_{kind}", "sender_business", sender.id, details={"status": c.status})
    return c


# --------------------------------------------------------------------------- readiness and the live gate
def latest_checks(db: Session, sender: SenderBusiness) -> dict[str, ReadinessCheck]:
    out: dict[str, ReadinessCheck] = {}
    for c in db.scalars(select(ReadinessCheck).where(ReadinessCheck.sender_business_id == sender.id)
                        .order_by(ReadinessCheck.created_at.desc()).limit(200)).all():
        out.setdefault(c.kind, c)
    return out


def readiness(db: Session, sender: SenderBusiness) -> dict[str, Any]:
    s = get_settings()
    row = get_row(db, sender)
    fp = fingerprint(row, sender)
    checks = latest_checks(db, sender)
    now = utcnow()
    items: list[dict[str, Any]] = []

    def item(key: str, label: str, status: str, detail: str) -> None:
        items.append({"key": key, "label": label, "status": status, "detail": detail})

    domain = (sender.from_email or "").rsplit("@", 1)[-1].lower() if sender.from_email else ""
    missing = [n for n, v in (("legal name", sender.legal_name), ("sender address", sender.from_email),
                              ("postal address", sender.postal_address)) if not v]
    if missing:
        item("identity", "Truthful sender identity", "fail", "Missing: " + ", ".join(missing))
    elif domain in FREEMAIL:
        item("identity", "Truthful sender identity", "fail", f"{domain} is a consumer mailbox; use your business domain.")
    else:
        item("identity", "Truthful sender identity", "pass", f"{sender.from_email} on {domain}")
    item("credentials_key", "Encrypted credential storage", "pass" if s.mail_credentials_key else
         ("fail" if s.is_production else "warn"),
         "MAIL_CREDENTIALS_KEY is set." if s.mail_credentials_key else "Development key derived from SECRET_KEY.")
    item("unsubscribe", "Public HTTPS unsubscribe endpoint", "pass" if s.public_base_url.startswith("https://") else "fail",
         f"{s.public_base_url}/u/<token> (GET shows, POST unsubscribes)")
    labels = {"smtp": "SMTP submission over verified TLS", "imap": "Reply and bounce ingestion (IMAP, read-only)",
              "dns": "SPF, DKIM and DMARC records", "auth_test": "Test message authenticated and aligned"}
    for kind, label in labels.items():
        c = checks.get(kind)
        if row is None or not (row.smtp_host if kind in ("smtp", "auth_test") else row.imap_host if kind == "imap" else True):
            item(kind, label, "fail", "Not configured.")
        elif c is None:
            item(kind, label, "fail", "Not checked yet.")
        elif c.config_fingerprint != fp:
            item(kind, label, "fail", "The configuration changed since the last check. Run it again.")
        elif c.status == "pending":
            item(kind, label, "pending", c.summary)
        elif c.completed_at and c.completed_at < now - timedelta(days=CHECK_VALID_DAYS):
            item(kind, label, "fail", f"Last checked more than {CHECK_VALID_DAYS} days ago.")
        else:
            item(kind, label, c.status, c.summary)
    lim = limits(db, sender)
    item("limits", "Sending limits", "pass" if lim["sender_daily"] > 0 else "fail",
         f"{lim['sender_daily']}/day per sender, {lim['domain_daily']}/day per recipient domain, "
         f"{lim['workspace_daily']}/day overall, at least {lim['min_interval_seconds']} s apart")
    blocking = [i for i in items if i["status"] not in ("pass", "warn")]
    if s.is_production:
        blocking = [i for i in items if i["status"] != "pass" and not (i["key"] == "dns" and i["status"] == "warn")]
    return {"items": items, "ready": not blocking, "blocking": [i["key"] for i in blocking],
            "live_enabled": bool(row and row.live_enabled), "fingerprint": fp,
            "note": "Readiness proves the configuration and one authenticated test message. It does not promise inbox "
                    "delivery; provider limits and recipient feedback still apply."}


def set_live(db: Session, ws, actor, sender: SenderBusiness, enabled: bool) -> MailTransport:
    row = get_row(db, sender)
    if row is None:
        raise DomainError("transport_not_configured", "Configure the provider first.", 409)
    if enabled:
        r = readiness(db, sender)
        if not r["ready"]:
            raise DomainError("not_ready", "Live sending stays off until every readiness item passes: "
                              + ", ".join(r["blocking"]) + ".", 409, {"blocking": r["blocking"]})
        row.live_enabled, row.live_enabled_at, row.live_enabled_by = True, utcnow(), actor
    else:
        row.live_enabled = False
    row.version += 1
    audit(db, ws, actor, "mail.live_enabled" if enabled else "mail.live_disabled", "mail_transport", row.id)
    return row


def limits(db: Session, sender: SenderBusiness) -> dict[str, int]:
    """Effective limits: the minimum of configured policy and the provider's permitted limit."""
    s = get_settings()
    row = get_row(db, sender)
    if row is None:
        return {"sender_daily": s.mail_daily_limit, "domain_daily": s.mail_daily_limit,
                "workspace_daily": s.mail_daily_limit * 2, "min_interval_seconds": 0, "complaint_pause_threshold": 1}
    sender_daily = row.sender_daily_limit
    if row.provider_daily_limit is not None:
        sender_daily = min(sender_daily, row.provider_daily_limit)
    return {"sender_daily": sender_daily, "domain_daily": row.domain_daily_limit,
            "workspace_daily": min(row.workspace_daily_limit, row.provider_daily_limit or row.workspace_daily_limit),
            "min_interval_seconds": row.min_interval_seconds, "complaint_pause_threshold": row.complaint_pause_threshold}
