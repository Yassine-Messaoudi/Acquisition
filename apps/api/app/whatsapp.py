"""WhatsApp messages to prospects.

The app never sends anything. It keeps the owner's reusable message templates, fills them for one business (name, town,
the link to the example website the owner made, the owner's name), and the owner opens their own WhatsApp with the text
ready (wa.me), reads it, sends it themselves, then records it in the contact log.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Location, MessageTemplate, Opportunity, SenderBusiness
from .shared import DomainError, audit

LANGS = ("en", "fr", "de")
COUNTRY_LANG = {"FR": "fr", "BE": "fr", "LU": "fr", "MA": "fr", "TN": "fr", "DZ": "fr", "CH": "de", "DE": "de", "AT": "de"}
PLACEHOLDERS = ("business", "city", "example_link", "my_name")

# Seeded once per workspace; the owner can change or remove them.
DEFAULT_TEMPLATES: list[dict[str, str]] = [
    {"language": "en", "step": "first", "name": "First message (English)", "body":
        "Hello {business} team, I'm {my_name}, I design websites for local businesses. I noticed {business} doesn't seem "
        "to have its own website yet, so I prepared a free example of what yours could look like:\n{example_link}\n\n"
        "If you like it, I can put it online for you. If not, no problem: just tell me and I won't write again."},
    {"language": "en", "step": "follow_up", "name": "Follow-up (English)", "body":
        "Hello again, did you have a chance to look at the example I made for {business}?\n{example_link}\n\n"
        "I'm happy to change anything (colours, services, photos). If it's not for you, just let me know."},
    {"language": "fr", "step": "first", "name": "Premier message (français)", "body":
        "Bonjour l'équipe de {business}, je suis {my_name} et je crée des sites web pour les commerces locaux. "
        "J'ai remarqué que {business} ne semble pas encore avoir son propre site, alors j'ai préparé un exemple gratuit "
        "de ce à quoi il pourrait ressembler :\n{example_link}\n\n"
        "Si cela vous plaît, je peux le mettre en ligne pour vous. Sinon, aucun souci : dites-le-moi et je ne vous écrirai plus."},
    {"language": "fr", "step": "follow_up", "name": "Relance (français)", "body":
        "Bonjour, avez-vous eu le temps de regarder l'exemple préparé pour {business} ?\n{example_link}\n\n"
        "Je peux tout adapter (couleurs, prestations, photos). Si cela ne vous intéresse pas, dites-le-moi simplement."},
    {"language": "de", "step": "first", "name": "Erste Nachricht (Deutsch)", "body":
        "Guten Tag, liebes Team von {business}, ich bin {my_name} und gestalte Websites für lokale Geschäfte. "
        "Mir ist aufgefallen, dass {business} anscheinend noch keine eigene Website hat. Deshalb habe ich kostenlos ein "
        "Beispiel vorbereitet, wie Ihre aussehen könnte:\n{example_link}\n\n"
        "Wenn sie Ihnen gefällt, stelle ich sie gerne für Sie online. Falls nicht, kein Problem: Sagen Sie es mir einfach, "
        "dann schreibe ich nicht mehr."},
    {"language": "de", "step": "follow_up", "name": "Nachfassen (Deutsch)", "body":
        "Guten Tag, hatten Sie Gelegenheit, sich das Beispiel für {business} anzusehen?\n{example_link}\n\n"
        "Ich passe gerne alles an (Farben, Angebot, Fotos). Falls es nichts für Sie ist, sagen Sie es mir einfach."},
]

# Same mobile rules as the map's contact priority (apps/web/src/lib/leadscore.ts).
_CC = {"CH": "41", "FR": "33", "DE": "49", "AT": "43", "BE": "32", "NL": "31", "LU": "352", "IT": "39", "ES": "34",
       "PT": "351", "GB": "44", "IE": "353", "MA": "212", "TN": "216", "DZ": "213"}
_MOBILE = {"CH": r"7[5-9]", "FR": r"[67]", "DE": r"1[5-7]", "AT": r"6[5-9]", "BE": r"4[5-9]", "NL": r"6", "LU": r"6",
           "IT": r"3", "ES": r"(6|7[1-4])", "PT": r"9", "GB": r"7[1-57-9]", "IE": r"8[3-9]", "MA": r"[67]", "TN": r"[2459]",
           "DZ": r"[567]"}
LINK = re.compile(r"^https?://[^\s<>\"']+$")


def international(raw: str, country: str) -> str | None:
    s = re.sub(r"[\s.\-/()]", "", raw.strip().replace("(0)", ""))
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+"):
        s = s[1:]
    else:
        cc = _CC.get(country)
        if not cc:
            return None
        s = cc + (s if country == "IT" else s.removeprefix("0"))
    return s if re.fullmatch(r"\d{8,15}", s) else None


def mobile_digits(raw: str | None, country: str) -> str | None:
    """International digits of the first mobile number in a phone field."""
    for part in re.split(r"[;,]", raw or ""):
        n = international(part, country) if part.strip() else None
        if not n:
            continue
        owner = max((k for k, cc in _CC.items() if n.startswith(cc)), key=lambda k: len(_CC[k]), default=None)
        if owner and re.match(_MOBILE[owner], n[len(_CC[owner]):]):
            return n
    return None


def my_name(db: Session, ws) -> str | None:
    s = db.scalar(select(SenderBusiness).where(SenderBusiness.workspace_id == ws))
    for v in ((s.from_name, s.trading_name, s.legal_name) if s else ()):
        if v and v.strip():
            return v.strip()
    return None


def info(db: Session, ws, opp: Opportunity) -> dict[str, Any]:
    loc = db.get(Location, opp.location_id)
    return {"my_name": my_name(db, ws), "language": COUNTRY_LANG.get(loc.country, "en"),
            "whatsapp": mobile_digits(loc.mobile, loc.country) or mobile_digits(loc.phone, loc.country),
            "example_link": opp.example_link, "do_not_contact": opp.do_not_contact_at is not None}


def set_example_link(db: Session, ws, actor, opp: Opportunity, link: str | None) -> None:
    if opp.erased_at:
        raise DomainError("erased", "This prospect was erased.", 409)
    link = (link or "").strip() or None
    if link and (len(link) > 500 or not LINK.match(link)):
        raise DomainError("invalid_link", "Paste a full web address starting with https:// (up to 500 characters).", 422)
    opp.example_link = link
    audit(db, ws, actor, "opportunity.example_link_set", "opportunity", opp.id, details={"set": link is not None})


# ------------------------------------------------------------------ templates
def templates(db: Session, ws) -> list[MessageTemplate]:
    rows = db.scalars(select(MessageTemplate).where(MessageTemplate.workspace_id == ws, MessageTemplate.archived_at.is_(None))
                      .order_by(MessageTemplate.sort, MessageTemplate.created_at)).all()
    if not rows and not db.scalar(select(func.count()).select_from(MessageTemplate).where(MessageTemplate.workspace_id == ws)):
        for i, t in enumerate(DEFAULT_TEMPLATES):
            db.add(MessageTemplate(workspace_id=ws, channel="whatsapp", sort=i, **t))
        db.flush()
        return templates(db, ws)
    return list(rows)


def template_out(t: MessageTemplate) -> dict[str, Any]:
    return {"id": str(t.id), "name": t.name, "channel": t.channel, "language": t.language, "step": t.step, "body": t.body, "sort": t.sort}


def save_template(db: Session, ws, actor, t: MessageTemplate | None, body: dict[str, Any]) -> MessageTemplate:
    name = (body.get("name") or "").strip()
    text = (body.get("body") or "").strip()
    if not name or len(name) > 80:
        raise DomainError("invalid_name", "Give the template a name of up to 80 characters.", 422)
    if not text or len(text) > 1000:
        raise DomainError("invalid_body", "Write the message (up to 1,000 characters).", 422)
    unknown = sorted(set(re.findall(r"\{(\w+)\}", text)) - set(PLACEHOLDERS))
    if unknown:
        raise DomainError("unknown_placeholder", "Unknown placeholder: " + ", ".join("{" + u + "}" for u in unknown)
                          + ". Use {business}, {city}, {example_link} or {my_name}.", 422)
    if body.get("language") not in LANGS or body.get("step") not in ("first", "follow_up"):
        raise DomainError("invalid_template", "Choose the language and whether it is a first message or a follow-up.", 422)
    if t is None:
        t = MessageTemplate(workspace_id=ws, channel="whatsapp", sort=int(body.get("sort") or 100))
        db.add(t)
    t.name, t.body, t.language, t.step = name, text, body["language"], body["step"]
    db.flush()
    audit(db, ws, actor, "message_template.saved", "message_template", t.id)
    return t
