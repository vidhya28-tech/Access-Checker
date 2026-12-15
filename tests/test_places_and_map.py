"""Tests for place search, state/district/category filters, accessibility statuses, and map APIs."""

from __future__ import annotations

from backend.db import execute_write, query_one
from backend.models.user_model import create_user
from tests.conftest import get_csrf_token


def _seed_sample_places() -> tuple[int, int]:
    hc_cat = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")["id"]
    hc_sub = query_one("SELECT id FROM categories WHERE slug = 'hospitals'")["id"]
    tr_cat = query_one("SELECT id FROM categories WHERE slug = 'transport'")["id"]
    tr_sub = query_one("SELECT id FROM categories WHERE slug = 'metro-stations'")["id"]
    ds_id = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")["id"]

    p1 = execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, 1)
        """,
        ("Victoria Public Hospital", hc_cat, hc_sub, "Bengaluru", "Bengaluru Urban", "Karnataka", 12.9635, 77.5736, ds_id),
    )
    p2 = execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, 1)
        """,
        ("Rajiv Chowk Metro Station", tr_cat, tr_sub, "New Delhi", "New Delhi", "Delhi", 28.6328, 77.2197, ds_id),
    )
    return p1, p2


def test_place_search_filters_and_strict_not_verified_defaults(app_ctx, client):
    p1, p2 = _seed_sample_places()

    # State filtering must return only matching state
    ka_res = client.get("/api/places?state=Karnataka").get_json()
    assert ka_res["total"] == 1
    assert ka_res["items"][0]["name"] == "Victoria Public Hospital"

    # District filtering
    dl_res = client.get("/api/places?state=Delhi&district=New%20Delhi").get_json()
    assert dl_res["total"] == 1
    assert dl_res["items"][0]["id"] == p2

    # Category filtering
    hc_res = client.get("/api/places?category=healthcare").get_json()
    assert hc_res["total"] == 1
    assert hc_res["items"][0]["id"] == p1

    # Place details must return all 14 facilities defaulting to NOT VERIFIED (never UNAVAILABLE)
    detail = client.get(f"/api/places/{p1}").get_json()["place"]
    assert len(detail["facilities"]) == 14
    assert all(f["status"] == "NOT VERIFIED" for f in detail["facilities"])

    # Nearby API
    nearby = client.get("/api/places/nearby?lat=12.9716&lon=77.5946&radius_km=10")
    assert nearby.status_code == 200
    assert nearby.get_json()["count"] == 1
    assert nearby.get_json()["items"][0]["id"] == p1

    # Nearby outside India must fail validation
    bad_nearby = client.get("/api/places/nearby?lat=51.5074&lon=-0.1278")
    assert bad_nearby.status_code == 400

    # Map markers API
    markers = client.get("/api/places/map?state=Karnataka").get_json()
    assert markers["count"] == 1
    assert "do not imply accessibility verification" in markers["marker_note"]


def test_admin_direct_facility_verification_and_history(app_ctx, client):
    p1, _ = _seed_sample_places()
    create_user("Admin", "admin@example.org", "Password123", role_name="admin")
    csrf = get_csrf_token(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf = login.get_json()["csrf_token"]

    fac = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'ramps'")["id"]
    ver_res = client.post(
        "/api/admin/observations/verify",
        json={
            "place_id": p1,
            "facility_id": fac,
            "status": "AVAILABLE",
            "evidence_summary": "Measured ramp slope and handrails",
            "verification_notes": "Site check completed",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert ver_res.status_code == 200

    detail = client.get(f"/api/places/{p1}").get_json()["place"]
    assert detail["verification_status"] == "verified"
    ramps = next(f for f in detail["facilities"] if f["slug"] == "ramps")
    assert ramps["status"] == "AVAILABLE"
    # Remaining 13 facilities must remain NOT VERIFIED
    others = [f for f in detail["facilities"] if f["slug"] != "ramps"]
    assert all(f["status"] == "NOT VERIFIED" for f in others)
    assert len(detail["verification_history"]) == 1
