"""Optional website check: the network boundary first, then the observations and the queue.

A local HTTP server stands in for prospect sites. Fictional host names resolve (through an injected resolver) to
public documentation-free addresses; the injected dialer proves the connection goes only to a vetted address and
then reaches the local server. Nothing leaves the machine.
"""
from __future__ import annotations

import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import select

from app import retention, sitecheck
from app.models import WebsiteCheck
from app.shared import DomainError

from factories import prospect, source

PUBLIC = {"site.example": ["93.184.216.34"], "www.site.example": ["93.184.216.35"],
          "rebind.example": ["10.0.0.5"], "v6map.example": ["::ffff:127.0.0.1"]}

HOME = b"""<!doctype html><html><head><title>  Garage   des Tests  </title></head><body>
<a href="/contact">Nous contacter</a> <a href="/services">Services</a> <a href="/old">Ancienne page</a>
<a href="/tarifs.pdf">Tarifs</a> <a href="https://elsewhere.example/">Partenaire</a>
<a href="mailto:owner@site.example">Email</a> <a href="tel:+33100000000">Appeler</a>
<form action="/send" method="post"><input name="x"></form></body></html>"""


class Site:
    def __init__(self):
        self.routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        self.delay = 0.0
        site = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                site.requests.append((self.headers.get("Host", ""), self.path, dict(self.headers)))
                if site.delay:
                    time.sleep(site.delay)
                status, headers, body = site.routes.get(f"{self.headers.get('Host')}{self.path}", (404, {}, b"not found"))
                self.send_response(status)
                for k, v in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            do_POST = None  # a check must never submit anything

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def site(monkeypatch):
    s = Site()
    dials: list[tuple[str, int]] = []
    resolved: list[str] = []

    def resolver(host):
        resolved.append(host)
        if host not in PUBLIC:
            raise OSError("no such host")
        return PUBLIC[host]

    def dial(ip, port, timeout):
        dials.append((ip, port))
        vetted = {a for v in PUBLIC.values() for a in v}
        assert ip in vetted, f"dialled an address that was not returned by the policy: {ip}"
        return socket.create_connection(("127.0.0.1", s.port), timeout=timeout)

    monkeypatch.setattr(sitecheck, "RESOLVER", resolver)
    monkeypatch.setattr(sitecheck, "DIAL", dial)
    monkeypatch.setattr(sitecheck, "SLEEP", lambda _s: None)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # must be ignored
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    s.dials, s.resolved = dials, resolved
    yield s
    s.server.shutdown()


def test_check_records_objective_observations_only(site):
    site.routes = {
        "site.example/": (301, {"Location": "http://www.site.example/accueil"}, b""),
        "www.site.example/accueil": (200, {}, HOME),
        "www.site.example/contact": (200, {}, b"<html>contact</html>"),
        "www.site.example/services": (200, {}, b"<html>ok</html>"),
    }
    r = sitecheck.inspect("http://site.example/")
    assert r["outcome"] == "ok" and r["http_status"] == 200
    assert r["redirects"] == [{"from": "http://site.example/", "to": "http://www.site.example/accueil", "status": 301}]
    assert r["title"] == "Garage des Tests"
    assert r["https"] is False and r["upgraded_to_https"] is False
    kinds = {x["kind"]: x for x in r["contact_routes"]}
    assert kinds["contact_page"]["path"] == "/contact"
    assert kinds["email_link"] == {"kind": "email_link", "count": 1}  # the address itself is not stored
    assert "owner@site.example" not in str(r)
    assert kinds["phone_link"]["count"] == 1 and kinds["form"]["count"] == 1
    assert [p["path"] for p in r["checked_paths"]] == ["/contact", "/services", "/old"]  # contact first, .pdf/external skipped
    assert r["broken_paths"] == [{"path": "/old", "status": 404}]
    assert r["requests"] == 5 <= sitecheck.MAX_REQUESTS
    assert "does not measure mobile usability" in r["limitations"]
    # Only GET, only vetted addresses, nothing identifying the operator, proxies ignored.
    assert {ip for ip, _ in site.dials} <= {"93.184.216.34", "93.184.216.35"}
    for host, path, headers in site.requests:
        low = {k.lower(): v for k, v in headers.items()}
        assert "cookie" not in low and "authorization" not in low and "proxy-authorization" not in low
        assert low["accept-encoding"] == "identity" and low["user-agent"].startswith("caw-sitecheck/")
    assert not any("elsewhere" in h for h, _, _ in site.requests)


@pytest.mark.parametrize("target,why", [
    ("http://169.254.169.254/latest/meta-data/", "is refused"),  # cloud metadata address
    ("http://rebind.example/", "private"),
    ("http://v6map.example/", "loopback"),
    ("http://site.example:8080/", "Port 8080"),
    ("file:///etc/passwd", "Only http and https"),
    ("http://user:pw@site.example/", "credentials"),
    ("http://metadata.google.internal/", "internal name"),
])
def test_every_redirect_hop_is_rechecked(site, target, why):
    site.routes = {"site.example/": (302, {"Location": target}, b"")}
    r = sitecheck.inspect("http://site.example/")
    assert r["outcome"] == "blocked", r
    assert why in r["note"]
    assert len(site.requests) == 1  # the forbidden hop was never contacted


def test_dns_rebinding_between_requests_is_refused(site, monkeypatch):
    answers = iter([["93.184.216.34"], ["10.1.2.3"], ["10.1.2.3"], ["10.1.2.3"]])
    monkeypatch.setattr(sitecheck, "RESOLVER", lambda host: next(answers))
    site.routes = {"site.example/": (200, {}, b'<title>t</title><a href="/contact">Contact</a>')}
    r = sitecheck.inspect("http://site.example/")
    assert r["outcome"] == "ok"
    assert r["checked_paths"][0]["status"] is None and "private" in r["checked_paths"][0]["note"]
    assert site.dials == [("93.184.216.34", 80)]


def test_redirect_loop_stops_at_the_limit(site):
    site.routes = {"site.example/": (302, {"Location": "/a"}, b""), "site.example/a": (302, {"Location": "/b"}, b""),
                   "site.example/b": (302, {"Location": "/c"}, b""), "site.example/c": (302, {"Location": "/"}, b"")}
    r = sitecheck.inspect("http://site.example/")
    assert r["outcome"] == "too_many_redirects" and len(site.requests) == 4


def test_body_is_capped_and_compressed_bodies_are_not_decoded(site, monkeypatch):
    monkeypatch.setattr(sitecheck, "MAX_BODY", 1000)
    site.routes = {"site.example/": (200, {}, b"<title>big</title>" + b"x" * 5000)}
    r = sitecheck.inspect("http://site.example/")
    assert r["truncated"] is True and r["title"] == "big"

    site.routes = {"site.example/": (200, {"Content-Encoding": "gzip"}, b"\x1f\x8b" + b"\0" * 50)}
    r = sitecheck.inspect("http://site.example/")
    assert "not decoded" in r["note"] and "title" not in r

    site.routes = {"site.example/": (200, {"Content-Type": "application/octet-stream"}, b"\0" * 10)}
    assert "Not an HTML page" in sitecheck.inspect("http://site.example/")["note"]


def test_timeout_and_unknown_host_are_not_proof_of_absence(site, monkeypatch):
    monkeypatch.setattr(sitecheck, "TIMEOUT", 0.3)
    site.delay = 1.5
    site.routes = {"site.example/": (200, {}, b"<title>slow</title>")}
    r = sitecheck.inspect("http://site.example/")
    assert r["outcome"] == "timeout" and "not proof" in r["note"]
    site.delay = 0
    r = sitecheck.inspect("http://nowhere.example/")
    assert r["outcome"] == "unresolvable" and "not proof" in r["note"]


def test_requests_are_refused_unless_enabled_permitted_and_not_recent(db, owner, site, monkeypatch):
    ws = owner.workspace_id
    _, loc, _, _, _ = prospect(db, ws)
    with pytest.raises(DomainError) as e:
        sitecheck.request_check(db, ws, loc.id, owner.id)
    assert e.value.code == "website_checks_disabled"

    monkeypatch.setattr(sitecheck, "enabled", lambda: True)
    with pytest.raises(DomainError) as e:
        sitecheck.request_check(db, ws, loc.id, owner.id)
    assert e.value.code == "no_website_url"
    loc.website_url = "http://localhost:8080/admin"
    with pytest.raises(DomainError) as e:
        sitecheck.request_check(db, ws, loc.id, owner.id)
    assert e.value.code == "url_blocked"

    no_enrich = source(db, ws, name="No enrichment", perm_enrichment="no")
    _, loc2, _, _, _ = prospect(db, ws, src=no_enrich, email="b@site-b.example", name="Other")
    loc2.website_url = "http://www.site.example/"
    with pytest.raises(DomainError) as e:
        sitecheck.request_check(db, ws, loc2.id, owner.id)
    assert e.value.code == "source_forbids_enrichment"

    loc.website_url = "http://site.example/"
    sitecheck.request_check(db, ws, loc.id, owner.id)
    with pytest.raises(DomainError) as e:
        sitecheck.request_check(db, ws, loc.id, owner.id)
    assert e.value.code == "check_rate_limited"
    db.commit()


def test_worker_api_and_erasure(client, db, owner, site, monkeypatch):
    ws = owner.workspace_id
    _, loc, _, opp, _ = prospect(db, ws)
    loc.website_url = "http://site.example/"
    db.commit()
    r = client.post(f"/api/v1/locations/{loc.id}/website-check")
    assert r.status_code == 409 and r.json()["error"]["code"] == "website_checks_disabled"
    assert sitecheck.run_once() is False  # the worker does nothing while disabled

    monkeypatch.setattr(sitecheck, "enabled", lambda: True)
    site.routes = {"site.example/": (200, {}, b"<title>Garage</title><a href='/contact'>Contact</a>"),
                   "site.example/contact": (200, {}, b"ok")}
    r = client.post(f"/api/v1/locations/{loc.id}/website-check")
    assert r.status_code == 202 and r.json()["status"] == "queued"
    check_id = r.json()["id"]
    assert sitecheck.run_once() is True
    got = client.get(f"/api/v1/website-checks/{check_id}").json()
    assert got["status"] == "done" and got["result"]["title"] == "Garage"
    detail = client.get(f"/api/v1/opportunities/{opp.id}").json()
    assert detail["website_checks_enabled"] is True and detail["website_checks"][0]["id"] == check_id
    assert "bounded checks" in client.get("/api/v1/diagnostics").json()["website_checks"]

    db.expire_all()
    retention.erase_prospect(db, ws, owner.id, db.get(type(opp), opp.id), "removal request", suppress=False)
    db.commit()
    assert db.scalars(select(WebsiteCheck).where(WebsiteCheck.location_id == loc.id)).all() == []


def _cert(tmp_path, name):
    """A throwaway CA and a server certificate for `name` (test only)."""
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = dt.datetime.now(dt.timezone.utc)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "caw test CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256()))
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(2)
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False).sign(ca_key, hashes.SHA256()))
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)  # noqa: E731
    (tmp_path / "ca.pem").write_bytes(pem(ca))
    (tmp_path / "srv.pem").write_bytes(pem(leaf) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(tmp_path / "ca.pem"), str(tmp_path / "srv.pem")


def test_https_is_pinned_but_still_verifies_the_host_name(site, tmp_path, monkeypatch):
    import ssl

    ca, srv = _cert(tmp_path, "www.site.example")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(srv)
    site.server.socket = ctx.wrap_socket(site.server.socket, server_side=True)
    site.routes = {"site.example/": (301, {"Location": "https://www.site.example/"}, b""),
                   "www.site.example/": (200, {}, b"<title>Secure</title>")}

    # Untrusted CA: refused, recorded as a TLS failure (never retried without verification).
    r = sitecheck.inspect("https://www.site.example/")
    assert r["outcome"] == "tls_failed" and "CERTIFICATE_VERIFY_FAILED" in r["note"]

    real = ssl.create_default_context
    monkeypatch.setattr(sitecheck.ssl, "create_default_context", lambda *a, **k: real(cafile=ca))
    r = sitecheck.inspect("https://www.site.example/")
    assert r["outcome"] == "ok" and r["https"] is True and r["title"] == "Secure"
    assert site.dials[-1] == ("93.184.216.35", 443)

    # Same vetted address, certificate for another name: refused.
    PUBLIC["other.example"] = ["93.184.216.35"]
    try:
        r = sitecheck.inspect("https://other.example/")
        assert r["outcome"] == "tls_failed" and "CERTIFICATE_VERIFY_FAILED" in r["note"], r["note"]
    finally:
        del PUBLIC["other.example"]
