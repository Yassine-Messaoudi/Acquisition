"""Map search over OpenStreetMap (faked: no network) and adding places as prospects."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app import osm
from app.models import Contact, Evidence, Location, Opportunity, SourcePolicy

ZURICH = dict(south=47.35, west=8.48, north=47.40, east=8.58)
ELEMENTS = [
    {"type": "node", "id": 101, "lat": 47.371, "lon": 8.538,
     "tags": {"shop": "hairdresser", "name": "Fictional Fade Zürich", "addr:street": "Teststrasse", "addr:housenumber": "5",
              "addr:postcode": "8001", "addr:city": "Zürich", "phone": "+41 44 000 00 01", "email": "hello@fade-zurich.example",
              "mobile": "+41 79 000 00 02", "opening_hours": "Tu-Sa 09:00-18:00"}},
    {"type": "way", "id": 202, "center": {"lat": 47.38, "lon": 8.54},
     "tags": {"shop": "hairdresser", "name": "Fictional Insta Cuts", "website": "https://www.instagram.com/insta.cuts.example"}},
    {"type": "node", "id": 303, "lat": 47.36, "lon": 8.52,
     "tags": {"shop": "hairdresser", "name": "Fictional Salon With Site", "website": "salon-with-site.example"}},
    {"type": "node", "id": 404, "lat": 47.36, "lon": 8.50, "tags": {"shop": "hairdresser"}},  # no name: skipped
]


@pytest.fixture
def fake(monkeypatch):
    calls: list[str] = []
    osm._cache.clear()

    def fetch(query):
        calls.append(query)
        if "(id:" in query:  # re-read on add: only the requested elements
            wanted = {f"{t}/{i}" for t, ids in (("node", "101,303"), ("way", "202")) for i in ids.split(",")}
            asked = {f"{t}/{i}" for t in ("node", "way", "relation") for part in query.split(f"{t}(id:")[1:]
                     for i in part.split(")")[0].split(",")}
            return {"elements": [e for e in ELEMENTS if f"{e['type']}/{e['id']}" in asked & wanted]}
        return {"elements": ELEMENTS}

    monkeypatch.setattr(osm, "FETCH", fetch)
    monkeypatch.setattr(osm, "_throttle", lambda ws: None)
    return calls


def test_website_classes():
    assert osm.website_class({}) == ("none", None)
    assert osm.website_class({"contact:instagram": "x"}) == ("social", None)
    assert osm.website_class({"website": "https://facebook.com/x"})[0] == "social"
    assert osm.website_class({"website": "booksy.com/en/123"})[0] == "social"
    assert osm.website_class({"website": "shop.example"}) == ("listed", "https://shop.example")


def test_place_keeps_a_separate_mobile_number():
    el = {"type": "node", "id": 7, "lat": 47.3, "lon": 8.5,
          "tags": {"name": "Fictional Two Phones", "phone": "+41 44 000 00 09", "contact:mobile": "+41 79 000 00 09"}}
    p = osm._place(el, "CH")
    assert p["phone"] == "+41 44 000 00 09" and p["mobile"] == "+41 79 000 00 09"
    assert osm._place({**el, "tags": {"name": "Fictional One Phone"}}, "CH")["mobile"] is None


def test_search_colours_and_query(client, db, owner, fake):
    r = client.get("/api/v1/map/search", params={"category": "hairdresser", "country": "CH", **ZURICH})
    assert r.status_code == 200, r.text
    d = r.json()
    names = {p["name"]: p for p in d["places"]}
    assert set(names) == {"Fictional Fade Zürich", "Fictional Insta Cuts", "Fictional Salon With Site"}
    assert names["Fictional Fade Zürich"]["website_class"] == "none"
    assert names["Fictional Fade Zürich"]["address"] == "Teststrasse 5"  # street first in CH
    assert names["Fictional Insta Cuts"]["website_class"] == "social" and names["Fictional Insta Cuts"]["lat"] == 47.38
    assert names["Fictional Salon With Site"]["website_class"] == "listed"
    assert d["counts"] == {"none": 1, "social": 1, "listed": 1} and "OpenStreetMap" in d["attribution"]
    q = fake[0]
    assert '["shop"="hairdresser"]' in q and "47.35000,8.48000,47.40000,8.58000" in q

    bad = client.get("/api/v1/map/search", params={"category": "x];out;", "country": "CH", **ZURICH})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_category"
    big = client.get("/api/v1/map/search", params={"category": "hairdresser", "country": "CH",
                                                    "south": 45.8, "west": 5.9, "north": 47.8, "east": 10.5})
    assert big.status_code == 422 and big.json()["error"]["code"] == "area_too_large"
    assert len(fake) == 1  # refused requests never reach OpenStreetMap


def test_add_places_as_prospects(client, db, owner, fake):
    r = client.post("/api/v1/map/add", json={"osm_refs": ["node/101", "way/202", "node/303"], "country": "CH"})
    assert r.status_code == 201, r.text
    assert r.json()["added"] == 3 and set(r.json()["prospects"]) == {"node/101", "way/202", "node/303"}
    ws = owner.workspace_id
    locs = {l.trading_name: l for l in db.scalars(select(Location).where(Location.workspace_id == ws)).all()}
    fade = locs["Fictional Fade Zürich"]
    assert fade.website_status == "no_link_in_source" and fade.osm_ref == "node/101" and float(fade.latitude) == 47.371
    assert fade.timezone == "Europe/Zurich" and fade.phone == "+41 44 000 00 01" and fade.locality == "Zürich"
    assert fade.mobile == "+41 79 000 00 02" and fade.opening_hours == "Tu-Sa 09:00-18:00"
    assert locs["Fictional Insta Cuts"].website_status == "social_or_booking_only"
    assert locs["Fictional Salon With Site"].website_status == "not_searched"
    assert locs["Fictional Salon With Site"].website_url == "https://salon-with-site.example"
    ev = db.scalar(select(Evidence).where(Evidence.subject_id == fade.id, Evidence.claim_type == "no_independent_website"))
    assert ev.verification_state == "unverified" and "Not proof" in ev.value  # the operator must check it
    opp = db.scalar(select(Opportunity).where(Opportunity.location_id == fade.id))
    c = db.get(Contact, opp.primary_contact_id)
    assert c.email == "hello@fade-zurich.example" and c.source_policy_id is not None
    src = db.get(SourcePolicy, c.source_policy_id)
    assert src.name == osm.SOURCE_NAME and src.perm_prospecting == "unknown" and "ODbL" in src.attribution

    # Adding again creates nothing; the search now links to the prospect.
    again = client.post("/api/v1/map/add", json={"osm_refs": ["node/101"], "country": "CH"}).json()
    assert again["added"] == 0 and again["already"] == 1
    assert len(db.scalars(select(SourcePolicy).where(SourcePolicy.name == osm.SOURCE_NAME)).all()) == 1
    found = client.get("/api/v1/map/search", params={"category": "hairdresser", "country": "CH", **ZURICH}).json()
    assert all(p["prospect_id"] for p in found["places"])

    mine = client.get("/api/v1/map/prospects", params=ZURICH).json()
    assert {p["name"]: p["website_class"] for p in mine["prospects"]} == {
        "Fictional Fade Zürich": "none", "Fictional Insta Cuts": "social", "Fictional Salon With Site": "listed"}

    assert client.post("/api/v1/map/add", json={"osm_refs": ["node/1;drop"], "country": "CH"}).json()["error"]["code"] == "invalid_ref"


def test_search_is_throttled(owner, db, monkeypatch):
    monkeypatch.setattr(osm, "FETCH", lambda q: {"elements": []})
    osm._last.clear()
    osm._cache.clear()
    osm.search(db, owner.workspace_id, category="bakery", country="FR", **ZURICH)
    with pytest.raises(Exception) as e:  # a different area is a new request: throttled
        osm.search(db, owner.workspace_id, category="bakery", country="FR", south=46.0, west=6.0, north=46.1, east=6.1)
    assert getattr(e.value, "code", None) == "osm_rate_limited"
    osm._last.clear()


def test_repeat_and_zoomed_in_searches_use_recent_results(client, owner, fake):
    params = {"category": "hairdresser", "country": "CH", **ZURICH}
    first = client.get("/api/v1/map/search", params=params).json()
    again = client.get("/api/v1/map/search", params=params).json()
    assert first["cached"] is False and again["cached"] is True and len(fake) == 1
    assert len(again["places"]) == len(first["places"]) == 3
    # Zooming in inside the searched area: no new request, only the places inside.
    inner = client.get("/api/v1/map/search", params={**params, "south": 47.365, "west": 8.53, "north": 47.39, "east": 8.545}).json()
    assert inner["cached"] is True and [p["name"] for p in inner["places"]] == ["Fictional Fade Zürich", "Fictional Insta Cuts"]
    # Another type, or an area outside, asks OpenStreetMap again.
    client.get("/api/v1/map/search", params={**params, "category": "bakery"})
    assert len(fake) == 2


def test_place_search(client, owner, monkeypatch):
    seen = []

    def fake(url):
        seen.append(url)
        return [{"display_name": "Lausanne, Vaud, Switzerland", "lat": "46.52", "lon": "6.63", "type": "city",
                 "boundingbox": ["46.50", "46.60", "6.58", "6.72"]}, {"display_name": "broken"}]

    monkeypatch.setattr(osm, "PLACE_FETCH", fake)
    r = client.get("/api/v1/map/place", params={"q": "  Lausanne ", "country": "CH"})
    assert r.status_code == 200, r.text
    assert r.json() == [{"name": "Lausanne, Vaud, Switzerland", "lat": 46.52, "lon": 6.63, "kind": "city",
                         "bounds": {"south": 46.5, "north": 46.6, "west": 6.58, "east": 6.72}}]
    assert "q=Lausanne&" in seen[0] and "countrycodes=ch" in seen[0]
    assert client.get("/api/v1/map/place", params={"q": "L"}).json()["error"]["code"] == "place_too_short"


def test_busy_servers_are_retried_with_growing_waits(monkeypatch):
    import io
    import urllib.error

    from app.shared import DomainError

    answers = ["busy", "busy", "ok"]
    waits: list[float] = []

    def urlopen(req, timeout):
        a = answers.pop(0) if answers else "busy"
        if a == "busy":
            raise urllib.error.HTTPError(req.full_url, 502, "at capacity", {}, io.BytesIO(b""))
        return io.BytesIO(b'{"elements": []}')

    monkeypatch.setattr(osm, "FETCH", None)
    monkeypatch.setattr(osm.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(osm, "SLEEP", waits.append)
    monkeypatch.setattr(osm, "get_settings", lambda: type("S", (), {"osm_overpass_url": "https://overpass.test/api"})())
    assert osm._post("[out:json];") == {"elements": []}
    assert waits == [4, 8]

    answers.clear()  # always busy: gives up after the last wait with a clear message
    waits.clear()
    with pytest.raises(DomainError) as e:
        osm._post("[out:json];")
    assert e.value.code == "osm_busy" and waits == [4, 8, 16]
