"""Tests for strict real-world data accuracy policy: provenance, tag mapping, missing/conflicting/outdated evidence, and moderation."""

from __future__ import annotations

import json

from backend.db import execute_write, query_one
from backend.models.user_model import create_user
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints
from scripts.normalize_data import normalize_osm_element
from tests.conftest import get_csrf_token


def _seed_osm_place_with_tags(tags: dict, name: str = "Civic Metro Station") -> int:
    cat_id = query_one("SELECT id FROM categories WHERE slug = 'transport'")["id"]
    ds_id = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")["id"]
    place_id = execute_write(
        """
        INSERT INTO places (name, category_id, city, district, state, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES (%s, %s, 'Bengaluru', 'Bengaluru Urban', 'Karnataka', 12.975, 77.606, 'external_dataset', 'unverified', %s, 1)
        """,
        (name, cat_id, ds_id),
    )
    execute_write(
        """
        INSERT INTO external_place_references (place_id, data_source_id, external_id, raw_tags_json)
        VALUES (%s, %s, %s, %s)
        """,
        (place_id, ds_id, f"osm:node/test-{place_id}", json.dumps(tags)),
    )
    return place_id


def test_osm_tag_mapping_strict_single_facility_and_not_verified():
    tags = {
        "name": "Sample Hospital",
        "wheelchair": "yes",
        "toilets:wheelchair": "yes",
        "tactile_paving": "yes",
    }
    hints = map_osm_tags_to_facility_hints(tags)

    # wheelchair=yes maps ONLY to wheelchair-entrance, NEVER ramps/elevators/parking
    assert "wheelchair-entrance" in hints
    assert "accessible-toilets" in hints
    assert "tactile-indicators" in hints
    assert "ramps" not in hints
    assert "elevators-lifts" not in hints
    assert "accessible-parking" not in hints

    for slug, hint in hints.items():
        assert hint["effective_status"] == "NOT VERIFIED", f"{slug} must stay NOT VERIFIED"
        assert hint["provenance"] == "osm_reported"

    # normalize_osm_element must NEVER convert wheelchair=yes/no into AVAILABLE/UNAVAILABLE
    norm_yes = normalize_osm_element(
        {"type": "node", "id": 101, "lat": 12.97, "lon": 77.59, "tags": {"name": "A", "wheelchair": "yes"}},
        "healthcare",
        "2026-12-13",
    )
    norm_no = normalize_osm_element(
        {"type": "node", "id": 102, "lat": 12.97, "lon": 77.59, "tags": {"name": "B", "wheelchair": "no"}},
        "healthcare",
        "2026-12-13",
    )
    assert norm_yes["wheelchair_entrance_status"] == "NOT VERIFIED"
    assert norm_no["wheelchair_entrance_status"] == "NOT VERIFIED"


def test_place_detail_separates_osm_hints_from_verified_and_rejects_missing_evidence(app_ctx, client):
    place_id = _seed_osm_place_with_tags({"wheelchair": "yes", "tactile_paving": "yes"})
    detail = client.get(f"/api/places/{place_id}").get_json()["place"]

    # Place has OSM hints, yet all 14 facilities MUST remain NOT VERIFIED
    assert len(detail["osm_tag_hints"]) == 2
    assert all(f["status"] == "NOT VERIFIED" for f in detail["facilities"])
    we = next(f for f in detail["facilities"] if f["slug"] == "wheelchair-entrance")
    assert "Unverified" in we["provenance_label"]
    assert we["osm_tag_hint"]["raw_tags"] == {"wheelchair": "yes"}

    # Admin attempting to mark AVAILABLE without traceable evidence must be rejected (HTTP 400)
    create_user("Admin", "admin@example.org", "Password123", role_name="admin")
    csrf = get_csrf_token(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf = login.get_json()["csrf_token"]
    fac_id = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'wheelchair-entrance'")["id"]

    bad_verify = client.post(
        "/api/admin/observations/verify",
        json={
            "place_id": place_id,
            "facility_id": fac_id,
            "status": "AVAILABLE",
            "evidence_summary": "",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_verify.status_code == 400
    assert "evidence" in bad_verify.get_json()["error"].lower()

    # Moderator candidate queue shows OSM hint place while keeping status NOT VERIFIED
    cand_res = client.get("/api/admin/osm-candidates").get_json()
    assert any(c["place_id"] == place_id for c in cand_res["items"])


def test_conflicting_and_outdated_evidence_policies(app_ctx, client):
    place_id = _seed_osm_place_with_tags({"toilets:wheelchair": "yes"}, name="District Library")
    create_user("Admin", "admin@example.org", "Password123", role_name="admin")
    create_user("Contributor", "contrib@example.org", "Password123", role_name="contributor")
    fac_id = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'accessible-toilets'")["id"]

    # 1. Admin verifies with old observation date (>24 months) -> surfaces outdated limitation
    csrf = get_csrf_token(client)
    adm_login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf = adm_login.get_json()["csrf_token"]
    ver = client.post(
        "/api/admin/observations/verify",
        json={
            "place_id": place_id,
            "facility_id": fac_id,
            "status": "AVAILABLE",
            "verification_method": "admin_site_audit",
            "observation_date": "2022-01-15",
            "evidence_summary": "Verified ground-floor accessible toilet with grab bars in 2022 audit.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert ver.status_code == 200

    detail_old = client.get(f"/api/places/{place_id}").get_json()["place"]
    toilet_old = next(f for f in detail_old["facilities"] if f["slug"] == "accessible-toilets")
    assert toilet_old["is_outdated"] is True
    assert toilet_old["confidence_level"] == "outdated"
    assert "24 months" in toilet_old["limitations_note"]

    # 2. Contributor reports conflicting observation (UNAVAILABLE)
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    csrf_c = get_csrf_token(client)
    c_login = client.post(
        "/api/auth/login",
        json={"email": "contrib@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf_c},
    )
    csrf_c = c_login.get_json()["csrf_token"]
    rep = client.post(
        "/api/community/reports",
        json={
            "report_type": "accessibility_observation",
            "place_id": place_id,
            "facility_id": fac_id,
            "proposed_status": "UNAVAILABLE",
            "observation_date": "2026-12-10",
            "notes": "Accessible toilet locked for renovation and currently unusable.",
        },
        headers={"X-CSRF-Token": csrf_c},
    )
    assert rep.status_code == 201
    report_id = rep.get_json()["report_id"]

    # 3. Admin inspects queue -> sees conflict indicator, flags conflict -> resets to NOT VERIFIED
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_c})
    csrf_a2 = get_csrf_token(client)
    a2 = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf_a2},
    )
    csrf_a2 = a2.get_json()["csrf_token"]

    queue = client.get("/api/admin/reports?status=pending").get_json()["items"]
    queued = next(r for r in queue if r["id"] == report_id)
    assert queued["has_conflict"] is True
    assert len(queued["osm_tag_hints"]) == 1

    flag_res = client.post(
        f"/api/admin/reports/{report_id}/moderate",
        json={"decision": "flag_conflict", "review_comments": "Locked during renovation; needs re-inspection."},
        headers={"X-CSRF-Token": csrf_a2},
    )
    assert flag_res.status_code == 200

    detail_after = client.get(f"/api/places/{place_id}").get_json()["place"]
    toilet_after = next(f for f in detail_after["facilities"] if f["slug"] == "accessible-toilets")
    assert toilet_after["status"] == "NOT VERIFIED"
    assert toilet_after["is_conflicting"] is True
    assert toilet_after["confidence_level"] == "conflicting"

    conflicts_res = client.get("/api/admin/conflicts").get_json()["items"]
    assert any(c["place_id"] == place_id for c in conflicts_res)
