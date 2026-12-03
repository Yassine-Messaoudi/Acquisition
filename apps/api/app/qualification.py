"""Explainable research-priority score, rubric 2 (Section 7). Internal prioritization points, not a probability.

Rubric 2 over rubric 1: contradicted evidence earns nothing until the conflict is resolved, evidence past the
freshness window is flagged, and operator overrides need a reason, keep the computed value alongside, and are
re-applied on every recalculation until cleared.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import evidence as evidence_rules
from .db import utcnow
from .models import Contact, ContactPermission, Evidence, Location, Opportunity, QualificationRun
from .shared import DomainError

RUBRIC_VERSION = "rubric-2"
FRESH_DAYS = evidence_rules.FRESH_DAYS
COMPONENT_MAX = {"concrete_problem": 40, "offer_fit": 25, "decision_maker_access": 15, "owner_confirmed_need": 15,
                 "research_completeness": 5}
PROBLEM_CLAIMS = {
    "no_independent_website", "inquiry_path_broken", "unclear_services", "documented_mobile_issue",
    "outdated_information", "broken_internal_links",
}
FIT_KEYS = ("business_service_fit", "language_fit", "realistic_scope")


def run(db: Session, opp: Opportunity, actor) -> QualificationRun:
    loc = db.get(Location, opp.location_id)
    subject_ids = [opp.location_id, opp.company_id]
    evidence = db.scalars(
        select(Evidence).where(Evidence.workspace_id == opp.workspace_id, Evidence.subject_id.in_(subject_ids))
        .order_by(Evidence.observed_at.desc())
    ).all()
    now = utcnow()
    contradicted = evidence_rules.conflicts(evidence)
    components: list[dict[str, Any]] = []

    # 1. Concrete problems (verified, uncontradicted, distinct claim types, max two; one problem is never counted twice)
    problems: dict[str, Evidence] = {}
    conflicted: list[Evidence] = []
    for ev in evidence:
        if ev.claim_type not in PROBLEM_CLAIMS or ev.verification_state != "verified":
            continue
        if str(ev.id) in contradicted:
            conflicted.append(ev)
            continue
        problems.setdefault(ev.claim_type, ev)
    picked = list(problems.values())[:2]
    stale = [e for e in picked if evidence_rules.freshness(e)["recheck"]]
    reason = ("Verified problems: " + ", ".join(e.claim_type for e in picked)) if picked \
        else "No verified problem matching an offered service yet."
    if conflicted:
        reason += f" {len(conflicted)} verified problem(s) are contradicted by other evidence and earn nothing until resolved."
    if stale:
        reason += f" {len(stale)} counted problem(s) were observed more than {FRESH_DAYS} days ago; recheck them."
    components.append({
        "key": "concrete_problem", "max": 40, "awarded": 20 * len(picked),
        "knowledge_state": "observed" if picked else ("conflicting" if conflicted else "unknown"),
        "evidence_ids": [str(e.id) for e in picked], "reason": reason,
    })

    # 2. Offer/delivery fit (operator assessment, each sub-dimension yes/no/unknown)
    fit = opp.fit_assessment or {}
    weights = {"business_service_fit": 10, "language_fit": 8, "realistic_scope": 7}
    fit_points = sum(weights[k] for k in FIT_KEYS if fit.get(k) == "yes")
    known = [k for k in FIT_KEYS if fit.get(k) in ("yes", "no")]
    components.append({
        "key": "offer_fit", "max": 25, "awarded": fit_points,
        "knowledge_state": "observed" if len(known) == len(FIT_KEYS) else ("partial" if known else "unknown"),
        "evidence_ids": [],
        "reason": "; ".join(f"{k}: {fit.get(k, 'unknown')}" for k in FIT_KEYS),
    })

    # 3. Decision-maker access: a contact with a recorded source and verification, or a documented introduction
    contact = db.get(Contact, opp.primary_contact_id) if opp.primary_contact_id else None
    intro = None
    if contact:
        intro = db.scalar(select(ContactPermission).where(
            ContactPermission.contact_id == contact.id, ContactPermission.basis == "documented_introduction",
            ContactPermission.withdrawn_at.is_(None)))
    access_ok = bool(contact and ((contact.source_policy_id and contact.verified_at and contact.email_key) or intro))
    components.append({
        "key": "decision_maker_access", "max": 15, "awarded": 15 if access_ok else 0,
        "knowledge_state": "observed" if access_ok else "unknown",
        "evidence_ids": [],
        "reason": ("Documented introduction" if intro else "Verified professional contact with recorded source")
        if access_ok else "No verified professional contact with a recorded source.",
    })

    # 4. Owner-confirmed timing/need — only an actual statement counts
    intent_ok = opp.purchase_intent == "owner_confirmed"
    components.append({
        "key": "owner_confirmed_need", "max": 15, "awarded": 15 if intent_ok else 0,
        "knowledge_state": opp.purchase_intent,
        "evidence_ids": [],
        "reason": opp.purchase_intent_note or ("Owner confirmed need/timing" if intent_ok else "No owner statement of need or timing."),
    })

    # 5. Research completeness and freshness
    website_checked = loc.website_status != "not_searched" and loc.website_checked_at is not None \
        and loc.website_checked_at > now - timedelta(days=FRESH_DAYS)
    contact_checked = bool(contact and contact.verified_at and contact.verified_at > now - timedelta(days=FRESH_DAYS))
    complete = website_checked and contact_checked and not contradicted
    components.append({
        "key": "research_completeness", "max": 5, "awarded": 5 if complete else 0,
        "knowledge_state": "observed" if complete else "incomplete",
        "evidence_ids": [],
        "reason": f"Website status checked within {FRESH_DAYS} days: {'yes' if website_checked else 'no'}; "
                  f"contact verified within {FRESH_DAYS} days: {'yes' if contact_checked else 'no'}; "
                  f"unresolved evidence conflicts: {'none' if not contradicted else 'yes'}",
    })

    for c in components:
        c["reviewer"] = "system"
    apply_overrides(components, opp.qualification_overrides or {})
    total = sum(c["awarded"] for c in components)
    known_components = sum(1 for c in components if c["knowledge_state"] not in ("unknown", "incomplete", "conflicting"))
    qr = QualificationRun(
        workspace_id=opp.workspace_id,
        opportunity_id=opp.id,
        rubric_version=RUBRIC_VERSION,
        components=components,
        total_points=total,
        max_points=100,
        evidence_coverage=f"{known_components} of {len(components)} components evidenced",
        next_action=next_action(opp, loc, contact, picked, fit),
        override_note="; ".join(f"{k}: {v['reason']}" for k, v in (opp.qualification_overrides or {}).items()) or None,
        created_by=actor,
    )
    db.add(qr)
    return qr


def apply_overrides(components: list[dict[str, Any]], overrides: dict[str, Any]) -> None:
    for c in components:
        o = overrides.get(c["key"])
        if not o:
            continue
        c["computed_awarded"] = c["awarded"]
        c["computed_reason"] = c["reason"]
        c["awarded"] = int(o["awarded"])
        c["knowledge_state"] = "operator_override"
        c["reason"] = f"Operator override: {o['reason']}"
        c["reviewer"] = o.get("by")
        c["overridden_at"] = o.get("at")


def set_override(opp: Opportunity, key: str, awarded: int | None, reason: str | None, actor) -> None:
    if key not in COMPONENT_MAX:
        raise DomainError("unknown_component", "Unknown rubric component.", 422)
    overrides = dict(opp.qualification_overrides or {})
    if awarded is None:
        overrides.pop(key, None)
    else:
        if not (reason or "").strip():
            raise DomainError("reason_required", "A manual score change needs an explanation.", 422)
        if not (0 <= awarded <= COMPONENT_MAX[key]):
            raise DomainError("out_of_range", f"Points for {key} must be between 0 and {COMPONENT_MAX[key]}.", 422)
        overrides[key] = {"awarded": awarded, "reason": reason.strip(), "by": str(actor), "at": utcnow().isoformat()}
    opp.qualification_overrides = overrides
    opp.version += 1


def next_action(opp: Opportunity, loc: Location, contact: Contact | None, problems: list, fit: dict) -> str:
    if not loc.trading_name or not loc.country:
        return "Complete basic identity research."
    if opp.sales_stage in ("won",):
        return "Show the agreed payment next step and plan delivery."
    if opp.sales_stage in ("lost", "archived"):
        return "Stopped: no further outreach."
    if opp.sales_stage == "replied" and opp.purchase_intent != "owner_confirmed":
        return "Respond to the reply; if they are interested but timing is unclear, ask one relevant discovery question."
    if opp.sales_stage == "replied":
        return "Respond to the reply (follow-ups are paused)."
    if not problems or fit.get("business_service_fit") == "no":
        return "Investigate briefly for a verified problem, or archive with a reason."
    if contact is None or not contact.email_key:
        return "Find a suitable professional contact or an introduction; do not guess an address."
    if opp.purchase_intent == "owner_confirmed":
        return "Prepare a proposal for the qualified need."
    return "Resolve the contact permission basis, then prepare a fact-based draft."
