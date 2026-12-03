"""SPF, DKIM and DMARC record checks for the sender domain (Section 11.5).

Records alone do not prove that a transmitted message authenticates; the readiness test message does that.
A lookup error is `unknown`, never `fail` and never `pass`.
"""
from __future__ import annotations

import re
from typing import Any, Callable

Resolver = Callable[[str, str], list[str]]  # (name, rdtype) -> list of record strings; raises LookupError on NXDOMAIN


class LookupFailed(Exception):
    """The DNS query could not be answered (timeout, no nameservers). Distinct from 'no such record'."""


def dns_resolver(name: str, rdtype: str) -> list[str]:
    import dns.exception
    import dns.resolver

    try:
        ans = dns.resolver.resolve(name, rdtype, lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except (dns.exception.Timeout, dns.resolver.NoNameservers, dns.resolver.NoResolverConfiguration) as e:
        raise LookupFailed(str(e)) from e
    out = []
    for r in ans:
        if rdtype == "TXT":
            out.append(b"".join(r.strings).decode("utf-8", errors="replace"))
        else:
            out.append(r.to_text())
    return out


_resolver: Resolver = dns_resolver


def set_resolver(r: Resolver | None) -> None:  # tests
    global _resolver
    _resolver = r or dns_resolver


SPF_LOOKUP_TERMS = re.compile(r"^[+\-~?]?(include:|a\b|a:|a/|mx\b|mx:|mx/|ptr|exists:|redirect=)", re.IGNORECASE)


def _txt(name: str) -> list[str]:
    return _resolver(name, "TXT")


def check_spf(domain: str) -> dict[str, Any]:
    try:
        recs = [r for r in _txt(domain) if r.lower().startswith("v=spf1")]
    except LookupFailed as e:
        return {"status": "unknown", "detail": f"DNS lookup failed: {e}"}
    if not recs:
        return {"status": "fail", "detail": f"No SPF record (TXT 'v=spf1 …') on {domain}."}
    if len(recs) > 1:
        return {"status": "fail", "detail": "More than one SPF record: receivers treat this as an error.", "records": recs}
    rec = recs[0]
    terms = rec.split()[1:]
    lookups = sum(1 for t in terms if SPF_LOOKUP_TERMS.match(t))
    all_term = next((t.lower() for t in terms if t.lower().lstrip("+-~?") == "all"), None)
    out = {"record": rec, "dns_lookup_terms": lookups}
    if all_term in ("+all", "all"):
        return {**out, "status": "fail", "detail": "'+all' authorizes every server on the internet."}
    if lookups > 10:
        return {**out, "status": "fail", "detail": f"{lookups} DNS-lookup terms at the top level (limit 10)."}
    if all_term is None and not any(t.lower().startswith("redirect=") for t in terms):
        return {**out, "status": "warn", "detail": "No 'all' mechanism: unauthorized senders get a neutral result."}
    if all_term == "?all":
        return {**out, "status": "warn", "detail": "'?all' is neutral; prefer '~all' or '-all'."}
    return {**out, "status": "pass", "detail": f"SPF published ({all_term or 'redirect'}). Your provider must be included."}


def check_dmarc(domain: str) -> dict[str, Any]:
    try:
        recs = [r for r in _txt(f"_dmarc.{domain}") if r.replace(" ", "").lower().startswith("v=dmarc1")]
    except LookupFailed as e:
        return {"status": "unknown", "detail": f"DNS lookup failed: {e}"}
    if not recs:
        return {"status": "fail", "detail": f"No DMARC record at _dmarc.{domain}."}
    if len(recs) > 1:
        return {"status": "fail", "detail": "More than one DMARC record.", "records": recs}
    tags = {}
    for part in recs[0].split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            tags[k.strip().lower()] = v.strip()
    p = tags.get("p", "").lower()
    out = {"record": recs[0], "policy": p, "adkim": tags.get("adkim", "r"), "aspf": tags.get("aspf", "r"),
           "reports": bool(tags.get("rua"))}
    if p not in ("none", "quarantine", "reject"):
        return {**out, "status": "fail", "detail": "DMARC policy (p=) is missing or invalid."}
    if p == "none":
        return {**out, "status": "warn", "detail": "p=none monitors only. It satisfies a basic requirement but does not "
                                                  "protect your domain."}
    return {**out, "status": "pass", "detail": f"DMARC p={p}" + ("" if out["reports"] else "; no aggregate report address")}


def check_dkim(domain: str, selector: str | None) -> dict[str, Any]:
    if not selector:
        return {"status": "unknown", "detail": "Enter the DKIM selector your provider uses (e.g. the part before "
                                               "'._domainkey'). A selector cannot be discovered from DNS."}
    name = f"{selector}._domainkey.{domain}"
    try:
        recs = _txt(name)
    except LookupFailed as e:
        return {"status": "unknown", "detail": f"DNS lookup failed: {e}"}
    if not recs:
        try:  # many providers publish the key behind a CNAME; TXT resolution follows it, so none means absent
            cname = _resolver(name, "CNAME")
        except LookupFailed:
            cname = []
        return {"status": "fail", "detail": f"No DKIM key at {name}" + (f" (CNAME {cname[0]} has no TXT key)" if cname else ".")}
    rec = " ".join(recs)
    m = re.search(r"(?:^|;)\s*p=([^;]*)", rec)
    if m is None:
        return {"status": "fail", "detail": "The DKIM record has no public key (p=).", "record": rec[:200]}
    if not m.group(1).strip():
        return {"status": "fail", "detail": "The DKIM key is revoked (empty p=).", "record": rec[:200]}
    return {"status": "pass", "detail": f"DKIM public key published at {name}.", "record": rec[:120] + ("…" if len(rec) > 120 else "")}


def check_mx(domain: str) -> dict[str, Any]:
    try:
        mx = _resolver(domain, "MX")
    except LookupFailed as e:
        return {"status": "unknown", "detail": f"DNS lookup failed: {e}"}
    if not mx:
        return {"status": "warn", "detail": "No MX record: replies and bounces to this domain may not arrive."}
    return {"status": "pass", "detail": ", ".join(sorted(mx))[:200]}


def check_domain(domain: str, dkim_selector: str | None) -> dict[str, Any]:
    domain = domain.strip().lower().rstrip(".")
    checks = {"spf": check_spf(domain), "dkim": check_dkim(domain, dkim_selector), "dmarc": check_dmarc(domain),
              "mx": check_mx(domain)}
    statuses = [c["status"] for c in checks.values()]
    overall = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "warn" if "warn" in statuses else "pass"
    failed = [k.upper() for k, c in checks.items() if c["status"] in ("fail", "unknown")]
    summary = {"pass": f"SPF, DKIM and DMARC are published for {domain}.",
               "warn": f"Records published for {domain}, with warnings.",
               "fail": f"Missing or invalid: {', '.join(failed)}.",
               "unknown": f"Could not verify: {', '.join(failed)}."}[overall]
    return {"status": overall, "summary": summary + " Records alone do not prove that a sent message authenticates; "
                                                    "run the readiness test.", "domain": domain, "checks": checks}
