"""Comprehensive automated tests for India-wide search, all 11 categories, cache expiry, resilience, and security."""

from __future__ import annotations

from pathlib import Path

from backend.db import execute_write, query_one
from backend.models.user_model import create_user
from backend.services import discovery_service
from backend.utils.constants import CATEGORIES_TREE, INDIA_STATES_AND_UTS
from backend.utils.text_search import collapse_spaced_initials, expand_query_variants
from tests.conftest import get_csrf_token


def test_query_normalization_and_city_spelling_variants():
    assert collapse_spaced_initials("S J C Institute of Technology") == "SJC Institute of Technology"
    variants = expand_query_variants("Hospitals in Bangalore")
    assert any("bengaluru" in v.lower() for v in variants)


def test_spaced_initials_search_finds_local_sjcit_and_rejects_sqli(app_ctx, client):
    cat_id = query_one("SELECT id FROM categories WHERE slug = 'education'")["id"]
    sub_id = query_one("SELECT id FROM categories WHERE slug = 'colleges'")["id"]
    ds_id = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Nominatim'")["id"]

    execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, website, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES ('Sri Jagadguru Chandrashekaranatha Swamiji Institute of Technology', %s, %s, 'Chadalupura', 'Chikkaballapura', 'Karnataka', 'https://sjcit.ac.in/', 13.3951113, 77.7298021, 'external_dataset', 'unverified', %s, 1)
        """,
        (cat_id, sub_id, ds_id),
    )

    # Local search with spaced initials 'S J C Institute of Technology' must now match!
    r_local = client.get("/api/places?q=S+J+C+Institute+of+Technology&state=Karnataka")
    assert r_local.status_code == 200
    data = r_local.get_json()
    assert data["total"] == 1
    assert "Swamiji Institute of Technology" in data["items"][0]["name"]

    # SQL injection attempt must be safely parameterized and return 0 rows (no error)
    r_sqli = client.get("/api/places?q=' OR '1'='1")
    assert r_sqli.status_code == 200
    assert r_sqli.get_json()["total"] == 0


def test_all_11_categories_mapping_and_misclassification_guard():
    samples = [
        ("hospital", "amenity", "City Hospital", {}, "healthcare"),
        ("college", "amenity", "Assam Engineering College", {}, "education"),
        ("station", "railway", "Chennai Central", {}, "transport"),
        ("courthouse", "amenity", "High Court", {}, "government"),
        ("park", "leisure", "Lodhi Garden", {}, "parks-recreation"),
        ("mall", "shop", "Inorbit Mall", {}, "shopping"),
        ("library", "amenity", "State Central Library", {}, "public-services"),
        ("place_of_worship", "amenity", "Kapaleeshwarar Temple", {"religion": "hindu"}, "religious-places"),
        ("restaurant", "amenity", "Udupi Cafe", {}, "hospitality"),
        ("museum", "tourism", "National Museum", {}, "tourism"),
        ("civic_hall", "amenity", "Town Plaza", {}, "other-public-places"),
    ]
    seen_cats = set()
    for osm_type, osm_cat, name, tags, expected_cat in samples:
        cat_slug, _sub = discovery_service._resolve_category_slugs(osm_type, osm_cat, name, tags)
        assert cat_slug == expected_cat
        seen_cats.add(cat_slug)
    assert len(seen_cats) == len(CATEGORIES_TREE) == 11

    # Misclassification check: hotel named 'MP Temples Inn' must stay hospitality, not religious-places
    hotel_cat, _ = discovery_service._resolve_category_slugs("hotel", "tourism", "MP Temples Inn", {})
    assert hotel_cat == "hospitality"
    bus_cat, _ = discovery_service._resolve_category_slugs("bus_stop", "highway", "Government Hospitals", {})
    assert bus_cat == "transport"


def test_discovery_pagination_cache_expiry_and_category_relevance(app_ctx, client, monkeypatch):
    assert len(INDIA_STATES_AND_UTS) == 36

    def fake_nom(query, limit=8):
        return (
            [
                {
                    "osm_type": "node",
                    "osm_id": 1001,
                    "name": "MP Temples Inn",
                    "display_name": "MP Temples Inn, Tamil Nadu, India",
                    "lat": "10.9591",
                    "lon": "79.3755",
                    "category": "tourism",
                    "type": "hotel",
                    "address": {"state": "Tamil Nadu"},
                    "extratags": {},
                },
                {
                    "osm_type": "node",
                    "osm_id": 1002,
                    "name": "Sri Pathaleswarar Temple",
                    "display_name": "Sri Pathaleswarar Temple, Viluppuram, Tamil Nadu, India",
                    "lat": "12.1180",
                    "lon": "79.4813",
                    "category": "amenity",
                    "type": "place_of_worship",
                    "address": {"state": "Tamil Nadu", "state_district": "Viluppuram"},
                    "extratags": {"religion": "hindu"},
                },
                {
                    "osm_type": "node",
                    "osm_id": 1003,
                    "name": "Meenakshi Amman Temple",
                    "display_name": "Meenakshi Amman Temple, Madurai, Tamil Nadu, India",
                    "lat": "9.9195",
                    "lon": "78.1193",
                    "category": "amenity",
                    "type": "place_of_worship",
                    "address": {"state": "Tamil Nadu", "city": "Madurai"},
                    "extratags": {"religion": "hindu"},
                },
            ],
            None,
        )

    monkeypatch.setattr(discovery_service, "_fetch_nominatim", fake_nom)
    monkeypatch.setattr(discovery_service, "_fetch_overpass_intent", lambda *a, **kw: ([], None))
    monkeypatch.setattr(discovery_service, "_fetch_google_places", lambda *a, **kw: ([], "not_configured"))

    # Hotel 'MP Temples Inn' must be filtered out for 'Temples in Tamil Nadu'
    p1 = client.get("/api/places/discover?q=Temples+in+Tamil+Nadu&page=1&page_size=1").get_json()
    assert p1["total"] == 2
    assert p1["total_pages"] == 2
    assert p1["items"][0]["category_slug"] == "religious-places"

    p2 = client.get("/api/places/discover?q=Temples+in+Tamil+Nadu&page=2&page_size=1").get_json()
    assert p2["cached"] is True
    assert p2["items"][0]["id"] != p1["items"][0]["id"]

    # Simulate expired cache -> triggers fresh fetch
    execute_write("UPDATE discovery_cache SET expires_at = '2020-01-01 00:00:00'")
    p_exp = client.get("/api/places/discover?q=Temples+in+Tamil+Nadu&page=1&page_size=2").get_json()
    assert p_exp["cached"] is False
    assert p_exp["total"] == 2


def test_api_key_never_leaked_and_unauthorized_moderation_blocked(app_ctx, client):
    app_ctx.config["GOOGLE_PLACES_API_KEY"] = "SECRET_TEST_GOOGLE_KEY_XYZ"
    res = client.get("/api/health").get_json()
    assert "SECRET_TEST_GOOGLE_KEY_XYZ" not in str(res)

    # Check frontend files contain no API key
    fe_root = Path(__file__).resolve().parent.parent / "frontend"
    for jf in (fe_root / "js").glob("*.js"):
        assert "GOOGLE_PLACES_API_KEY" not in jf.read_text(encoding="utf-8")

    # Unauthorized contributor cannot moderate discovered evidence
    create_user("Contrib", "c@example.org", "Password123", role_name="contributor")
    csrf = get_csrf_token(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "c@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf2 = login.get_json()["csrf_token"]
    mod_attempt = client.post(
        "/api/admin/discovered-evidence/1/moderate",
        json={"decision": "approve", "status": "AVAILABLE"},
        headers={"X-CSRF-Token": csrf2},
    )
    assert mod_attempt.status_code == 403
