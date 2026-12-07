import uuid

import pytest
from sqlalchemy import select

from app import bootstrap, imports, url_guard
from app.models import Company, Location, Suppression, UnsubscribeToken
from app.shared import DomainError, sha256_hex
from app.templates import RenderError, render

from factories import prospect, source


# --------------------------------------------------------------------------- SSRF guard
def fake_resolver(table):
    return lambda host: table[host]


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest/meta-data/", "http://127.0.0.1/", "http://10.0.0.5/", "http://[::1]/",
    "http://[::ffff:10.0.0.1]/", "ftp://example.com/", "http://user:pw@example.com/", "http://example.com:8080/",
    "http://metadata.google.internal/", "http://localhost/",
])
def test_url_guard_rejects_internal_and_unsafe(url):
    with pytest.raises(DomainError):
        url_guard.check_url(url, fake_resolver({}))


def test_url_guard_checks_every_resolved_address_and_redirect_hop():
    r = fake_resolver({"good.example": ["93.184.216.34"], "rebind.example": ["93.184.216.34", "192.168.1.1"],
                       "evil.example": ["10.1.2.3"]})
    assert url_guard.check_url("https://good.example/", r)
    with pytest.raises(DomainError):
        url_guard.check_url("https://rebind.example/", r)
    with pytest.raises(DomainError):
        url_guard.check_redirect_chain("https://good.example/", ["http://evil.example/x"], r)
    with pytest.raises(DomainError):
        url_guard.check_redirect_chain("https://good.example/", ["http://169.254.169.254/"], r)


# --------------------------------------------------------------------------- templates
def test_template_escapes_html_and_rejects_header_injection():
    ctx = {"observation": "<script>alert(1)</script>", "observation_evidence_id": "x", "offer_scope": "a site",
           "next_step": "Call?", "business_name": "Garage <b>", "sender_name": "S", "from_name": "S", "contact_source": "test",
           "unsubscribe_url": "http://x/u/t"}
    r = render("no_independent_website", "en", ctx, commercial=True)
    assert "<script>" not in r.html and "&lt;script&gt;" in r.html
    with pytest.raises(DomainError):
        render("no_independent_website", "en", {**ctx, "business_name": "Garage\r\nBcc: x@y"}, commercial=True)


def test_template_never_invents_missing_facts():
    with pytest.raises(RenderError) as e:
        render("no_independent_website", "fr", {"business_name": "G", "sender_name": "S", "from_name": "S",
                                                "contact_source": "x"}, commercial=True)
    assert "observation" in e.value.missing


# --------------------------------------------------------------------------- auth, CSRF, workspace isolation
def test_auth_and_csrf_required(client):
    from fastapi.testclient import TestClient

    from app.main import create_app

    anon = TestClient(create_app())
    assert anon.get("/api/v1/overview").status_code == 401
    r = client.post("/api/v1/setup/mail-pause", json={"paused": True}, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_workspace_isolation(db, client, owner):
    from app.models import Opportunity

    # A second workspace created directly in the database (the product itself has one owner).
    from app.models import User, Workspace

    ws2 = Workspace(name="other")
    db.add(ws2)
    db.flush()
    db.add(User(workspace_id=ws2.id, email="x@other.local", password_hash="x", display_name="x"))
    comp, loc, c, opp, ev = prospect(db, ws2.id)
    db.commit()
    assert client.get(f"/api/v1/opportunities/{opp.id}").status_code == 404
    assert client.patch(f"/api/v1/opportunities/{opp.id}", json={"version": 1, "next_action": "x"}).status_code == 404
    assert db.get(Opportunity, opp.id).next_action is None
    listing = client.get("/api/v1/opportunities").json()
    assert all(i["id"] != str(opp.id) for i in listing["items"])


def test_stale_version_conflict(client, db, owner):
    comp, loc, c, opp, ev = prospect(db, owner.workspace_id)
    db.commit()
    assert client.patch(f"/api/v1/opportunities/{opp.id}", json={"version": 1, "next_action": "a"}).status_code == 200
    r = client.patch(f"/api/v1/opportunities/{opp.id}", json={"version": 1, "next_action": "b"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "version_conflict"


def test_login_rate_limit(client, owner):
    from fastapi.testclient import TestClient

    from app.main import create_app

    c = TestClient(create_app())
    for _ in range(5):
        assert c.post("/api/v1/auth/login", json={"email": owner.email, "password": "nope-nope-nope"}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": owner.email, "password": "nope-nope-nope"}).status_code == 429


# --------------------------------------------------------------------------- unsubscribe endpoint
def test_unsubscribe_get_is_safe_post_suppresses_idempotently(db, client, owner):
    from app.outreach import get_sender

    ws = owner.workspace_id
    comp, loc, c, opp, ev = prospect(db, ws)
    sender = get_sender(db, ws)
    token = "tok-" + uuid.uuid4().hex
    db.add(UnsubscribeToken(workspace_id=ws, sender_business_id=sender.id, contact_id=c.id, email_key=c.email_key,
                            token_hash=sha256_hex(token)))
    db.commit()
    anon = client.__class__(client.app)
    r = anon.get(f"/u/{token}")
    assert r.status_code == 200 and c.email not in r.text
    assert db.scalar(select(Suppression)) is None
    for _ in range(2):
        r = anon.post(f"/u/{token}", data={"List-Unsubscribe": "One-Click"})
        assert r.status_code == 200 and c.email not in r.text
    assert len(db.scalars(select(Suppression)).all()) == 1
    bogus = anon.post("/u/not-a-real-token", data={"List-Unsubscribe": "One-Click"})
    assert bogus.status_code == 200 and bogus.text == r.text  # no token-validity oracle


# --------------------------------------------------------------------------- imports
CSV = (
    "raison_sociale;enseigne;siren;siret;code_postal;ville;email;pays\n"
    "Garage A SARL;Garage A;900000101;90000010100011;26000;Valence;contact@garage-a.example;FR\n"
    "Garage A SARL;Garage A Bis;900000101;90000010100029;26000;Valence;;FR\n"
    "Sans Identifiant;Garage Sans Id;;;26100;Romans;bad-email;FR\n"
    "=HYPERLINK(\"x\");Formule;;;26200;Montélimar;;FR\n"
    ";;;;;;;FR\n"
).encode("cp1252")


def test_import_preview_commit_reimport_and_duplicates(db, owner):
    ws = owner.workspace_id
    src = source(db, ws)
    b = imports.preview(db, ws, owner.id, filename="t.csv", data=CSV, source_policy_id=src.id, mapping=None, default_country=None)
    assert b.encoding == "cp1252"
    assert b.counts == {"new": 4, "updated": 0, "skipped": 0, "conflicting": 0, "rejected": 1}
    assert db.scalar(select(Company)) is None  # preview is a dry run
    imports.commit(db, ws, owner.id, b.id)
    assert len(db.scalars(select(Company)).all()) == 3  # two establishments share one legal entity
    assert len(db.scalars(select(Location)).all()) == 4
    formula = db.scalar(select(Company).where(Company.legal_name.like("=%")))
    assert formula is not None  # kept as inert text, flagged in row messages
    b2 = imports.preview(db, ws, owner.id, filename="t.csv", data=CSV, source_policy_id=src.id, mapping=None, default_country=None)
    imports.commit(db, ws, owner.id, b2.id)
    assert b2.counts["new"] == 0 and b2.counts["skipped"] == 2 and b2.counts["conflicting"] == 2
    assert len(db.scalars(select(Location)).all()) == 4
    with pytest.raises(DomainError):
        imports.commit(db, ws, owner.id, b2.id)


def test_prohibited_source_cannot_import(db, owner):
    src = source(db, owner.workspace_id, status="prohibited")
    with pytest.raises(DomainError):
        imports.preview(db, owner.workspace_id, owner.id, filename="t.csv", data=CSV, source_policy_id=src.id, mapping=None,
                        default_country=None)


def test_email_key_keeps_dots_and_plus_tags():
    from app.shared import email_key

    assert email_key(" First.Last+tag@Example.COM ") == "first.last+tag@example.com"
    assert email_key("not an email") is None


def test_unknown_stays_unknown_in_api(client, db, owner):
    comp, loc, c, opp, ev = prospect(db, owner.workspace_id)
    db.commit()
    body = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert body["opportunity"]["declared_budget_amount"] is None
    assert body["turnover"] == [] and body["company"]["financial_research_status"] == "not_searched"


def test_seed_demo_runs_and_refuses_twice(db, owner):
    out = bootstrap.seed_demo(db)
    assert len(out) == 11
    with pytest.raises(DomainError):
        bootstrap.seed_demo(db)


def test_set_owner_password_changes_login_and_signs_out_sessions(client, owner, db):
    from conftest import PASSWORD
    from fastapi.testclient import TestClient

    from app import auth
    from app.main import create_app

    assert client.get("/api/v1/auth/me").status_code == 200
    with pytest.raises(DomainError):
        auth.set_owner_password(db, owner.email, "too-short")           # the length rule still applies
    with pytest.raises(DomainError):
        auth.set_owner_password(db, "nobody@test.local", "a-new-long-password-1")
    assert auth.set_owner_password(db, owner.email.upper(), "a-new-long-password-1") >= 1
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401             # the open session was signed out
    c = TestClient(create_app())
    assert c.post("/api/v1/auth/login", json={"email": owner.email, "password": PASSWORD}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": owner.email, "password": "a-new-long-password-1"}).status_code == 200
