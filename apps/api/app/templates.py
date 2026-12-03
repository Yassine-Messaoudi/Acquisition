"""Deterministic FR/EN message templates with whitelisted, typed variables (Section 13.8).

Missing required facts produce a structured error; nothing is invented.
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Any

from .shared import no_header_breaks

# Variables an operator may supply in draft.fields
OPERATOR_FIELDS = {
    "observation": "The verified observation, as a full sentence in your own words",
    "observation_evidence_id": "Evidence record that supports the observation",
    "hypothesis": "Optional full sentence: a possible consequence, phrased as a question or hypothesis",
    "offer_scope": "The bounded improvement you propose (completes \"I offer …\")",
    "next_step": "The single next step you ask for, as a full question (e.g. \"Would a 15-minute call next week suit you?\")",
    "greeting_name": "Optional recipient name for the greeting",
    "body": "Free text (manual replies only)",
}


@dataclass(frozen=True)
class Template:
    key: str
    step: str
    label: str
    required: tuple[str, ...]
    subject: dict[str, str]
    paragraphs: dict[str, list[tuple[str, str | None]]]  # (text, field that must be present or None)


T = {
    "no_independent_website": Template(
        key="no_independent_website",
        step="initial",
        label="No independent website found",
        required=("observation", "observation_evidence_id", "offer_scope", "next_step"),
        subject={"fr": "{business_name} : une question sur votre présence en ligne", "en": "{business_name}: a question about your website"},
        paragraphs={
            "fr": [
                ("Bonjour{greeting},", None),
                ("{observation}", "observation"),
                ("{hypothesis}", "hypothesis"),
                ("Je propose {offer_scope}.", "offer_scope"),
                ("{next_step}", "next_step"),
            ],
            "en": [
                ("Hello{greeting},", None),
                ("{observation}", "observation"),
                ("{hypothesis}", "hypothesis"),
                ("I offer {offer_scope}.", "offer_scope"),
                ("{next_step}", "next_step"),
            ],
        },
    ),
    "difficult_inquiry": Template(
        key="difficult_inquiry",
        step="initial",
        label="Difficult inquiry process",
        required=("observation", "observation_evidence_id", "offer_scope", "next_step"),
        subject={"fr": "{business_name} : votre formulaire de contact", "en": "{business_name}: your contact page"},
        paragraphs={
            "fr": [("Bonjour{greeting},", None), ("{observation}", "observation"), ("{hypothesis}", "hypothesis"),
                   ("Je propose {offer_scope}.", "offer_scope"), ("{next_step}", "next_step")],
            "en": [("Hello{greeting},", None), ("{observation}", "observation"), ("{hypothesis}", "hypothesis"),
                   ("I offer {offer_scope}.", "offer_scope"), ("{next_step}", "next_step")],
        },
    ),
    "follow_up": Template(
        key="follow_up",
        step="follow_up",
        label="One relevant follow-up",
        required=("next_step",),
        subject={"fr": "Re: {previous_subject}", "en": "Re: {previous_subject}"},
        paragraphs={
            "fr": [("Bonjour{greeting},", None),
                   ("Je me permets de revenir vers vous au sujet de mon précédent message.", None),
                   ("{next_step}", "next_step")],
            "en": [("Hello{greeting},", None), ("I am following up once on my previous message.", None),
                   ("{next_step}", "next_step")],
        },
    ),
    "manual_reply": Template(
        key="manual_reply",
        step="reply",
        label="Reply to the contact",
        required=("body",),
        subject={"fr": "Re: {previous_subject}", "en": "Re: {previous_subject}"},
        paragraphs={"fr": [("{body}", "body")], "en": [("{body}", "body")]},
    ),
}

FOOTER = {
    "fr": {
        "signature": "{from_name}\n{sender_name}",
        "commercial": "Ceci est un message commercial de {sender_name}.",
        "source": "Votre adresse professionnelle provient de : {contact_source}.",
        "postal": "Adresse : {postal_address}",
        "privacy": "Données personnelles : {privacy_url}",
        "optout": "Pour ne plus recevoir de messages de ma part, répondez « stop » ou utilisez ce lien : {unsubscribe_url}",
    },
    "en": {
        "signature": "{from_name}\n{sender_name}",
        "commercial": "This is a commercial message from {sender_name}.",
        "source": "Your professional address came from: {contact_source}.",
        "postal": "Postal address: {postal_address}",
        "privacy": "Privacy information: {privacy_url}",
        "optout": "To stop receiving messages from me, reply \"stop\" or use this link: {unsubscribe_url}",
    },
}


class RenderError(Exception):
    def __init__(self, missing: list[str]):
        super().__init__("missing fields: " + ", ".join(missing))
        self.missing = missing


@dataclass
class Rendered:
    subject: str
    text: str
    html: str
    sentence_evidence: dict[str, Any]


def render(template_key: str, language: str, ctx: dict[str, Any], *, commercial: bool) -> Rendered:
    tpl = T.get(template_key)
    if tpl is None:
        raise RenderError([f"unknown template {template_key}"])
    lang = language if language in ("fr", "en") else "en"
    missing = [f for f in tpl.required if not str(ctx.get(f) or "").strip()]
    for f in ("sender_name", "from_name", "business_name"):
        if not str(ctx.get(f) or "").strip():
            missing.append(f)
    if commercial and not str(ctx.get("contact_source") or "").strip():
        missing.append("contact_source")
    if ctx.get("postal_required") and not str(ctx.get("postal_address") or "").strip():
        missing.append("postal_address")
    if missing:
        raise RenderError(missing)

    values = {k: ("" if v is None else str(v).strip()) for k, v in ctx.items()}
    values["greeting"] = f" {values['greeting_name']}" if values.get("greeting_name") else ""
    subject = no_header_breaks(tpl.subject[lang].format_map(_Safe(values)), "Subject")
    paragraphs: list[str] = []
    sentence_evidence: dict[str, Any] = {}
    for text, needs in tpl.paragraphs[lang]:
        if needs and not values.get(needs):
            continue  # optional sentence omitted, never invented
        p = text.format_map(_Safe(values))
        if needs == "observation":
            sentence_evidence[str(len(paragraphs))] = values.get("observation_evidence_id")
        paragraphs.append(p)
    foot = FOOTER[lang]
    signature = foot["signature"].format_map(_Safe(values))
    if values.get("from_name") == values.get("sender_name"):
        signature = values["from_name"]  # no duplicated line when the from-name is the business name
    footer = [signature]
    if commercial:
        footer.append(foot["commercial"].format_map(_Safe(values)))
        footer.append(foot["source"].format_map(_Safe(values)))
    if values.get("postal_address"):
        footer.append(foot["postal"].format_map(_Safe(values)))
    if values.get("privacy_url"):
        footer.append(foot["privacy"].format_map(_Safe(values)))
    footer.append(foot["optout"].format_map(_Safe(values)))

    text_body = "\n\n".join(paragraphs) + "\n\n-- \n" + "\n".join(footer) + "\n"
    html_paras = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)
    html_foot = "".join(f"<p style=\"color:#555;font-size:12px\">{html.escape(f).replace(chr(10), '<br>')}</p>" for f in footer)
    html_body = f"<!doctype html><html><body>{html_paras}<hr>{html_foot}</body></html>"
    return Rendered(subject=subject, text=text_body, html=html_body, sentence_evidence=sentence_evidence)


class _Safe(dict):
    def __missing__(self, key: str) -> str:
        return ""
