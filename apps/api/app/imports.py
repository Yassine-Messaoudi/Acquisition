"""CSV import: preview (dry run) then commit of that exact preview (Section 5.2, Section 6)."""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import (Company, Contact, Evidence, ImportBatch, ImportMappingProfile, ImportRow, Location, Opportunity,
                     SourcePolicy)
from .shared import DomainError, NotFound, audit, email_key, sha256_hex

TARGETS = {
    "legal_name": ["legal_name", "raison_sociale", "denomination", "company", "nom_legal"],
    "trading_name": ["trading_name", "enseigne", "nom_commercial", "name", "nom"],
    "country": ["country", "pays"],
    "registry_name": ["registry_name", "registre"],
    "registry_id": ["registry_id", "siren", "uid", "ein"],
    "legal_form": ["legal_form", "forme_juridique"],
    "establishment_id": ["establishment_id", "siret"],
    "address": ["address", "adresse"],
    "postal_code": ["postal_code", "code_postal", "zip"],
    "locality": ["locality", "city", "ville", "commune"],
    "region": ["region", "département", "departement", "state"],
    "phone": ["phone", "telephone", "téléphone"],
    "activity": ["activity", "activite", "activité", "naf_label"],
    "website_url": ["website_url", "website", "site_web"],
    "contact_name": ["contact_name", "contact"],
    "contact_role": ["contact_role", "role", "fonction"],
    "contact_email": ["contact_email", "email", "courriel"],
    "contact_source_note": ["contact_source_note", "source_contact"],
    "timezone": ["timezone", "fuseau"],
    "language": ["language", "langue"],
}
WEBSITE_STATUSES = {
    "not_searched", "no_link_in_source", "search_found_none", "social_or_booking_only",
    "independent_site_found", "owner_confirmed_none", "verified_problem",
}
FORMULA_PREFIX = re.compile(r"^[=+\-@\t\r]")
IDENTITY_TARGETS = {"legal_name", "trading_name", "country"}
LEGAL_FORMS = {"sarl", "sas", "sasu", "eurl", "sa", "snc", "sci", "ei", "gmbh", "ag", "ug", "kg", "ohg", "sarl", "sàrl",
               "llc", "inc", "ltd", "corp", "co", "lp", "llp"}
ADDRESS_ABBREVIATIONS = {"av": "avenue", "ave": "avenue", "bd": "boulevard", "bld": "boulevard", "pl": "place",
                         "rte": "route", "ch": "chemin", "imp": "impasse", "st": "saint", "str": "strasse", "straße": "strasse"}


def _fold(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def norm_name(value: str | None) -> str:
    """Comparison key only. Two names with the same key are flagged for review, never merged automatically."""
    return " ".join(w for w in _fold(value).split() if w not in LEGAL_FORMS)


def norm_address(value: str | None) -> str:
    return " ".join(ADDRESS_ABBREVIATIONS.get(w, w) for w in _fold(value).split())


def header_signature(headers: list[str]) -> str:
    return sha256_hex("|".join(sorted(h.strip().lower() for h in headers)))


def decode(data: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise DomainError("encoding", "The file is neither UTF-8 nor Windows-1252 text.", 422)


def parse(data: bytes) -> tuple[list[str], list[dict[str, str]], str]:
    s = get_settings()
    if len(data) > s.import_max_bytes:
        raise DomainError("file_too_large", f"Files are limited to {s.import_max_bytes // 1024 // 1024} MB; split it locally.", 413)
    text, enc = decode(data)
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = [h.strip() for h in (reader.fieldnames or []) if h]
    if not headers:
        raise DomainError("no_header", "The CSV needs a header row.", 422)
    rows: list[dict[str, str]] = []
    for i, r in enumerate(reader):
        if i >= s.import_max_rows:
            raise DomainError("too_many_rows", f"Imports are limited to {s.import_max_rows} rows; filter the file locally.", 413)
        rows.append({(k or "").strip(): (v or "").strip() for k, v in r.items() if k})
    return headers, rows, enc


def suggest_mapping(headers: list[str]) -> dict[str, str]:
    low = {h.lower(): h for h in headers}
    out: dict[str, str] = {}
    for target, aliases in TARGETS.items():
        for a in aliases:
            if a in low:
                out[target] = low[a]
                break
    return out


def normalize(raw: dict[str, str], mapping: dict[str, str], default_country: str | None) -> tuple[dict[str, Any], list[str], bool]:
    """Return normalized values, messages, and whether the row is rejected."""
    v = {t: (raw.get(col) or "").strip() or None for t, col in mapping.items() if t in TARGETS}
    msgs: list[str] = []
    country = (v.get("country") or default_country or "").upper()
    if len(country) != 2 or not country.isalpha():
        return v, ["Missing or invalid 2-letter country code."], True
    v["country"] = country
    if not (v.get("trading_name") or v.get("legal_name")):
        return v, ["Needs a trading name or legal name."], True
    v["trading_name"] = v.get("trading_name") or v.get("legal_name")
    v["legal_name"] = v.get("legal_name") or v.get("trading_name")
    for k in ("legal_name", "trading_name", "address", "activity", "contact_name", "contact_role"):
        if v.get(k) and FORMULA_PREFIX.match(v[k]):
            msgs.append(f"{k} starts with a spreadsheet formula character; stored as text.")
    if v.get("registry_id"):
        v["registry_id"] = re.sub(r"\s+", "", v["registry_id"])
        v["registry_name"] = v.get("registry_name") or {"FR": "SIREN", "CH": "UID", "US": "EIN", "DE": "HRB"}.get(country)
    if v.get("establishment_id"):
        v["establishment_id"] = re.sub(r"\s+", "", v["establishment_id"])
    if v.get("website_url") and not re.match(r"^https?://", v["website_url"], re.I):
        msgs.append("Website URL ignored: only http(s) URLs are stored.")
        v["website_url"] = None
    if v.get("contact_email"):
        key = email_key(v["contact_email"])
        if key is None:
            msgs.append("Contact email is not a valid address; contact not created.")
            v["contact_email"] = None
        v["contact_email_key"] = key
    return v, msgs, False


def find_profile(db: Session, ws, headers: list[str], profile_id: uuid.UUID | None = None) -> ImportMappingProfile | None:
    if profile_id:
        prof = db.scalar(select(ImportMappingProfile).where(ImportMappingProfile.id == profile_id,
                                                            ImportMappingProfile.workspace_id == ws))
        if prof is None:
            raise NotFound("Mapping profile")
        return prof
    return db.scalar(select(ImportMappingProfile).where(ImportMappingProfile.workspace_id == ws,
                                                        ImportMappingProfile.header_signature == header_signature(headers))
                     .order_by(ImportMappingProfile.created_at.desc()).limit(1))


def save_profile(db: Session, ws, actor, batch: ImportBatch, name: str) -> ImportMappingProfile:
    if not (name or "").strip():
        raise DomainError("name_required", "Name the mapping profile.", 422)
    rows = db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id).limit(1)).all()
    headers = list(rows[0].raw.keys()) if rows else []
    mapping = {k: v for k, v in (batch.mapping or {}).items() if not k.startswith("_")}
    existing = db.scalar(select(ImportMappingProfile).where(ImportMappingProfile.workspace_id == ws,
                                                            ImportMappingProfile.name == name.strip()))
    prof = existing or ImportMappingProfile(workspace_id=ws, name=name.strip(), created_by=actor)
    prof.header_signature, prof.headers, prof.mapping = header_signature(headers), headers, mapping
    prof.default_country = (batch.mapping or {}).get("_default_country") or None
    prof.source_policy_id = batch.source_policy_id
    if existing is None:
        db.add(prof)
    db.flush()
    audit(db, ws, actor, "import.mapping_profile_saved", "import_mapping_profile", prof.id)
    return prof


def source_warnings(src: SourcePolicy) -> list[str]:
    out = []
    if src.review_due and src.review_due < date.today():
        out.append(f"The review of source '{src.name}' was due on {src.review_due}. Records can be stored, but contacts "
                   "from this source need review before any outreach.")
    if src.status in ("unknown", "restricted"):
        out.append(f"Source '{src.name}' is {src.status}: imported records are kept for investigation and cannot populate "
                   "outreach without review.")
    if src.allowed_fields:
        out.append("This source only allows these fields: " + ", ".join(src.allowed_fields) + ". Other mapped columns are dropped.")
    return out


def preview(db: Session, workspace_id, actor, *, filename: str, data: bytes, source_policy_id: uuid.UUID,
            mapping: dict[str, str] | None, default_country: str | None,
            profile_id: uuid.UUID | None = None) -> ImportBatch:
    src = db.scalar(select(SourcePolicy).where(SourcePolicy.id == source_policy_id, SourcePolicy.workspace_id == workspace_id))
    if src is None:
        raise NotFound("Source policy")
    if src.status == "prohibited" or src.perm_retention == "no":
        raise DomainError("source_prohibited", f"Source '{src.name}' does not allow storing this data.", 409)
    headers, rows, enc = parse(data)
    profile = None
    if not mapping:
        profile = find_profile(db, workspace_id, headers, profile_id)
        if profile is not None:
            mapping = {t: c for t, c in profile.mapping.items() if c in headers}
            default_country = default_country or profile.default_country
    mapping = mapping or suggest_mapping(headers)
    unknown_cols = [c for c in mapping.values() if c not in headers]
    if unknown_cols:
        raise DomainError("bad_mapping", "Mapped columns are not in the file: " + ", ".join(unknown_cols), 422)
    if src.allowed_fields:
        allowed = set(src.allowed_fields) | IDENTITY_TARGETS
        mapping = {t: c for t, c in mapping.items() if t in allowed}
    batch = ImportBatch(
        workspace_id=workspace_id, source_policy_id=src.id, filename=filename[:300], checksum=sha256_hex(data),
        encoding=enc, mapping={**mapping, "_default_country": default_country or "",
                               "_profile": profile.name if profile else ""}, status="previewed",
        is_fixture=src.is_fixture,
    )
    db.add(batch)
    db.flush()
    counts = {"new": 0, "updated": 0, "skipped": 0, "conflicting": 0, "rejected": 0}
    seen: dict[str, int] = {}
    for i, raw in enumerate(rows, start=1):
        norm, msgs, rejected = normalize(raw, mapping, default_country)
        candidate = None
        if rejected:
            outcome, extra = "rejected", []
        else:
            outcome, extra, (_, _, candidate) = _plan(db, workspace_id, norm)
            for key in _file_keys(norm):
                if key in seen:
                    outcome, extra = "conflicting", [f"Duplicate of row {seen[key]} in this file; review before importing."]
                    break
            for key in _file_keys(norm):
                seen.setdefault(key, i)
        counts[outcome] += 1
        db.add(ImportRow(batch_id=batch.id, row_number=i, raw=raw, normalized=norm, outcome=outcome,
                         messages=msgs + extra, identity_key=_identity(norm) if not rejected else None,
                         candidate_location_id=candidate.id if candidate is not None else None))
    batch.counts = counts
    audit(db, workspace_id, actor, "import.previewed", "import_batch", batch.id, details=counts)
    return batch


def _identity(v: dict[str, Any]) -> str:
    if v.get("establishment_id"):
        return f"est:{v['country']}:{v['establishment_id']}"
    if v.get("registry_id"):
        return f"reg:{v['country']}:{v.get('registry_name')}:{v['registry_id']}:{(v.get('trading_name') or '').lower()}"
    return f"name:{v['country']}:{(v.get('trading_name') or '').lower()}:{v.get('postal_code') or ''}"


def _file_keys(v: dict[str, Any]) -> list[str]:
    keys = [_identity(v)]
    if v.get("postal_code"):
        keys.append(f"nm:{v['country']}:{v['postal_code']}:{norm_name(v.get('trading_name'))}")
        if v.get("address"):
            keys.append(f"ad:{v['country']}:{v['postal_code']}:{norm_address(v.get('address'))}")
    return keys


def _candidates(db: Session, ws, v: dict[str, Any], exclude_company=None) -> tuple[Location | None, str | None]:
    """Same postal code and the same normalized name or address: a candidate for review, never an automatic merge."""
    if not v.get("postal_code"):
        return None, None
    rows = db.scalars(select(Location).where(Location.workspace_id == ws, Location.country == v["country"],
                                             Location.postal_code == v["postal_code"])).all()
    name, addr = norm_name(v.get("trading_name")), norm_address(v.get("address"))
    for cand in rows:
        if exclude_company is not None and cand.company_id == exclude_company:
            continue
        if name and norm_name(cand.trading_name) == name:
            return cand, f"Possible duplicate of '{cand.trading_name}' ({cand.postal_code}): same name after normalization."
        if addr and cand.address and norm_address(cand.address) == addr:
            return cand, f"Possible duplicate of '{cand.trading_name}': same address ({cand.address}, {cand.postal_code})."
    return None, None


def _find(db: Session, ws, v: dict[str, Any]) -> tuple[Company | None, Location | None, str | None, Location | None]:
    company = None
    if v.get("registry_id"):
        company = db.scalar(select(Company).where(
            Company.workspace_id == ws, Company.country == v["country"], Company.registry_name == v.get("registry_name"),
            Company.registry_id == v["registry_id"]))
        if company is not None and v.get("legal_name") and norm_name(company.legal_name) != norm_name(v["legal_name"]):
            first = db.scalar(select(Location).where(Location.company_id == company.id).limit(1))
            return None, None, (f"Registry id {v['registry_id']} already belongs to '{company.legal_name}', but this row says "
                                f"'{v['legal_name']}'. Check before linking."), first
    loc = None
    if v.get("establishment_id"):
        loc = db.scalar(select(Location).where(Location.workspace_id == ws, Location.establishment_id == v["establishment_id"]))
    elif company is not None:
        loc = db.scalar(select(Location).where(
            Location.company_id == company.id, Location.trading_name == v["trading_name"],
            Location.postal_code.is_not_distinct_from(v.get("postal_code"))))
    if loc is None:
        # Never merge on a similar name or address: flag a candidate for review instead.
        cand, why = _candidates(db, ws, v, exclude_company=company.id if company is not None else None)
        if cand is not None:
            cand_company = db.get(Company, cand.company_id)
            ids_differ = bool(company is not None or (v.get("registry_id") and cand_company.registry_id
                                                       and cand_company.registry_id != v["registry_id"]))
            if not ids_differ:
                return None, None, why + " No legal identifier confirms it.", cand
            if company is None:
                return None, None, why + " The registry identifiers differ; confirm they are separate businesses.", cand
    if loc is not None and company is None:
        company = db.get(Company, loc.company_id)
    return company, loc, None, None


def _plan(db: Session, ws, v: dict[str, Any]) -> tuple[str, list[str], tuple]:
    company, loc, dup, cand = _find(db, ws, v)
    if dup:
        return "conflicting", [dup], (None, None, cand)
    if loc is not None:
        fillable = [k for k, attr in (("address", "address"), ("phone", "phone"), ("activity", "activity"),
                                      ("website_url", "website_url"), ("locality", "locality")) if v.get(k) and getattr(loc, attr) is None]
        if fillable:
            return "updated", ["Fills empty fields only: " + ", ".join(fillable)], (company, loc, None)
        return "skipped", ["Already imported; existing values are never overwritten."], (company, loc, None)
    return "new", [], (company, loc, None)


def commit(db: Session, workspace_id, actor, batch_id: uuid.UUID) -> ImportBatch:
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.workspace_id == workspace_id)
                      .with_for_update())
    if batch is None:
        raise NotFound("Import preview")
    if batch.status != "previewed":
        raise DomainError("already_committed", "This preview was already committed.", 409)
    src = db.get(SourcePolicy, batch.source_policy_id)
    counts = {"new": 0, "updated": 0, "skipped": 0, "conflicting": 0, "rejected": 0}
    now = utcnow()
    rows = db.scalars(select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_number)).all()
    for row in rows:
        if row.outcome == "rejected":
            counts["rejected"] += 1
            continue
        v = row.normalized
        if row.outcome == "conflicting" and any(m.startswith("Duplicate of row") for m in (row.messages or [])):
            counts["conflicting"] += 1  # within-file duplicate: left for review
            continue
        outcome, msgs, (company, loc, cand) = _plan(db, workspace_id, v)
        row.outcome = outcome
        row.messages = [m for m in (row.messages or [])
                        if not m.startswith(("Fills", "Already", "Possible", "Registry id"))] + msgs
        row.candidate_location_id = cand.id if cand is not None else None
        counts[outcome] += 1
        if outcome in ("conflicting", "skipped"):
            continue
        _apply(db, workspace_id, batch, src, row, v, company, loc, now)
    batch.status = "committed"
    batch.committed_at = now
    batch.counts = counts
    audit(db, workspace_id, actor, "import.committed", "import_batch", batch.id, details=counts)
    return batch


def _apply(db: Session, workspace_id, batch: ImportBatch, src: SourcePolicy, row: ImportRow, v: dict[str, Any],
           company: Company | None, loc: Location | None, now) -> None:
    if company is None:
        company = Company(
            workspace_id=workspace_id, legal_name=v["legal_name"], country=v["country"], legal_form=v.get("legal_form"),
            registry_name=v.get("registry_name") if v.get("registry_id") else None, registry_id=v.get("registry_id"),
            source_policy_id=src.id, is_fixture=batch.is_fixture)
        db.add(company)
        db.flush()
    if loc is None:
        loc = Location(
            workspace_id=workspace_id, company_id=company.id, trading_name=v["trading_name"],
            establishment_registry="SIRET" if v.get("establishment_id") and v["country"] == "FR" else None,
            establishment_id=v.get("establishment_id"), address=v.get("address"), postal_code=v.get("postal_code"),
            locality=v.get("locality"), region=v.get("region"), country=v["country"], phone=v.get("phone"),
            activity=v.get("activity"), website_url=v.get("website_url"), timezone=v.get("timezone"),
            website_status="no_link_in_source" if not v.get("website_url") else "not_searched",
            is_fixture=batch.is_fixture)
        db.add(loc)
        db.flush()
        db.add(Evidence(
            workspace_id=workspace_id, subject_type="location", subject_id=loc.id, claim_type="identity_record",
            value=v["trading_name"], kind="fact", source_policy_id=src.id, source_location=f"{batch.filename} row {row.row_number}",
            observed_at=now, reuse_status="approved" if src.status == "approved" else "unknown",
            verification_state="unverified", import_row_id=row.id, is_fixture=batch.is_fixture))
        opp = Opportunity(workspace_id=workspace_id, company_id=company.id, location_id=loc.id, is_fixture=batch.is_fixture,
                          next_action="Research the business and record observations.")
        db.add(opp)
        db.flush()
    else:
        for k in ("address", "phone", "activity", "website_url", "locality"):
            if v.get(k) and getattr(loc, k) is None:
                setattr(loc, k, v[k])
        loc.version += 1
        opp = db.scalar(select(Opportunity).where(Opportunity.location_id == loc.id))
    if v.get("contact_email_key"):
        contact = db.scalar(select(Contact).where(
            Contact.workspace_id == workspace_id, Contact.company_id == company.id,
            Contact.email_key == v["contact_email_key"]))
        if contact is None:
            contact = Contact(
                workspace_id=workspace_id, company_id=company.id, location_id=loc.id, name=v.get("contact_name"),
                role=v.get("contact_role"), email=v["contact_email"].strip(), email_key=v["contact_email_key"],
                jurisdiction=v["country"], timezone=v.get("timezone"), language=(v.get("language") or "")[:5] or None,
                source_policy_id=src.id, source_note=v.get("contact_source_note") or src.name,
                is_fixture=batch.is_fixture)
            db.add(contact)
            db.flush()
            if opp and opp.primary_contact_id is None:
                opp.primary_contact_id = contact.id
    row.company_id = company.id
    row.location_id = loc.id


def resolve(db: Session, ws, actor, row_id: uuid.UUID, action: str, reason: str | None) -> ImportRow:
    """Operator decision on a conflicting row, audited. 'link_existing' only fills empty fields of the candidate."""
    row = db.scalar(select(ImportRow).join(ImportBatch, ImportBatch.id == ImportRow.batch_id)
                    .where(ImportRow.id == row_id, ImportBatch.workspace_id == ws).with_for_update())
    if row is None:
        raise NotFound("Import row")
    batch = db.get(ImportBatch, row.batch_id)
    if batch.status != "committed":
        raise DomainError("not_committed", "Commit the preview first; then review the conflicting rows.", 409)
    if row.outcome != "conflicting" or row.resolution:
        raise DomainError("not_conflicting", "Only an unresolved conflicting row can be resolved.", 409)
    if action not in ("create_new", "link_existing", "ignore"):
        raise DomainError("invalid_action", "Choose create_new, link_existing or ignore.", 422)
    if action != "ignore" and not (reason or "").strip():
        raise DomainError("reason_required", "Record why this row is a separate business or the same one.", 422)
    src = db.get(SourcePolicy, batch.source_policy_id)
    v = row.normalized
    now = utcnow()
    if action == "create_new":
        company = None
        if v.get("registry_id"):
            company = db.scalar(select(Company).where(
                Company.workspace_id == ws, Company.country == v["country"], Company.registry_name == v.get("registry_name"),
                Company.registry_id == v["registry_id"]))
            if company is not None and norm_name(company.legal_name) != norm_name(v.get("legal_name")):
                raise DomainError("registry_in_use", "That registry id already belongs to another legal name; it cannot be "
                                                     "created twice. Link it or correct the source row.", 409)
        _apply(db, ws, batch, src, row, v, company, None, now)
    elif action == "link_existing":
        if row.candidate_location_id is None:
            raise DomainError("no_candidate", "There is no existing record to link to.", 409)
        loc = db.scalar(select(Location).where(Location.id == row.candidate_location_id, Location.workspace_id == ws))
        _apply(db, ws, batch, src, row, v, db.get(Company, loc.company_id), loc, now)
    row.resolution = {"create_new": "created_new", "link_existing": "linked_existing", "ignore": "ignored"}[action]
    row.resolution_reason = (reason or "").strip() or None
    row.resolved_at = now
    audit(db, ws, actor, "import.duplicate_resolved", "import_row", row.id,
          details={"action": action, "reason": row.resolution_reason,
                   "candidate_location_id": str(row.candidate_location_id) if row.candidate_location_id else None})
    return row
