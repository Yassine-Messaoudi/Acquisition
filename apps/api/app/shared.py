"""Cross-cutting helpers: errors, audit, money, hashing, normalization."""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent


class DomainError(Exception):
    """A structured, user-correctable failure. Never carries a stack trace to the browser."""

    def __init__(self, code: str, message: str, status: int = 400, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


class NotFound(DomainError):
    def __init__(self, what: str):
        super().__init__("not_found", f"{what} was not found in this workspace.", 404)


class VersionConflict(DomainError):
    def __init__(self, what: str, current: int):
        super().__init__(
            "version_conflict",
            f"{what} was changed elsewhere (now version {current}). Reload and reapply your edit.",
            409,
            {"current_version": current},
        )


def check_version(obj: Any, expected: int | None, what: str) -> None:
    if expected is None:
        raise DomainError("version_required", f"Provide the version of the {what} you edited.", 422)
    if obj.version != expected:
        raise VersionConflict(what, obj.version)
    obj.version += 1


def audit(
    db: Session,
    workspace_id: uuid.UUID,
    actor: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    *,
    version: int | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            entity_version=version,
            reason=reason,
            details=details,
        )
    )


# --------------------------------------------------------------------------- money
CENT = Decimal("0.01")


def dec(value: Any, field: str = "amount", *, allow_none: bool = False) -> Decimal | None:
    """Parse a decimal string strictly. Floats are refused so binary rounding never enters."""
    if value is None or value == "":
        if allow_none:
            return None
        raise DomainError("missing_amount", f"{field} is required.", 422)
    if isinstance(value, float):
        raise DomainError("float_amount", f"{field} must be sent as a decimal string, not a float.", 422)
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise DomainError("invalid_amount", f"{field} is not a valid decimal number.", 422)
    if not d.is_finite():
        raise DomainError("invalid_amount", f"{field} must be finite.", 422)
    return d


def money(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def money_str(d: Decimal | None) -> str | None:
    return None if d is None else format(money(d), "f")


def check_currency(code: str) -> str:
    code = (code or "").strip().upper()
    if code not in {"EUR", "CHF", "USD", "TND", "GBP"}:
        raise DomainError("unsupported_currency", f"Currency {code or '(empty)'} is not configured.", 422)
    return code


# --------------------------------------------------------------------------- hashing / tokens
def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def canonical_hash(obj: Any) -> str:
    return sha256_hex(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str))


# --------------------------------------------------------------------------- normalization
def email_key(email: str | None) -> str | None:
    """Conservative key: trims and lowercases. Dots and +tags are never removed."""
    if not email:
        return None
    e = email.strip()
    if "@" not in e or e.count("@") != 1 or any(c in e for c in " \r\n<>,;"):
        return None
    local, domain = e.rsplit("@", 1)
    if not local or "." not in domain:
        return None
    return f"{local.lower()}@{domain.lower()}"


def no_header_breaks(value: str, field: str) -> str:
    if "\r" in value or "\n" in value:
        raise DomainError("header_injection", f"{field} must not contain line breaks.", 422)
    return value
