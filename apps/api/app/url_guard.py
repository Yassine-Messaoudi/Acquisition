"""Destination policy for any future website check (Section 12 §9).

Phase 1 performs no automated fetching. This guard validates a URL and every redirect hop
against the policy so the boundary is tested before a fetcher is ever enabled.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Callable, Iterable
from urllib.parse import urljoin, urlsplit

from .shared import DomainError

ALLOWED_PORTS = {None, 80, 443}
METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}
Resolver = Callable[[str], Iterable[str]]


def _default_resolver(host: str) -> list[str]:
    return list({ai[4][0] for ai in socket.getaddrinfo(host, None)})


def _bad_ip(ip: ipaddress._BaseAddress) -> str | None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _bad_ip(ip.ipv4_mapped) or None
    if isinstance(ip, ipaddress.IPv6Address) and ip.sixtofour is not None:
        return _bad_ip(ip.sixtofour)
    checks = [
        ("loopback", ip.is_loopback), ("private", ip.is_private), ("link-local", ip.is_link_local),
        ("multicast", ip.is_multicast), ("reserved", ip.is_reserved), ("unspecified", ip.is_unspecified),
        ("non-global", not ip.is_global),
    ]
    for name, hit in checks:
        if hit:
            return name
    return None


def check_url(url: str, resolver: Resolver | None = None) -> list[str]:
    """Return the vetted IP addresses for url, or raise DomainError('url_blocked')."""
    resolver = resolver or _default_resolver
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise DomainError("url_blocked", "Malformed URL.", 422)
    if parts.scheme not in ("http", "https"):
        raise DomainError("url_blocked", "Only http and https URLs are allowed.", 422)
    if parts.username or parts.password or "@" in parts.netloc:
        raise DomainError("url_blocked", "URLs with embedded credentials are refused.", 422)
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise DomainError("url_blocked", "The URL has no host.", 422)
    if port not in ALLOWED_PORTS:
        raise DomainError("url_blocked", f"Port {port} is not allowed.", 422)
    if host in METADATA_HOSTS or host == "localhost" or host.endswith(".localhost") or host.endswith(".internal"):
        raise DomainError("url_blocked", f"Host {host} is an internal name.", 422)
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
        addresses = [str(literal)]
    except ValueError:
        try:
            addresses = list(resolver(host))
        except OSError:
            raise DomainError("url_unresolvable", f"Host {host} could not be resolved (this is not proof the site is absent).", 422)
    if not addresses:
        raise DomainError("url_unresolvable", f"Host {host} has no addresses.", 422)
    for a in addresses:
        reason = _bad_ip(ipaddress.ip_address(a.split("%")[0]))
        if reason:
            raise DomainError("url_blocked", f"{host} resolves to a {reason} address ({a}); the request is refused.", 422)
    return addresses


def check_redirect_chain(start: str, hops: list[str], resolver: Resolver | None = None, max_hops: int = 3) -> None:
    """Apply the complete policy to every hop. Relative Location values are resolved against the previous URL."""
    if len(hops) > max_hops:
        raise DomainError("url_blocked", f"More than {max_hops} redirects.", 422)
    current = start
    check_url(current, resolver)
    for loc in hops:
        current = urljoin(current, loc)
        check_url(current, resolver)
