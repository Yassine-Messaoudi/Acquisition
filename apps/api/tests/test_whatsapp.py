"""WhatsApp: templates, the example-site link and the recorded message. The app never sends anything."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app import retention, whatsapp
from app.db import utcnow
from app.models import Location, MessageTemplate, Opportunity

from factories import prospect, ready_sender


def _opp(db, ws, **kw):
    comp, loc, c, opp, ev = prospect(db, ws, **kw)
    loc.locality = "Lyon"
    loc.phone = "04 00 00 00 01"
    loc.mobile = "06 12 34 56 78"
    db.commit()
    return loc, opp


def test_mobile_numbers_are_read_per_country():
    assert whatsapp.mobile_digits("04 00 00 00 01; 06 12 34 56 78", "FR") == "33612345678"
    assert whatsapp.mobile_digits("+41 44 123 45 67", "CH") is None
    assert whatsapp.mobile_digits("+41 79 123 45 67", "CH") == "41791234567"
    assert whatsapp.mobile_digits(None, "FR") is None


def test_info_gives_number_language_and_name(client, db, owner):
    ready_sender(db, owner.workspace_id)
    db.commit()
    loc, opp = _opp(db, owner.workspace_id)
    d = client.get(f"/api/v1/opportunities/{opp.id}/whatsapp").json()
    assert d == {"my_name": "Test Studio", "language": "fr", "whatsapp": "33612345678", "example_link": None, "do_not_contact": False}


def test_example_link_is_validated_and_kept(client, db, owner):
    loc, opp = _opp(db, owner.workspace_id)
    url = f"/api/v1/opportunities/{opp.id}/example-link"
    assert client.put(url, json={"example_link": "javascript:alert(1)"}).json()["error"]["code"] == "invalid_link"
    assert client.put(url, json={"example_link": "my site"}).status_code == 422
    r = client.put(url, json={"example_link": " https://example.test/garage "})
    assert r.status_code == 200 and r.json()["example_link"] == "https://example.test/garage"
    assert client.put(url, json={"example_link": ""}).json()["example_link"] is None


def test_message_is_recorded_with_a_follow_up(client, db, owner):
    loc, opp = _opp(db, owner.workspace_id)
    day = (utcnow().date() + timedelta(days=3)).isoformat()
    r = client.post(f"/api/v1/opportunities/{opp.id}/contact-logs", json={
        "channel": "whatsapp", "direction": "outbound", "outcome": "left_message", "follow_up_on": day,
        "note": "WhatsApp (First message) to +33612345678: Bonjour"})
    assert r.status_code == 201, r.text
    d = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert d["opportunity"]["sales_stage"] == "contacted"
    assert d["location"]["mobile"] == "06 12 34 56 78"
    assert any(l["channel"] == "whatsapp" and l["follow_up_on"] == day for l in d["contact_logs"])


def test_objection_and_erasure(client, db, owner):
    loc, opp = _opp(db, owner.workspace_id)
    client.put(f"/api/v1/opportunities/{opp.id}/example-link", json={"example_link": "https://example.test/x"})
    r = client.post(f"/api/v1/opportunities/{opp.id}/contact-logs",
                    json={"channel": "whatsapp", "direction": "inbound", "outcome": "do_not_contact", "note": "Please stop"})
    assert r.status_code == 201, r.text
    assert client.get(f"/api/v1/opportunities/{opp.id}/whatsapp").json()["do_not_contact"] is True
    r = client.post(f"/api/v1/opportunities/{opp.id}/contact-logs",
                    json={"channel": "whatsapp", "direction": "outbound", "outcome": "left_message"})
    assert r.status_code >= 400

    db.expire_all()
    retention.erase_prospect(db, owner.workspace_id, owner.id, db.get(Opportunity, opp.id), "removal request", suppress=False)
    db.commit()
    db.expire_all()
    o = db.get(Opportunity, opp.id)
    assert o.example_link is None
    assert db.get(Location, loc.id).mobile is None


def test_templates_are_seeded_once_and_validated(client, db, owner):
    rows = client.get("/api/v1/message-templates").json()
    assert len(rows) == 6
    assert {(t["language"], t["step"]) for t in rows} == {(l, s) for l in ("en", "fr", "de") for s in ("first", "follow_up")}
    assert all("{example_link}" in t["body"] for t in rows)

    bad = client.post("/api/v1/message-templates", json={"name": "X", "language": "en", "step": "first", "body": "Hi {price}"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_placeholder"
    r = client.post("/api/v1/message-templates", json={"name": "Short", "language": "en", "step": "first",
                                                      "body": "Hi {business}, see {example_link}"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    r = client.put(f"/api/v1/message-templates/{tid}", json={"name": "Shorter", "language": "en", "step": "follow_up",
                                                             "body": "Hello {business}"})
    assert r.json()["name"] == "Shorter" and r.json()["step"] == "follow_up"

    # Removing every template does not bring the defaults back.
    for t in client.get("/api/v1/message-templates").json():
        assert client.delete(f"/api/v1/message-templates/{t['id']}").status_code == 204
    assert client.get("/api/v1/message-templates").json() == []
    assert db.scalar(select(MessageTemplate).where(MessageTemplate.workspace_id == owner.workspace_id)) is not None
