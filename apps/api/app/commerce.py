"""Quotes, proposals, invoices, payments, projects, time, and realized economics (Sections 8 and 10)."""
from __future__ import annotations

import html
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import pricing
from .db import utcnow
from .models import (
    Company,
    Expense,
    Invoice,
    Location,
    Opportunity,
    PaymentAllocation,
    PaymentEntry,
    PaymentReadiness,
    PriceBook,
    PriceBookItem,
    PriceBookVersion,
    Project,
    Proposal,
    QuoteItem,
    QuoteVersion,
    SenderBusiness,
    Task,
    TimeEntry,
)
from .outreach import create_task
from .shared import DomainError, NotFound, audit, canonical_hash, check_currency, dec, money, money_str

ZERO = Decimal("0")
MILESTONES = [
    "Intake", "Content ready", "Build", "Internal checks", "Client review", "Agreed revisions", "Acceptance",
    "Final payment", "Launch / handover", "Care",
]


# --------------------------------------------------------------------------- price book
def latest_price_book_version(db: Session, ws) -> PriceBookVersion:
    v = db.scalar(select(PriceBookVersion).where(PriceBookVersion.workspace_id == ws)
                  .order_by(PriceBookVersion.created_at.desc(), PriceBookVersion.version_no.desc()))
    if v is None:
        raise DomainError("price_book_missing", "Create a price book in Setup first.", 409)
    return v


def publish_price_book_version(db: Session, ws, actor, payload: dict[str, Any]) -> PriceBookVersion:
    """Every edit publishes a new immutable version; quotes keep a reference to the version they used."""
    currency = check_currency(payload.get("currency", "EUR"))
    book = db.scalar(select(PriceBook).where(PriceBook.workspace_id == ws, PriceBook.currency == currency))
    if book is None:
        book = PriceBook(workspace_id=ws, name=payload.get("name") or f"Price book {currency}", currency=currency)
        db.add(book)
        db.flush()
    n = (db.scalar(select(func.max(PriceBookVersion.version_no)).where(PriceBookVersion.price_book_id == book.id)) or 0) + 1
    v = PriceBookVersion(
        workspace_id=ws, price_book_id=book.id, version_no=n,
        internal_hourly_cost=dec(payload.get("internal_hourly_cost"), "internal hourly cost"),
        contingency_fraction=dec(payload.get("contingency_fraction"), "contingency"),
        target_margin_fraction=dec(payload.get("target_margin_fraction"), "target margin"),
        payment_fee_fraction=dec(payload.get("payment_fee_fraction", "0"), "payment fee"),
        payment_fee_base_multiplier=dec(payload.get("payment_fee_base_multiplier", "1"), "fee base multiplier"),
        price_step=dec(payload.get("price_step"), "price step"),
        default_acquisition_hours=dec(payload.get("default_acquisition_hours", "0"), "acquisition hours"),
        deposit_fraction=dec(payload.get("deposit_fraction", "0.5"), "deposit fraction"),
        tax_treatment=(payload.get("tax_treatment") or "Tax treatment not yet configured — confirm with a competent local adviser.").strip(),
        note=payload.get("note"), created_by=actor,
    )
    if not (ZERO <= v.deposit_fraction <= 1):
        raise DomainError("invalid_fraction", "Deposit fraction must be between 0 and 1.", 422)
    # Validate the denominator now so an unusable book is never published.
    if not (1 <= v.payment_fee_base_multiplier <= 2):
        raise DomainError("invalid_fee_base", "The fee base multiplier must be between 1 and 2.", 422)
    if 1 - v.target_margin_fraction - v.payment_fee_fraction * v.payment_fee_base_multiplier <= 0:
        raise DomainError("invalid_margin_denominator", "Target margin plus payment fee must be below 100%.", 422)
    db.add(v)
    db.flush()
    items = payload.get("items") or []
    if not items:
        raise DomainError("empty_price_book", "Add at least one scope item.", 422)
    keys = set()
    for it in items:
        key = (it.get("item_key") or "").strip()
        if not key or key in keys:
            raise DomainError("bad_item_key", "Each item needs a unique key.", 422)
        keys.add(key)
        db.add(PriceBookItem(
            version_id=v.id, item_key=key, label=it.get("label") or key, description=it.get("description"),
            kind=it.get("kind") or "package", list_price=dec(it.get("list_price"), f"{key} price"),
            est_hours=dec(it.get("est_hours"), f"{key} hours"), fixed_cost=dec(it.get("fixed_cost", "0"), f"{key} fixed cost"),
            is_example=bool(it.get("is_example", True)), price_reason=(it.get("price_reason") or "").strip() or None,
        ))
    audit(db, ws, actor, "price_book.published", "price_book_version", v.id, version=n)
    return v


def price_book_out(db: Session, v: PriceBookVersion) -> dict[str, Any]:
    book = db.get(PriceBook, v.price_book_id)
    items = db.scalars(select(PriceBookItem).where(PriceBookItem.version_id == v.id).order_by(PriceBookItem.kind, PriceBookItem.list_price)).all()
    return {
        "id": str(v.id), "version_no": v.version_no, "currency": book.currency, "name": book.name,
        "internal_hourly_cost": str(v.internal_hourly_cost), "contingency_fraction": str(v.contingency_fraction),
        "target_margin_fraction": str(v.target_margin_fraction), "payment_fee_fraction": str(v.payment_fee_fraction),
        "payment_fee_base_multiplier": str(v.payment_fee_base_multiplier),
        "price_step": str(v.price_step), "default_acquisition_hours": str(v.default_acquisition_hours),
        "deposit_fraction": str(v.deposit_fraction), "tax_treatment": v.tax_treatment, "note": v.note,
        "created_at": v.created_at.isoformat(),
        "items": [{"item_key": i.item_key, "label": i.label, "description": i.description, "kind": i.kind,
                   "list_price": str(i.list_price), "est_hours": str(i.est_hours), "fixed_cost": str(i.fixed_cost),
                   "is_example": i.is_example, "price_reason": i.price_reason} for i in items],
    }


# --------------------------------------------------------------------------- quotes
def create_quote(db: Session, ws, actor, opp: Opportunity, payload: dict[str, Any]) -> QuoteVersion:
    v = latest_price_book_version(db, ws)
    if payload.get("price_book_version_id") and str(v.id) != str(payload["price_book_version_id"]):
        v = db.scalar(select(PriceBookVersion).where(PriceBookVersion.id == uuid.UUID(str(payload["price_book_version_id"])),
                                                     PriceBookVersion.workspace_id == ws))
        if v is None:
            raise NotFound("Price book version")
    book = db.get(PriceBook, v.price_book_id)
    catalog = {i.item_key: i for i in db.scalars(select(PriceBookItem).where(PriceBookItem.version_id == v.id)).all()}
    lines: list[pricing.Line] = []
    for sel in payload.get("items") or []:
        it = catalog.get(sel.get("item_key"))
        if it is None:
            raise DomainError("unknown_item", f"Scope item {sel.get('item_key')} is not in price book v{v.version_no}.", 422)
        qty = dec(sel.get("quantity", "1"), "quantity")
        lines.append(pricing.Line(it.item_key, it.label, qty, it.list_price, it.est_hours, it.fixed_cost))
    acq = dec(payload.get("acquisition_hours"), "acquisition hours", allow_none=True)
    acq = v.default_acquisition_hours if acq is None else acq
    params = pricing.PriceParams(v.internal_hourly_cost, v.contingency_fraction, v.target_margin_fraction,
                                 v.payment_fee_fraction, v.price_step, v.payment_fee_base_multiplier)
    fixed = dec(payload.get("period_fixed_costs"), "fixed costs", allow_none=True)
    discount = dec(payload.get("discount_amount") or "0", "discount")
    r = pricing.calculate(
        params, lines, acq, discount_amount=discount, discount_reason=payload.get("discount_reason"),
        below_floor_override=payload.get("below_floor_override"), declared_budget=opp.declared_budget_amount,
        declared_budget_currency=opp.declared_budget_currency, currency=book.currency,
        tax_configured=not v.tax_treatment.startswith("Tax treatment not yet configured"), period_fixed_costs=fixed,
    )
    n = (db.scalar(select(func.max(QuoteVersion.version_no)).where(QuoteVersion.opportunity_id == opp.id)) or 0) + 1
    for old in db.scalars(select(QuoteVersion).where(QuoteVersion.opportunity_id == opp.id, QuoteVersion.status == "draft")).all():
        old.status = "superseded"
    q = QuoteVersion(
        workspace_id=ws, opportunity_id=opp.id, version_no=n, price_book_version_id=v.id, calc_version=pricing.CALC_VERSION,
        currency=book.currency, status="draft",
        inputs={"items": [{"item_key": ln.key, "quantity": str(ln.quantity)} for ln in lines], "acquisition_hours": str(acq),
                "internal_hourly_cost": str(v.internal_hourly_cost), "contingency_fraction": str(v.contingency_fraction),
                "target_margin_fraction": str(v.target_margin_fraction), "payment_fee_fraction": str(v.payment_fee_fraction),
                "payment_fee_base_multiplier": str(v.payment_fee_base_multiplier), "price_step": str(v.price_step),
                "period_fixed_costs": money_str(fixed),
                "declared_budget": money_str(opp.declared_budget_amount), "declared_budget_currency": opp.declared_budget_currency},
        breakdown={"labor_hours": str(r.labor_hours), "labor_cost": str(r.labor_cost), "acquisition_cost": str(r.acquisition_cost),
                   "fixed_costs": str(r.fixed_costs), "base_cost": str(r.base_cost),
                   "cost_with_contingency": str(r.cost_with_contingency), "raw_price_floor": str(r.raw_price_floor),
                   "pre_discount_price": str(r.pre_discount_price), "fee_at_final": str(r.fee_at_final),
                   "contribution_at_final": str(r.contribution_at_final),
                   "break_even_jobs": r.break_even_jobs},
        scope_price=r.scope_price, price_floor=r.price_floor, discount_amount=r.discount_amount,
        discount_reason=payload.get("discount_reason"), final_price=r.final_price,
        margin_fraction_at_final=r.margin_fraction_at_final, below_floor_override=payload.get("below_floor_override"),
        recommendation=r.recommendation, warnings=r.warnings, created_by=actor,
    )
    db.add(q)
    db.flush()
    for ln in lines:
        db.add(QuoteItem(quote_version_id=q.id, item_key=ln.key, label=ln.label, quantity=ln.quantity, unit_price=ln.unit_price,
                         hours=ln.hours * ln.quantity, fixed_cost=ln.fixed_cost * ln.quantity, line_total=r.line_totals[ln.key]))
    audit(db, ws, actor, "quote.calculated", "quote_version", q.id, version=n,
          details={"final_price": str(r.final_price), "price_floor": str(r.price_floor), "price_book_version": v.version_no})
    return q


def quote_out(db: Session, q: QuoteVersion) -> dict[str, Any]:
    items = db.scalars(select(QuoteItem).where(QuoteItem.quote_version_id == q.id)).all()
    pbv = db.get(PriceBookVersion, q.price_book_version_id)
    return {
        "id": str(q.id), "version_no": q.version_no, "status": q.status, "currency": q.currency,
        "price_book_version_no": pbv.version_no, "calc_version": q.calc_version,
        "scope_price": str(q.scope_price), "price_floor": str(q.price_floor), "discount_amount": str(q.discount_amount),
        "discount_reason": q.discount_reason, "final_price": str(q.final_price),
        "margin_fraction_at_final": str(q.margin_fraction_at_final), "below_floor_override": q.below_floor_override,
        "recommendation": q.recommendation, "warnings": q.warnings, "breakdown": q.breakdown, "inputs": q.inputs,
        "created_at": q.created_at.isoformat(),
        "items": [{"item_key": i.item_key, "label": i.label, "quantity": str(i.quantity), "unit_price": str(i.unit_price),
                   "hours": str(i.hours), "fixed_cost": str(i.fixed_cost), "line_total": str(i.line_total)} for i in items],
    }


# --------------------------------------------------------------------------- proposals
DEFAULT_TERMS = {
    "en": {
        "assumptions": "The client supplies accurate business information, texts and images they are entitled to use.",
        "content_responsibilities": "Client: texts, photos, logo, business details. Supplier: structure, build, technical setup.",
        "exclusions": "Booking software, online payments, customer portals, e-commerce, ERP integrations, paid advertising, copywriting beyond light editing.",
        "revision_rounds": 2,
        "timetable": "Work starts after the deposit is received and the content is ready. Indicative delivery: 3–4 weeks after start.",
        "support_terms": "30 days of corrections for defects after handover. Ongoing care only under a separate written agreement.",
        "ownership": "The client owns the domain and hosting accounts, registered in the client's name. Site content and design are handed over on final payment.",
        "handover": "Handover includes account access confirmation, a backup copy and a short written guide.",
        "acceptance_process": "Acceptance by written reply or signature on this proposal version.",
    },
    "fr": {
        "assumptions": "Le client fournit des informations exactes, des textes et des images qu'il a le droit d'utiliser.",
        "content_responsibilities": "Client : textes, photos, logo, informations. Prestataire : structure, réalisation, mise en place technique.",
        "exclusions": "Logiciel de réservation, paiement en ligne, espace client, e-commerce, intégrations ERP, publicité payante, rédaction au-delà d'une relecture légère.",
        "revision_rounds": 2,
        "timetable": "Le travail commence après réception de l'acompte et des contenus. Livraison indicative : 3 à 4 semaines après le démarrage.",
        "support_terms": "30 jours de corrections des défauts après la livraison. Maintenance uniquement par accord écrit séparé.",
        "ownership": "Le client est titulaire du domaine et de l'hébergement, à son nom. Le contenu et le design sont remis au paiement du solde.",
        "handover": "La remise comprend la confirmation des accès, une sauvegarde et un court guide écrit.",
        "acceptance_process": "Acceptation par réponse écrite ou signature de cette version de la proposition.",
    },
}


def create_proposal(db: Session, ws, actor, opp: Opportunity, quote_id: uuid.UUID, payload: dict[str, Any]) -> Proposal:
    q = db.scalar(select(QuoteVersion).where(QuoteVersion.id == quote_id, QuoteVersion.workspace_id == ws,
                                             QuoteVersion.opportunity_id == opp.id))
    if q is None:
        raise NotFound("Quote")
    if q.status == "superseded":
        raise DomainError("quote_superseded", "This quote version was superseded; use the latest.", 409)
    lang = payload.get("language") if payload.get("language") in ("fr", "en") else "en"
    sender = db.scalar(select(SenderBusiness).where(SenderBusiness.workspace_id == ws))
    company = db.get(Company, opp.company_id)
    loc = db.get(Location, opp.location_id)
    pbv = db.get(PriceBookVersion, q.price_book_version_id)
    terms = {**DEFAULT_TERMS[lang], **{k: v for k, v in (payload.get("terms") or {}).items() if k in DEFAULT_TERMS[lang] and v}}
    deposit = money(q.final_price * pbv.deposit_fraction)
    expires_on = utcnow().date() + timedelta(days=int(payload.get("valid_days") or 30))
    items = quote_out(db, q)["items"]
    snapshot = {
        "supplier": {"legal_name": sender.legal_name, "trading_name": sender.trading_name, "email": sender.from_email,
                     "postal_address": sender.postal_address, "is_fixture": sender.is_fixture},
        "client": {"legal_name": company.legal_name, "trading_name": loc.trading_name, "registry_id": company.registry_id,
                   "address": ", ".join(filter(None, [loc.address, loc.postal_code, loc.locality])), "country": loc.country},
        "language": lang, "currency": q.currency, "items": items, "price": str(q.final_price),
        "discount": {"amount": str(q.discount_amount), "reason": q.discount_reason},
        "tax_treatment": pbv.tax_treatment, "external_costs": "Domain and hosting are billed directly to the client by the provider.",
        "deposit": {"amount": str(deposit), "fraction": str(pbv.deposit_fraction)},
        "balance": {"amount": str(q.final_price - deposit), "due": "On acceptance of the delivered site, before handover."},
        "terms": terms, "expires_on": expires_on.isoformat(), "quote_version": q.version_no,
        "price_book_version": pbv.version_no, "calc_version": q.calc_version,
    }
    n = (db.scalar(select(func.max(Proposal.version_no)).where(Proposal.opportunity_id == opp.id)) or 0) + 1
    for old in db.scalars(select(Proposal).where(Proposal.opportunity_id == opp.id, Proposal.status.in_(("draft", "sent")))).all():
        old.status = "superseded"
    p = Proposal(
        workspace_id=ws, opportunity_id=opp.id, quote_version_id=q.id, version_no=n, status="draft", language=lang,
        currency=q.currency, total=q.final_price, deposit_amount=deposit, snapshot=snapshot,
        rendered_html=render_proposal_html(snapshot, n), content_hash=canonical_hash(snapshot), expires_on=expires_on,
        is_fixture=opp.is_fixture,
    )
    q.status = "approved"
    db.add(p)
    db.flush()
    audit(db, ws, actor, "proposal.created", "proposal", p.id, version=n)
    return p


def render_proposal_html(s: dict[str, Any], version_no: int) -> str:
    e = html.escape
    fr = s["language"] == "fr"
    L = (lambda f, en: f if fr else en)
    rows = "".join(
        f"<tr><td>{e(i['label'])}</td><td class=num>{e(i['quantity'])}</td></tr>"
        for i in s["items"])
    t = s["terms"]
    fixture = ("<p class=fixture>" + L("Document de démonstration — identités fictives.", "Demonstration document — fictional identities.") + "</p>") \
        if s["supplier"].get("is_fixture") else ""
    disc = ""
    if Decimal(s["discount"]["amount"]) > 0:
        disc = f"<p>{L('Remise', 'Discount')}: {e(s['discount']['amount'])} {e(s['currency'])} — {e(s['discount']['reason'] or '')}</p>"
    return f"""<article class="proposal">{fixture}
<h1>{L('Proposition', 'Proposal')} v{version_no}</h1>
<section class=parties><div><h3>{L('Prestataire', 'Supplier')}</h3><p>{e(s['supplier']['legal_name'] or '')}<br>{e(s['supplier']['trading_name'] or '')}<br>{e(s['supplier']['postal_address'] or '')}<br>{e(s['supplier']['email'] or '')}</p></div>
<div><h3>{L('Client', 'Client')}</h3><p>{e(s['client']['legal_name'])}<br>{e(s['client']['trading_name'])}<br>{e(s['client']['address'])}<br>{e(s['client']['registry_id'] or '')}</p></div></section>
<h2>{L('Périmètre', 'Scope')}</h2><table><thead><tr><th>{L('Élément', 'Item')}</th><th>{L('Qté', 'Qty')}</th></tr></thead><tbody>{rows}</tbody>
<tfoot><tr><th>{L('Prix forfaitaire pour ce périmètre', 'Fixed price for this scope')}</th><th class=num>{e(s['price'])} {e(s['currency'])}</th></tr></tfoot></table>
{disc}<p><strong>{L('Fiscalité', 'Tax treatment')}:</strong> {e(s['tax_treatment'])}</p>
<p><strong>{L('Frais externes', 'External costs')}:</strong> {e(s['external_costs'])}</p>
<h2>{L('Paiement', 'Payment')}</h2><p>{L('Acompte', 'Deposit')}: {e(s['deposit']['amount'])} {e(s['currency'])}. {L('Solde', 'Balance')}: {e(s['balance']['amount'])} {e(s['currency'])} — {e(s['balance']['due'])}</p>
<h2>{L('Conditions', 'Terms')}</h2><dl>
<dt>{L('Hypothèses', 'Assumptions')}</dt><dd>{e(t['assumptions'])}</dd>
<dt>{L('Responsabilités', 'Content responsibilities')}</dt><dd>{e(t['content_responsibilities'])}</dd>
<dt>{L('Exclusions', 'Excluded work')}</dt><dd>{e(t['exclusions'])}</dd>
<dt>{L('Révisions', 'Revision rounds')}</dt><dd>{e(str(t['revision_rounds']))}</dd>
<dt>{L('Calendrier', 'Timetable')}</dt><dd>{e(t['timetable'])}</dd>
<dt>{L('Support', 'Support')}</dt><dd>{e(t['support_terms'])}</dd>
<dt>{L('Propriété', 'Ownership')}</dt><dd>{e(t['ownership'])}</dd>
<dt>{L('Remise', 'Handover')}</dt><dd>{e(t['handover'])}</dd>
<dt>{L('Acceptation', 'Acceptance')}</dt><dd>{e(t['acceptance_process'])}</dd></dl>
<p>{L('Valable jusqu’au', 'Valid until')} {e(s['expires_on'])}.</p></article>"""


def proposal_out(p: Proposal) -> dict[str, Any]:
    return {
        "id": str(p.id), "opportunity_id": str(p.opportunity_id), "version_no": p.version_no, "status": p.status,
        "language": p.language, "currency": p.currency, "total": str(p.total), "deposit_amount": str(p.deposit_amount),
        "expires_on": p.expires_on.isoformat(), "sent_at": p.sent_at.isoformat() if p.sent_at else None,
        "decided_at": p.decided_at.isoformat() if p.decided_at else None, "acceptance_method": p.acceptance_method,
        "acceptance_evidence": p.acceptance_evidence, "content_hash": p.content_hash, "rendered_html": p.rendered_html,
        "snapshot": p.snapshot, "is_fixture": p.is_fixture,
    }


def proposal_transition(db: Session, ws, actor, p: Proposal, action: str, payload: dict[str, Any]) -> Project | None:
    opp = db.get(Opportunity, p.opportunity_id)
    now = utcnow()
    if action == "mark_sent":
        if p.status != "draft":
            raise DomainError("bad_transition", "Only a draft proposal can be marked as sent.", 409)
        p.status, p.sent_at = "sent", now
        if opp.sales_stage not in ("won",):
            opp.sales_stage = "proposal_sent"
            opp.next_action = "Await the proposal decision."
            opp.version += 1
        audit(db, ws, actor, "proposal.sent", "proposal", p.id, version=p.version_no)
        return None
    if action == "decline":
        if p.status not in ("sent", "draft"):
            raise DomainError("bad_transition", "Only an open proposal can be declined.", 409)
        p.status, p.decided_at = "declined", now
        p.acceptance_evidence = payload.get("evidence")
        audit(db, ws, actor, "proposal.declined", "proposal", p.id, reason=payload.get("evidence"))
        return None
    if action == "accept":
        if p.status != "sent":
            raise DomainError("bad_transition", "Mark the proposal as sent before recording acceptance.", 409)
        if p.expires_on < now.date():
            raise DomainError("proposal_expired", "This proposal expired; issue a new version.", 409)
        method = payload.get("method")
        evidence = (payload.get("evidence") or "").strip()
        if method not in ("written_reply", "signed_document", "manual_record") or not evidence:
            raise DomainError("acceptance_evidence_required",
                              "Record how the client accepted (reply, signed document, or manual record) and the evidence.", 422)
        p.status, p.decided_at, p.acceptance_method, p.acceptance_evidence = "accepted", now, method, evidence
        if payload.get("inbound_message_id"):
            p.acceptance_inbound_id = uuid.UUID(str(payload["inbound_message_id"]))
        opp.sales_stage = "won"
        opp.next_action = "Collect the agreed deposit, then start delivery."
        opp.version += 1
        loc = db.get(Location, opp.location_id)
        project = Project(
            workspace_id=ws, opportunity_id=opp.id, proposal_id=p.id, name=f"{loc.trading_name} — website",
            status="planned", currency=p.currency, contract_total=p.total, deposit_required=p.deposit_amount,
            is_fixture=p.is_fixture,
        )
        db.add(project)
        db.flush()
        for i, m in enumerate(MILESTONES):
            db.add(Task(workspace_id=ws, project_id=project.id, title=m, kind="milestone", milestone_order=i, is_fixture=p.is_fixture))
        from .delivery import seed_content

        seed_content(db, project)
        if p.deposit_amount > 0:
            db.add(Invoice(workspace_id=ws, project_id=project.id, proposal_id=p.id, kind="deposit", currency=p.currency,
                           net_amount=p.deposit_amount, tax_amount=ZERO, total=p.deposit_amount, status="draft",
                           is_fixture=p.is_fixture))
        audit(db, ws, actor, "proposal.accepted", "proposal", p.id, version=p.version_no,
              details={"method": method, "project_id": str(project.id)})
        refresh_project_readiness(db, project)
        return project
    raise DomainError("unknown_action", "Unknown proposal action.", 422)


# --------------------------------------------------------------------------- invoices and payments
def payment_readiness(db: Session, ws) -> PaymentReadiness | None:
    return db.scalar(select(PaymentReadiness).where(PaymentReadiness.workspace_id == ws))


CONTRACT_KINDS = ("deposit", "balance", "other", "change")  # care invoices belong to the care plan, not the build contract


def create_balance_invoice(db: Session, ws, actor, project: Project) -> Invoice:
    # The balance covers the accepted proposal only; accepted change requests are invoiced on their own.
    invoiced = db.scalar(select(func.coalesce(func.sum(Invoice.total), 0)).where(
        Invoice.project_id == project.id, Invoice.status != "void",
        Invoice.kind.in_(("deposit", "balance", "other")))) or ZERO
    remaining = project.contract_total - Decimal(invoiced)
    if remaining <= 0:
        raise DomainError("nothing_to_invoice", "The contract total is already fully invoiced.", 409)
    inv = Invoice(workspace_id=ws, project_id=project.id, proposal_id=project.proposal_id, kind="balance",
                  currency=project.currency, net_amount=remaining, tax_amount=ZERO, total=remaining, status="draft",
                  is_fixture=project.is_fixture)
    db.add(inv)
    db.flush()
    audit(db, ws, actor, "invoice.drafted", "invoice", inv.id)
    return inv


def issue_invoice(db: Session, ws, actor, inv: Invoice, payload: dict[str, Any]) -> Invoice:
    if inv.status != "draft":
        raise DomainError("bad_transition", "Only a draft invoice can be issued.", 409)
    pr = payment_readiness(db, ws)
    if pr is None or pr.status != "verified" or not (pr.payment_instructions or "").strip():
        raise DomainError(
            "payment_not_ready",
            "Payment readiness is not verified, so an invoice with payment instructions cannot be issued. "
            "Research, drafting and proposals can continue meanwhile (Setup → Payment readiness).",
            409,
        )
    tax = dec(payload.get("tax_amount") or "0", "tax amount")
    if tax < 0:
        raise DomainError("negative_tax", "Tax cannot be negative.", 422)
    inv.tax_amount = tax
    inv.total = inv.net_amount + tax
    year = utcnow().year
    count = db.scalar(select(func.count()).select_from(Invoice).where(
        Invoice.workspace_id == ws, Invoice.invoice_no.like(f"INV-{year}-%"))) or 0
    inv.invoice_no = f"INV-{year}-{count + 1:04d}"
    inv.status = "issued"
    inv.issued_on = utcnow().date()
    inv.due_on = inv.issued_on + timedelta(days=int(payload.get("due_days") or 14))
    sender = db.scalar(select(SenderBusiness).where(SenderBusiness.workspace_id == ws))
    inv.snapshot = {"issuer": {"legal_name": sender.legal_name, "address": sender.postal_address},
                    "invoice_identity": pr.invoice_identity, "payment_instructions": pr.payment_instructions,
                    "is_fixture": sender.is_fixture}
    audit(db, ws, actor, "invoice.issued", "invoice", inv.id, details={"invoice_no": inv.invoice_no})
    return inv


def record_payment(db: Session, ws, actor, payload: dict[str, Any]) -> PaymentEntry:
    gross = dec(payload.get("gross_amount"), "gross amount")
    fee = dec(payload.get("fee_amount") or "0", "fee amount")
    if gross <= 0 or fee < 0 or fee > gross:
        raise DomainError("invalid_amounts", "Gross must be positive and fees between 0 and the gross amount.", 422)
    entry_type = payload.get("entry_type") or "receipt"
    if entry_type not in ("receipt", "refund"):
        raise DomainError("invalid_type", "Entry type must be receipt or refund.", 422)
    project = None
    if payload.get("project_id"):
        project = db.scalar(select(Project).where(Project.id == uuid.UUID(str(payload["project_id"])), Project.workspace_id == ws))
        if project is None:
            raise NotFound("Project")
    currency = check_currency(payload.get("currency") or (project.currency if project else ""))
    received_on = date.fromisoformat(payload["received_on"]) if payload.get("received_on") else utcnow().date()
    pe = PaymentEntry(
        workspace_id=ws, project_id=project.id if project else None, entry_type=entry_type, currency=currency,
        gross_amount=money(gross), fee_amount=money(fee), net_amount=money(gross) - money(fee), received_on=received_on,
        method=payload.get("method"), reference=payload.get("reference"), evidence_note=payload.get("evidence_note"),
        status="unverified", recorded_by=actor, is_fixture=project.is_fixture if project else False,
    )
    db.add(pe)
    db.flush()
    audit(db, ws, actor, f"payment.{entry_type}_recorded", "payment_entry", pe.id,
          details={"gross": str(pe.gross_amount), "fee": str(pe.fee_amount), "currency": currency})
    return pe


def verify_payment(db: Session, ws, actor, pe: PaymentEntry, payload: dict[str, Any]) -> PaymentEntry:
    action = payload.get("action", "verify")
    if pe.status != "unverified":
        raise DomainError("bad_transition", "Only an unverified entry can be verified or rejected.", 409)
    if action == "verify":
        if not (payload.get("evidence_note") or pe.evidence_note or pe.reference):
            raise DomainError("evidence_required", "Record the transaction reference or evidence you checked.", 422)
        pe.status, pe.verified_at, pe.verified_by = "verified", utcnow(), actor
        if payload.get("evidence_note"):
            pe.evidence_note = payload["evidence_note"]
    elif action == "reject":
        pe.status = "rejected"
    else:
        raise DomainError("unknown_action", "Use verify or reject.", 422)
    audit(db, ws, actor, f"payment.{pe.status}", "payment_entry", pe.id)
    _refresh_for_payment(db, pe)
    return pe


def allocate(db: Session, ws, actor, pe: PaymentEntry, payload: dict[str, Any]) -> PaymentAllocation:
    inv = db.scalar(select(Invoice).where(Invoice.id == uuid.UUID(str(payload.get("invoice_id"))), Invoice.workspace_id == ws))
    if inv is None:
        raise NotFound("Invoice")
    if inv.status != "issued":
        raise DomainError("invoice_not_issued", "Allocate payments only to issued invoices.", 409)
    if pe.status != "verified":
        raise DomainError("payment_not_verified", "Verify the payment before allocating it.", 409)
    if inv.currency != pe.currency:
        raise DomainError("currency_mismatch",
                          f"Payment is {pe.currency} and the invoice is {inv.currency}; amounts are never mixed without a recorded conversion.", 409)
    amount = money(dec(payload.get("amount"), "amount"))
    already = db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
        PaymentAllocation.payment_entry_id == pe.id)) or ZERO
    if amount <= 0 or amount > pe.gross_amount - Decimal(already):
        raise DomainError("over_allocation", "The allocation exceeds the unallocated part of this payment.", 422)
    if pe.entry_type == "receipt":
        if amount > invoice_balance(db, inv)["outstanding"]:
            raise DomainError("over_allocation", "The allocation exceeds the invoice's outstanding amount.", 422)
    else:
        if amount > invoice_balance(db, inv)["settled"]:
            raise DomainError("over_allocation", "A refund allocation cannot exceed what was settled on the invoice.", 422)
    tax_share = money(amount * inv.tax_amount / inv.total) if inv.total > 0 else ZERO
    alloc = PaymentAllocation(payment_entry_id=pe.id, invoice_id=inv.id, amount=amount, net_sale_amount=amount - tax_share,
                              tax_amount=tax_share)
    db.add(alloc)
    db.flush()
    audit(db, ws, actor, "payment.allocated", "payment_allocation", alloc.id,
          details={"invoice": inv.invoice_no, "amount": str(amount)})
    project = db.get(Project, inv.project_id)
    refresh_project_readiness(db, project)
    return alloc


def invoice_balance(db: Session, inv: Invoice) -> dict[str, Decimal]:
    rows = db.execute(
        select(PaymentEntry.entry_type, func.coalesce(func.sum(PaymentAllocation.amount), 0))
        .join(PaymentEntry, PaymentEntry.id == PaymentAllocation.payment_entry_id)
        .where(PaymentAllocation.invoice_id == inv.id, PaymentEntry.status == "verified")
        .group_by(PaymentEntry.entry_type)
    ).all()
    sums = {t: Decimal(v) for t, v in rows}
    settled = sums.get("receipt", ZERO) - sums.get("refund", ZERO)
    return {"settled": settled, "outstanding": inv.total - settled}


def deposit_status(db: Session, project: Project) -> dict[str, Any]:
    deposits = db.scalars(select(Invoice).where(Invoice.project_id == project.id, Invoice.kind == "deposit",
                                                Invoice.status == "issued")).all()
    settled = sum((invoice_balance(db, i)["settled"] for i in deposits), ZERO)
    satisfied = settled >= project.deposit_required or bool(project.deposit_waiver_reason)
    return {"required": project.deposit_required, "settled": settled,
            "remaining": max(project.deposit_required - settled, ZERO), "satisfied": satisfied,
            "waived": bool(project.deposit_waiver_reason)}


def refresh_project_readiness(db: Session, project: Project) -> None:
    ds = deposit_status(db, project)
    if project.status == "planned" and ds["satisfied"]:
        project.status = "ready"
        project.version += 1
    elif project.status == "ready" and not ds["satisfied"]:
        project.status = "planned"  # e.g. after a refund
        project.version += 1


def _refresh_for_payment(db: Session, pe: PaymentEntry) -> None:
    if pe.project_id:
        refresh_project_readiness(db, db.get(Project, pe.project_id))


PROJECT_TRANSITIONS = {
    "planned": {"paused", "cancelled"},
    "ready": {"active", "paused", "cancelled"},
    "active": {"client_review", "paused", "cancelled"},
    "client_review": {"active", "completed", "paused"},
    "paused": {"planned", "active", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def project_transition(db: Session, ws, actor, project: Project, to: str, reason: str | None) -> Project:
    if to == "waive_deposit":
        if not (reason or "").strip():
            raise DomainError("reason_required", "Record why the deposit is waived or deferred.", 422)
        project.deposit_waiver_reason = reason
        audit(db, ws, actor, "project.deposit_waived", "project", project.id, reason=reason)
        refresh_project_readiness(db, project)
        return project
    if to not in PROJECT_TRANSITIONS.get(project.status, set()):
        raise DomainError("bad_transition", f"A {project.status} project cannot move to {to}.", 409)
    if to == "active" and project.status in ("ready", "paused"):
        from .delivery import content_status

        cs = content_status(db, project)
        if not cs["ready"] and not project.content_override_reason:
            if not (reason or "").strip():
                raise DomainError("content_not_ready",
                                  "Content is not ready (" + ("; ".join(cs["outstanding"]) or "no content checklist")
                                  + "). Record a reason to start anyway.", 409, {"outstanding": cs["outstanding"]})
            project.content_override_reason = reason
    if to == "completed":
        outstanding = project_financials(db, project)["outstanding_total"]
        if outstanding > 0 and not (reason or "").strip():
            raise DomainError("balance_outstanding",
                              f"{outstanding} {project.currency} is still outstanding. Record a reason to complete anyway.", 409)
    project.status = to
    project.version += 1
    audit(db, ws, actor, f"project.{to}", "project", project.id, reason=reason)
    if to == "completed":
        opp = db.get(Opportunity, project.opportunity_id)
        opp.next_action = "Review the realized economics and lessons."
        opp.version += 1
    return project


def project_financials(db: Session, project: Project) -> dict[str, Any]:
    from .delivery import accepted_changes_total

    invoices = db.scalars(select(Invoice).where(Invoice.project_id == project.id, Invoice.status != "void",
                                                Invoice.kind.in_(CONTRACT_KINDS))).all()
    issued = [i for i in invoices if i.status == "issued"]
    issued_outstanding = sum((invoice_balance(db, i)["outstanding"] for i in issued), ZERO)
    drafts = sum((i.total for i in invoices if i.status == "draft"), ZERO)
    changes = accepted_changes_total(db, project)
    agreed = project.contract_total + changes
    uninvoiced = max(agreed - sum((i.total for i in invoices), ZERO), ZERO)
    # Not yet collected = unpaid issued invoices + draft invoices + agreed value not yet invoiced.
    return {"outstanding_total": issued_outstanding + drafts + uninvoiced, "uninvoiced": uninvoiced,
            "issued_outstanding": issued_outstanding, "draft_invoices": drafts,
            "accepted_changes": changes, "agreed_total": agreed}


# --------------------------------------------------------------------------- time and expenses
def add_time(db: Session, ws, actor, payload: dict[str, Any]) -> TimeEntry:
    from .models import TIME_CATEGORIES

    cat = payload.get("category")
    if cat not in TIME_CATEGORIES:
        raise DomainError("invalid_category", "Choose a time category.", 422)
    minutes = int(payload.get("minutes") or 0)
    if minutes <= 0 or minutes > 24 * 60:
        raise DomainError("invalid_minutes", "Minutes must be between 1 and 1440.", 422)
    opp_id = payload.get("opportunity_id")
    proj_id = payload.get("project_id")
    if proj_id:
        project = db.scalar(select(Project).where(Project.id == uuid.UUID(str(proj_id)), Project.workspace_id == ws))
        if project is None:
            raise NotFound("Project")
        opp_id = opp_id or str(project.opportunity_id)
    if opp_id:
        if db.scalar(select(Opportunity.id).where(Opportunity.id == uuid.UUID(str(opp_id)), Opportunity.workspace_id == ws)) is None:
            raise NotFound("Prospect")
    if not opp_id and not proj_id:
        raise DomainError("subject_required", "Link time to a prospect or project.", 422)
    te = TimeEntry(workspace_id=ws, opportunity_id=uuid.UUID(str(opp_id)) if opp_id else None,
                   project_id=uuid.UUID(str(proj_id)) if proj_id else None, category=cat, minutes=minutes,
                   worked_on=date.fromisoformat(payload["worked_on"]) if payload.get("worked_on") else utcnow().date(),
                   note=payload.get("note"))
    db.add(te)
    db.flush()
    return te


def edit_time(db: Session, ws, actor, te: TimeEntry, minutes: int, reason: str) -> TimeEntry:
    if not (reason or "").strip():
        raise DomainError("reason_required", "Explain why the logged duration changes.", 422)
    if minutes <= 0 or minutes > 24 * 60:
        raise DomainError("invalid_minutes", "Minutes must be between 1 and 1440.", 422)
    audit(db, ws, actor, "time.edited", "time_entry", te.id, reason=reason, details={"from": te.minutes, "to": minutes})
    te.minutes, te.edit_reason = minutes, reason
    return te


def add_expense(db: Session, ws, actor, payload: dict[str, Any]) -> Expense:
    """A project expense (direct delivery cost) or a prospect-only expense (acquisition cost, even without a sale)."""
    from .models import EXPENSE_CATEGORIES

    project = opp = None
    if payload.get("project_id"):
        project = db.scalar(select(Project).where(Project.id == uuid.UUID(str(payload["project_id"])), Project.workspace_id == ws))
        if project is None:
            raise NotFound("Project")
    elif payload.get("opportunity_id"):
        opp = db.scalar(select(Opportunity).where(Opportunity.id == uuid.UUID(str(payload["opportunity_id"])),
                                                  Opportunity.workspace_id == ws))
        if opp is None:
            raise NotFound("Prospect")
    else:
        raise DomainError("subject_required", "Link the expense to a project or a prospect.", 422)
    category = payload.get("category") or "other"
    if category not in EXPENSE_CATEGORIES:
        raise DomainError("invalid_category", "Choose an expense category.", 422)
    amount = money(dec(payload.get("amount"), "amount"))
    if amount <= 0:
        raise DomainError("invalid_amount", "Expense must be positive.", 422)
    currency = payload.get("currency") or (project.currency if project else "")
    ex = Expense(workspace_id=ws, project_id=project.id if project else None,
                 opportunity_id=project.opportunity_id if project else opp.id,
                 currency=check_currency(currency), amount=amount, category=category,
                 evidence_note=(payload.get("evidence_note") or "").strip() or None,
                 description=(payload.get("description") or "").strip() or "Expense",
                 incurred_on=date.fromisoformat(payload["incurred_on"]) if payload.get("incurred_on") else utcnow().date(),
                 is_fixture=(project or opp).is_fixture)
    db.add(ex)
    db.flush()
    audit(db, ws, actor, "expense.recorded", "expense", ex.id, details={"amount": str(amount), "currency": ex.currency})
    return ex


# --------------------------------------------------------------------------- economics
def economics(db: Session, ws, project: Project) -> dict[str, Any]:
    """Contribution = net-sale receipt allocations − net-sale refunds − withheld fees − direct expenses.

    Each amount counted once; tax components are reported separately; no imputed labor is subtracted.
    """
    invoice_ids = db.scalars(select(Invoice.id).where(Invoice.project_id == project.id)).all()
    per: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    if invoice_ids:
        for pe, alloc in db.execute(
            select(PaymentEntry, PaymentAllocation).join(PaymentAllocation, PaymentAllocation.payment_entry_id == PaymentEntry.id)
            .where(PaymentAllocation.invoice_id.in_(invoice_ids), PaymentEntry.status == "verified")
        ).all():
            sign = 1 if pe.entry_type == "receipt" else -1
            per[pe.currency]["net_sale_collected"] += sign * alloc.net_sale_amount
            per[pe.currency]["tax_collected"] += sign * alloc.tax_amount
    for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.project_id == project.id, PaymentEntry.status == "verified")).all():
        per[pe.currency]["fees_withheld"] += pe.fee_amount
        if pe.entry_type == "receipt":
            per[pe.currency]["cash_received_net"] += pe.net_amount
        else:
            per[pe.currency]["cash_received_net"] -= pe.gross_amount
    # Direct delivery costs plus acquisition costs recorded on the same prospect, each counted once.
    expenses = db.scalars(select(Expense).where(Expense.workspace_id == ws, (Expense.project_id == project.id) | (
        Expense.project_id.is_(None) & (Expense.opportunity_id == project.opportunity_id)))).all()
    for ex in expenses:
        per[ex.currency]["direct_expenses"] += ex.amount
    minutes = db.scalar(select(func.coalesce(func.sum(TimeEntry.minutes), 0)).where(
        TimeEntry.workspace_id == ws,
        (TimeEntry.project_id == project.id) | (TimeEntry.opportunity_id == project.opportunity_id),
    )) or 0
    by_cat = dict(db.execute(select(TimeEntry.category, func.sum(TimeEntry.minutes)).where(
        TimeEntry.workspace_id == ws,
        (TimeEntry.project_id == project.id) | (TimeEntry.opportunity_id == project.opportunity_id),
    ).group_by(TimeEntry.category)).all())
    hours = Decimal(minutes) / 60
    out_curr = {}
    for cur, v in per.items():
        contribution = v["net_sale_collected"] - v["fees_withheld"] - v["direct_expenses"]
        out_curr[cur] = {
            "net_sale_collected": money_str(v["net_sale_collected"]), "tax_collected_separately": money_str(v["tax_collected"]),
            "fees_withheld": money_str(v["fees_withheld"]), "direct_expenses": money_str(v["direct_expenses"]),
            "cash_received_net": money_str(v["cash_received_net"]),
            "contribution": money_str(contribution),
            "effective_hourly_contribution": money_str(contribution / hours) if hours > 0 else None,
        }
    warnings = []
    if minutes == 0:
        warnings.append("No time logged: effective hourly contribution is unknown.")
    if not expenses:
        warnings.append("No direct expenses recorded. If there were none, this is fine; otherwise contribution is overstated.")
    if len(out_curr) > 1:
        warnings.append("Several currencies: totals are shown separately and never summed.")
    fin = project_financials(db, project)
    return {
        "currency_results": out_curr, "hours": str(hours.quantize(Decimal("0.01"))), "minutes_by_category": by_cat,
        "contract_total": str(project.contract_total), "currency": project.currency,
        "accepted_changes": money_str(fin["accepted_changes"]), "agreed_total": money_str(fin["agreed_total"]),
        "outstanding_total": money_str(fin["outstanding_total"]), "uninvoiced": money_str(fin["uninvoiced"]), "issued_outstanding": money_str(fin["issued_outstanding"]), "draft_invoices": money_str(fin["draft_invoices"]),
        "deposit": {k: (money_str(v) if isinstance(v, Decimal) else v) for k, v in deposit_status(db, project).items()},
        "basis": "Contribution before fixed overhead, income tax and imputed owner compensation. Hours include acquisition and delivery time linked to this prospect/project, each entry once.",
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- reconciliation (Phase 4)
def reverse_payment(db: Session, ws, actor, pe: PaymentEntry, reason: str | None) -> PaymentEntry:
    """A verified entry that did not hold (returned transfer, chargeback, recorded in error) stays in the ledger as reversed.

    Its allocations stop counting toward settlement and contribution; nothing is deleted.
    """
    if pe.status != "verified":
        raise DomainError("bad_transition", "Only a verified entry can be reversed. Reject an unverified one instead.", 409)
    if not (reason or "").strip():
        raise DomainError("reason_required", "Explain why the entry is reversed (e.g. transfer returned by the bank).", 422)
    pe.status, pe.reversed_at, pe.reversed_by, pe.reversal_reason = "reversed", utcnow(), actor, reason.strip()
    audit(db, ws, actor, "payment.reversed", "payment_entry", pe.id, reason=reason)
    _refresh_for_payment(db, pe)
    for inv_id in db.scalars(select(PaymentAllocation.invoice_id).where(PaymentAllocation.payment_entry_id == pe.id)).all():
        refresh_project_readiness(db, db.get(Project, db.get(Invoice, inv_id).project_id))
    return pe


def void_invoice(db: Session, ws, actor, inv: Invoice, reason: str | None) -> Invoice:
    if inv.status == "void":
        raise DomainError("bad_transition", "This invoice is already void.", 409)
    if not (reason or "").strip():
        raise DomainError("reason_required", "Explain why the invoice is voided.", 422)
    has_alloc = db.scalar(select(func.count()).select_from(PaymentAllocation).join(
        PaymentEntry, PaymentEntry.id == PaymentAllocation.payment_entry_id).where(
        PaymentAllocation.invoice_id == inv.id, PaymentEntry.status == "verified")) or 0
    if has_alloc:
        raise DomainError("invoice_has_payments",
                          "Verified payments are allocated to this invoice. Record a refund or reverse the payment instead.", 409)
    inv.status, inv.void_reason, inv.voided_at = "void", reason.strip(), utcnow()  # its number stays used
    audit(db, ws, actor, "invoice.voided", "invoice", inv.id, reason=reason, details={"invoice_no": inv.invoice_no})
    refresh_project_readiness(db, db.get(Project, inv.project_id))
    return inv


def reconciliation(db: Session, ws) -> dict[str, Any]:
    """Per-currency ledger reconciliation. Every figure is derived from ledger rows; currencies are never summed."""
    cur: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    unallocated = []
    for pe in db.scalars(select(PaymentEntry).where(PaymentEntry.workspace_id == ws)).all():
        c = cur[pe.currency]
        if pe.status != "verified":
            c[f"{pe.status}_count"] += 1
            continue
        allocated = Decimal(db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
            PaymentAllocation.payment_entry_id == pe.id)) or 0)
        if pe.entry_type == "receipt":
            c["receipts_gross"] += pe.gross_amount
            c["receipts_allocated"] += allocated
        else:
            c["refunds_gross"] += pe.gross_amount
            c["refunds_allocated"] += allocated
        c["fees_withheld"] += pe.fee_amount
        c["net_cash"] += pe.net_amount if pe.entry_type == "receipt" else -(pe.gross_amount + pe.fee_amount)
        if pe.gross_amount - allocated > 0:
            unallocated.append({"id": str(pe.id), "entry_type": pe.entry_type, "currency": pe.currency,
                                "unallocated": money_str(pe.gross_amount - allocated), "received_on": pe.received_on.isoformat(),
                                "reference": pe.reference, "project_id": str(pe.project_id) if pe.project_id else None})
    overdue = []
    today = utcnow().date()
    for inv in db.scalars(select(Invoice).where(Invoice.workspace_id == ws, Invoice.status == "issued")).all():
        bal = invoice_balance(db, inv)
        c = cur[inv.currency]
        c["invoiced_total"] += inv.total
        c["invoices_settled"] += bal["settled"]
        c["invoices_outstanding"] += bal["outstanding"]
        if bal["outstanding"] > 0 and inv.due_on and inv.due_on < today:
            overdue.append({"invoice_no": inv.invoice_no, "currency": inv.currency, "outstanding": money_str(bal["outstanding"]),
                            "due_on": inv.due_on.isoformat(), "project_id": str(inv.project_id)})
    out = {}
    for code, c in cur.items():
        # Allocations are the only link between ledger and invoices, so these two figures must agree.
        expected = c["receipts_allocated"] - c["refunds_allocated"]
        out[code] = {k: (money_str(v) if not k.endswith("_count") else int(v)) for k, v in c.items()} | {
            "balanced": expected == c["invoices_settled"],
            "check": f"receipts allocated − refunds allocated = {money_str(expected)}; invoices settled = {money_str(c['invoices_settled'])}",
        }
    return {"currencies": out, "unallocated": unallocated, "overdue": overdue,
            "basis": "Gross settlement − withheld fees = net received for receipts. A refund's cash effect is its gross plus any "
                     "fee you paid to send it. Unverified, rejected and reversed entries are listed but never counted."}
