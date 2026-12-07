"""Map search over OpenStreetMap data (Overpass API), and adding places as prospects.

OpenStreetMap is open data (ODbL): free to use with attribution ("© OpenStreetMap contributors"). What it says about a
website is what volunteers recorded: a missing `website` tag is *not* proof that a business has no website, so places are
added with an unverified observation that the operator checks before relying on it.

Only the map rectangle and a fixed category filter are sent to Overpass; no workspace data leaves the server.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import utcnow
from .models import Company, Contact, Evidence, Location, Opportunity, SourcePolicy
from .shared import DomainError, audit, email_key

# Fixed category filters (never built from user text).
CATEGORIES: dict[str, tuple[str, list[str]]] = {
    "hairdresser": ("Hairdressers & barbers", ['["shop"="hairdresser"]']),
    "beauty": ("Beauty salons", ['["shop"="beauty"]']),
    "restaurant": ("Restaurants", ['["amenity"="restaurant"]']),
    "cafe": ("Cafés", ['["amenity"="cafe"]']),
    "fast_food": ("Fast food", ['["amenity"="fast_food"]']),
    "bakery": ("Bakeries", ['["shop"="bakery"]']),
    "butcher": ("Butchers", ['["shop"="butcher"]']),
    "florist": ("Florists", ['["shop"="florist"]']),
    "clothes": ("Clothes shops", ['["shop"="clothes"]']),
    "car_repair": ("Car repair", ['["shop"="car_repair"]']),
    "tradesman": ("Plumbers, electricians, painters", ['["craft"~"^(plumber|electrician|painter|carpenter|roofer)$"]']),
    "dentist": ("Dentists", ['["amenity"="dentist"]']),
    "fitness": ("Gyms & fitness", ['["leisure"="fitness_centre"]']),
}
SOCIAL_HOSTS = ("facebook.com", "instagram.com", "tiktok.com", "linkedin.com", "twitter.com", "x.com", "youtube.com",
                "wa.me", "whatsapp.com", "linktr.ee", "planity.com", "treatwell.", "booksy.com", "fresha.com",
                "pagesjaunes.fr", "local.ch", "search.ch", "yelp.", "tripadvisor.", "google.com", "goo.gl")
TIMEZONES = {"CH": "Europe/Zurich", "FR": "Europe/Paris", "DE": "Europe/Berlin", "AT": "Europe/Vienna",
             "BE": "Europe/Brussels", "NL": "Europe/Amsterdam", "LU": "Europe/Luxembourg", "IT": "Europe/Rome",
             "ES": "Europe/Madrid", "PT": "Europe/Lisbon", "GB": "Europe/London", "IE": "Europe/Dublin",
             "MA": "Africa/Casablanca", "TN": "Africa/Tunis", "DZ": "Africa/Algiers"}
MAX_SPAN_DEG = 0.6          # roughly a large city and its surroundings
MAX_RESULTS = 800
TIMEOUT = 95                # seconds; the public servers can be slow at busy times
SOURCE_NAME = "OpenStreetMap (map search)"
USER_AGENT = "ClientAcquisitionWorkspace/1.0 (self-hosted; map search)"

FETCH: Callable[[str], dict[str, Any]] | None = None   # tests replace this; default posts to Overpass
_last: dict[str, float] = {}
_lock = threading.Lock()


def _post(query: str) -> dict[str, Any]:
    if FETCH is not None:
        return FETCH(query)
    data = urllib.parse.urlencode({"data": query}).encode()
    urls = [u.strip() for u in get_settings().osm_overpass_url.split(",") if u.strip()]
    seen: set[str] = set()  # what went wrong on each server: busy, slow, unreachable
    for wait in BUSY_RETRY_WAITS:  # "at capacity": the servers ask clients to retry with growing waits
        if wait:
            if "busy" not in seen or "slow" in seen:
                break  # retry only when a server said it was busy (a slow one already used its time)
            SLEEP(wait)
            seen = set()
        result = _try_servers(urls, data, seen)
        if result is not None:
            return result
    if "busy" in seen:
        raise DomainError("osm_busy", "The OpenStreetMap search servers are busy right now. Wait a minute and try again.", 503)
    if "slow" in seen:
        raise DomainError("osm_slow", "OpenStreetMap is answering very slowly right now. Try again in a minute, or search a smaller area.", 504)
    raise DomainError("osm_unavailable", "The OpenStreetMap search servers could not be reached. Try again in a minute.", 502)


BUSY_RETRY_WAITS = (0, 4, 8, 16)  # seconds before each attempt; total stays well under the browser's wait
SLEEP = time.sleep


def _try_servers(urls: list[str], data: bytes, seen: set[str]) -> dict[str, Any] | None:
    for url in urls:  # public instances share the load; a busy, slow or broken one is skipped
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - fixed, configured https endpoints
                return json.loads(r.read(20_000_000))
        except urllib.error.HTTPError as e:
            if e.code == 400:
                raise DomainError("osm_query_refused", "OpenStreetMap refused the search. Try a smaller area.", 502) from None
            seen.add("busy" if e.code in (429, 502, 503, 504) else "unreachable")
        except urllib.error.URLError as e:
            seen.add("slow" if isinstance(e.reason, TimeoutError) else "unreachable")
        except TimeoutError:
            seen.add("slow")
        except (OSError, ValueError):  # includes an error page instead of data (a broken mirror)
            seen.add("unreachable")
    return None


def _throttle(ws) -> None:
    gap = get_settings().osm_min_seconds_between_searches
    with _lock:
        now = time.monotonic()
        last = _last.get(str(ws))
        if last is not None and now - last < gap:
            raise DomainError("osm_rate_limited", f"One map search every {gap} seconds, please.", 429)
        _last[str(ws)] = now


# Recent results, so searching the same city again (or zooming in after a search) is instant and spares the public servers.
CACHE_SECONDS = 30 * 60
_cache: list[tuple[float, str, tuple[float, float, float, float], list[dict[str, Any]]]] = []


def _remember(category: str, box: tuple[float, float, float, float], elements: list[dict[str, Any]]) -> None:
    with _lock:
        _cache.append((time.monotonic(), category, box, elements))
        del _cache[:-30]


def _cached(category: str, south: float, west: float, north: float, east: float):
    """Elements of a recent search of the same type whose area contains this one (filtered to it), or (None, False)."""
    now = time.monotonic()
    with _lock:
        _cache[:] = [c for c in _cache if now - c[0] < CACHE_SECONDS]
        for _, cat, (s, w, n, e), els in reversed(_cache):
            if cat == category and s <= south and w <= west and n >= north and e >= east:
                if len(els) > MAX_RESULTS and (s, w, n, e) != (south, west, north, east):
                    continue  # a truncated result may miss places in the smaller area
                inside = [el for el in els if _inside(el, south, west, north, east)]
                return inside, True
    return None, False


def _inside(el: dict[str, Any], south: float, west: float, north: float, east: float) -> bool:
    lat = el.get("lat", (el.get("center") or {}).get("lat"))
    lon = el.get("lon", (el.get("center") or {}).get("lon"))
    return lat is not None and lon is not None and south <= lat <= north and west <= lon <= east


def _bbox(south: float, west: float, north: float, east: float) -> str:
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise DomainError("invalid_area", "The map area is not valid.", 422)
    if north - south > MAX_SPAN_DEG or east - west > MAX_SPAN_DEG:
        raise DomainError("area_too_large", "Zoom in to a city or a region before searching (the area is too large).", 422)
    return f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"


def website_class(tags: dict[str, str]) -> tuple[str, str | None]:
    """('listed'|'social'|'none', url). Social and booking pages are not an independent website."""
    url = tags.get("website") or tags.get("contact:website") or tags.get("url")
    social = tags.get("contact:facebook") or tags.get("contact:instagram") or tags.get("facebook") or tags.get("instagram")
    if url:
        u = url.strip()
        if not u.lower().startswith(("http://", "https://")):
            u = "https://" + u
        host = (urllib.parse.urlsplit(u).hostname or "").lower()
        if any(h in host for h in SOCIAL_HOSTS):
            return "social", u
        return "listed", u
    if social:
        return "social", None
    return "none", None


def _place(el: dict[str, Any], country: str) -> dict[str, Any] | None:
    tags = el.get("tags") or {}
    name = (tags.get("name") or "").strip()
    if not name:
        return None
    lat = el.get("lat", (el.get("center") or {}).get("lat"))
    lon = el.get("lon", (el.get("center") or {}).get("lon"))
    if lat is None or lon is None:
        return None
    street = " ".join(x for x in (tags.get("addr:housenumber"), tags.get("addr:street")) if x) if country not in (
        "CH", "DE", "AT", "NL", "BE", "IT", "ES", "PT", "LU") else " ".join(
        x for x in (tags.get("addr:street"), tags.get("addr:housenumber")) if x)
    kind, url = website_class(tags)
    return {
        "osm_ref": f"{el['type']}/{el['id']}", "name": name[:300], "lat": float(lat), "lon": float(lon),
        "address": street or None, "postal_code": tags.get("addr:postcode"), "city": tags.get("addr:city"),
        "country": (tags.get("addr:country") or country).upper()[:2],
        "phone": tags.get("phone") or tags.get("contact:phone") or tags.get("contact:mobile"),
        # A separate mobile number, when one is tagged besides the main phone (mobiles are usually on WhatsApp).
        "mobile": tags.get("mobile") or tags.get("contact:mobile"),
        "email": tags.get("email") or tags.get("contact:email"),
        "website": url, "website_class": kind, "opening_hours": tags.get("opening_hours"),
        "activity": tags.get("shop") or tags.get("amenity") or tags.get("craft") or tags.get("leisure"),
    }


def search(db: Session, ws, *, category: str, country: str, south: float, west: float, north: float, east: float) -> dict[str, Any]:
    if category not in CATEGORIES:
        raise DomainError("invalid_category", "Choose a business type.", 422)
    country = (country or "").upper()
    if len(country) != 2 or not country.isalpha():
        raise DomainError("invalid_country", "Choose a country.", 422)
    box = _bbox(south, west, north, east)
    elements, cached = _cached(category, south, west, north, east)
    if elements is None:
        _throttle(ws)
        parts = "".join(f"nwr{f}({box});" for f in CATEGORIES[category][1])
        elements = _post(f"[out:json][timeout:80];({parts});out center tags {MAX_RESULTS + 1};").get("elements", [])
        _remember(category, (south, west, north, east), elements)
    data = {"elements": elements}
    places = [p for p in (_place(el, country) for el in data.get("elements", [])) if p]
    truncated = len(data.get("elements", [])) > MAX_RESULTS
    places = places[:MAX_RESULTS]
    known = dict(db.execute(select(Location.osm_ref, Opportunity.id).join(Opportunity, Opportunity.location_id == Location.id)
                            .where(Location.workspace_id == ws, Location.osm_ref.in_([p["osm_ref"] for p in places]))).all()) \
        if places else {}
    for p in places:
        p["prospect_id"] = str(known[p["osm_ref"]]) if p["osm_ref"] in known else None
    counts = {k: sum(1 for p in places if p["website_class"] == k) for k in ("none", "social", "listed")}
    return {"places": places, "truncated": truncated, "counts": counts, "category": category, "cached": cached,
            "attribution": "© OpenStreetMap contributors (ODbL)", "searched_at": utcnow().isoformat()}


def _source(db: Session, ws) -> SourcePolicy:
    src = db.scalar(select(SourcePolicy).where(SourcePolicy.workspace_id == ws, SourcePolicy.name == SOURCE_NAME))
    if src:
        return src
    src = SourcePolicy(
        workspace_id=ws, name=SOURCE_NAME, publisher="OpenStreetMap contributors", url="https://www.openstreetmap.org",
        source_type="open_data", terms_url="https://www.openstreetmap.org/copyright", status="approved",
        perm_retention="yes", perm_enrichment="yes", perm_export="yes", perm_prospecting="unknown",
        attribution="© OpenStreetMap contributors, ODbL", reviewed_at=utcnow().date(),
        explanation="Open data under the Open Database License: may be stored and reused with attribution. Records are "
                    "volunteer-maintained and may be outdated; a missing website tag is not proof of no website. "
                    "Prospecting by email still needs your review of each contact (set 'prospecting' when decided).")
    db.add(src)
    db.flush()
    return src


def add(db: Session, ws, actor, *, osm_refs: list[str], country: str) -> dict[str, Any]:
    refs = list(dict.fromkeys(r.strip() for r in osm_refs if r and r.strip()))
    if not refs:
        raise DomainError("nothing_selected", "Select at least one place.", 422)
    if len(refs) > 50:
        raise DomainError("too_many", "Add at most 50 places at a time.", 422)
    ids: dict[str, list[str]] = {"node": [], "way": [], "relation": []}
    for r in refs:
        t, _, i = r.partition("/")
        if t not in ids or not i.isdigit():
            raise DomainError("invalid_ref", f"Unknown map reference {r!r}.", 422)
        ids[t].append(i)
    country = (country or "").upper()
    existing = set(db.scalars(select(Location.osm_ref).where(Location.workspace_id == ws, Location.osm_ref.in_(refs))).all())
    todo = {t: [i for i in v if f"{t}/{i}" not in existing] for t, v in ids.items()}
    created: list[str] = []
    if any(todo.values()):
        # Re-read the places from OpenStreetMap: what is stored comes from the source, not from the browser.
        q = "".join(f"{t}(id:{','.join(v)});" for t, v in todo.items() if v)
        data = _post(f"[out:json][timeout:80];({q});out center tags;")
        src = _source(db, ws)
        today = utcnow()
        for el in data.get("elements", []):
            p = _place(el, country)
            if not p or p["osm_ref"] in existing:
                continue
            created.append(_create(db, ws, actor, p, src, today))
            existing.add(p["osm_ref"])
    audit(db, ws, actor, "map.places_added", "source_policy", None, details={"added": len(created), "requested": len(refs)})
    db.flush()
    linked = {ref: str(oid) for ref, oid in db.execute(
        select(Location.osm_ref, Opportunity.id).join(Opportunity, Opportunity.location_id == Location.id)
        .where(Location.workspace_id == ws, Location.osm_ref.in_(refs))).all()}
    return {"added": len(created), "already": len(linked) - len(created), "not_found": len(refs) - len(linked),
            "prospects": linked}


def _create(db: Session, ws, actor, p: dict[str, Any], src: SourcePolicy, now) -> str:
    country = p["country"]
    comp = Company(workspace_id=ws, legal_name=p["name"], country=country, source_policy_id=src.id)
    db.add(comp)
    db.flush()
    status = {"none": "no_link_in_source", "social": "social_or_booking_only", "listed": "not_searched"}[p["website_class"]]
    loc = Location(workspace_id=ws, company_id=comp.id, trading_name=p["name"], country=country, address=p["address"],
                   postal_code=p["postal_code"], locality=p["city"], phone=(p["phone"] or "")[:60] or None,
                   mobile=(p.get("mobile") or "")[:60] or None, opening_hours=(p.get("opening_hours") or "")[:500] or None,
                   activity=(p["activity"] or "").replace("_", " ") or None, website_url=p["website"], website_status=status,
                   timezone=TIMEZONES.get(country), latitude=Decimal(str(round(p["lat"], 6))),
                   longitude=Decimal(str(round(p["lon"], 6))), osm_ref=p["osm_ref"])
    db.add(loc)
    db.flush()
    opp = Opportunity(workspace_id=ws, company_id=comp.id, location_id=loc.id,
                      next_action="Check the website status yourself, then call or visit.")
    db.add(opp)
    db.flush()
    src_url = f"https://www.openstreetmap.org/{p['osm_ref']}"
    db.add(Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type="identity_record",
                    value=p["name"], kind="fact", source_policy_id=src.id, source_url=src_url, observed_at=now,
                    reuse_status="approved", created_by=actor))
    if p["website_class"] != "listed":
        what = "no website" if p["website_class"] == "none" else "only a social media or booking page"
        db.add(Evidence(workspace_id=ws, subject_type="location", subject_id=loc.id, claim_type="no_independent_website",
                        value=f"OpenStreetMap lists {what} for this place (read {now.date().isoformat()}). Not proof: "
                              "search the name and town yourself, then verify or reject this observation.",
                        kind="fact", source_policy_id=src.id, source_url=src_url, observed_at=now, reuse_status="approved",
                        created_by=actor))
    if p["email"] and email_key(p["email"]):
        c = Contact(workspace_id=ws, company_id=comp.id, location_id=loc.id, email=p["email"][:320],
                       email_key=email_key(p["email"]), jurisdiction=country, timezone=TIMEZONES.get(country),
                    source_policy_id=src.id, source_note=f"Published on OpenStreetMap ({src_url})")
        db.add(c)
        db.flush()
        opp.primary_contact_id = c.id
    audit(db, ws, actor, "prospect.created_from_map", "opportunity", opp.id, details={"osm_ref": p["osm_ref"]})
    return str(opp.id)


PLACE_FETCH: Callable[[str], list[dict[str, Any]]] | None = None   # tests replace this
_last_place: dict[str, float] = {}


def find_place(ws, q: str, country: str | None = None) -> list[dict[str, Any]]:
    """Cities, towns, districts or postcodes matching what the operator typed (OpenStreetMap Nominatim)."""
    q = " ".join((q or "").split())[:120]
    if len(q) < 2:
        raise DomainError("place_too_short", "Type at least two letters of a city, town or postcode.", 422)
    params = {"q": q, "format": "jsonv2", "limit": "6", "addressdetails": "0", "accept-language": "en"}
    if country and len(country) == 2 and country.isalpha():
        params["countrycodes"] = country.lower()
    url = get_settings().osm_nominatim_url + "?" + urllib.parse.urlencode(params)
    if PLACE_FETCH is not None:
        raw = PLACE_FETCH(url)
    else:
        with _lock:
            now = time.monotonic()
            if now - _last_place.get(str(ws), 0) < 1.0:
                raise DomainError("place_rate_limited", "One place search per second, please.", 429)
            _last_place[str(ws)] = now
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - fixed, configured https endpoint
                raw = json.loads(r.read(2_000_000))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise DomainError("place_unavailable", "The place search could not be reached. Try again, or pick a city from the list.", 502) from None
    out = []
    for p in raw if isinstance(raw, list) else []:
        try:
            lat, lon = float(p["lat"]), float(p["lon"])
            bb = [float(x) for x in p.get("boundingbox") or []]  # south, north, west, east
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"name": p.get("display_name") or q, "lat": lat, "lon": lon, "kind": p.get("type") or p.get("addresstype"),
                    "bounds": {"south": bb[0], "north": bb[1], "west": bb[2], "east": bb[3]} if len(bb) == 4 else None})
    return out


GREEN = ("independent_site_found",)
RED = ("no_link_in_source", "search_found_none", "owner_confirmed_none")


def prospects_in(db: Session, ws, *, south: float, west: float, north: float, east: float) -> dict[str, Any]:
    rows = db.execute(
        select(Opportunity.id, Opportunity.sales_stage, Location.trading_name, Location.latitude, Location.longitude,
               Location.website_status, Location.website_url, Location.phone, Location.locality, Location.activity)
        .join(Location, Location.id == Opportunity.location_id)
        .where(Opportunity.workspace_id == ws, Opportunity.erased_at.is_(None), Location.latitude.is_not(None),
               Location.latitude.between(south, north), Location.longitude.between(west, east))
        .limit(2000)).all()
    unplaced = db.scalar(select(Opportunity.id).join(Location, Location.id == Opportunity.location_id)
                         .where(Opportunity.workspace_id == ws, Location.latitude.is_(None)).limit(1)) is not None
    out = []
    for r in rows:
        if r.website_status in RED:
            kind = "none"
        elif r.website_status == "social_or_booking_only":
            kind = "social"
        elif r.website_status in GREEN or r.website_url:
            kind = "listed"
        elif r.website_status == "verified_problem":
            kind = "social"
        else:
            kind = "unknown"
        out.append({"id": str(r.id), "name": r.trading_name, "lat": float(r.latitude), "lon": float(r.longitude),
                    "stage": r.sales_stage, "website_status": r.website_status, "website_class": kind,
                    "phone": r.phone, "city": r.locality, "activity": r.activity})
    return {"prospects": out, "some_without_position": unplaced}
