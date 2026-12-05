"""Contact log: calls and shop visits move the pipeline truthfully; 'do not contact' is permanent and blocks email."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app import eligibility, retention
from app.db import utcnow
from app.models import Contact, ContactLog, Opportunity, Suppression, Task
from app.outreach import get_sender
from app.shared import email_key

from factories import prospect, ready_sender


def _opp(db, ws, **kw):
    comp, loc, c, opp, ev = prospect(db, ws, **kw)
    opp.sales_stage = "qualified"
    db.commit()
    return comp, loc, c, opp


def _log(client, opp, **body):
    return client.post(f"/api/v1/opportunities/{opp.id}/contact-logs", json=body)


def test_call_attempts_and_call_back(client, db, owner):
    _, _, _, opp = _opp(db, owner.workspace_id, name="Fade Barbers")
    r = _log(client, opp, channel="phone", outcome="no_answer")
    assert r.status_code == 201, r.text
    d = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert d["opportunity"]["sales_stage"] == "contacted"
    db.expire_all()
    assert db.get(Opportunity, opp.id).first_contact_at is not None

    r = _log(client, opp, channel="phone", outcome="call_back")
    assert r.status_code == 422 and r.json()["error"]["code"] == "follow_up_required"
    tomorrow = (utcnow().date() + timedelta(days=1)).isoformat()
    r = _log(client, opp, channel="phone", outcome="call_back", spoke_with="Sam (staff)",
             note="Owner is in on Saturday mornings", follow_up_on=tomorrow)
    assert r.status_code == 201
    d = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert d["opportunity"]["next_action_due"] == tomorrow and "Saturday" in d["opportunity"]["next_action"]
    assert [l["outcome"] for l in d["contact_logs"]] == ["call_back", "no_answer"]
    tasks = db.scalars(select(Task).where(Task.opportunity_id == opp.id, Task.kind == "follow_up")).all()
    assert len(tasks) == 1 and tasks[0].status == "todo" and tasks[0].due_on.isoformat() == tomorrow

    # A visit answers the open follow-up; the owner is interested.
    r = _log(client, opp, channel="visit", outcome="interested")
    assert r.status_code == 422 and r.json()["error"]["code"] == "note_required"
    r = _log(client, opp, channel="visit", outcome="interested", spoke_with="Karim (owner)",
             note="Wants a simple site with prices and a booking button")
    assert r.status_code == 201
    db.expire_all()
    assert db.get(Task, tasks[0].id).status == "done"
    o = db.get(Opportunity, opp.id)
    assert o.sales_stage == "replied" and o.next_action.startswith("Prepare a quote")


def test_refusal_and_validation(client, db, owner):
    _, _, _, opp = _opp(db, owner.workspace_id, name="Corner Shop")
    assert _log(client, opp, channel="fax", outcome="no_answer").json()["error"]["code"] == "invalid_channel"
    future = (utcnow() + timedelta(days=1)).isoformat()
    assert _log(client, opp, channel="phone", outcome="no_answer", happened_at=future).json()["error"]["code"] == "future_contact"
    past_day = (utcnow().date() - timedelta(days=1)).isoformat()
    assert _log(client, opp, channel="phone", outcome="left_message", follow_up_on=past_day).json()["error"]["code"] == "follow_up_past"
    assert _log(client, opp, channel="phone", outcome="not_interested").json()["error"]["code"] == "note_required"
    r = _log(client, opp, channel="phone", outcome="not_interested", note="Happy with their Instagram page")
    assert r.status_code == 201
    db.expire_all()
    o = db.get(Opportunity, opp.id)
    assert o.sales_stage == "lost" and "Instagram" in o.loss_reason and o.do_not_contact_at is None


def test_do_not_contact_is_permanent_and_blocks_email(client, db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    comp, loc, c, opp = _opp(db, ws, name="Sharp Cuts", email="owner@sharp-cuts.example")
    tomorrow = (utcnow().date() + timedelta(days=1)).isoformat()
    _log(client, opp, channel="phone", outcome="left_message", follow_up_on=tomorrow)
    r = _log(client, opp, channel="visit", outcome="do_not_contact", note="Owner asked us not to come back or call")
    assert r.status_code == 201, r.text
    db.expire_all()
    o = db.get(Opportunity, opp.id)
    assert o.do_not_contact_at is not None and o.sales_stage == "lost" and o.next_action is None
    assert db.scalars(select(Task.status).where(Task.opportunity_id == opp.id)).all() == ["not_applicable"]
    sender = get_sender(db, ws)
    sup = db.scalar(select(Suppression).where(Suppression.email_key == email_key("owner@sharp-cuts.example")))
    assert sup is not None and sup.scope == "all_marketing"

    # Further outbound contact is refused; a contact they start is still recorded.
    r = _log(client, opp, channel="phone", outcome="no_answer")
    assert r.status_code == 409 and r.json()["error"]["code"] == "do_not_contact"
    assert _log(client, opp, channel="phone", direction="inbound", outcome="other",
                note="They called to ask for our card").status_code == 201

    # A new address found later for the same shop is blocked too, not just the suppressed one.
    c2 = Contact(workspace_id=ws, company_id=comp.id, location_id=loc.id, email="shop@sharp-cuts.example",
                 email_key=email_key("shop@sharp-cuts.example"), jurisdiction="FR", timezone="Europe/Paris",
                 source_policy_id=c.source_policy_id, verified_at=utcnow(), is_fixture=True)
    db.add(c2)
    db.flush()
    d = eligibility.evaluate(db, c2, sender)
    assert d.decision == "blocked" and "DO_NOT_CONTACT" in d.reason_codes
    detail = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert detail["opportunity"]["do_not_contact_at"]


def test_contact_belongs_to_business_and_erasure_clears_notes(client, db, owner):
    ws = owner.workspace_id
    _, _, _, other = _opp(db, ws, name="Other Shop", email="a@other-shop.example")
    _, _, c, opp = _opp(db, ws, name="Blade Room", email="b@blade-room.example")
    other_contact = db.get(Opportunity, other.id).primary_contact_id
    r = _log(client, opp, channel="phone", outcome="no_answer", contact_id=str(other_contact))
    assert r.status_code == 422 and r.json()["error"]["code"] == "contact_mismatch"
    assert _log(client, opp, channel="phone", outcome="other", contact_id=str(c.id), spoke_with="Lee",
                note="Personal mobile given").status_code == 201
    db.expire_all()
    retention.erase_prospect(db, ws, owner.id, db.get(Opportunity, opp.id), "removal request", suppress=False)
    db.commit()
    log = db.scalar(select(ContactLog).where(ContactLog.opportunity_id == opp.id))
    assert log.note is None and log.spoke_with is None and log.outcome == "other"
