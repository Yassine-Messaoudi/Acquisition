"""Phase 3: controlled production mail. Everything here runs locally with fakes: no provider, no real DNS, no network."""
from __future__ import annotations

import socket
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import campaigns, dispatch, dnscheck, eligibility, mailconfig, mailops, mailparse, mailsync, outreach
from app.config import get_settings
from app.db import SessionLocal, utcnow
from app.models import (
    Campaign,
    DeliveryEvent,
    Evidence,
    InboundMessage,
    MailboxSyncState,
    MailTransport,
    Opportunity,
    ReadinessCheck,
    SendAttempt,
    SendIntent,
    SenderBusiness,
    Suppression,
    Task,
    Thread,
)
from app.shared import DomainError

from factories import draft, permit, prospect, ready_sender

SENDER = "hello@test-studio.example"


def eligible(db, principal, email):
    ws = principal.workspace_id
    ready_sender(db, ws)
    comp, loc, c, opp, ev = prospect(db, ws, email=email, name=f"Garage {email.split('@')[0]}")
    permit(db, ws, c)
    d = draft(db, ws, opp, c, ev)
    db.commit()
    return c, d


def drain(worker="w1"):
    n = 0
    while dispatch.run_once(worker):
        n += 1
    return n


def sent_intent(db, principal, transport, email="owner@garage-test.example"):
    c, d = eligible(db, principal, email)
    i = outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    db.expire_all()
    assert db.get(SendIntent, i.id).state == "accepted_by_transport"
    mid = db.scalar(select(SendAttempt.message_id_header).where(SendAttempt.intent_id == i.id))
    return c, d, db.get(SendIntent, i.id), mid


@pytest.fixture
def production(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "app_env", "production")
    from cryptography.fernet import Fernet

    monkeypatch.setattr(s, "mail_credentials_key", Fernet.generate_key().decode())
    monkeypatch.setattr(s, "public_base_url", "https://caw.example")
    yield s


def provider_config(db, principal, **kw):
    sender = outreach.get_sender(db, principal.workspace_id)
    body = {"smtp_host": "smtp.provider.example", "smtp_port": 587, "smtp_security": "starttls", "smtp_username": "u",
            "smtp_password": "smtp-secret-123", "imap_host": "imap.provider.example", "imap_port": 993,
            "imap_security": "tls", "imap_username": "u", "imap_password": "imap-secret-456", "dkim_selector": "s1",
            "controlled_test_recipient": "me@owner-mailbox.example", **kw}
    row = mailconfig.save(db, principal.workspace_id, principal.user_id, sender, body)
    db.commit()
    return sender, row


# =========================================================================== credentials and configuration
def test_credentials_are_encrypted_and_never_returned(db, principal, client):
    ready_sender(db, principal.workspace_id)
    db.commit()
    r = client.put("/api/v1/mail/transport", json={"smtp_host": "smtp.provider.example", "smtp_security": "starttls",
                                                    "smtp_username": "u", "smtp_password": "very-secret-pw",
                                                    "imap_host": "imap.provider.example", "imap_password": "imap-pw-2"})
    assert r.status_code == 200, r.text
    assert "very-secret-pw" not in r.text and "imap-pw-2" not in r.text
    assert r.json()["transport"]["smtp_password_set"] is True
    db.expire_all()
    row = db.scalar(select(MailTransport))
    assert row.smtp_password_enc and "very-secret-pw" not in row.smtp_password_enc
    assert mailconfig.decrypt(row.smtp_password_enc) == "very-secret-pw"
    g = client.get("/api/v1/mail/transport")
    assert "very-secret-pw" not in g.text and "password_enc" not in g.text
    # an empty password field keeps the stored secret; it is never echoed back
    client.put("/api/v1/mail/transport", json={"smtp_password": ""})
    db.expire_all()
    assert mailconfig.decrypt(db.scalar(select(MailTransport)).smtp_password_enc) == "very-secret-pw"


def test_unencrypted_transport_refused_except_local_fixture(db, principal, client):
    ready_sender(db, principal.workspace_id)
    db.commit()
    r = client.put("/api/v1/mail/transport", json={"smtp_host": "smtp.provider.example", "smtp_security": "none"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "tls_required"
    assert client.put("/api/v1/mail/transport", json={"smtp_host": "mailpit", "smtp_port": 1025,
                                                      "smtp_security": "none"}).status_code == 200


def test_unencrypted_local_fixture_refused_in_production(db, principal, production):
    ready_sender(db, principal.workspace_id)
    sender = outreach.get_sender(db, principal.workspace_id)
    with pytest.raises(DomainError) as e:
        mailconfig.save(db, principal.workspace_id, principal.user_id, sender,
                        {"smtp_host": "mailpit", "smtp_port": 1025, "smtp_security": "none"})
    assert e.value.code == "tls_required"


def test_smtp_probe_refuses_server_without_starttls_and_sends_nothing():
    """A server that does not offer STARTTLS fails the probe; credentials and MAIL FROM are never sent."""
    seen: list[bytes] = []
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def serve():
        conn, _ = srv.accept()
        f = conn.makefile("rwb")
        f.write(b"220 fake ESMTP\r\n")
        f.flush()
        for line in f:
            seen.append(line)
            if line.upper().startswith(b"EHLO"):
                f.write(b"250-fake\r\n250 AUTH PLAIN\r\n")
            elif line.upper().startswith(b"QUIT"):
                f.write(b"221 bye\r\n")
                f.flush()
                break
            else:
                f.write(b"250 ok\r\n")
            f.flush()
        conn.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    cfg = mailconfig.SmtpConfig("127.0.0.1", port, "starttls", "user", "pw", 5, "provider")
    r = mailconfig.probe_smtp(cfg)
    t.join(5)
    srv.close()
    assert r["status"] == "fail"
    assert any(s["step"] == "starttls" and not s["ok"] for s in r["steps"])
    joined = b"".join(seen).upper()
    assert b"AUTH" not in joined and b"MAIL FROM" not in joined


# =========================================================================== readiness and the live gate
def _pass_all_checks(db, principal, sender):
    for kind in ("smtp", "imap", "dns", "auth_test"):
        mailconfig.record_check(db, principal.workspace_id, principal.user_id, sender, kind,
                                {"status": "pass", "summary": f"{kind} ok (test)"})
    db.commit()


def test_live_gate_requires_every_readiness_item_and_owner_enablement(db, principal, production):
    sender, row = provider_config(db, principal)
    ready_sender(db, principal.workspace_id)
    db.commit()
    st = eligibility.transport_status(sender)
    assert st["mode"] == "not_configured" and not st["ready"]
    with pytest.raises(DomainError) as e:
        mailconfig.set_live(db, principal.workspace_id, principal.user_id, sender, True)
    assert e.value.code == "not_ready"

    _pass_all_checks(db, principal, sender)
    assert mailconfig.readiness(db, sender)["ready"] is True
    assert eligibility.transport_status(sender)["mode"] == "ready_not_enabled"
    mailconfig.set_live(db, principal.workspace_id, principal.user_id, sender, True)
    db.commit()
    st = eligibility.transport_status(sender)
    assert st["mode"] == "live" and st["ready"]

    # Changing a connection field disables live sending and invalidates every check (fingerprint changed).
    mailconfig.save(db, principal.workspace_id, principal.user_id, sender, {"smtp_host": "smtp2.provider.example"})
    db.commit()
    db.expire_all()
    assert db.scalar(select(MailTransport)).live_enabled is False
    r = mailconfig.readiness(db, sender)
    assert not r["ready"] and {"smtp", "imap", "dns", "auth_test"} <= set(r["blocking"])


def test_freemail_sender_and_expired_checks_block_readiness(db, principal, production):
    sender, row = provider_config(db, principal)
    ready_sender(db, principal.workspace_id)
    _pass_all_checks(db, principal, sender)
    for c in db.scalars(select(ReadinessCheck)).all():
        c.completed_at = utcnow() - timedelta(days=31)
    db.commit()
    assert "smtp" in mailconfig.readiness(db, sender)["blocking"]
    sender.from_email = "someone@gmail.com"
    db.commit()
    assert "identity" in mailconfig.readiness(db, sender)["blocking"]


def test_production_dispatch_requires_live_and_never_uses_fixture_records(db, principal, transport, production):
    c, d = eligible(db, principal, "owner@garage-test.example")
    sender, row = provider_config(db, principal)
    with pytest.raises(DomainError):
        outreach.send_draft(db, principal, d.id)  # not ready: refused before anything is queued
    db.rollback()
    _pass_all_checks(db, principal, sender)
    mailconfig.set_live(db, principal.workspace_id, principal.user_id, sender, True)
    db.commit()
    with pytest.raises(DomainError) as e:
        outreach.send_draft(db, principal, d.id)  # fictional demonstration contact: never on the production transport
    db.rollback()
    assert "demo" in e.value.message.lower() or "fixture" in e.value.code
    assert db.scalar(select(func.count()).select_from(SendIntent)) == 0
    assert transport.sent == []


def test_readiness_test_message_and_authentication_results(db, principal, transport):
    sender, row = provider_config(db, principal)
    ready_sender(db, principal.workspace_id)
    db.commit()
    out = mailops.send_readiness_test(db, principal.workspace_id, principal.user_id, sender)
    db.commit()
    assert out["accepted"] and out["check"].status == "pending"
    rcpt, mime = transport.sent[0]
    assert rcpt == "me@owner-mailbox.example"  # only the controlled recipient
    assert "List-Unsubscribe-Post: List-Unsubscribe=One-Click" in mime
    mid = out["check"].test_message_id

    def received(ar: str, h: str) -> bytes:
        return (f"Authentication-Results: mx.owner-mailbox.example; {ar}\n"
                f"DKIM-Signature: v=1; a=rsa-sha256; d=test-studio.example; s=s1; h={h}; bh=x; b=y\n" + mime).encode()

    good_ar = ("spf=pass smtp.mailfrom=test-studio.example; dkim=pass header.d=test-studio.example; "
               "dmarc=pass header.from=test-studio.example")
    p = mailparse.parse(received(good_ar, "from:to:subject:date:message-id:list-unsubscribe:list-unsubscribe-post"))
    assert p.message_id == mid
    assert mailparse.evaluate_authentication(p, "test-studio.example")["status"] == "pass"
    p2 = mailparse.parse(received(good_ar, "from:to:subject"))
    r2 = mailparse.evaluate_authentication(p2, "test-studio.example")
    assert r2["status"] == "fail" and "List-Unsubscribe" in r2["summary"]
    p3 = mailparse.parse(received("spf=pass smtp.mailfrom=bounce.esp.example; dkim=pass header.d=esp.example; dmarc=fail",
                                  "from:list-unsubscribe:list-unsubscribe-post"))
    assert mailparse.evaluate_authentication(p3, "test-studio.example")["status"] == "fail"

    # The synchronized mailbox delivers the received copy: the pending check completes.
    res = mailsync.process_raw(db, principal.workspace_id, sender.id, "acct", "INBOX", 1, 1,
                               received(good_ar, "from:to:subject:list-unsubscribe:list-unsubscribe-post"))
    db.commit()
    assert res == "readiness_test"
    db.expire_all()
    rc = db.get(ReadinessCheck, out["check"].id)
    assert rc.status == "pass" and rc.completed_at is not None
    assert db.scalar(select(func.count()).select_from(InboundMessage)) == 0  # never shown as a prospect reply


def test_pasted_headers_must_match_a_pending_test(db, principal, client, transport):
    ready_sender(db, principal.workspace_id)
    db.commit()
    client.put("/api/v1/mail/transport", json={"smtp_host": "smtp.provider.example", "smtp_security": "starttls",
                                               "controlled_test_recipient": "me@owner-mailbox.example"})
    r = client.post("/api/v1/mail/transport/readiness-test")
    assert r.status_code == 200 and r.json()["check"]["status"] == "pending"
    mid = r.json()["check"]["test_message_id"]
    bad = client.post("/api/v1/mail/transport/readiness-test/headers",
                      json={"raw": "Message-ID: <other@x.example>\nFrom: a@b.example\n\nx"})
    assert bad.status_code == 409
    raw = (f"Authentication-Results: mx.example; spf=pass; dkim=pass header.d=test-studio.example; dmarc=pass\n"
           f"DKIM-Signature: v=1; d=test-studio.example; h=from:list-unsubscribe:list-unsubscribe-post; b=x\n"
           f"Message-ID: {mid}\nFrom: {SENDER}\n\n")
    ok = client.post("/api/v1/mail/transport/readiness-test/headers", json={"raw": raw})
    assert ok.status_code == 200 and ok.json()["status"] == "pass", ok.text


# =========================================================================== DNS checks (fake resolver)
def _resolver(records):
    def r(name, rdtype):
        v = records.get((name, rdtype))
        if isinstance(v, Exception):
            raise v
        return list(v or [])
    return r


def test_dns_checks_with_fake_resolver():
    try:
        dnscheck.set_resolver(_resolver({
            ("good.example", "TXT"): ["v=spf1 include:_spf.esp.example -all"],
            ("_dmarc.good.example", "TXT"): ["v=DMARC1; p=quarantine; rua=mailto:d@good.example"],
            ("s1._domainkey.good.example", "TXT"): ["v=DKIM1; k=rsa; p=MIGfMA0GCSq"],
            ("good.example", "MX"): ["10 mx.good.example."],
        }))
        r = dnscheck.check_domain("good.example", "s1")
        assert r["status"] == "pass", r
        assert "do not prove" in r["summary"]

        dnscheck.set_resolver(_resolver({
            ("bad.example", "TXT"): ["v=spf1 +all", "v=spf1 -all"],
            ("_dmarc.bad.example", "TXT"): ["v=DMARC1; p=none"],
            ("s1._domainkey.bad.example", "TXT"): ["v=DKIM1; p="],
        }))
        assert dnscheck.check_spf("bad.example")["status"] == "fail"  # two SPF records
        assert dnscheck.check_dmarc("bad.example")["status"] == "warn"
        assert "revoked" in dnscheck.check_dkim("bad.example", "s1")["detail"]
        assert dnscheck.check_mx("bad.example")["status"] == "warn"
        assert dnscheck.check_dkim("bad.example", None)["status"] == "unknown"

        dnscheck.set_resolver(_resolver({("plus.example", "TXT"): ["v=spf1 +all"]}))
        assert dnscheck.check_spf("plus.example")["status"] == "fail"
        many = "v=spf1 " + " ".join(f"include:i{n}.example" for n in range(11)) + " -all"
        dnscheck.set_resolver(_resolver({("many.example", "TXT"): [many]}))
        assert dnscheck.check_spf("many.example")["status"] == "fail"

        dnscheck.set_resolver(_resolver({("down.example", "TXT"): dnscheck.LookupFailed("timeout"),
                                         ("_dmarc.down.example", "TXT"): dnscheck.LookupFailed("timeout"),
                                         ("down.example", "MX"): dnscheck.LookupFailed("timeout")}))
        r = dnscheck.check_domain("down.example", None)
        assert r["status"] == "unknown"  # a lookup failure is never a pass and never a fail
    finally:
        dnscheck.set_resolver(None)


# =========================================================================== parsing
def test_parse_dsn_arf_and_auto_reply():
    dsn = mailparse.parse(mailops.fixture_dsn(SENDER, "x@r.example", "5.1.1", "<orig@test-studio.example>").encode())
    assert dsn.report_type == "delivery-status"
    assert dsn.original_message_id == "<orig@test-studio.example>"
    assert dsn.dsn[0].final_recipient == "x@r.example" and mailparse.bounce_kind(dsn.dsn[0]) == "hard"
    soft = mailparse.parse(mailops.fixture_dsn(SENDER, "x@r.example", "4.2.0", "<o@t>", action="delayed").encode())
    assert mailparse.bounce_kind(soft.dsn[0]) == "soft"
    pol = mailparse.parse(mailops.fixture_dsn(SENDER, "x@r.example", "5.7.26", "<o@t>").encode())
    assert mailparse.bounce_kind(pol.dsn[0]) == "policy"
    arf = mailparse.parse(mailops.fixture_arf(SENDER, "x@r.example", "<orig@t>").encode())
    assert arf.report_type == "feedback-report" and arf.feedback_type == "abuse" and arf.original_message_id == "<orig@t>"
    auto = mailparse.parse(mailops.fixture_reply(SENDER, "x@r.example", "Out of office", "away", None,
                                                 auto_submitted="auto-replied").encode())
    assert auto.automation and auto.report_type is None
    human = mailparse.parse(mailops.fixture_reply(SENDER, "x@r.example", "Re: hello", "Yes please", "<a@b>").encode())
    assert human.automation is None and human.in_reply_to == "<a@b>"


# =========================================================================== read-only IMAP synchronization
class FakeImap:
    """Imitates the subset of imaplib used by the sync. Records every command to prove read-only access."""

    def __init__(self, box):
        self.box = box
        self.commands = []

    def select(self, mailbox, readonly=False):
        self.commands.append(("SELECT", readonly))
        return "OK", [str(len(self.box["messages"])).encode()]

    def response(self, name):
        return name, [str(self.box["uidvalidity"]).encode()]

    def uid(self, cmd, *args):
        self.commands.append(("UID", cmd, args))
        if cmd == "SEARCH":
            lo = int(args[1].split()[1].split(":")[0])
            return "OK", [" ".join(str(u) for u in sorted(self.box["messages"]) if u >= lo).encode()]
        if cmd == "FETCH":
            assert args[1] == "(BODY.PEEK[])"  # never marks messages as seen
            uid = int(args[0])
            return "OK", [(f"1 (UID {uid} BODY[] {{n}}".encode(), self.box["messages"][uid]), b")"]
        raise AssertionError(f"unexpected UID {cmd}")

    def logout(self):
        pass


@pytest.fixture
def mailbox():
    box = {"uidvalidity": 100, "messages": {}}
    fakes = []

    def factory(cfg):
        f = FakeImap(box)
        fakes.append(f)
        return f

    mailconfig.set_imap_factory(factory)
    yield box, fakes
    mailconfig.set_imap_factory(None)


def test_imap_sync_reply_bounce_complaint_unmatched_and_rescan(db, principal, transport, mailbox):
    box, fakes = mailbox
    c1, d1, i1, mid1 = sent_intent(db, principal, transport, "one@garage-one.example")
    c2, d2, i2, mid2 = sent_intent(db, principal, transport, "two@garage-two.example")
    c3, d3, i3, mid3 = sent_intent(db, principal, transport, "three@garage-three.example")
    sender, row = provider_config(db, principal)
    row.complaint_pause_threshold = 5
    db.commit()
    box["messages"] = {
        1: mailops.fixture_reply(SENDER, "one@garage-one.example", "Re: site", "Interested, call me.", mid1).encode(),
        2: mailops.fixture_dsn(SENDER, "two@garage-two.example", "5.1.1", mid2).encode(),
        3: mailops.fixture_dsn(SENDER, "ghost@elsewhere.example", "5.1.1", "<forged@evil.example>").encode(),
        4: mailops.fixture_arf(SENDER, "three@garage-three.example", mid3).encode(),
        5: mailops.fixture_reply(SENDER, "one@garage-one.example", "Automatic reply", "Away", mid1,
                                 auto_submitted="auto-replied").encode(),
        6: mailops.fixture_reply(SENDER, "one@garage-one.example", "Re: site", "Please remove me from your list.", mid1).encode(),
    }
    r = mailsync.sync_sender(sender.id)
    assert r["status"] == "ok", r
    assert r["processed"] == 6
    # read-only: EXAMINE, SEARCH and FETCH BODY.PEEK only
    assert all(cmd[0] == "SELECT" and cmd[1] is True or cmd[0] == "UID" and cmd[1] in ("SEARCH", "FETCH")
               for f in fakes for cmd in f.commands)

    db.expire_all()
    kinds = sorted(e.kind for e in db.scalars(select(DeliveryEvent)).all())
    assert kinds == sorted(["human_reply", "bounce_hard", "unmatched_report", "complaint", "auto_reply", "unsubscribed"])
    supp = {s.email_key: s for s in db.scalars(select(Suppression)).all()}
    assert supp["two@garage-two.example"].reason == "hard_bounce"
    assert supp["three@garage-three.example"].reason == "complaint"
    assert "one@garage-one.example" in supp  # explicit objection by reply
    assert "ghost@elsewhere.example" not in supp  # unmatched report: no effect, only review
    assert db.scalar(select(func.count()).select_from(Task).where(Task.title.like("Review a delivery-status report%"))) == 1
    auto = db.scalar(select(DeliveryEvent).where(DeliveryEvent.kind == "auto_reply"))
    assert auto.details.get("automation")  # auto-replies never count as engagement
    # transmission state is never overwritten by downstream events
    assert db.get(SendIntent, i2.id).state == "accepted_by_transport"
    # the thread knows the conversation; the complaint paused automation
    assert db.get(Thread, i3.thread_id).automation_paused is True

    # Second sync: nothing new, no duplicates.
    assert mailsync.sync_sender(sender.id)["processed"] == 0
    n_msgs = db.scalar(select(func.count()).select_from(InboundMessage))

    # UIDVALIDITY changes and the server renumbers: a full rescan deduplicates by fingerprint and Message-ID.
    box["uidvalidity"] = 200
    box["messages"] = {u + 10: raw for u, raw in box["messages"].items()}
    r = mailsync.sync_sender(sender.id)
    assert r["status"] == "ok"
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(InboundMessage)) == n_msgs
    assert set(r["outcomes"]) <= {"duplicate_after_rescan", "readiness_test", "own_message"}
    assert "one@garage-one.example" in {s.email_key for s in db.scalars(select(Suppression)).all()}  # objection survives
    st = db.scalar(select(MailboxSyncState))
    assert st.uid_validity == 200 and st.rescans == 1 and st.last_uid == 16


def test_soft_bounces_pause_recipient_policy_bounce_pauses_sender_and_lift(db, principal, client, transport):
    c, d, i, mid = sent_intent(db, principal, transport, "soft@garage-soft.example")
    sender = outreach.get_sender(db, principal.workspace_id)
    ws = principal.workspace_id
    assert mailsync.process_raw(db, ws, sender.id, "a", "INBOX", 1, 1,
                                mailops.fixture_dsn(SENDER, c.email, "4.2.0", mid, action="delayed").encode()) == "bounce_soft"
    db.commit()
    assert db.scalar(select(Suppression)) is None  # one temporary failure changes nothing
    assert mailsync.process_raw(db, ws, sender.id, "a", "INBOX", 1, 2,
                                mailops.fixture_dsn(SENDER, c.email, "4.4.1", mid, action="delayed",
                                                    diagnostic="smtp; 451 try later").encode()) == "recipient_paused"
    db.commit()
    s = db.scalar(select(Suppression))
    assert s.scope == "paused" and s.reason == "repeated_soft_bounce"
    # the pause is liftable with a reason; a permanent suppression is not
    assert client.post(f"/api/v1/suppressions/{s.id}/lift", json={"reason": "mailbox fixed, confirmed by phone"}).status_code == 200
    db.expire_all()
    assert db.scalar(select(Suppression)) is None

    assert mailsync.process_raw(db, ws, sender.id, "a", "INBOX", 1, 3,
                                mailops.fixture_dsn(SENDER, c.email, "5.1.1", mid).encode()) == "bounce_hard"
    db.commit()
    hard = db.scalar(select(Suppression))
    assert client.post(f"/api/v1/suppressions/{hard.id}/lift", json={"reason": "try"}).status_code == 409

    assert mailsync.process_raw(db, ws, sender.id, "a", "INBOX", 1, 4,
                                mailops.fixture_dsn(SENDER, c.email, "5.7.26", mid,
                                                    diagnostic="smtp; 550 5.7.26 DMARC").encode()) == "bounce_policy"
    db.commit()
    db.expire_all()
    assert db.get(SenderBusiness, sender.id).global_pause is True


def test_bounce_for_a_different_recipient_is_not_trusted(db, principal, transport):
    c, d, i, mid = sent_intent(db, principal, transport, "real@garage-real.example")
    sender = outreach.get_sender(db, principal.workspace_id)
    out = mailsync.process_raw(db, principal.workspace_id, sender.id, "a", "INBOX", 1, 1,
                               mailops.fixture_dsn(SENDER, "victim@other.example", "5.1.1", mid).encode())
    db.commit()
    assert out == "unmatched_report"
    assert db.scalar(select(Suppression)) is None


def test_complaint_suppresses_and_reaching_threshold_pauses_sender(db, principal, transport):
    c, d, i, mid = sent_intent(db, principal, transport, "angry@garage-angry.example")
    sender = outreach.get_sender(db, principal.workspace_id)
    # A queued follow-up to the same recipient must be canceled by the complaint (suppression race).
    ev = db.scalar(select(Evidence))
    opp = db.get(Opportunity, db.get(Thread, i.thread_id).opportunity_id)
    fu = draft(db, principal.workspace_id, opp, c, ev, thread_id=i.thread_id, step="follow_up", delay=3)
    db.commit()
    fi = outreach.send_draft(db, principal, fu.id)
    db.commit()
    assert db.get(SendIntent, fi.id).state == "scheduled"
    assert mailsync.process_raw(db, principal.workspace_id, sender.id, "a", "INBOX", 1, 1,
                                mailops.fixture_arf(SENDER, c.email, mid).encode()) == "complaint"
    db.commit()
    db.expire_all()
    assert db.get(SendIntent, fi.id).state == "canceled"
    assert db.get(SenderBusiness, sender.id).global_pause is True  # default threshold is one complaint
    drain()
    assert len(transport.sent) == 1  # only the original message ever reached the transport


# =========================================================================== limits and pacing
def test_domain_limit_and_minimum_interval_reschedule_instead_of_sending(db, principal, transport):
    sender = ready_sender(db, principal.workspace_id)
    db.commit()
    mailconfig.save(db, principal.workspace_id, principal.user_id, sender,
                    {"smtp_host": "smtp.provider.example", "domain_daily_limit": 1, "min_interval_seconds": 0})
    db.commit()
    _, d1 = eligible(db, principal, "a@same-domain.example")
    _, d2 = eligible(db, principal, "b@same-domain.example")
    _, d3 = eligible(db, principal, "c@other-domain.example")
    ids = []
    for d in (d1, d2, d3):
        ids.append(outreach.send_draft(db, principal, d.id).id)
        db.commit()
    drain()
    db.expire_all()
    states = [db.get(SendIntent, i).state for i in ids]
    assert states.count("accepted_by_transport") == 2 and states.count("scheduled") == 1
    held = db.get(SendIntent, ids[states.index("scheduled")])
    assert held.scheduled_for > utcnow() + timedelta(hours=1)
    assert len(transport.sent) == 2

    # pacing: a minimum interval holds the next message even when daily limits allow it
    db.scalar(select(MailTransport)).min_interval_seconds = 3600
    db.scalar(select(MailTransport)).domain_daily_limit = 10
    db.commit()
    _, d4 = eligible(db, principal, "d@fourth-domain.example")
    i4 = outreach.send_draft(db, principal, d4.id)
    db.commit()
    drain()
    db.expire_all()
    assert db.get(SendIntent, i4.id).state == "scheduled"
    assert db.get(SendIntent, i4.id).scheduled_for > utcnow() + timedelta(minutes=30)


def test_effective_limit_is_minimum_of_policy_and_provider(db, principal):
    sender = ready_sender(db, principal.workspace_id)
    mailconfig.save(db, principal.workspace_id, principal.user_id, sender,
                    {"smtp_host": "smtp.provider.example", "sender_daily_limit": 50, "provider_daily_limit": 7})
    db.commit()
    assert mailconfig.limits(db, sender)["sender_daily"] == 7


# =========================================================================== campaigns
def test_campaign_freezes_drafts_spreads_by_cap_and_obeys_pause_and_cancel(db, principal, client, transport):
    drafts = [eligible(db, principal, f"c{n}@camp{n}.example")[1] for n in range(3)]
    r = client.post("/api/v1/campaigns", json={"name": "Garages wave 1", "daily_cap": 2,
                                               "draft_ids": [str(d.id) for d in drafts]})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    h = {"Idempotency-Key": "approve-1"}
    a1 = client.post(f"/api/v1/campaigns/{cid}/approve", headers=h)
    a2 = client.post(f"/api/v1/campaigns/{cid}/approve", headers=h)  # duplicate request
    assert a1.status_code == 200 and a2.status_code == 200 and a1.json()["frozen_hash"] == a2.json()["frozen_hash"]
    intents = db.scalars(select(SendIntent).where(SendIntent.campaign_id == cid)).all()
    assert len(intents) == 3
    later = [i for i in intents if i.scheduled_for > utcnow() + timedelta(hours=20)]
    assert len(later) == 1  # third message is held to the next day by the daily cap

    # frozen: no drafts can be added after approval
    extra = eligible(db, principal, "late@camp-late.example")[1]
    p = client.patch(f"/api/v1/campaigns/{cid}", json={"version": a1.json()["version"], "draft_ids": [str(extra.id)]})
    assert p.status_code == 409

    assert client.post(f"/api/v1/campaigns/{cid}/pause", json={}).status_code == 200
    drain()
    assert transport.sent == []
    assert client.post(f"/api/v1/campaigns/{cid}/resume", json={}).status_code == 200
    drain()
    assert len(transport.sent) == 2
    c = client.post(f"/api/v1/campaigns/{cid}/cancel", json={"reason": "enough for now"}).json()
    db.expire_all()
    assert c["status"] == "canceled"
    assert sorted(i.state for i in db.scalars(select(SendIntent).where(SendIntent.campaign_id == cid)).all()) == \
        ["accepted_by_transport", "accepted_by_transport", "canceled"]


def test_campaign_refuses_unready_duplicate_and_reply_drafts(db, principal, client):
    c, d = eligible(db, principal, "ok@camp-ok.example")
    ws = principal.workspace_id
    comp, loc, c2, opp2, ev2 = prospect(db, ws, email="noperm@camp-noperm.example", name="No Permission")
    d2 = draft(db, ws, opp2, c2, ev2)  # no permission recorded: not ready
    db.commit()
    r = client.post("/api/v1/campaigns", json={"name": "x", "daily_cap": 5, "draft_ids": [str(d.id), str(d2.id)]})
    cid = r.json()["id"]
    a = client.post(f"/api/v1/campaigns/{cid}/approve", headers={"Idempotency-Key": f"k-{cid}"})
    assert a.status_code == 409 and a.json()["error"]["code"] == "drafts_not_ready"
    assert db.scalar(select(func.count()).select_from(SendIntent)) == 0  # nothing partially scheduled
    dup = client.post("/api/v1/campaigns", json={"name": "y", "draft_ids": [str(d.id), str(d.id)]})
    assert dup.status_code == 422
    big = client.patch(f"/api/v1/campaigns/{cid}", json={"version": r.json()["version"], "daily_cap": 999, "draft_ids": [str(d.id)]})
    assert big.status_code == 200
    capped = client.post(f"/api/v1/campaigns/{cid}/approve", headers={"Idempotency-Key": f"k-{cid}"})
    assert capped.status_code == 422 and capped.json()["error"]["code"] == "cap_above_limit"


def test_invalidated_approval_inside_campaign_is_not_sent(db, principal, client, transport):
    drafts = [eligible(db, principal, f"v{n}@inv{n}.example")[1] for n in range(2)]
    cid = client.post("/api/v1/campaigns", json={"name": "inv", "daily_cap": 5,
                                                 "draft_ids": [str(d.id) for d in drafts]}).json()["id"]
    assert client.post(f"/api/v1/campaigns/{cid}/approve", headers={"Idempotency-Key": f"k-{cid}"}).status_code == 200
    # editing a frozen draft after approval invalidates its approval: dispatch refuses it
    r = client.patch(f"/api/v1/drafts/{drafts[0].id}", json={"version": db.get(type(drafts[0]), drafts[0].id).version,
                                                             "fields": {**drafts[0].fields, "next_step": "Changed"}})
    assert r.status_code == 200
    drain()
    db.expire_all()
    states = {i.draft_id: i.state for i in db.scalars(select(SendIntent).where(SendIntent.campaign_id == cid)).all()}
    assert states[drafts[0].id] == "needs_review"
    assert len(transport.sent) == 1 and transport.sent[0][0] == "v1@inv1.example"
