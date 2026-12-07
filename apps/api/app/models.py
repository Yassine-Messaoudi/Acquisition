"""Persistence models. Business rules live in the domain service modules.

Conventions: UUID keys, timestamptz, NUMERIC money (Decimal), NULL means unknown.
Every business record carries workspace_id; services always filter on the
session's workspace.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, IdMixin, utcnow

UUIDT = PGUUID(as_uuid=True)
MONEY = Numeric(14, 2)


def ws_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUIDT, ForeignKey("workspaces.id"), nullable=False, index=True)


# --------------------------------------------------------------------------- identity
class Workspace(IdMixin, Base):
    __tablename__ = "workspaces"
    name: Mapped[str] = mapped_column(String(200))


class User(IdMixin, Base):
    __tablename__ = "users"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="owner")


class UserSession(IdMixin, Base):
    __tablename__ = "sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginAttempt(IdMixin, Base):
    __tablename__ = "login_attempts"
    email: Mapped[str] = mapped_column(String(320), index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean)


class AuditEvent(IdMixin, Base):
    __tablename__ = "audit_events"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, index=True)
    entity_version: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class IdempotencyReceipt(IdMixin, Base):
    __tablename__ = "api_idempotency_receipts"
    __table_args__ = (UniqueConstraint("workspace_id", "operation", "idempotency_key"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    operation: Mapped[str] = mapped_column(String(80))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


# --------------------------------------------------------------------------- operator setup
class SenderBusiness(IdMixin, Base):
    __tablename__ = "sender_businesses"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    legal_name: Mapped[str | None] = mapped_column(String(200))
    trading_name: Mapped[str | None] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(2))
    from_name: Mapped[str | None] = mapped_column(String(200))
    from_email: Mapped[str | None] = mapped_column(String(320))
    reply_to: Mapped[str | None] = mapped_column(String(320))
    postal_address: Mapped[str | None] = mapped_column(Text)
    privacy_url: Mapped[str | None] = mapped_column(Text)
    global_pause: Mapped[bool] = mapped_column(Boolean, default=False)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class PaymentReadiness(IdMixin, Base):
    __tablename__ = "payment_readiness"
    __table_args__ = (
        CheckConstraint("status in ('unverified','setup_in_progress','verified','suspended')", name="payment_readiness_status"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="unverified")
    accepted_activity: Mapped[str | None] = mapped_column(Text)
    invoice_identity: Mapped[str | None] = mapped_column(Text)
    receiving_method: Mapped[str | None] = mapped_column(Text)
    payment_instructions: Mapped[str | None] = mapped_column(Text)
    fees_note: Mapped[str | None] = mapped_column(Text)
    withdrawal_path: Mapped[str | None] = mapped_column(Text)
    tax_note: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


class MarketRulePack(IdMixin, Base):
    __tablename__ = "market_rule_packs"
    __table_args__ = (UniqueConstraint("workspace_id", "jurisdiction", "channel", "version_label"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    jurisdiction: Mapped[str] = mapped_column(String(2))
    channel: Mapped[str] = mapped_column(String(20), default="email")
    version_label: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|paused
    allowed_bases: Mapped[list[str]] = mapped_column(JSONB)
    required_fields: Mapped[list[str]] = mapped_column(JSONB)
    allows_follow_up: Mapped[bool] = mapped_column(Boolean, default=True)
    summary: Mapped[str] = mapped_column(Text)
    source_refs: Mapped[list[str]] = mapped_column(JSONB)
    reviewed_by: Mapped[str] = mapped_column(String(200))
    reviewed_at: Mapped[date] = mapped_column(Date)
    review_due: Mapped[date] = mapped_column(Date)


# --------------------------------------------------------------------------- sources & imports
class SourcePolicy(IdMixin, Base):
    __tablename__ = "source_policies"
    __table_args__ = (
        CheckConstraint("status in ('approved','restricted','unknown','prohibited')", name="source_policy_status"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    name: Mapped[str] = mapped_column(String(200))
    publisher: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(40))  # csv_file|manual|owner_supplied|official_open_data
    jurisdiction: Mapped[str | None] = mapped_column(String(2))
    terms_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="unknown")
    perm_retention: Mapped[str] = mapped_column(String(10), default="unknown")  # yes|no|unknown
    perm_enrichment: Mapped[str] = mapped_column(String(10), default="unknown")
    perm_export: Mapped[str] = mapped_column(String(10), default="unknown")
    perm_prospecting: Mapped[str] = mapped_column(String(10), default="unknown")
    allowed_fields: Mapped[list[str] | None] = mapped_column(JSONB)
    attribution: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[date | None] = mapped_column(Date)
    reviewer: Mapped[str | None] = mapped_column(String(200))
    review_due: Mapped[date | None] = mapped_column(Date)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ImportBatch(IdMixin, Base):
    __tablename__ = "import_batches"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    source_policy_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("source_policies.id"))
    filename: Mapped[str] = mapped_column(String(300))
    checksum: Mapped[str] = mapped_column(String(64))
    encoding: Mapped[str] = mapped_column(String(30))
    mapping: Mapped[dict[str, str]] = mapped_column(JSONB)
    mapping_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="previewed")  # previewed|committed
    counts: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportRow(IdMixin, Base):
    __tablename__ = "import_rows"
    __table_args__ = (UniqueConstraint("batch_id", "row_number"),)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("import_batches.id"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    normalized: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    identity_key: Mapped[str | None] = mapped_column(String(400))
    outcome: Mapped[str] = mapped_column(String(20))  # new|updated|skipped|conflicting|rejected
    messages: Mapped[list[str]] = mapped_column(JSONB, default=list)
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    candidate_location_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    resolution: Mapped[str | None] = mapped_column(String(20))  # created_new|linked_existing|ignored
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportMappingProfile(IdMixin, Base):
    """A saved column mapping, reapplied when a file with the same header set is uploaded."""
    __tablename__ = "import_mapping_profiles"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    name: Mapped[str] = mapped_column(String(120))
    header_signature: Mapped[str] = mapped_column(String(64), index=True)
    headers: Mapped[list[str]] = mapped_column(JSONB)
    mapping: Mapped[dict[str, str]] = mapped_column(JSONB)
    default_country: Mapped[str | None] = mapped_column(String(2))
    source_policy_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("source_policies.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


# --------------------------------------------------------------------------- businesses
class Company(IdMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        Index(
            "uq_company_registry",
            "workspace_id", "country", "registry_name", "registry_id",
            unique=True, postgresql_where=text("registry_id IS NOT NULL"),
        ),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    legal_name: Mapped[str] = mapped_column(String(300))
    country: Mapped[str] = mapped_column(String(2))
    legal_form: Mapped[str | None] = mapped_column(String(100))
    registry_name: Mapped[str | None] = mapped_column(String(60))
    registry_id: Mapped[str | None] = mapped_column(String(60))
    operating_status: Mapped[str | None] = mapped_column(String(40))
    financial_research_status: Mapped[str] = mapped_column(String(30), default="not_searched")
    financial_research_note: Mapped[str | None] = mapped_column(Text)
    source_policy_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("source_policies.id"))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Location(IdMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        Index(
            "uq_location_establishment",
            "workspace_id", "establishment_registry", "establishment_id",
            unique=True, postgresql_where=text("establishment_id IS NOT NULL"),
        ),
        CheckConstraint(
            "website_status in ('not_searched','no_link_in_source','search_found_none','social_or_booking_only',"
            "'independent_site_found','owner_confirmed_none','verified_problem')",
            name="location_website_status",
        ),
        Index("uq_location_osm_ref", "workspace_id", "osm_ref", unique=True, postgresql_where=text("osm_ref IS NOT NULL")),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("companies.id"), index=True)
    trading_name: Mapped[str] = mapped_column(String(300))
    establishment_registry: Mapped[str | None] = mapped_column(String(60))
    establishment_id: Mapped[str | None] = mapped_column(String(60))
    address: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(String(20))
    locality: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(2))
    phone: Mapped[str | None] = mapped_column(String(60))
    activity: Mapped[str | None] = mapped_column(String(200))
    website_url: Mapped[str | None] = mapped_column(Text)
    website_status: Mapped[str] = mapped_column(String(40), default="not_searched")
    website_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str | None] = mapped_column(String(60))
    # Map position and OpenStreetMap element (e.g. "node/123") when the place was added from the map.
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    osm_ref: Mapped[str | None] = mapped_column(String(40))
    # A separate mobile number and the opening hours, as OpenStreetMap lists them (used for WhatsApp).
    mobile: Mapped[str | None] = mapped_column(String(60))
    opening_hours: Mapped[str | None] = mapped_column(Text)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Contact(IdMixin, Base):
    __tablename__ = "contacts"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("companies.id"), index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("locations.id"))
    name: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    email_key: Mapped[str | None] = mapped_column(String(320), index=True)
    phone: Mapped[str | None] = mapped_column(String(60))
    jurisdiction: Mapped[str | None] = mapped_column(String(2))
    timezone: Mapped[str | None] = mapped_column(String(60))
    language: Mapped[str | None] = mapped_column(String(5))
    source_policy_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("source_policies.id"))
    source_note: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Evidence(IdMixin, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        Index("ix_evidence_subject", "subject_type", "subject_id", "claim_type"),
        CheckConstraint("kind in ('fact','owner_statement','operator_observation','assumption')", name="evidence_kind"),
        CheckConstraint("reuse_status in ('approved','restricted','unknown')", name="evidence_reuse"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    subject_type: Mapped[str] = mapped_column(String(20))  # company|location|contact
    subject_id: Mapped[uuid.UUID] = mapped_column(UUIDT)
    claim_type: Mapped[str] = mapped_column(String(60))
    value: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(30))
    source_policy_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("source_policies.id"))
    source_url: Mapped[str | None] = mapped_column(Text)
    source_location: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_period: Mapped[str | None] = mapped_column(String(60))
    language: Mapped[str | None] = mapped_column(String(5))
    reuse_status: Mapped[str] = mapped_column(String(20), default="unknown")
    excerpt: Mapped[str | None] = mapped_column(Text)
    verification_state: Mapped[str] = mapped_column(String(20), default="unverified")  # unverified|verified|rejected
    conflict_group: Mapped[str | None] = mapped_column(String(80))
    origin_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    import_row_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class TurnoverObservation(IdMixin, Base):
    __tablename__ = "turnover_observations"
    __table_args__ = (
        CheckConstraint(
            "(value_kind = 'exact' AND amount IS NOT NULL AND lower_amount IS NULL AND upper_amount IS NULL) OR "
            "(value_kind = 'reported_range' AND amount IS NULL AND lower_amount IS NOT NULL AND upper_amount IS NOT NULL "
            "AND lower_amount <= upper_amount)",
            name="turnover_value_shape",
        ),
        CheckConstraint("perimeter in ('legal_entity','consolidated_group','establishment','service_line')", name="turnover_perimeter"),
        CheckConstraint("perimeter <> 'establishment' OR location_id IS NOT NULL", name="turnover_establishment_location"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("companies.id"), index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("locations.id"))
    perimeter: Mapped[str] = mapped_column(String(30))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    tax_basis: Mapped[str] = mapped_column(String(20))
    value_kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    lower_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    upper_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    evidence_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("evidence.id"))
    status: Mapped[str] = mapped_column(String(20), default="known")
    assessment: Mapped[str] = mapped_column(String(30))
    origin_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, index=True)  # reposts of one filing share this
    origin_reference: Mapped[str | None] = mapped_column(String(300))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RevenueScenario(IdMixin, Base):
    """Planning scenario from explicit inputs. Never measured turnover and never an input to pricing.

    Rows are immutable; an edit saves a new row that points at the one it replaces.
    """
    __tablename__ = "revenue_scenarios"
    __table_args__ = (
        CheckConstraint("result_status in ('computed_scenario','insufficient_inputs','invalid')", name="scenario_status"),
        CheckConstraint("perimeter in ('legal_entity','consolidated_group','establishment','service_line')", name="scenario_perimeter"),
        CheckConstraint(
            "(result_status = 'computed_scenario' AND low_output IS NOT NULL AND base_output IS NOT NULL AND high_output IS NOT NULL "
            "AND low_output <= base_output AND base_output <= high_output) OR "
            "(result_status <> 'computed_scenario' AND low_output IS NULL AND base_output IS NULL AND high_output IS NULL)",
            name="scenario_outputs",
        ),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("companies.id"), index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("locations.id"))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("revenue_scenarios.id"))
    label: Mapped[str | None] = mapped_column(String(200))
    model: Mapped[str] = mapped_column(String(40))
    model_version: Mapped[str] = mapped_column(String(30))
    perimeter: Mapped[str] = mapped_column(String(30))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    tax_basis: Mapped[str] = mapped_column(String(20))
    parameters: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    dependency_note: Mapped[str | None] = mapped_column(Text)
    low_output: Mapped[Decimal | None] = mapped_column(MONEY)
    base_output: Mapped[Decimal | None] = mapped_column(MONEY)
    high_output: Mapped[Decimal | None] = mapped_column(MONEY)
    result_status: Mapped[str] = mapped_column(String(30))
    evidence_strength: Mapped[str] = mapped_column(String(30))
    limitations: Mapped[list[str]] = mapped_column(JSONB, default=list)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


# --------------------------------------------------------------------------- opportunities & qualification
class Opportunity(IdMixin, Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        Index("ix_opp_ws_stage_next", "workspace_id", "sales_stage", "next_action_due"),
        CheckConstraint(
            "research_state in ('unreviewed','researching','sufficient','needs_update','archived')", name="opp_research_state"
        ),
        CheckConstraint(
            "sales_stage in ('research','qualified','contacted','replied','discovery','proposal_sent','won','lost','archived')",
            name="opp_sales_stage",
        ),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    company_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("companies.id"), index=True)
    location_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("locations.id"), index=True)
    primary_contact_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("contacts.id"))
    research_state: Mapped[str] = mapped_column(String(20), default="unreviewed")
    sales_stage: Mapped[str] = mapped_column(String(20), default="research")
    acquisition_channel: Mapped[str] = mapped_column(String(40), default="direct_local")
    playbook: Mapped[str | None] = mapped_column(String(40))
    observed_problem: Mapped[str | None] = mapped_column(Text)
    fit_assessment: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    purchase_intent: Mapped[str] = mapped_column(String(20), default="unknown")  # unknown|observed|owner_confirmed|conflicting
    purchase_intent_note: Mapped[str | None] = mapped_column(Text)
    declared_budget_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    declared_budget_currency: Mapped[str | None] = mapped_column(String(3))
    declared_budget_note: Mapped[str | None] = mapped_column(Text)
    next_action: Mapped[str | None] = mapped_column(Text)
    next_action_due: Mapped[date | None] = mapped_column(Date)
    loss_reason: Mapped[str | None] = mapped_column(Text)
    first_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Business scale is a separate, non-monetary dimension; it never implies budget or intent.
    scale_state: Mapped[str] = mapped_column(String(20), default="unknown", server_default="unknown")  # unknown|observed|owner_confirmed|conflicting
    scale_note: Mapped[str | None] = mapped_column(Text)
    scale_evidence_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    # Operator overrides of rubric components: {key: {awarded, reason, by, at}}; reapplied on recalculation.
    qualification_overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    erasure_reason: Mapped[str | None] = mapped_column(Text)
    # Set when the business asked not to be contacted (by phone, in person or otherwise); permanent.
    do_not_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The link to the example website the owner made for this business, used in WhatsApp messages.
    example_link: Mapped[str | None] = mapped_column(String(500))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


CONTACT_CHANNELS = ("phone", "visit", "sms", "whatsapp", "social", "other")
CONTACT_OUTCOMES = ("no_answer", "left_message", "call_back", "interested", "not_interested", "do_not_contact", "other")


class ContactLog(IdMixin, Base):
    """A conversation or attempt outside the app's email: a call, a visit to the shop, a text message."""
    __tablename__ = "contact_logs"
    __table_args__ = (
        CheckConstraint("channel in ('phone','visit','sms','whatsapp','social','other')", name="contact_log_channel"),
        CheckConstraint("direction in ('outbound','inbound')", name="contact_log_direction"),
        CheckConstraint("outcome in ('no_answer','left_message','call_back','interested','not_interested',"
                        "'do_not_contact','other')", name="contact_log_outcome"),
        Index("ix_contact_log_opp", "opportunity_id", "happened_at"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("contacts.id"))
    channel: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    outcome: Mapped[str] = mapped_column(String(20))
    spoke_with: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    follow_up_on: Mapped[date | None] = mapped_column(Date)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("users.id"))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class MessageTemplate(IdMixin, Base):
    """A WhatsApp message the owner reuses. Placeholders: {business} {city} {example_link} {my_name}."""
    __tablename__ = "message_templates"
    __table_args__ = (
        CheckConstraint("language in ('en','fr','de')", name="message_template_language"),
        CheckConstraint("step in ('first','follow_up')", name="message_template_step"),
        CheckConstraint("channel in ('whatsapp')", name="message_template_channel"),
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    name: Mapped[str] = mapped_column(String(80))
    channel: Mapped[str] = mapped_column(String(20), default="whatsapp")
    language: Mapped[str] = mapped_column(String(2))
    step: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QualificationRun(IdMixin, Base):
    __tablename__ = "qualification_runs"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    rubric_version: Mapped[str] = mapped_column(String(20))
    components: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    total_points: Mapped[int] = mapped_column(Integer)
    max_points: Mapped[int] = mapped_column(Integer)
    evidence_coverage: Mapped[str] = mapped_column(String(40))
    next_action: Mapped[str] = mapped_column(Text)
    override_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


# --------------------------------------------------------------------------- pricing
class PriceBook(IdMixin, Base):
    __tablename__ = "price_books"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))


class PriceBookVersion(IdMixin, Base):
    __tablename__ = "price_book_versions"
    __table_args__ = (UniqueConstraint("price_book_id", "version_no"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    price_book_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("price_books.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    internal_hourly_cost: Mapped[Decimal] = mapped_column(MONEY)
    contingency_fraction: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    target_margin_fraction: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    payment_fee_fraction: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    # Processor fee charged on a tax-inclusive amount: multiplier on the fee fraction (1 + tax rate). 1 = fee on the net price.
    payment_fee_base_multiplier: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("1"), server_default=text("1"))
    price_step: Mapped[Decimal] = mapped_column(MONEY)
    default_acquisition_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    deposit_fraction: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    tax_treatment: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class PriceBookItem(IdMixin, Base):
    __tablename__ = "price_book_items"
    __table_args__ = (UniqueConstraint("version_id", "item_key"),)
    version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("price_book_versions.id"), index=True)
    item_key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20))  # package|addon|care
    # Why this item changes the price: pages|languages|content|integration|accessibility|migration|support|urgency|other
    price_reason: Mapped[str | None] = mapped_column(String(30))
    list_price: Mapped[Decimal] = mapped_column(MONEY)
    est_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    fixed_cost: Mapped[Decimal] = mapped_column(MONEY)
    is_example: Mapped[bool] = mapped_column(Boolean, default=True)


class QuoteVersion(IdMixin, Base):
    __tablename__ = "quote_versions"
    __table_args__ = (UniqueConstraint("opportunity_id", "version_no"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    price_book_version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("price_book_versions.id"))
    calc_version: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved|superseded
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    scope_price: Mapped[Decimal] = mapped_column(MONEY)
    price_floor: Mapped[Decimal] = mapped_column(MONEY)
    discount_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    discount_reason: Mapped[str | None] = mapped_column(Text)
    final_price: Mapped[Decimal] = mapped_column(MONEY)
    margin_fraction_at_final: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    below_floor_override: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(String(40))
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class QuoteItem(IdMixin, Base):
    __tablename__ = "quote_items"
    quote_version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("quote_versions.id"), index=True)
    item_key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    unit_price: Mapped[Decimal] = mapped_column(MONEY)
    hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    fixed_cost: Mapped[Decimal] = mapped_column(MONEY)
    line_total: Mapped[Decimal] = mapped_column(MONEY)
    __table_args__ = (CheckConstraint("quantity >= 0 AND hours >= 0 AND fixed_cost >= 0", name="quote_item_nonneg"),)


# --------------------------------------------------------------------------- outreach permissions
class ContactPermission(IdMixin, Base):
    __tablename__ = "contact_permissions"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"), index=True)
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    channel: Mapped[str] = mapped_column(String(20), default="email")
    purpose: Mapped[str] = mapped_column(String(40))  # commercial_prospecting|requested_proposal|service_delivery
    jurisdictions: Mapped[list[str]] = mapped_column(JSONB)
    basis: Mapped[str] = mapped_column(String(50))
    basis_evidence: Mapped[str | None] = mapped_column(Text)
    professional_role: Mapped[str | None] = mapped_column(String(200))
    relevance_explanation: Mapped[str | None] = mapped_column(Text)
    source_notice_version: Mapped[str | None] = mapped_column(String(40))
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class EligibilityReview(IdMixin, Base):
    __tablename__ = "eligibility_reviews"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(40))
    step: Mapped[str] = mapped_column(String(20))
    rule_pack_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    rule_pack_version: Mapped[str | None] = mapped_column(String(40))
    decision: Mapped[str] = mapped_column(String(20))  # eligible|blocked|needs_review
    reason_codes: Mapped[list[str]] = mapped_column(JSONB)
    explanations: Mapped[list[str]] = mapped_column(JSONB)
    inputs_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Suppression(IdMixin, Base):
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("workspace_id", "sender_business_id", "email_key"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    email_key: Mapped[str] = mapped_column(String(320))
    scope: Mapped[str] = mapped_column(String(30), default="all_marketing")
    reason: Mapped[str] = mapped_column(String(40))
    source_event: Mapped[str | None] = mapped_column(Text)


class UnsubscribeToken(IdMixin, Base):
    __tablename__ = "unsubscribe_tokens"
    # One random token per rendered message version; only its SHA-256 hash is stored.
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"), index=True)
    email_key: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------------- messages
class Thread(IdMixin, Base):
    __tablename__ = "threads"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"))
    subject: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|awaiting_response|closed
    automation_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    last_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Draft(IdMixin, Base):
    __tablename__ = "drafts"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"))
    thread_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("threads.id"))
    step: Mapped[str] = mapped_column(String(20), default="initial")  # initial|follow_up|reply
    purpose: Mapped[str] = mapped_column(String(40), default="commercial_prospecting")
    template_key: Mapped[str] = mapped_column(String(60))
    language: Mapped[str] = mapped_column(String(5))
    fields: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    follow_up_delay_days: Mapped[int | None] = mapped_column(Integer)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class MessageVersion(IdMixin, Base):
    __tablename__ = "message_versions"
    __table_args__ = (UniqueConstraint("draft_id", "version_no"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    draft_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("drafts.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    from_header: Mapped[str] = mapped_column(Text)
    reply_to: Mapped[str | None] = mapped_column(Text)
    recipient_email: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str] = mapped_column(Text)
    template_key: Mapped[str] = mapped_column(String(60))
    language: Mapped[str] = mapped_column(String(5))
    offer_key: Mapped[str | None] = mapped_column(Text)
    evidence_ids: Mapped[list[str]] = mapped_column(JSONB)
    sentence_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))


class MessageApproval(IdMixin, Base):
    __tablename__ = "message_approvals"
    message_version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("message_versions.id"), index=True)
    approved_by: Mapped[uuid.UUID] = mapped_column(UUIDT)
    content_hash: Mapped[str] = mapped_column(String(64))
    eligibility_review_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidation_reason: Mapped[str | None] = mapped_column(Text)


SEND_STATES = (
    "needs_review", "scheduled", "claimed", "dispatching", "accepted_by_transport",
    "rejected_retryable", "rejected_permanent", "delivery_unknown", "canceled",
)


class SendIntent(IdMixin, Base):
    __tablename__ = "send_intents"
    __table_args__ = (
        UniqueConstraint("workspace_id", "logical_send_key"),
        Index("ix_send_intents_runnable", "state", "scheduled_for"),
        CheckConstraint("state in (" + ",".join(f"'{s}'" for s in SEND_STATES) + ")", name="send_intent_state"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    logical_send_key: Mapped[str] = mapped_column(String(200), nullable=False)
    draft_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("drafts.id"))
    thread_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("threads.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("contacts.id"), index=True)
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    approved_version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("message_versions.id"), nullable=False)
    approval_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("message_approvals.id"), nullable=False)
    step: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(30))
    state_reason: Mapped[str | None] = mapped_column(Text)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recipient_timezone: Mapped[str] = mapped_column(String(60))
    message_id_header: Mapped[str] = mapped_column(String(300))
    attempts_count: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(120))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resend_of_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("campaigns.id"), index=True)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SendIntentHistory(IdMixin, Base):
    __tablename__ = "send_intent_history"
    intent_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("send_intents.id"), index=True)
    from_state: Mapped[str | None] = mapped_column(String(30))
    to_state: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(Text)
    message_version_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class SendAttempt(IdMixin, Base):
    __tablename__ = "send_attempts"
    __table_args__ = (UniqueConstraint("intent_id", "attempt_no"),)
    intent_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("send_intents.id"), index=True)
    attempt_no: Mapped[int] = mapped_column(Integer)
    transport: Mapped[str] = mapped_column(String(40))
    phase: Mapped[str] = mapped_column(String(30))  # prepared|connecting|envelope|transmitting|completed
    outcome: Mapped[str | None] = mapped_column(String(30))
    smtp_code: Mapped[int | None] = mapped_column(Integer)
    enhanced_code: Mapped[str | None] = mapped_column(String(20))
    response: Mapped[str | None] = mapped_column(Text)
    mime: Mapped[str] = mapped_column(Text)
    message_id_header: Mapped[str] = mapped_column(String(300), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InboundMessage(IdMixin, Base):
    __tablename__ = "inbound_messages"
    __table_args__ = (UniqueConstraint("workspace_id", "account", "mailbox", "uid_validity", "uid",
                                       name="uq_inbound_mailbox_coordinates"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    thread_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("threads.id"), index=True)
    account: Mapped[str] = mapped_column(String(320), default="", server_default="")  # IMAP user@host; '' = dev fixture
    mailbox: Mapped[str] = mapped_column(String(120))
    uid_validity: Mapped[int] = mapped_column(BigInteger)  # IMAP values are unsigned 32-bit
    uid: Mapped[int] = mapped_column(BigInteger)
    report_type: Mapped[str | None] = mapped_column(String(40))  # delivery-status|feedback-report|None
    authentication_results: Mapped[str | None] = mapped_column(Text)
    message_id_header: Mapped[str | None] = mapped_column(String(300))
    in_reply_to: Mapped[str | None] = mapped_column(String(300))
    references: Mapped[str | None] = mapped_column(Text)
    from_email: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    auto_submitted: Mapped[str | None] = mapped_column(String(60))
    classification: Mapped[str] = mapped_column(String(30))
    # human_reply|auto_reply|bounce|interested|declined|opt_out|needs_matching
    match_method: Mapped[str] = mapped_column(String(30))  # in_reply_to|sender_address|unmatched
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------- Phase 3: production mail
class MailTransport(IdMixin, Base):
    """Provider SMTP/IMAP settings for one sender. Passwords are encrypted at rest and never returned by the API."""
    __tablename__ = "mail_transports"
    __table_args__ = (
        UniqueConstraint("sender_business_id"),
        CheckConstraint("smtp_security in ('starttls','tls','none')", name="mail_transport_smtp_security"),
        CheckConstraint("imap_security in ('starttls','tls','none')", name="mail_transport_imap_security"),
        CheckConstraint("sender_daily_limit >= 0 and domain_daily_limit >= 0 and workspace_daily_limit >= 0 "
                        "and min_interval_seconds >= 0", name="mail_transport_limits"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    smtp_host: Mapped[str | None] = mapped_column(String(253))
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_security: Mapped[str] = mapped_column(String(10), default="starttls")
    smtp_username: Mapped[str | None] = mapped_column(String(320))
    smtp_password_enc: Mapped[str | None] = mapped_column(Text)
    imap_host: Mapped[str | None] = mapped_column(String(253))
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    imap_security: Mapped[str] = mapped_column(String(10), default="tls")
    imap_username: Mapped[str | None] = mapped_column(String(320))
    imap_password_enc: Mapped[str | None] = mapped_column(Text)
    imap_mailbox: Mapped[str] = mapped_column(String(120), default="INBOX")
    dkim_selector: Mapped[str | None] = mapped_column(String(63))
    controlled_test_recipient: Mapped[str | None] = mapped_column(String(320))
    provider_daily_limit: Mapped[int | None] = mapped_column(Integer)
    sender_daily_limit: Mapped[int] = mapped_column(Integer, default=10)
    domain_daily_limit: Mapped[int] = mapped_column(Integer, default=3)
    workspace_daily_limit: Mapped[int] = mapped_column(Integer, default=20)
    min_interval_seconds: Mapped[int] = mapped_column(Integer, default=120)
    complaint_pause_threshold: Mapped[int] = mapped_column(Integer, default=1)
    live_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    live_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_enabled_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ReadinessCheck(IdMixin, Base):
    """One sender-readiness check result. Valid only for the configuration fingerprint it was run against."""
    __tablename__ = "sender_readiness_checks"
    __table_args__ = (
        CheckConstraint("kind in ('smtp','imap','dns','auth_test')", name="readiness_kind"),
        CheckConstraint("status in ('pass','warn','fail','unknown','pending')", name="readiness_status"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    config_fingerprint: Mapped[str] = mapped_column(String(64))
    test_message_id: Mapped[str | None] = mapped_column(String(300), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class MailboxSyncState(IdMixin, Base):
    __tablename__ = "mailbox_sync_states"
    __table_args__ = (UniqueConstraint("workspace_id", "account", "mailbox"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    account: Mapped[str] = mapped_column(String(320))
    mailbox: Mapped[str] = mapped_column(String(120))
    uid_validity: Mapped[int | None] = mapped_column(BigInteger)
    last_uid: Mapped[int] = mapped_column(BigInteger, default=0)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    rescans: Mapped[int] = mapped_column(Integer, default=0)


DELIVERY_EVENT_KINDS = ("bounce_hard", "bounce_soft", "bounce_policy", "bounce_other", "delayed", "complaint", "auto_reply", "human_reply",
                        "unsubscribed", "unmatched_report")


class DeliveryEvent(IdMixin, Base):
    """Downstream events, kept apart from the transmission state of a send intent."""
    __tablename__ = "delivery_events"
    __table_args__ = (
        CheckConstraint("kind in (" + ",".join(f"'{k}'" for k in DELIVERY_EVENT_KINDS) + ")", name="delivery_event_kind"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    intent_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("send_intents.id"), index=True)
    attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("send_attempts.id"))
    inbound_message_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("inbound_messages.id"))
    kind: Mapped[str] = mapped_column(String(20))
    recipient_key: Mapped[str | None] = mapped_column(String(320), index=True)
    status_code: Mapped[str | None] = mapped_column(String(20))
    diagnostic: Mapped[str | None] = mapped_column(Text)
    trusted: Mapped[bool] = mapped_column(Boolean, default=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Campaign(IdMixin, Base):
    """A bounded, operator-approved set of frozen drafts. Approval never extends to drafts added later."""
    __tablename__ = "campaigns"
    __table_args__ = (
        CheckConstraint("status in ('draft','approved','paused','completed','canceled')", name="campaign_status"),
        CheckConstraint("daily_cap > 0", name="campaign_daily_cap"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    sender_business_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("sender_businesses.id"))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    daily_cap: Mapped[int] = mapped_column(Integer, default=5)
    draft_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    frozen_hash: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    version: Mapped[int] = mapped_column(Integer, default=1)


# --------------------------------------------------------------------------- proposals, invoices, payments
class Proposal(IdMixin, Base):
    __tablename__ = "proposals"
    __table_args__ = (
        UniqueConstraint("opportunity_id", "version_no"),
        CheckConstraint(
            "status in ('draft','sent','accepted','declined','expired','superseded')", name="proposal_status"
        ),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    quote_version_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("quote_versions.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    language: Mapped[str] = mapped_column(String(5))
    currency: Mapped[str] = mapped_column(String(3))
    total: Mapped[Decimal] = mapped_column(MONEY)
    deposit_amount: Mapped[Decimal] = mapped_column(MONEY)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    rendered_html: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    expires_on: Mapped[date] = mapped_column(Date)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acceptance_method: Mapped[str | None] = mapped_column(String(30))
    acceptance_evidence: Mapped[str | None] = mapped_column(Text)
    acceptance_inbound_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class Project(IdMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "status in ('planned','ready','active','client_review','completed','paused','cancelled')", name="project_status"
        ),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("proposals.id"), unique=True)
    name: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="planned")
    currency: Mapped[str] = mapped_column(String(3))
    contract_total: Mapped[Decimal] = mapped_column(MONEY)
    deposit_required: Mapped[Decimal] = mapped_column(MONEY)
    deposit_waiver_reason: Mapped[str | None] = mapped_column(Text)
    content_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    content_override_reason: Mapped[str | None] = mapped_column(Text)
    client_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client_acceptance_method: Mapped[str | None] = mapped_column(String(30))
    client_acceptance_evidence: Mapped[str | None] = mapped_column(Text)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class Invoice(IdMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("workspace_id", "invoice_no"),
        CheckConstraint("status in ('draft','issued','void')", name="invoice_status"),
        CheckConstraint("net_amount >= 0 AND tax_amount >= 0", name="invoice_nonneg"),
        CheckConstraint("kind in ('deposit','balance','other','change','care','care_extra')", name="invoice_kind"),
        Index("uq_invoice_care_period", "care_plan_id", "period_start", unique=True,
              postgresql_where=text("kind = 'care' AND status <> 'void'")),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    proposal_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("proposals.id"))
    invoice_no: Mapped[str | None] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(20))  # deposit|balance|other|change|care|care_extra
    currency: Mapped[str] = mapped_column(String(3))
    net_amount: Mapped[Decimal] = mapped_column(MONEY)
    tax_amount: Mapped[Decimal] = mapped_column(MONEY)
    total: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    issued_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    care_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("care_plans.id"), index=True)
    change_request_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("change_requests.id"))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class PaymentEntry(IdMixin, Base):
    __tablename__ = "payment_entries"
    __table_args__ = (
        CheckConstraint("gross_amount > 0", name="payment_gross_positive"),
        CheckConstraint("fee_amount >= 0", name="payment_fee_nonneg"),
        CheckConstraint("net_amount = gross_amount - fee_amount", name="payment_net_reconciles"),
        CheckConstraint("entry_type in ('receipt','refund')", name="payment_entry_type"),
        CheckConstraint("status in ('unverified','verified','rejected','reversed')", name="payment_status"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    entry_type: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    gross_amount: Mapped[Decimal] = mapped_column(MONEY)
    fee_amount: Mapped[Decimal] = mapped_column(MONEY)
    net_amount: Mapped[Decimal] = mapped_column(MONEY)
    received_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str | None] = mapped_column(String(60))
    reference: Mapped[str | None] = mapped_column(String(200))
    evidence_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="unverified")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    reversal_reason: Mapped[str | None] = mapped_column(Text)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class PaymentAllocation(IdMixin, Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (CheckConstraint("amount > 0 AND net_sale_amount >= 0 AND tax_amount >= 0", name="allocation_amounts"),)
    payment_entry_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("payment_entries.id"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)  # gross settlement credited to the invoice
    net_sale_amount: Mapped[Decimal] = mapped_column(MONEY)
    tax_amount: Mapped[Decimal] = mapped_column(MONEY)


# --------------------------------------------------------------------------- delivery
class Task(IdMixin, Base):
    __tablename__ = "tasks"
    __table_args__ = (CheckConstraint("status in ('todo','doing','done','not_applicable')", name="task_status"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="general")  # milestone|reply_needed|mail_review|follow_up|care|change_request|general
    milestone_order: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="todo")  # todo|doing|done|not_applicable
    status_reason: Mapped[str | None] = mapped_column(Text)
    due_on: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


TIME_CATEGORIES = (
    "research", "sales", "meetings", "implementation", "revisions", "deployment", "administration", "support",
)


class TimeEntry(IdMixin, Base):
    __tablename__ = "time_entries"
    __table_args__ = (
        CheckConstraint("minutes > 0", name="time_minutes_positive"),
        CheckConstraint("opportunity_id IS NOT NULL OR project_id IS NOT NULL", name="time_has_subject"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("opportunities.id"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    category: Mapped[str] = mapped_column(String(30))
    minutes: Mapped[int] = mapped_column(Integer)
    worked_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    edit_reason: Mapped[str | None] = mapped_column(Text)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class Expense(IdMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="expense_positive"),
        CheckConstraint("project_id IS NOT NULL OR opportunity_id IS NOT NULL", name="expense_has_subject"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("opportunities.id"))
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(30), default="other", server_default="other")
    evidence_note: Mapped[str | None] = mapped_column(Text)
    incurred_on: Mapped[date] = mapped_column(Date)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------- Phase 4: delivery operations and learning
EXPENSE_CATEGORIES = ("hosting", "domain", "software", "subcontractor", "stock_media", "travel", "advertising", "other")


class ChangeRequest(IdMixin, Base):
    """Work outside the accepted proposal. Never edits the proposal; an accepted priced change is invoiced separately."""
    __tablename__ = "change_requests"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        CheckConstraint("status in ('proposed','accepted','declined','withdrawn')", name="cr_status"),
        CheckConstraint("price >= 0 AND est_hours >= 0", name="cr_nonneg"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    est_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    price: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_method: Mapped[str | None] = mapped_column(String(30))
    decision_evidence: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class ContentItem(IdMixin, Base):
    __tablename__ = "content_items"
    __table_args__ = (
        CheckConstraint("status in ('requested','received','accepted','not_needed')", name="content_status"),
        CheckConstraint("kind in ('business_details','text','image','logo','access','other')", name="content_kind"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    label: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30))
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="requested")
    due_on: Mapped[date | None] = mapped_column(Date)
    received_on: Mapped[date | None] = mapped_column(Date)
    # Imagery and logos need a recorded right to use them before acceptance.
    use_basis: Mapped[str | None] = mapped_column(String(30))  # client_owned|client_licensed|supplier_licensed|created_for_client
    use_basis_note: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)


class RevisionRound(IdMixin, Base):
    __tablename__ = "revision_rounds"
    __table_args__ = (UniqueConstraint("project_id", "round_no"),
                      CheckConstraint("status in ('open','done')", name="revision_status"))
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    round_no: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)
    requested_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open")
    within_allowance: Mapped[bool] = mapped_column(Boolean)
    change_request_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("change_requests.id"))
    overage_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Handover(IdMixin, Base):
    __tablename__ = "handovers"
    __table_args__ = (CheckConstraint("care_decision in ('undecided','care_plan','none')", name="handover_care"),)
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), unique=True)
    domain_owner: Mapped[str | None] = mapped_column(Text)
    hosting_owner: Mapped[str | None] = mapped_column(Text)
    access_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    backup_location: Mapped[str | None] = mapped_column(Text)
    guide_delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    care_decision: Mapped[str] = mapped_column(String(20), default="undecided")
    notes: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    version: Mapped[int] = mapped_column(Integer, default=1)


class CarePlan(IdMixin, Base):
    """A written maintenance agreement. Periods produce draft invoices and review tasks; nothing is charged silently."""
    __tablename__ = "care_plans"
    __table_args__ = (
        CheckConstraint("status in ('draft','active','cancelled')", name="care_status"),
        CheckConstraint("cadence in ('monthly','quarterly','yearly')", name="care_cadence"),
        CheckConstraint("price >= 0 AND included_minutes >= 0", name="care_nonneg"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("projects.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    duties: Mapped[str] = mapped_column(Text)
    response_expectation: Mapped[str] = mapped_column(Text)
    included_minutes: Mapped[int] = mapped_column(Integer)
    exclusions: Mapped[str] = mapped_column(Text)
    cadence: Mapped[str] = mapped_column(String(20))
    price: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    starts_on: Mapped[date] = mapped_column(Date)
    renewal_terms: Mapped[str] = mapped_column(Text)
    cancellation_terms: Mapped[str] = mapped_column(Text)
    subscriptions_owner: Mapped[str] = mapped_column(Text)
    agreement_evidence: Mapped[str | None] = mapped_column(Text)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_on: Mapped[date | None] = mapped_column(Date)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)


class CareOverageDecision(IdMixin, Base):
    __tablename__ = "care_overage_decisions"
    __table_args__ = (UniqueConstraint("care_plan_id", "period_start"),
                      CheckConstraint("decision in ('bill_separately','absorbed','scope_change')", name="care_overage_decision"))
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    care_plan_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("care_plans.id"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    over_minutes: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    reason: Mapped[str] = mapped_column(Text)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("invoices.id"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class WorkTimer(IdMixin, Base):
    """At most one timer per user; it survives reloads and can be paused. Stopping logs an actual time entry."""
    __tablename__ = "work_timers"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("users.id"), unique=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("opportunities.id"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUIDT, ForeignKey("projects.id"))
    category: Mapped[str] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL = paused
    accumulated_seconds: Mapped[int] = mapped_column(Integer, default=0)


class ExportJob(IdMixin, Base):
    __tablename__ = "export_jobs"
    __table_args__ = (
        CheckConstraint("status in ('queued','running','done','failed','expired')", name="export_status"),
        CheckConstraint("kind in ('full_json','prospects_csv','suppressions_csv','ledger_csv')", name="export_kind"),
        Index("ix_export_ready", "status", "created_at"),
    )
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(String(200))
    content_type: Mapped[str | None] = mapped_column(String(80))
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    row_counts: Mapped[dict[str, int] | None] = mapped_column(JSONB)


class RetentionPolicy(IdMixin, Base):
    __tablename__ = "retention_policies"
    __table_args__ = (UniqueConstraint("workspace_id", "data_class"),
                      CheckConstraint("keep_days IS NULL OR keep_days >= 1", name="retention_keep_days"))
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    data_class: Mapped[str] = mapped_column(String(40))
    keep_days: Mapped[int | None] = mapped_column(Integer)  # NULL = keep; nothing runs for this class
    basis: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    version: Mapped[int] = mapped_column(Integer, default=1)


class RetentionRun(IdMixin, Base):
    __tablename__ = "retention_runs"
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    trigger: Mapped[str] = mapped_column(String(20))  # manual|scheduled
    counts: Mapped[dict[str, int]] = mapped_column(JSONB)
    actor: Mapped[uuid.UUID | None] = mapped_column(UUIDT)


class BackupRun(IdMixin, Base):
    """Written by the backup tool container (infra/backup). Not workspace-scoped: a dump covers the whole database."""
    __tablename__ = "backup_runs"
    __table_args__ = (CheckConstraint("kind in ('backup','restore_check')", name="backup_kind"),
                      CheckConstraint("status in ('ok','failed')", name="backup_status"))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(300))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    details: Mapped[str | None] = mapped_column(Text)


class WebsiteCheck(IdMixin, Base):
    """One permitted, bounded check of a prospect's own website (spec §5.4, §12 §9). Off unless WEBSITE_CHECKS_ENABLED."""
    __tablename__ = "website_checks"
    __table_args__ = (CheckConstraint("status in ('queued','running','done','failed')", name="website_check_status"),
                      Index("ix_website_check_ready", "status", "created_at"),
                      Index("ix_website_check_host", "workspace_id", "host", "created_at"))
    workspace_id: Mapped[uuid.UUID] = ws_fk()
    location_id: Mapped[uuid.UUID] = mapped_column(UUIDT, ForeignKey("locations.id"), index=True)
    url: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUIDT)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
