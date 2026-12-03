"""Workspace defaults and the development-only fictional demonstration data (Section 9)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import commerce, inbox, outreach
from .auth import Principal, create_owner
from .config import get_settings
from .db import utcnow
from .eligibility import RULE_PACK_SEED
from .models import (
    Company,
    Contact,
    ContactPermission,
    Draft,
    Evidence,
    Invoice,
    Location,
    MarketRulePack,
    Opportunity,
    PaymentReadiness,
    SenderBusiness,
    SourcePolicy,
    TurnoverObservation,
    User,
)
from .shared import DomainError, email_key

STARTER_PRICE_BOOK = {
    "currency": "EUR",
    "name": "Starter price book (editable examples)",
    "internal_hourly_cost": "20",
    "contingency_fraction": "0.10",
    "target_margin_fraction": "0.25",
    "payment_fee_fraction": "0",
    "price_step": "25",
    "default_acquisition_hours": "6",
    "deposit_fraction": "0.5",
    "tax_treatment": "Not yet configured: confirm VAT/tax treatment with a competent local adviser before invoicing.",
    "note": "Editable examples from the specification, not market averages or guaranteed viable prices.",
    "items": [
        {"item_key": "pilot_site", "label": "Pilot site (3 pages, one language)", "kind": "package", "list_price": "750",
         "est_hours": "24", "fixed_cost": "50"},
        {"item_key": "standard_site", "label": "Standard small site (up to 5 pages)", "kind": "package", "list_price": "1100",
         "est_hours": "34", "fixed_cost": "50"},
        {"item_key": "extra_page", "label": "Additional page", "kind": "addon", "list_price": "150", "est_hours": "4",
         "fixed_cost": "0"},
        {"item_key": "second_language", "label": "Second language (client-supplied translation)", "kind": "addon",
         "list_price": "250", "est_hours": "8", "fixed_cost": "0"},
        {"item_key": "care_month", "label": "Care plan, one month (limited, see terms)", "kind": "care", "list_price": "49",
         "est_hours": "1.5", "fixed_cost": "0"},
    ],
}


def init_workspace(db: Session, user: User) -> None:
    ws = user.workspace_id
    settings = get_settings()
    sender = SenderBusiness(workspace_id=ws, global_pause=settings.is_production)
    db.add(sender)
    db.flush()
    db.add(PaymentReadiness(workspace_id=ws, sender_business_id=sender.id, status="unverified"))
    today = utcnow().date()
    for p in RULE_PACK_SEED:
        db.add(MarketRulePack(workspace_id=ws, channel="email", status="active", reviewed_by="Specification defaults (operator to review)",
                              reviewed_at=date(2026, 12, 3), review_due=today + timedelta(days=180), **p))
    commerce.publish_price_book_version(db, ws, user.id, STARTER_PRICE_BOOK)


def create_owner_with_workspace(db: Session, email: str, password: str, name: str) -> User:
    user = create_owner(db, email, password, name, "Private workspace")
    init_workspace(db, user)
    db.commit()
    return user


def ensure_dev_owner(db: Session) -> None:
    s = get_settings()
    if s.is_production or not s.owner_email or not s.owner_password:
        return
    if db.scalar(select(User.id).limit(1)) is None:
        create_owner_with_workspace(db, s.owner_email, s.owner_password, "Owner")


# --------------------------------------------------------------------------- fictional demo data
def _principal(user: User) -> Principal:
    import uuid

    return Principal(user_id=user.id, workspace_id=user.workspace_id, email=user.email, display_name=user.display_name,
                     session_id=uuid.uuid4(), csrf_token="seed")


def _biz(db, ws, src, *, legal, trading, country, locality, tz, registry_id=None, activity="Réparation automobile",
         postal=None, website=None, website_status="no_link_in_source"):
    comp = Company(workspace_id=ws, legal_name=legal, country=country, registry_id=registry_id,
                   registry_name={"FR": "SIREN", "CH": "UID", "US": "EIN", "DE": "HRB"}[country] if registry_id else None,
                   source_policy_id=src.id, is_fixture=True)
    db.add(comp)
    db.flush()
    loc = Location(workspace_id=ws, company_id=comp.id, trading_name=trading, country=country, locality=locality,
                   postal_code=postal, timezone=tz, activity=activity, website_url=website, website_status=website_status,
                   website_checked_at=utcnow() if website_status != "not_searched" else None, is_fixture=True)
    db.add(loc)
    db.flush()
    opp = Opportunity(workspace_id=ws, company_id=comp.id, location_id=loc.id, is_fixture=True,
                      research_state="researching", next_action="Research the business and record observations.")
    db.add(opp)
    db.flush()
    return comp, loc, opp


def _contact(db, ws, comp, loc, src, email, *, name=None, role="Gérant", tz="Europe/Paris", lang="fr", verified=True):
    c = Contact(workspace_id=ws, company_id=comp.id, location_id=loc.id, name=name, role=role, email=email,
                email_key=email_key(email), jurisdiction=comp.country, timezone=tz, language=lang, source_policy_id=src.id,
                source_note="Fictional demo dataset", verified_at=utcnow() if verified else None, is_fixture=True)
    db.add(c)
    db.flush()
    return c


def _ev(db, ws, subject, claim, value, src, *, kind="operator_observation", verified=True, conflict=None, excerpt=None):
    e = Evidence(workspace_id=ws, subject_type="location", subject_id=subject.id, claim_type=claim, value=value, kind=kind,
                 source_policy_id=src.id if src else None, observed_at=utcnow(), reuse_status="approved" if src and src.status == "approved" else "restricted" if src and src.status == "restricted" else "unknown",
                 verification_state="verified" if verified else "unverified", conflict_group=conflict, excerpt=excerpt,
                 is_fixture=True)
    db.add(e)
    db.flush()
    return e


def _b2b(db, ws, sender, contact, *, basis="relevant_b2b_rule", evidence=None):
    db.add(ContactPermission(
        workspace_id=ws, contact_id=contact.id, sender_business_id=sender.id, purpose="commercial_prospecting",
        jurisdictions=[contact.jurisdiction], basis=basis, basis_evidence=evidence,
        professional_role=contact.role, relevance_explanation="A website offer is relevant to the manager of a repair business.",
        source_notice_version="notice-v1", granted_at=utcnow(), is_fixture=True))
    db.flush()


def seed_demo(db: Session) -> dict[str, str]:
    s = get_settings()
    if s.is_production:
        raise DomainError("not_available", "Demo data cannot be seeded in production.", 409)
    user = db.scalar(select(User).limit(1))
    if user is None:
        raise DomainError("no_owner", "Create the owner first.", 409)
    ws = user.workspace_id
    if db.scalar(select(SourcePolicy.id).where(SourcePolicy.workspace_id == ws, SourcePolicy.is_fixture.is_(True))):
        raise DomainError("already_seeded", "Demo data already exists in this workspace.", 409)
    pr_ = _principal(user)
    sender = outreach.get_sender(db, ws)
    sender.legal_name = "Atelier Démo Web (entreprise fictive)"
    sender.trading_name = "Atelier Démo"
    sender.country = "TN"
    sender.from_name = "Atelier Démo"
    sender.from_email = "bonjour@atelier-demo.example"
    sender.reply_to = "bonjour@atelier-demo.example"
    sender.privacy_url = "https://atelier-demo.example/confidentialite"
    sender.postal_address = None  # deliberately missing: demonstrates the US requirement (case 6)
    sender.is_fixture = True
    sender.version += 1
    readiness = db.scalar(select(PaymentReadiness).where(PaymentReadiness.workspace_id == ws))
    readiness.status = "verified"
    readiness.accepted_activity = "FICTIONAL DEMO: web design services to non-resident businesses"
    readiness.invoice_identity = "FICTIONAL DEMO identity — not a real business"
    readiness.receiving_method = "FICTIONAL DEMO account — replace before any real use"
    readiness.payment_instructions = "DEMO ONLY — no real account. Do not pay."
    readiness.withdrawal_path = "FICTIONAL DEMO"
    readiness.confirmed_at = utcnow()
    readiness.version += 1

    demo = SourcePolicy(workspace_id=ws, name="Fictional demo dataset", publisher="This application", source_type="csv_file",
                        status="approved", perm_retention="yes", perm_enrichment="yes", perm_export="yes", perm_prospecting="yes",
                        explanation="Invented records with reserved .example domains; no real person or business.",
                        reviewer="Seed script", reviewed_at=utcnow().date(), review_due=utcnow().date() + timedelta(days=365),
                        is_fixture=True)
    restricted = SourcePolicy(workspace_id=ws, name="Regional directory extract (fictional, restricted)", publisher="Fictional publisher",
                              source_type="csv_file", status="restricted", perm_retention="yes", perm_enrichment="no",
                              perm_export="no", perm_prospecting="no",
                              explanation="Terms allow consultation and storage of identity fields only; no prospecting or export.",
                              reviewer="Seed script", reviewed_at=utcnow().date(), is_fixture=True)
    db.add_all([demo, restricted])
    db.flush()
    out: dict[str, str] = {}

    # 2. Many reviews and salary clues: revenue and budget stay unknown
    comp, loc, opp = _biz(db, ws, demo, legal="Carrosserie des Tilleuls SARL", trading="Carrosserie des Tilleuls", country="FR",
                          locality="Valence", tz="Europe/Paris", registry_id="900000002")
    _ev(db, ws, loc, "public_review_count", "240 reviews, average 4.8", demo, kind="fact")
    _ev(db, ws, loc, "job_advert", "Advert for a body-shop technician, salary range shown", demo, kind="fact")
    _ev(db, ws, loc, "staff_photos", "3 people visible on photos", demo)
    opp.observed_problem = "Many reviews and a job advert; none of this reveals turnover, budget or intent."
    out["case_2_reviews_and_salary_clues"] = str(opp.id)

    # 3. Legal-entity turnover with two locations
    comp, loc, opp = _biz(db, ws, demo, legal="Groupe Auto Rhône SAS", trading="Auto Rhône — Lyon 7e", country="FR",
                          locality="Lyon", tz="Europe/Paris", registry_id="900000003")
    loc2 = Location(workspace_id=ws, company_id=comp.id, trading_name="Auto Rhône — Villeurbanne", country="FR",
                    locality="Villeurbanne", timezone="Europe/Paris", activity="Réparation automobile", is_fixture=True)
    db.add(loc2)
    db.flush()
    db.add(Opportunity(workspace_id=ws, company_id=comp.id, location_id=loc2.id, is_fixture=True,
                       next_action="Research the business and record observations."))
    ev = Evidence(workspace_id=ws, subject_type="company", subject_id=comp.id, claim_type="reported_turnover", value="2400000",
                  unit="EUR", kind="fact", source_policy_id=demo.id, source_location="Fictional filing, income statement line 'Chiffre d'affaires net'",
                  observed_at=utcnow(), effective_period="2024-01-01/2024-12-31", reuse_status="approved",
                  verification_state="verified", is_fixture=True)
    db.add(ev)
    db.flush()
    db.add(TurnoverObservation(workspace_id=ws, company_id=comp.id, perimeter="legal_entity", period_start=date(2024, 1, 1),
                               period_end=date(2024, 12, 31), currency="EUR", tax_basis="excluding_vat", value_kind="exact",
                               amount=Decimal("2400000"), evidence_id=ev.id, status="known", assessment="reported_not_audited"))
    comp.financial_research_status = "found"
    out["case_3_entity_turnover_two_locations"] = str(opp.id)

    # 4. Germany without permission: drafting works, sending blocked
    comp, loc, opp = _biz(db, ws, demo, legal="Autohaus Beispiel GmbH", trading="Autohaus Beispiel", country="DE",
                          locality="Freiburg", tz="Europe/Berlin", registry_id="HRB000004", activity="Kfz-Werkstatt")
    c = _contact(db, ws, comp, loc, demo, "info@autohaus-beispiel.example", role="Geschäftsführer", tz="Europe/Berlin", lang="en")
    opp.primary_contact_id = c.id
    e = _ev(db, ws, loc, "no_independent_website", "Only a directory listing found on 2026-12-01; no own website.", demo)
    db.add(Draft(workspace_id=ws, opportunity_id=opp.id, contact_id=c.id, template_key="no_independent_website", language="en",
                 fields={"observation": "I could only find a directory listing for Autohaus Beispiel, not a website of your own.",
                         "observation_evidence_id": str(e.id), "offer_scope": "a three-page site with your services and a clear contact button",
                         "next_step": "Would a short call next week be useful?"}, is_fixture=True))
    out["case_4_germany_blocked"] = str(opp.id)

    # 5. Switzerland with a documented introduction
    comp, loc, opp = _biz(db, ws, demo, legal="Garage Exemple Sàrl", trading="Garage Exemple", country="CH", locality="Lausanne",
                          tz="Europe/Zurich", registry_id="CHE000000005")
    c = _contact(db, ws, comp, loc, demo, "contact@garage-exemple.example", tz="Europe/Zurich")
    opp.primary_contact_id = c.id
    _b2b(db, ws, sender, c, basis="documented_introduction",
         evidence="Introduced in writing by a mutual professional contact on 2026-11-28 (fictional); owner agreed to receive one email.")
    e = _ev(db, ws, loc, "no_independent_website", "No own website found; owner confirmed during the introduction.", demo)
    db.add(Draft(workspace_id=ws, opportunity_id=opp.id, contact_id=c.id, template_key="no_independent_website", language="fr",
                 fields={"observation": "Suite à notre mise en relation, vous m'avez indiqué ne pas avoir de site propre.",
                         "observation_evidence_id": str(e.id), "offer_scope": "un site de trois pages présentant vos services avec un bouton de contact",
                         "next_step": "Puis-je vous envoyer une proposition chiffrée ?"}, is_fixture=True))
    out["case_5_switzerland_introduction"] = str(opp.id)

    # 6. US recipient, sender postal address missing
    comp, loc, opp = _biz(db, ws, demo, legal="Example Auto Repair LLC", trading="Example Auto Repair", country="US",
                          locality="Burlington, VT", tz="America/New_York", registry_id="00-0000006", activity="Auto repair")
    c = _contact(db, ws, comp, loc, demo, "owner@example-auto.example", role="Owner", tz="America/New_York", lang="en")
    opp.primary_contact_id = c.id
    _b2b(db, ws, sender, c)
    e = _ev(db, ws, loc, "inquiry_path_broken", "Contact page link returns an error page (checked manually 2026-12-01).", demo)
    db.add(Draft(workspace_id=ws, opportunity_id=opp.id, contact_id=c.id, template_key="difficult_inquiry", language="en",
                 fields={"observation": "The contact link on your website currently opens an error page.",
                         "observation_evidence_id": str(e.id), "offer_scope": "a fixed contact page and a clear call button",
                         "next_step": "Would it help if I sent a short fix proposal?"}, is_fixture=True))
    out["case_6_us_missing_postal"] = str(opp.id)

    def eligible_fr(legal, trading, locality, email, rid):
        comp, loc, opp = _biz(db, ws, demo, legal=legal, trading=trading, country="FR", locality=locality, tz="Europe/Paris",
                              registry_id=rid)
        c = _contact(db, ws, comp, loc, demo, email)
        opp.primary_contact_id = c.id
        _b2b(db, ws, sender, c)
        e = _ev(db, ws, loc, "no_independent_website", "Search on 2026-12-01 found only a directory listing.", demo)
        return comp, loc, opp, c, e

    def draft(opp, c, e, template="no_independent_website", step_fields=None, thread=None, delay=None):
        d = Draft(workspace_id=ws, opportunity_id=opp.id, contact_id=c.id, template_key=template, language="fr", thread_id=thread,
                  step="follow_up" if template == "follow_up" else "initial", follow_up_delay_days=delay, is_fixture=True,
                  fields=step_fields or {"observation": "Je n'ai trouvé qu'une fiche d'annuaire pour votre garage, sans site propre.",
                                         "observation_evidence_id": str(e.id),
                                         "offer_scope": "un site de trois pages avec vos prestations et un bouton d'appel",
                                         "next_step": "Un échange de 15 minutes la semaine prochaine vous conviendrait-il ?"})
        db.add(d)
        db.flush()
        return d

    # 7. Opt-out after a follow-up was queued
    comp, loc, opp, c, e = eligible_fr("Garage du Moulin SARL", "Garage du Moulin", "Romans-sur-Isère", "contact@garage-du-moulin.example", "900000007")
    d1 = draft(opp, c, e)
    i1 = outreach.send_draft(db, pr_, d1.id, not_before=utcnow() + timedelta(days=2))
    d2 = draft(opp, c, e, "follow_up", {"next_step": "Souhaitez-vous que je vous envoie un exemple ?"}, thread=i1.thread_id, delay=5)
    outreach.send_draft(db, pr_, d2.id)
    inbox.ingest(db, ws, mailbox="dev-fixture", uid_validity=1, uid=inbox.next_dev_uid(db, "dev-fixture"),
                 from_email=c.email, subject="Re: votre message", body="STOP merci", in_reply_to=i1.message_id_header,
                 is_fixture=True)
    out["case_7_opt_out_cancels_queue"] = str(opp.id)

    # 8. Reply while a follow-up waits
    comp, loc, opp, c, e = eligible_fr("Garage Saint-Éloi EURL", "Garage Saint-Éloi", "Montélimar", "atelier@garage-saint-eloi.example", "900000008")
    d1 = draft(opp, c, e)
    i1 = outreach.send_draft(db, pr_, d1.id, not_before=utcnow() + timedelta(days=2))
    d2 = draft(opp, c, e, "follow_up", {"next_step": "Je reste disponible si le sujet vous intéresse."}, thread=i1.thread_id, delay=5)
    outreach.send_draft(db, pr_, d2.id)
    inbox.ingest(db, ws, mailbox="dev-fixture", uid_validity=1, uid=inbox.next_dev_uid(db, "dev-fixture"),
                 from_email=c.email, subject="Re: votre message",
                 body="Bonjour, pourquoi pas. Quel serait le prix pour 3 pages ?", in_reply_to=i1.message_id_header, is_fixture=True)
    out["case_8_reply_pauses_follow_up"] = str(opp.id)

    # 9. Accepted proposal with a partial deposit
    comp, loc, opp, c, e = eligible_fr("Garage des Lilas SAS", "Garage des Lilas", "Die", "direction@garage-des-lilas.example", "900000009")
    opp.purchase_intent = "owner_confirmed"
    opp.purchase_intent_note = "Owner asked for a proposal by phone on 2026-11-30 (fictional)."
    q = commerce.create_quote(db, ws, user.id, opp, {"items": [{"item_key": "pilot_site", "quantity": "1"}]})
    p = commerce.create_proposal(db, ws, user.id, opp, q.id, {"language": "fr"})
    commerce.proposal_transition(db, ws, user.id, p, "mark_sent", {})
    project = commerce.proposal_transition(db, ws, user.id, p, "accept",
                                           {"method": "manual_record", "evidence": "Signed proposal v1 received by post (fictional)."})
    inv = db.scalar(select(Invoice).where(Invoice.project_id == project.id, Invoice.kind == "deposit"))
    commerce.issue_invoice(db, ws, user.id, inv, {})
    pe = commerce.record_payment(db, ws, user.id, {"project_id": str(project.id), "gross_amount": "200.00", "fee_amount": "5.00",
                                                    "reference": "DEMO-TRANSFER-001", "evidence_note": "Fictional bank statement line"})
    commerce.verify_payment(db, ws, user.id, pe, {})
    commerce.allocate(db, ws, user.id, pe, {"invoice_id": str(inv.id), "amount": "200.00"})
    out["case_9_partial_deposit"] = str(opp.id)

    # 10. Website URL pointing at an internal address
    comp, loc, opp = _biz(db, ws, demo, legal="Garage Interne SARL", trading="Garage Interne", country="FR", locality="Crest",
                          tz="Europe/Paris", registry_id="900000010", website="http://169.254.169.254/latest/meta-data/",
                          website_status="not_searched")
    out["case_10_internal_url"] = str(opp.id)

    # 11. Uncertain SMTP outcome (development fault injection on this address)
    comp, loc, opp, c, e = eligible_fr("Garage Incertain SARL", "Garage Incertain", "Nyons", "uncertain@garage-incertain.example", "900000011")
    draft(opp, c, e)
    out["case_11_uncertain_smtp"] = str(opp.id)

    # 12. Contradictory evidence and restricted source rights
    comp, loc, opp = _biz(db, ws, restricted, legal="Garage Contradictoire SARL", trading="Garage Contradictoire", country="FR",
                          locality="Aubenas", tz="Europe/Paris", registry_id="900000012")
    c = _contact(db, ws, comp, loc, restricted, "info@garage-contradictoire.example")
    opp.primary_contact_id = c.id
    _ev(db, ws, loc, "website_status_claim", "Directory says: no website", restricted, kind="fact", verified=False, conflict="website-presence")
    _ev(db, ws, loc, "website_status_claim", "Search on 2026-12-02 found https://garage-contradictoire.example", demo,
        verified=False, conflict="website-presence")
    out["case_12_conflict_and_restricted_source"] = str(opp.id)

    db.commit()
    return out
