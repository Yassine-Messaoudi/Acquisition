"""Optional website check (spec §5.4 and §12 §9). Off unless WEBSITE_CHECKS_ENABLED=true.

What it may observe: the HTTP outcome, redirects, whether HTTPS worked with a verified certificate, the page title,
visible contact routes, and obviously broken internal paths. It never claims to measure mobile usability,
accessibility, performance, search ranking, conversion or security.

Network boundary:
- every URL, every redirect hop and every probed path goes through url_guard.check_url (scheme, credentials, port,
  internal names, every resolved address);
- the connection is opened to an address that check returned (no second, unchecked DNS lookup), while TLS still
  verifies the certificate against the host name;
- redirects are followed manually (at most 3), with the complete policy reapplied;
- bodies are capped, never decompressed, and read under a total deadline;
- only a fixed set of headers is sent: no cookies, authorization or proxy settings (http.client ignores *_PROXY);
- GET only: no forms are submitted, no sign-in is attempted;
- at most MAX_REQUESTS requests per check, spaced out, and one check per host per configured period.
"""
from __future__ import annotations

import http.client
import re
import socket
import ssl
import time
import uuid
from datetime import timedelta
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import url_guard
from .config import get_settings
from .db import SessionLocal, utcnow
from .models import Company, Location, SourcePolicy, WebsiteCheck
from .shared import DomainError, audit

USER_AGENT = "caw-sitecheck/1 (one-page check of a business's own site; no crawling)"
MAX_BODY = 512 * 1024
TIMEOUT = 10.0
DEADLINE = 30.0
MAX_REDIRECTS = 3
MAX_PROBES = 3
MAX_REQUESTS = 1 + MAX_REDIRECTS + MAX_PROBES
SPACING = 1.0
LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 2
LIMITATIONS = ("A basic HTTP check does not measure mobile usability, accessibility, performance, search ranking, "
               "conversion or security. A timeout or error is not proof that the business has no website.")
_CONTACT = re.compile(r"contact|kontakt|contactez|nous-contacter|joindre|rendez-vous|reservation|réservation|devis", re.I)
_SKIP_EXT = re.compile(r"\.(pdf|jpe?g|png|gif|webp|svg|ico|css|js|zip|mp4|mp3|docx?|xlsx?)$", re.I)

Dial = Callable[[str, int, float], socket.socket]
# Overridable in tests; production uses the real resolver and a direct TCP connection.
RESOLVER: url_guard.Resolver | None = None
DIAL: Dial | None = None
SLEEP: Callable[[float], None] = time.sleep


def enabled() -> bool:
    return get_settings().website_checks_enabled


def _dial(ip: str, port: int, timeout: float) -> socket.socket:
    return socket.create_connection((ip, port), timeout=timeout)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: float, dial: Dial):
        super().__init__(host, port=port, timeout=timeout)
        self._ip, self._dial_fn = ip, dial

    def connect(self) -> None:
        self.sock = self._dial_fn(self._ip, self.port, self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: float, dial: Dial):
        super().__init__(host, port=port, timeout=timeout, context=ssl.create_default_context())
        self._ip, self._dial_fn = ip, dial

    def connect(self) -> None:
        sock = self._dial_fn(self._ip, self.port, self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)  # certificate checked against the name


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.in_title = False
        self.links: list[tuple[str, str]] = []
        self._a: list[str] | None = None
        self._href = ""
        self.forms = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self.in_title = True
        elif tag == "a":
            self._href, self._a = (dict(attrs).get("href") or "").strip(), []
        elif tag == "form":
            self.forms += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        elif tag == "a" and self._a is not None:
            if len(self.links) < 500:
                self.links.append((self._href, " ".join("".join(self._a).split())[:80]))
            self._a = None

    def handle_data(self, data: str) -> None:
        if self.in_title and sum(map(len, self.title)) < 400:
            self.title.append(data)
        if self._a is not None:
            self._a.append(data)


class _Budget:
    def __init__(self) -> None:
        self.requests = 0
        self.start = time.monotonic()

    def take(self) -> None:
        if self.requests >= MAX_REQUESTS:
            raise DomainError("check_budget", "Request budget for this check used up.", 429)
        if time.monotonic() - self.start > DEADLINE:
            raise TimeoutError("check deadline reached")
        if self.requests:
            SLEEP(SPACING)
        self.requests += 1


def _request(url: str, budget: _Budget, read_body: bool) -> dict[str, Any]:
    """One GET to a vetted address. Returns status, headers of interest and (optionally) a capped body."""
    ips = url_guard.check_url(url, RESOLVER)
    budget.take()
    parts = urlsplit(url)
    host = parts.hostname or ""
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
    cls = _PinnedHTTPS if secure else _PinnedHTTP
    conn = cls(host, port, ips[0], TIMEOUT, DIAL or _dial)
    try:
        conn.putrequest("GET", path, skip_accept_encoding=True)
        for k, v in (("User-Agent", USER_AGENT), ("Accept", "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"),
                     ("Accept-Encoding", "identity"), ("Connection", "close")):
            conn.putheader(k, v)
        conn.endheaders()
        resp = conn.getresponse()
        out: dict[str, Any] = {"status": resp.status, "location": resp.getheader("Location"),
                               "content_type": (resp.getheader("Content-Type") or "").split(";")[0].strip().lower(),
                               "charset": _charset(resp.getheader("Content-Type") or ""),
                               "encoding": (resp.getheader("Content-Encoding") or "identity").strip().lower(),
                               "address": ips[0]}
        if read_body:
            chunks, size = [], 0
            while size <= MAX_BODY:
                if time.monotonic() - budget.start > DEADLINE:
                    raise TimeoutError("check deadline reached")
                chunk = resp.read(min(16384, MAX_BODY + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            body = b"".join(chunks)
            out["truncated"] = len(body) > MAX_BODY
            out["body"] = body[:MAX_BODY]
        return out
    finally:
        conn.close()


def _charset(ct: str) -> str:
    m = re.search(r"charset=([\w.-]+)", ct, re.I)
    return m.group(1) if m else "utf-8"


def inspect(url: str) -> dict[str, Any]:
    """Run the bounded check and return objective observations. Raises nothing for network outcomes."""
    budget = _Budget()
    start = url.strip()
    result: dict[str, Any] = {"requested_url": start, "redirects": [], "limitations": LIMITATIONS}
    current = start
    try:
        resp = _request(current, budget, read_body=True)
        while resp["status"] in (301, 302, 303, 307, 308) and resp["location"]:
            if len(result["redirects"]) >= MAX_REDIRECTS:
                result["outcome"] = "too_many_redirects"
                result["note"] = f"More than {MAX_REDIRECTS} redirects; not followed further."
                return _finish(result, current, resp, budget)
            nxt = urljoin(current, resp["location"])
            result["redirects"].append({"from": current, "to": nxt, "status": resp["status"]})
            current = nxt
            resp = _request(current, budget, read_body=True)
    except DomainError as e:
        result["outcome"] = "blocked" if e.code == "url_blocked" else ("unresolvable" if e.code == "url_unresolvable" else "stopped")
        result["note"] = e.message
        result["final_url"] = current
        result["requests"] = budget.requests
        return result
    except ssl.SSLError as e:
        result["outcome"] = "tls_failed"
        result["note"] = f"HTTPS connection failed certificate or protocol checks ({e.__class__.__name__}: {getattr(e, 'reason', '') or e})."
        result["final_url"] = current
        result["requests"] = budget.requests
        return result
    except (TimeoutError, socket.timeout):
        result["outcome"] = "timeout"
        result["note"] = "No answer in time. This is not proof that the site is absent."
        result["final_url"] = current
        result["requests"] = budget.requests
        return result
    except (OSError, http.client.HTTPException) as e:
        result["outcome"] = "connection_failed"
        result["note"] = f"The connection failed ({e.__class__.__name__}). This is not proof that the site is absent."
        result["final_url"] = current
        result["requests"] = budget.requests
        return result
    result["outcome"] = "ok" if 200 <= resp["status"] < 300 else "http_error"
    return _finish(result, current, resp, budget)


def _finish(result: dict[str, Any], current: str, resp: dict[str, Any], budget: _Budget) -> dict[str, Any]:
    parts = urlsplit(current)
    result.update({"final_url": current, "http_status": resp["status"], "content_type": resp["content_type"] or None,
                   "https": parts.scheme == "https",
                   "upgraded_to_https": urlsplit(result["requested_url"]).scheme == "http" and parts.scheme == "https",
                   "truncated": resp.get("truncated", False)})
    if result["outcome"] != "ok":
        result["requests"] = budget.requests
        return result
    if resp["encoding"] not in ("identity", ""):
        result["note"] = f"The page was sent {resp['encoding']}-compressed although identity was requested; it was not decoded."
        result["requests"] = budget.requests
        return result
    if resp["content_type"] not in ("text/html", "application/xhtml+xml"):
        result["note"] = "Not an HTML page; no content was read."
        result["requests"] = budget.requests
        return result
    page = _Page()
    try:
        page.feed(resp["body"].decode(resp["charset"], errors="replace"))
        page.close()
    except (LookupError, AssertionError):
        page.feed(resp["body"].decode("utf-8", errors="replace"))
    title = " ".join("".join(page.title).split())
    result["title"] = title[:200] or None
    routes: list[dict[str, Any]] = []
    internal: list[str] = []
    seen: set[str] = set()
    mailto = tel = 0
    for href, text in page.links:
        low = href.lower()
        if low.startswith("mailto:"):
            mailto += 1
            continue
        if low.startswith("tel:"):
            tel += 1
            continue
        if not href or low.startswith(("#", "javascript:", "data:")):
            continue
        target = urlsplit(urljoin(current, href))
        if target.scheme not in ("http", "https") or (target.hostname or "") != (parts.hostname or ""):
            continue
        path = target.path or "/"
        if path in seen or _SKIP_EXT.search(path):
            continue
        seen.add(path)
        if _CONTACT.search(path) or _CONTACT.search(text):
            routes.append({"kind": "contact_page", "path": path[:200], "label": text[:80] or None})
            internal.insert(0, path)
        elif path != (parts.path or "/"):
            internal.append(path)
    if mailto:
        routes.append({"kind": "email_link", "count": mailto})  # addresses are not stored
    if tel:
        routes.append({"kind": "phone_link", "count": tel})
    if page.forms:
        routes.append({"kind": "form", "count": page.forms})  # never submitted
    result["contact_routes"] = routes[:10]
    probes = []
    for path in internal[:MAX_PROBES]:
        url = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
        try:
            r = _request(url, budget, read_body=False)
            probes.append({"path": path[:200], "status": r["status"]})
        except DomainError as e:
            probes.append({"path": path[:200], "status": None, "note": e.message})
            if e.code == "check_budget":
                break
        except (OSError, TimeoutError, http.client.HTTPException) as e:
            probes.append({"path": path[:200], "status": None, "note": e.__class__.__name__})
    result["checked_paths"] = probes
    result["broken_paths"] = [p for p in probes if p["status"] in (404, 410)]
    result["requests"] = budget.requests
    return result


# ----------------------------------------------------------------- queue
def _location_source(db: Session, loc: Location) -> SourcePolicy | None:
    co = db.get(Company, loc.company_id)
    return db.get(SourcePolicy, co.source_policy_id) if co and co.source_policy_id else None


def request_check(db: Session, ws: uuid.UUID, location_id: uuid.UUID, user_id: uuid.UUID | None) -> WebsiteCheck:
    if not enabled():
        raise DomainError("website_checks_disabled",
                          "Automated website checks are off (WEBSITE_CHECKS_ENABLED=false). Record a manual observation instead.", 409)
    loc = db.get(Location, location_id)
    if loc is None or loc.workspace_id != ws:
        raise DomainError("not_found", "Location not found.", 404)
    if not loc.website_url:
        raise DomainError("no_website_url", "Record the website URL first.", 422)
    src = _location_source(db, loc)
    if src is not None and (src.status == "prohibited" or src.perm_enrichment == "no"):
        raise DomainError("source_forbids_enrichment",
                          f"The source '{src.name}' does not permit enrichment of its records; no automated check.", 409)
    try:  # refuse at once a URL the policy rejects; an unresolvable host is still checked and recorded with its date
        url_guard.check_url(loc.website_url, RESOLVER)
    except DomainError as e:
        if e.code != "url_unresolvable":
            raise
    host = (urlsplit(loc.website_url.strip()).hostname or "").lower().rstrip(".")
    hours = get_settings().website_check_min_hours_per_host
    since = utcnow() - timedelta(hours=hours)
    recent = db.scalar(select(WebsiteCheck).where(WebsiteCheck.workspace_id == ws, WebsiteCheck.host == host,
                                                  WebsiteCheck.created_at > since).order_by(WebsiteCheck.created_at.desc()).limit(1))
    if recent is not None:
        raise DomainError("check_rate_limited",
                          f"{host} was already checked in the last {hours} h; use that result.", 429)
    job = WebsiteCheck(workspace_id=ws, location_id=loc.id, url=loc.website_url.strip(), host=host, requested_by=user_id)
    db.add(job)
    db.flush()
    audit(db, ws, user_id, "website_check.requested", "location", loc.id, details={"host": host})
    return job


def run_once() -> bool:
    if not enabled():
        return False
    now = utcnow()
    with SessionLocal() as db:
        for stale in db.scalars(select(WebsiteCheck).where(WebsiteCheck.status == "running", WebsiteCheck.lease_until < now)
                                .with_for_update(skip_locked=True)).all():
            stale.status = "queued" if stale.attempts < MAX_ATTEMPTS else "failed"
            stale.error = None if stale.status == "queued" else "The worker stopped while checking this site."
        job = db.scalar(select(WebsiteCheck).where(WebsiteCheck.status == "queued").order_by(WebsiteCheck.created_at)
                        .limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.commit()
            return False
        job.status, job.attempts, job.started_at, job.lease_until = "running", job.attempts + 1, now, now + LEASE
        db.commit()
        job_id, url = job.id, job.url
    try:
        result, error = inspect(url), None
    except Exception as e:  # noqa: BLE001 - recorded for the operator
        result, error = None, f"{e.__class__.__name__}"
    with SessionLocal() as db:
        job = db.get(WebsiteCheck, job_id)
        if job.status == "running":
            job.status = "failed" if error else "done"
            job.result, job.error = result, error
            job.finished_at, job.lease_until = utcnow(), None
        db.commit()
    return True


def check_out(c: WebsiteCheck) -> dict[str, Any]:
    return {"id": str(c.id), "url": c.url, "host": c.host, "status": c.status, "created_at": c.created_at.isoformat(),
            "finished_at": c.finished_at.isoformat() if c.finished_at else None, "result": c.result, "error": c.error}
