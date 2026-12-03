import socket
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import dispatch, inbox, outreach
from app.config import get_settings
from app.db import SessionLocal, utcnow
from app.models import Draft, Opportunity, SendAttempt, SendIntent, SenderBusiness, Suppression, Thread
from app.shared import DomainError

from factories import draft, permit, prospect, ready_sender


def setup_eligible(db, principal, email="owner@garage-test.example"):
    ws = principal.workspace_id
    ready_sender(db, ws)
    comp, loc, c, opp, ev = prospect(db, ws, email=email)
    permit(db, ws, c)
    d = draft(db, ws, opp, c, ev)
    db.commit()
    return opp, c, ev, d


def drain(worker="w1"):
    n = 0
    while dispatch.run_once(worker):
        n += 1
    return n


def state(db, intent_id):
    db.expire_all()
    return db.get(SendIntent, intent_id).state


def test_send_is_idempotent_and_reaches_transport_once(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    i1 = outreach.send_draft(db, principal, d.id)
    db.commit()
    i2 = outreach.send_draft(db, principal, d.id)  # double click, unchanged content
    db.commit()
    assert i1.id == i2.id
    assert db.scalar(select(SendIntent).where(SendIntent.draft_id == d.id)) is not None
    assert drain() == 1
    assert len(transport.sent) == 1
    assert state(db, i1.id) == "accepted_by_transport"
    assert db.get(Opportunity, opp.id).sales_stage == "contacted"
    mime = transport.sent[0][1]
    assert "List-Unsubscribe-Post: List-Unsubscribe=One-Click" in mime
    with pytest.raises(DomainError) as e:
        outreach.send_draft(db, principal, d.id)
    assert e.value.code == "already_submitted"


def test_uncertain_outcome_is_not_retried(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    transport.next.append(dispatch.SubmitResult("unknown", None, None, "timeout after DATA"))
    i = outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    assert state(db, i.id) == "delivery_unknown"
    assert drain() == 0 and len(transport.sent) == 1


def test_retryable_failure_rescheduled_with_backoff(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    transport.next.append(dispatch.SubmitResult("retryable", 451, "4.3.0", "try later"))
    i = outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    db.expire_all()
    intent = db.get(SendIntent, i.id)
    assert intent.state == "rejected_retryable" and intent.scheduled_for > utcnow()


def test_hard_bounce_suppresses_recipient_and_policy_block_pauses_sender(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    transport.next.append(dispatch.SubmitResult("permanent_recipient", 550, "5.1.1", "no such user"))
    outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    assert db.scalar(select(Suppression).where(Suppression.email_key == c.email_key)).reason == "hard_bounce"

    opp2, c2, ev2, d2 = setup_eligible(db, principal, email="other@garage-two.example")
    transport.next.append(dispatch.SubmitResult("permanent_sender", 550, "5.7.26", "DMARC policy"))
    outreach.send_draft(db, principal, d2.id)
    db.commit()
    drain()
    db.expire_all()
    assert db.scalar(select(SenderBusiness)).global_pause is True
    assert db.scalar(select(Suppression).where(Suppression.email_key == c2.email_key)) is None


def test_opt_out_cancels_queued_follow_up_and_survives_reimport(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    i1 = outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    fu = draft(db, principal.workspace_id, opp, c, ev, template="follow_up", thread_id=i1.thread_id, step="follow_up", delay=4,
               next_step="Je reste disponible.")
    i2 = outreach.send_draft(db, principal, fu.id)
    db.commit()
    assert state(db, i2.id) == "scheduled"
    inbox.ingest(db, principal.workspace_id, mailbox="t", uid_validity=1, uid=1, from_email=c.email, subject="Re",
                 body="Stop, merci", in_reply_to=i1.message_id_header)
    db.commit()
    assert state(db, i2.id) == "canceled"
    # A duplicate import of the same address cannot resurrect it: suppression is keyed by address and sender.
    from factories import prospect as again

    _, _, c_dup, _, _ = again(db, principal.workspace_id, email=c.email.upper())
    permit(db, principal.workspace_id, c_dup)
    from app import eligibility

    assert "SUPPRESSED" in eligibility.evaluate(db, c_dup, outreach.get_sender(db, principal.workspace_id)).reason_codes


def test_reply_pauses_follow_up_before_transport_and_creates_task(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    i1 = outreach.send_draft(db, principal, d.id)
    db.commit()
    drain()
    fu = draft(db, principal.workspace_id, opp, c, ev, template="follow_up", thread_id=i1.thread_id, step="follow_up",
               next_step="Je reste disponible.")
    i2 = outreach.send_draft(db, principal, fu.id)
    db.commit()
    inbox.ingest(db, principal.workspace_id, mailbox="t", uid_validity=1, uid=2, from_email=c.email, subject="Re",
                 body="Bonjour, combien pour 3 pages ?", in_reply_to=i1.message_id_header)
    db.commit()
    assert state(db, i2.id) == "needs_review"
    drain()
    assert len(transport.sent) == 1
    db.expire_all()
    assert db.get(Opportunity, opp.id).sales_stage == "replied"
    # Out-of-office does not count as engagement
    msg = inbox.ingest(db, principal.workspace_id, mailbox="t", uid_validity=1, uid=3, from_email=c.email, subject="Absent",
                       body="Je suis absent", auto_submitted="auto-replied", in_reply_to=i1.message_id_header)
    assert msg.classification == "auto_reply"
    # Re-ingesting the same mailbox coordinates is a no-op
    again = inbox.ingest(db, principal.workspace_id, mailbox="t", uid_validity=1, uid=3, from_email=c.email, subject="Absent",
                         body="Je suis absent", auto_submitted="auto-replied")
    assert again.id == msg.id


def test_editing_after_approval_requires_new_review(db, principal, client, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    r = client.post(f"/api/v1/drafts/{d.id}/send", json={"not_before": (utcnow() + timedelta(days=1)).isoformat()},
                    headers={"Idempotency-Key": "k1"})
    assert r.status_code == 200, r.text
    intent_id = r.json()["id"]
    r = client.patch(f"/api/v1/drafts/{d.id}", json={"version": 1, "fields": {**d.fields, "offer_scope": "un site de 5 pages"}})
    assert r.status_code == 200, r.text
    assert state(db, intent_id) == "needs_review"
    r = client.post(f"/api/v1/drafts/{d.id}/send", json={}, headers={"Idempotency-Key": "k2"})
    assert r.status_code == 200 and r.json()["id"] == intent_id and r.json()["state"] == "scheduled"
    # Same key with a different body is a conflict, same key + same body replays the result
    assert client.post(f"/api/v1/drafts/{d.id}/send", json={"not_before": "2030-01-01T00:00:00Z"},
                       headers={"Idempotency-Key": "k2"}).status_code == 409
    assert client.post(f"/api/v1/drafts/{d.id}/send", json={}, headers={"Idempotency-Key": "k2"}).json()["id"] == intent_id


def test_global_pause_holds_dispatch(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    s = outreach.get_sender(db, principal.workspace_id)
    s.global_pause = True
    i = outreach.send_draft(db, principal, d.id)
    db.commit()
    assert drain() == 0 and state(db, i.id) == "scheduled"


def test_competing_workers_cannot_claim_same_intent(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    outreach.send_draft(db, principal, d.id)
    db.commit()
    assert dispatch.claim_one("a") is not None
    assert dispatch.claim_one("b") is None


def test_lease_recovery_after_transmission_is_uncertain(db, principal, transport):
    opp, c, ev, d = setup_eligible(db, principal)
    i = outreach.send_draft(db, principal, d.id)
    db.commit()
    iid = dispatch.claim_one("crashy")
    aid = dispatch.prepare(iid, "crashy")
    dispatch._set_phase(aid, "transmitting")
    with SessionLocal() as s2:
        row = s2.get(SendIntent, iid)
        row.lease_expires_at = utcnow() - timedelta(seconds=1)
        s2.commit()
    dispatch.recover_leases()
    assert state(db, i.id) == "delivery_unknown"
    assert drain() == 0


def test_send_window_skips_weekend_and_handles_dst():
    # Saturday 2026-03-28 20:00 UTC in Paris -> Monday 30 March 08:00 CEST (after DST change on 29 March) = 06:00 UTC
    after = datetime(2026, 3, 28, 20, 0, tzinfo=timezone.utc)
    nxt = outreach.next_allowed_instant(after, "Europe/Paris", "08:00-18:30", True)
    assert nxt == datetime(2026, 3, 30, 6, 0, tzinfo=timezone.utc)
    with pytest.raises(DomainError):
        outreach.next_allowed_instant(after, "Not/AZone", "08:00-18:30", True)


# --------------------------------------------------------------------------- real SMTP protocol against a local test server
class TinySMTP(threading.Thread):
    """Minimal SMTP server. mode='ok' accepts; mode='drop' closes after DATA without replying."""

    def __init__(self, mode):
        super().__init__(daemon=True)
        self.mode = mode
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.received = b""

    def run(self):
        conn, _ = self.sock.accept()
        f = conn.makefile("rb")
        conn.sendall(b"220 test\r\n")
        while True:
            line = f.readline()
            if not line:
                break
            cmd = line.strip().upper()
            if cmd.startswith(b"EHLO") or cmd.startswith(b"HELO"):
                conn.sendall(b"250 test\r\n")
            elif cmd.startswith(b"MAIL") or cmd.startswith(b"RCPT"):
                conn.sendall(b"250 2.1.0 ok\r\n")
            elif cmd == b"DATA":
                conn.sendall(b"354 go\r\n")
                while True:
                    dl = f.readline()
                    self.received += dl
                    if dl in (b".\r\n", b""):
                        break
                if self.mode == "drop":
                    conn.close()
                    return
                conn.sendall(b"250 2.0.0 queued\r\n")
            elif cmd == b"QUIT":
                conn.sendall(b"221 bye\r\n")
                break
            else:
                conn.sendall(b"250 ok\r\n")
        conn.close()


@pytest.mark.parametrize("mode,expected", [("ok", "accepted"), ("drop", "unknown")])
def test_real_smtp_transport_outcomes(mode, expected, monkeypatch):
    srv = TinySMTP(mode)
    srv.start()
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(s, "smtp_port", srv.port)
    monkeypatch.setattr(s, "smtp_timeout_seconds", 5.0)
    phases = []
    r = dispatch.SMTPTransport().submit("Subject: t\r\n\r\nhello\r\n", "a@test.example", "b@test.example", phases.append)
    assert r.outcome == expected
    assert phases[-1] == "transmitting"
    assert b"hello" in srv.received
