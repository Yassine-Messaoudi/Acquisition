"""Small builders for fictional test records (reserved .example domains only)."""
from __future__ import annotations

from app.db import utcnow
from app.models import Company, Contact, ContactPermission, Draft, Evidence, Location, Opportunity, SourcePolicy
from app.outreach import get_sender
from app.shared import email_key


def source(db, ws, **kw):
    s = SourcePolicy(workspace_id=ws, name=kw.pop("name", "Test source"), source_type="csv_file",
                     status=kw.pop("status", "approved"), perm_retention="yes", perm_enrichment=kw.pop("perm_enrichment", "yes"), perm_export="yes",
                     perm_prospecting=kw.pop("perm_prospecting", "yes"), explanation="test", is_fixture=True, **kw)
    db.add(s)
    db.flush()
    return s


def prospect(db, ws, country="FR", email="owner@garage-test.example", tz="Europe/Paris", src=None, name="Garage Test"):
    src = src or source(db, ws)
    comp = Company(workspace_id=ws, legal_name=f"{name} SARL", country=country, source_policy_id=src.id, is_fixture=True)
    db.add(comp)
    db.flush()
    loc = Location(workspace_id=ws, company_id=comp.id, trading_name=name, country=country, timezone=tz, is_fixture=True)
    db.add(loc)
    db.flush()
    c = Contact(workspace_id=ws, company_id=comp.id, location_id=loc.id, email=email, email_key=email_key(email),
                role="Gérant", jurisdiction=country, timezone=tz, source_policy_id=src.id, verified_at=utcnow(), is_fixture=True)
    db.add(c)
    db.flush()
    opp = Opportunity(workspace_id=ws, company_id=comp.id, location_id=loc.id, primary_contact_id=c.id, is_fixture=True)
    db.add(opp)
    db.flush()
    ev = Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type="no_independent_website",
                  value="Only a directory listing found", kind="operator_observation", source_policy_id=src.id,
                  observed_at=utcnow(), reuse_status="approved", verification_state="verified", is_fixture=True)
    db.add(ev)
    db.flush()
    return comp, loc, c, opp, ev


def permit(db, ws, contact, basis="relevant_b2b_rule", evidence=None, **kw):
    sender = get_sender(db, ws)
    p = ContactPermission(workspace_id=ws, contact_id=contact.id, sender_business_id=sender.id, purpose="commercial_prospecting",
                          jurisdictions=[contact.jurisdiction], basis=basis, basis_evidence=evidence,
                          professional_role=kw.get("role", "Gérant"),
                          relevance_explanation=kw.get("relevance", "Website offer relevant to the manager."),
                          source_notice_version=kw.get("notice", "notice-v1"), granted_at=utcnow())
    db.add(p)
    db.flush()
    return p


def ready_sender(db, ws, postal=True):
    s = get_sender(db, ws)
    s.legal_name = "Test Studio (fictional)"
    s.trading_name = "Test Studio"
    s.from_name = "Test Studio"
    s.from_email = "hello@test-studio.example"
    s.postal_address = "1 Example Street, Example City" if postal else None
    db.flush()
    return s


def draft(db, ws, opp, contact, ev, template="no_independent_website", thread_id=None, step="initial", delay=None, **fields):
    d = Draft(workspace_id=ws, opportunity_id=opp.id, contact_id=contact.id, template_key=template, language="fr", step=step,
              thread_id=thread_id, follow_up_delay_days=delay,
              fields=fields or {"observation": "Je n'ai trouvé qu'une fiche d'annuaire.", "observation_evidence_id": str(ev.id),
                                "offer_scope": "un site de trois pages", "next_step": "Un appel de 15 minutes ?"})
    db.add(d)
    db.flush()
    return d
