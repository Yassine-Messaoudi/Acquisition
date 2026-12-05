"""Recipient eligibility and transport readiness (Section 11 §2–3, Section 13.2).

Source rights, recipient permission, and transport readiness are evaluated independently.
A qualification score is never an input here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import (
    Contact,
    ContactPermission,
    EligibilityReview,
    MarketRulePack,
    SenderBusiness,
    SourcePolicy,
    Suppression,
)

RULE_PACK_SEED: list[dict[str, Any]] = [
    {
        "jurisdiction": "FR",
        "version_label": "FR-email-2026.12",
        "allowed_bases": ["relevant_b2b_rule", "express_consent", "requested_response"],
        "required_fields": ["professional_role", "relevance_explanation", "source_notice_version"],
        "allows_follow_up": True,
        "summary": (
            "B2B route only: professional role, relevance of the offer to that role, information about the data "
            "origin and purpose, sender identity and a simple objection mechanism must all be present. "
            "Consumer or uncertain recipients are excluded from this route."
        ),
        "source_refs": ["https://www.cnil.fr/fr/communication-electronique-quelles-regles"],
    },
    {
        "jurisdiction": "DE",
        "version_label": "DE-email-2026.12",
        "allowed_bases": ["express_consent", "verified_existing_customer_exception", "requested_response"],
        "required_fields": ["basis_evidence"],
        "allows_follow_up": True,
        "summary": (
            "UWG §7: email advertising generally needs prior express consent, or a separately documented "
            "existing-customer exception. A public address, personalization or legitimate interest is not enough."
        ),
        "source_refs": ["https://www.gesetze-im-internet.de/uwg_2004/__7.html"],
    },
    {
        "jurisdiction": "CH",
        "version_label": "CH-email-2026.12",
        "allowed_bases": [
            "express_consent", "verified_existing_customer_exception", "requested_response", "documented_introduction",
        ],
        "required_fields": ["basis_evidence"],
        "allows_follow_up": True,
        "summary": (
            "Conservative product policy: documented consent or a verified exception for prospecting. A documented, "
            "appropriate personal introduction supports one individual message only; it is not permission for a sequence."
        ),
        "source_refs": ["https://www.edoeb.admin.ch/en/advertising-marketing"],
    },
    {
        "jurisdiction": "US",
        "version_label": "US-email-2026.12",
        "allowed_bases": ["relevant_b2b_rule", "express_consent", "requested_response", "documented_introduction"],
        "required_fields": ["sender_postal_address", "relevance_explanation"],
        "allows_follow_up": True,
        "summary": (
            "CAN-SPAM: truthful identity and subject, identification as a commercial message, a valid sender postal "
            "address and an easy opt-out honored immediately. Sector or state rules still need separate assessment."
        ),
        "source_refs": ["https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business"],
    },
]

CONSENT_ONLY_EXPLANATION = "This market requires a documented permission basis before commercial email."

FIELD_LABELS = {
    "professional_role": "the recipient's professional role",
    "relevance_explanation": "why the offer is relevant to that professional role",
    "source_notice_version": "the data-origin notice included in the message",
    "basis_evidence": "evidence for the permission basis (who, when, how, for what purpose)",
    "sender_postal_address": "a valid sender postal address (Setup → Sender identity)",
}


@dataclass
class Decision:
    decision: str  # eligible|blocked|needs_review
    reason_codes: list[str] = field(default_factory=list)
    explanations: list[str] = field(default_factory=list)
    rule_pack: MarketRulePack | None = None
    permission: ContactPermission | None = None

    def block(self, code: str, text: str) -> None:
        self.decision = "blocked"
        self.reason_codes.append(code)
        self.explanations.append(text)

    def review(self, code: str, text: str) -> None:
        if self.decision != "blocked":
            self.decision = "needs_review"
        self.reason_codes.append(code)
        self.explanations.append(text)


def is_suppressed(db: Session, workspace_id, sender_id, email_key: str | None) -> bool:
    if not email_key:
        return False
    return (
        db.scalar(
            select(Suppression.id).where(
                Suppression.workspace_id == workspace_id,
                Suppression.sender_business_id == sender_id,
                Suppression.email_key == email_key,
            )
        )
        is not None
    )


def evaluate(
    db: Session,
    contact: Contact,
    sender: SenderBusiness,
    *,
    purpose: str = "commercial_prospecting",
    step: str = "initial",
    has_inbound_reply: bool = False,
    today: date | None = None,
) -> Decision:
    settings = get_settings()
    today = today or utcnow().date()
    d = Decision("eligible")

    if is_suppressed(db, contact.workspace_id, sender.id, contact.email_key):
        d.block("SUPPRESSED", "This recipient opted out or was suppressed; no further messages from this sender.")
        return d
    from .contactlog import location_blocked

    if location_blocked(db, contact.workspace_id, contact.location_id):
        d.block("DO_NOT_CONTACT", "This business asked not to be contacted; no further messages.")
        return d
    if not contact.email_key:
        d.block("NO_VALID_EMAIL", "The contact has no valid professional email address. Do not guess one.")
        return d
    if settings.is_production and contact.is_fixture:
        d.block("FIXTURE_IN_PRODUCTION", "Fictional demo contacts can never use production mail.")
        return d

    if not sender.from_email or not (sender.legal_name or sender.trading_name):
        d.review("SENDER_IDENTITY_INCOMPLETE", "Complete the truthful sender identity (name and from-address) in Setup.")

    if step == "reply":
        # Answering a message the recipient sent us: a requested response, not prospecting.
        if not has_inbound_reply:
            d.block("NO_INBOUND_TO_ANSWER", "A reply needs an inbound message from this contact in the thread.")
        if not contact.timezone:
            d.review("RECIPIENT_TIMEZONE_UNKNOWN", "Choose the recipient's time zone; the server time zone is never assumed.")
        return d

    # --- source rights (independent of permission)
    src = db.get(SourcePolicy, contact.source_policy_id) if contact.source_policy_id else None
    if src is None:
        d.review("SOURCE_UNRECORDED", "Record where this contact address came from before using it for outreach.")
    elif src.status == "prohibited" or src.perm_prospecting == "no":
        d.block("SOURCE_PROHIBITS_PROSPECTING", f"Source '{src.name}' does not permit prospecting use.")
    elif src.status in ("unknown",) or src.perm_prospecting == "unknown":
        d.review("SOURCE_RIGHTS_UNKNOWN", f"Prospecting rights for source '{src.name}' are not yet reviewed.")
    elif src.status == "restricted" and src.perm_prospecting != "yes":
        d.block("SOURCE_RESTRICTED", f"Source '{src.name}' is restricted for this use.")
    elif src.review_due and src.review_due < today:
        d.review("SOURCE_REVIEW_DUE", f"Source policy '{src.name}' passed its review date.")

    # --- jurisdiction and rule pack
    if not contact.jurisdiction:
        d.review("JURISDICTION_UNKNOWN", "Recipient jurisdiction is unknown. Research and drafting remain available.")
        return d
    pack = db.scalar(
        select(MarketRulePack)
        .where(
            MarketRulePack.workspace_id == contact.workspace_id,
            MarketRulePack.jurisdiction == contact.jurisdiction,
            MarketRulePack.channel == "email",
            MarketRulePack.status == "active",
        )
        .order_by(MarketRulePack.reviewed_at.desc())
    )
    d.rule_pack = pack
    if pack is None:
        d.review(
            "NO_RULE_PACK",
            f"No reviewed email rule pack is active for {contact.jurisdiction}. Research and drafting only.",
        )
        return d
    if pack.review_due < today:
        d.review("RULE_PACK_REVIEW_DUE", f"Rule pack {pack.version_label} passed its review date; recheck the rules.")

    # --- permission basis
    now = utcnow()
    perms = db.scalars(
        select(ContactPermission).where(
            ContactPermission.workspace_id == contact.workspace_id,
            ContactPermission.contact_id == contact.id,
            ContactPermission.sender_business_id == sender.id,
            ContactPermission.channel == "email",
        ).order_by(ContactPermission.created_at.desc())
    ).all()
    active = [
        p for p in perms
        if p.withdrawn_at is None
        and (p.expires_at is None or p.expires_at > now)
        and p.purpose == purpose
        and contact.jurisdiction in (p.jurisdictions or [])
        and p.basis in pack.allowed_bases
    ]
    if not active:
        if any(p.withdrawn_at is not None for p in perms):
            d.block("PERMISSION_WITHDRAWN", "The recipient withdrew permission.")
        elif "relevant_b2b_rule" in pack.allowed_bases:
            d.review(
                "NO_PERMISSION_BASIS",
                "Record the permission basis (for example the B2B relevance assessment) for this contact.",
            )
        else:
            d.block("PRIOR_PERMISSION_REQUIRED", f"{CONSENT_ONLY_EXPLANATION} {pack.summary}")
        return d
    perm = active[0]
    d.permission = perm

    for f in pack.required_fields:
        missing = False
        if f == "sender_postal_address":
            missing = not (sender.postal_address or "").strip()
        elif f == "basis_evidence":
            missing = perm.basis != "relevant_b2b_rule" and not (perm.basis_evidence or "").strip()
        elif f in ("professional_role", "relevance_explanation", "source_notice_version"):
            if f == "relevance_explanation" or perm.basis == "relevant_b2b_rule":
                missing = not (getattr(perm, f) or "").strip()
        if missing:
            d.review(f"MISSING_{f.upper()}", f"Missing {FIELD_LABELS[f]}.")

    if step == "follow_up" and (not pack.allows_follow_up or perm.basis == "documented_introduction"):
        d.block(
            "FOLLOW_UP_NOT_PERMITTED",
            "This basis supports one individual message only; a follow-up sequence is not permitted.",
        )
    if not contact.timezone:
        d.review("RECIPIENT_TIMEZONE_UNKNOWN", "Choose the recipient's time zone; the server time zone is never assumed.")
    return d


def record_review(db: Session, contact: Contact, d: Decision, *, purpose: str, step: str) -> EligibilityReview:
    review = EligibilityReview(
        workspace_id=contact.workspace_id,
        contact_id=contact.id,
        purpose=purpose,
        step=step,
        rule_pack_id=d.rule_pack.id if d.rule_pack else None,
        rule_pack_version=d.rule_pack.version_label if d.rule_pack else None,
        decision=d.decision,
        reason_codes=d.reason_codes,
        explanations=d.explanations,
        inputs_snapshot={
            "jurisdiction": contact.jurisdiction,
            "permission_id": str(d.permission.id) if d.permission else None,
            "basis": d.permission.basis if d.permission else None,
            "source_policy_id": str(contact.source_policy_id) if contact.source_policy_id else None,
        },
    )
    db.add(review)
    db.flush()
    return review


def transport_status(sender: SenderBusiness) -> dict[str, Any]:
    """Mail mode shown everywhere: local demonstration, live, configured-but-not-enabled, or not configured.

    Production dispatch requires every readiness item to pass AND the owner to have enabled live sending.
    """
    from sqlalchemy.orm import object_session

    from . import mailconfig

    settings = get_settings()
    if not settings.is_production:
        mode = "local_demo"
        problems: list[str] = []
        label = "Local demonstration: mail goes to the local capture sink only"
    else:
        problems = settings.production_mail_problems()
        db = object_session(sender)
        r = mailconfig.readiness(db, sender) if db is not None else {"ready": False, "blocking": ["unknown"], "live_enabled": False}
        if not r["ready"]:
            problems.append("Sender readiness incomplete: " + ", ".join(r["blocking"]) + ". See Setup → Mail transport.")
            mode, label = "not_configured", "Live mail not ready"
        elif not r["live_enabled"]:
            problems.append("All readiness checks pass, but live sending has not been enabled by the owner.")
            mode, label = "ready_not_enabled", "Live mail ready, not enabled"
        else:
            mode, label = "live", "Live mail: messages go to real recipients through your provider"
    if sender.global_pause:
        label = "Mail paused: nothing will be submitted until you resume"
    return {
        "mode": mode,
        "paused": sender.global_pause,
        "ready": not problems,
        "problems": problems,
        "label": label,
    }
