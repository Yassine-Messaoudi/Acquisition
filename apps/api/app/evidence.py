"""Evidence freshness and conflicts (Section 6). Conflicting claims are kept side by side, never overwritten."""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Iterable

from .db import utcnow
from .models import Evidence

FRESH_DAYS = 90  # product default for rechecking website/contact observations; not a legal retention period
# Historical by nature: a period-bound figure does not become "stale"; its use is flagged elsewhere.
NO_RECHECK = {"reported_turnover"}
# Claims that hold a single value for one subject: two different non-rejected values conflict automatically.
SINGLE_VALUED = {"phone", "address", "legal_name", "trading_name", "website_url", "headcount", "establishment_count",
                 "opening_hours", "identity_record"}
# Claims that cannot both be true for one subject.
OPPOSING = {
    "no_independent_website": {"independent_site_found"},
    "independent_site_found": {"no_independent_website"},
}
CLAIM_TYPES = [
    "no_independent_website", "independent_site_found", "inquiry_path_broken", "unclear_services",
    "documented_mobile_issue", "outdated_information", "broken_internal_links", "owner_statement", "service_offered",
    "headcount", "establishment_count", "phone", "address", "opening_hours", "other",
]


def _norm(v: str | None) -> str:
    return " ".join((v or "").lower().split())


def freshness(e: Evidence) -> dict[str, Any]:
    age = (utcnow() - e.observed_at).days
    recheck = e.claim_type not in NO_RECHECK and age > FRESH_DAYS
    return {"age_days": age, "recheck": recheck,
            "freshness_note": f"Observed {age} days ago; recheck before relying on it (window {FRESH_DAYS} days)." if recheck else None}


def conflicts(items: Iterable[Evidence]) -> dict[str, list[str]]:
    """Map evidence id → ids of non-rejected evidence that contradicts it (automatic or operator-marked)."""
    live = [e for e in items if e.verification_state != "rejected"]
    out: dict[str, set[str]] = {}

    def link(a: Evidence, b: Evidence) -> None:
        out.setdefault(str(a.id), set()).add(str(b.id))
        out.setdefault(str(b.id), set()).add(str(a.id))

    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a.subject_id != b.subject_id:
                continue
            if a.conflict_group and a.conflict_group == b.conflict_group:
                link(a, b)
            elif a.claim_type == b.claim_type and a.claim_type in SINGLE_VALUED and _norm(a.value) != _norm(b.value):
                link(a, b)
            elif b.claim_type in OPPOSING.get(a.claim_type, set()):
                link(a, b)
    return {k: sorted(v) for k, v in out.items()}


def new_conflict_group() -> str:
    return f"manual:{uuid.uuid4()}"
