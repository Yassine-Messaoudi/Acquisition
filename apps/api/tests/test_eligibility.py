from app import eligibility, outreach
from app.db import utcnow

from factories import permit, prospect, ready_sender, source


def ev(db, contact, ws, step="initial"):
    return eligibility.evaluate(db, contact, outreach.get_sender(db, ws), step=step)


def test_germany_public_email_alone_is_blocked_consent_works_withdrawal_blocks(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws, country="DE", tz="Europe/Berlin", email="info@autohaus.example")
    d = ev(db, c, ws)
    assert d.decision == "blocked" and "PRIOR_PERMISSION_REQUIRED" in d.reason_codes
    p = permit(db, ws, c, basis="express_consent", evidence="Signed form 2026-11-30")
    assert ev(db, c, ws).decision == "eligible"
    p.withdrawn_at = utcnow()
    db.flush()
    assert "PERMISSION_WITHDRAWN" in ev(db, c, ws).reason_codes


def test_germany_legitimate_interest_style_basis_is_not_accepted(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws, country="DE", tz="Europe/Berlin")
    permit(db, ws, c, basis="relevant_b2b_rule")
    assert ev(db, c, ws).decision == "blocked"


def test_france_missing_relevance_or_notice_needs_information(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws)
    permit(db, ws, c, relevance="", notice="")
    d = ev(db, c, ws)
    assert d.decision == "needs_review"
    assert {"MISSING_RELEVANCE_EXPLANATION", "MISSING_SOURCE_NOTICE_VERSION"} <= set(d.reason_codes)


def test_unknown_jurisdiction_is_research_only(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws, country="IT", tz="Europe/Rome")
    d = ev(db, c, ws)
    assert d.decision == "needs_review" and "NO_RULE_PACK" in d.reason_codes


def test_us_requires_sender_postal_address(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws, postal=False)
    _, _, c, _, _ = prospect(db, ws, country="US", tz="America/New_York")
    permit(db, ws, c)
    d = ev(db, c, ws)
    assert "MISSING_SENDER_POSTAL_ADDRESS" in d.reason_codes
    ready_sender(db, ws, postal=True)
    assert ev(db, c, ws).decision == "eligible"


def test_swiss_introduction_allows_one_message_not_a_sequence(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws, country="CH", tz="Europe/Zurich")
    permit(db, ws, c, basis="documented_introduction", evidence="Introduced by a mutual contact on 2026-11-28")
    assert ev(db, c, ws).decision == "eligible"
    assert "FOLLOW_UP_NOT_PERMITTED" in ev(db, c, ws, step="follow_up").reason_codes


def test_source_rights_are_independent_of_permission(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    src = source(db, ws, status="restricted", perm_prospecting="no")
    _, _, c, _, _ = prospect(db, ws, src=src)
    permit(db, ws, c)
    d = ev(db, c, ws)
    assert d.decision == "blocked" and "SOURCE_PROHIBITS_PROSPECTING" in d.reason_codes


def test_suppression_beats_everything(db, owner):
    ws = owner.workspace_id
    s = ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws)
    permit(db, ws, c)
    outreach.suppress(db, ws, s.id, c.email_key, "opt_out", "test")
    assert ev(db, c, ws).reason_codes == ["SUPPRESSED"]


def test_missing_timezone_needs_choice(db, owner):
    ws = owner.workspace_id
    ready_sender(db, ws)
    _, _, c, _, _ = prospect(db, ws, tz=None)
    permit(db, ws, c)
    assert "RECIPIENT_TIMEZONE_UNKNOWN" in ev(db, c, ws).reason_codes
