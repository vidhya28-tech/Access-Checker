"""Comprehensive Section P tests for 201 CSV integrity, auth, first-admin setup,
report moderation workflow, photo evidence moderation, suggestions, and dynamic stats.
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from backend.db import query_all, query_one
from backend.models.user_model import create_user
from scripts.import_user_201_csv import CSV_FACILITY_MAP, CSV_PATH, validate_csv
from tests.conftest import get_csrf_token


def _make_image_bytes(fmt: str = "PNG") -> io.BytesIO:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(42, 110, 82)).save(buf, format=fmt)
    buf.seek(0)
    return buf


def _seed_sample_place(app_ctx) -> int:
    from backend.db import execute_write

    cat = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")
    sub = query_one("SELECT id FROM categories WHERE slug = 'hospitals'")
    ds = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")
    return execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, latitude, longitude, data_source_id, is_active)
        VALUES ('Test District Hospital', %s, %s, 'Kolar', 'Kolar', 'Karnataka', 13.136, 78.129, %s, 1)
        """,
        (cat["id"], sub["id"], ds["id"]),
    )


def test_user_201_csv_exact_integrity():
    assert CSV_PATH.exists(), f"Copied 201 CSV missing at {CSV_PATH}"
    rows = validate_csv(CSV_PATH)
    assert len(rows) == 201
    avail = sum(1 for r in rows if r["verified_status"] == "Available")
    not_ver = sum(1 for r in rows if r["verified_status"] == "Not Verified")
    assert avail == 152
    assert not_ver == 49
    assert len(CSV_FACILITY_MAP) == 8


def test_confirm_password_and_first_admin_setup(app_ctx, client):
    csrf = get_csrf_token(client)

    # Confirm password mismatch rejected
    r_mis = client.post(
        "/api/auth/register",
        json={
            "full_name": "Mismatch User",
            "email": "mismatch@example.org",
            "password": "Password123",
            "confirm_password": "Password999",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_mis.status_code == 400

    # Protected first-admin setup requires token in config & zero existing admins
    app_ctx.config["FIRST_ADMIN_SETUP_TOKEN"] = "SuperSecretSetupToken2026"
    status_res = client.get("/api/auth/admin-setup-status").get_json()
    assert status_res["has_admin"] is False
    assert status_res["setup_token_configured"] is True

    # Bad setup token rejected
    r_bad = client.post(
        "/api/auth/setup-first-admin",
        json={
            "setup_token": "WrongToken",
            "full_name": "Main Admin",
            "email": "admin1@example.org",
            "password": "AdminPassword123",
            "confirm_password": "AdminPassword123",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad.status_code == 403

    # Valid token creates first admin
    r_ok = client.post(
        "/api/auth/setup-first-admin",
        json={
            "setup_token": "SuperSecretSetupToken2026",
            "full_name": "Main Admin",
            "email": "admin1@example.org",
            "password": "AdminPassword123",
            "confirm_password": "AdminPassword123",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_ok.status_code == 201
    assert r_ok.get_json()["user"]["role"] == "admin"

    # Once any admin exists, setup endpoint is permanently locked
    r_second = client.post(
        "/api/auth/setup-first-admin",
        json={
            "setup_token": "SuperSecretSetupToken2026",
            "full_name": "Second Admin",
            "email": "admin2@example.org",
            "password": "AdminPassword123",
            "confirm_password": "AdminPassword123",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_second.status_code == 403


def test_full_report_photo_suggestion_moderation_workflow(app_ctx, client):
    place_id = _seed_sample_place(app_ctx)
    ramps = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'ramps'")
    toilets = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'accessible-toilets'")
    create_user("Contrib One", "c1@example.org", "Password123", role_name="contributor")
    create_user("Admin One", "a1@example.org", "Password123", role_name="admin")

    # Visitor checks
    assert client.get("/api/places").status_code == 200
    assert client.post("/api/community/suggestions", json={"suggestion_type": "website_improvement", "title": "Hi", "description": "Need auth check"}, headers={"X-CSRF-Token": get_csrf_token(client)}).status_code == 401

    # Sign in as contributor
    csrf = get_csrf_token(client)
    login_c = client.post(
        "/api/auth/login",
        json={"email": "c1@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login_c.status_code == 200
    c_csrf = login_c.get_json()["csrf_token"]

    # Reject executable/spoofed file upload
    import json as _json

    bad_upload = client.post(
        "/api/community/reports",
        data={
            "payload": _json.dumps({
                "report_type": "photo_evidence",
                "place_id": place_id,
                "facility_id": ramps["id"],
                "proposed_status": "AVAILABLE",
                "notes": "Malicious file test",
            }),
            "evidence": (io.BytesIO(b"MZ_FAKE_EXE"), "malware.exe"),
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": c_csrf},
    )
    assert bad_upload.status_code == 400

    # Valid WEBP upload + barrier report
    good_upload = client.post(
        "/api/community/reports",
        data={
            "payload": _json.dumps({
                "report_type": "accessibility_barrier",
                "place_id": place_id,
                "facility_id": ramps["id"],
                "current_displayed_status": "NOT VERIFIED",
                "proposed_status": "AVAILABLE",
                "notes": "Main ramp verified with photo evidence.",
            }),
            "caption": "Ramp photo",
            "evidence": (_make_image_bytes("WEBP"), "ramp.webp"),
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": c_csrf},
    )
    assert good_upload.status_code == 201
    rep_id = good_upload.get_json()["report_id"]

    # Pending report must NOT change live facility observation yet
    assert query_one("SELECT * FROM facility_observations WHERE place_id = %s", (place_id,)) is None

    # Contributor edits own pending report
    ed = client.patch(
        f"/api/community/reports/{rep_id}",
        json={"notes": "Updated ramp observation with slope and handrail details."},
        headers={"X-CSRF-Token": c_csrf},
    )
    assert ed.status_code == 200

    # Second report for withdrawal test
    rep2 = client.post(
        "/api/community/reports",
        json={
            "report_type": "missing_info",
            "place_id": place_id,
            "facility_id": toilets["id"],
            "proposed_status": "UNAVAILABLE",
            "notes": "No accessible restroom observed on ground floor.",
        },
        headers={"X-CSRF-Token": c_csrf},
    )
    rep2_id = rep2.get_json()["report_id"]
    wd = client.post(f"/api/community/reports/{rep2_id}/withdraw", headers={"X-CSRF-Token": c_csrf})
    assert wd.status_code == 200
    assert wd.get_json()["status"] == "withdrawn"

    # Contributor submits suggestion
    sug = client.post(
        "/api/community/suggestions",
        json={
            "suggestion_type": "accessibility_improvement",
            "place_id": place_id,
            "title": "Add tactile paving near entrance",
            "description": "Entrance threshold lacks tactile tiles for visually impaired visitors.",
        },
        headers={"X-CSRF-Token": c_csrf},
    )
    assert sug.status_code == 201
    sug_id = sug.get_json()["suggestion_id"]

    # Contributor blocked from admin stats
    assert client.get("/api/admin/stats").status_code == 403

    # Sign out & sign in as Admin
    client.post("/api/auth/logout", headers={"X-CSRF-Token": c_csrf})
    csrf_a0 = get_csrf_token(client)
    login_a = client.post(
        "/api/auth/login",
        json={"email": "a1@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf_a0},
    )
    a_csrf = login_a.get_json()["csrf_token"]

    # Workflow: PENDING -> UNDER REVIEW -> MORE INFO NEEDED -> APPROVED
    r_ur = client.post(
        f"/api/admin/reports/{rep_id}/moderate",
        json={"decision": "under_review", "review_comments": "Assigned for verification."},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert r_ur.status_code == 200
    assert r_ur.get_json()["status"] == "under_review"

    # Reject without reason must fail (400)
    r_bad_mi = client.post(
        f"/api/admin/reports/{rep_id}/moderate",
        json={"decision": "more_info_needed", "review_comments": "no"},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert r_bad_mi.status_code == 400

    # Valid more_info_needed preserves status untouched
    r_mi = client.post(
        f"/api/admin/reports/{rep_id}/moderate",
        json={"decision": "more_info_needed", "review_comments": "Please confirm handrail height."},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert r_mi.status_code == 200
    assert r_mi.get_json()["status"] == "more_info_needed"
    assert query_one("SELECT * FROM facility_observations WHERE place_id = %s", (place_id,)) is None

    # Approve report -> updates ONLY ramps, records verification_history & approves attached photo
    r_app = client.post(
        f"/api/admin/reports/{rep_id}/moderate",
        json={"decision": "approve", "review_comments": "Verified photo shows safe ramp."},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert r_app.status_code == 200
    obs_ramps = query_one(
        "SELECT * FROM facility_observations WHERE place_id = %s AND facility_id = %s",
        (place_id, ramps["id"]),
    )
    assert obs_ramps["status"] == "AVAILABLE"
    assert obs_ramps["is_verified"] == 1
    assert query_one(
        "SELECT * FROM facility_observations WHERE place_id = %s AND facility_id = %s",
        (place_id, toilets["id"]),
    ) is None
    hist = query_all("SELECT * FROM verification_history WHERE place_id = %s", (place_id,))
    assert len(hist) == 1
    assert hist[0]["previous_status"] == "NOT VERIFIED"
    assert hist[0]["new_status"] == "AVAILABLE"

    # Verify uploaded photo status updated & admin evidence listing works
    ev_list = client.get("/api/admin/evidence").get_json()["items"]
    assert len(ev_list) == 1
    assert ev_list[0]["review_status"] == "approved"

    # Moderate suggestion cleanly
    sug_app = client.post(
        f"/api/admin/suggestions/{sug_id}/moderate",
        json={"decision": "approve", "admin_response": "Forwarded to municipal accessibility board."},
        headers={"X-CSRF-Token": a_csrf},
    )
    assert sug_app.status_code == 200
    assert sug_app.get_json()["status"] == "approved"

    # Dynamic admin stats match real DB rows
    stats = client.get("/api/admin/stats").get_json()["stats"]
    assert stats["total_reports"] == 2
    assert stats["approved_reports"] == 1
    assert stats["withdrawn_reports"] == 1
    assert stats["total_uploaded_photos"] == 1
    assert stats["approved_photos"] == 1
    assert stats["total_suggestions"] == 1



def test_supplementary_10_hospitals_csv_and_matching(app_ctx, client):
    from scripts.import_bengaluru_10_hospitals import (
        HOSP_CSV_PATH,
        run_import as run_hosp_import,
        validate_hospitals_csv,
    )

    hosp_rows = validate_hospitals_csv(HOSP_CSV_PATH)
    assert len(hosp_rows) == 10

    # Seed 2 alias-matching OSM records beforehand to verify duplicate prevention + metadata merge
    from backend.db import execute_write

    cat = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")
    sub = query_one("SELECT id FROM categories WHERE slug = 'hospitals'")
    ds_osm = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Nominatim'")
    pid_existing = execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, latitude, longitude, data_source_id, is_active)
        VALUES ('Manipal Hospital North', %s, %s, 'Bengaluru', 'Bengaluru Urban', 'Karnataka', 13.1074, 77.6033, %s, 1)
        """,
        (cat["id"], sub["id"], ds_osm["id"]),
    )

    res1 = run_hosp_import(commit=True, app=app_ctx)
    assert res1["existing_places_matched"] == 1
    assert res1["new_places_created"] == 9
    assert res1["observations_imported"] == 80
    assert res1["evidence_queued"] == 80

    # Re-importing must create ZERO duplicate places or observations
    res2 = run_hosp_import(commit=True, app=app_ctx)
    assert res2["new_places_created"] == 0
    assert res2["existing_places_matched"] == 0
    assert res2["skipped_already_imported"] == 10
    assert res2["observations_imported"] == 0

    # Verify matched place preserved identity & pending verification (never auto-promoted to verified)
    detail = client.get(f"/api/places/{pid_existing}").get_json()["place"]
    assert detail["name"] == "Manipal Hospital Hebbal (North)"
    assert detail["verification_status"] == "pending_review"
    assert detail["verified_facility_count"] == 0
    assert detail["has_verified_accessibility"] is False
    assert sum(1 for f in detail["facilities"] if f["status"] == "NOT VERIFIED") == 6


def test_homepage_honest_copy_and_routing_fallback(app_ctx, client):
    home_html = client.get("/").data.decode("utf-8")
    assert "Discover Public Places Across India" in home_html
    assert "Explore public places across India using geographic discovery." in home_html
    assert "Discover Accessible Public Places Across All 28 States" not in home_html

    # Place without verified data exposes has_verified_accessibility=False
    place_id = _seed_sample_place(app_ctx)
    detail = client.get(f"/api/places/{place_id}").get_json()["place"]
    assert detail["has_verified_accessibility"] is False
    assert detail["has_any_facility_observations"] is False

    # Unconfigured routing service honestly returns available=False without inventing geometry
    app_ctx.config["ROUTING_SERVICE_URL"] = ""
    route_res = client.get(f"/api/places/{place_id}/route?origin_lat=12.9716&origin_lon=77.5946").get_json()
    assert route_res["available"] is False
    assert "geometry" not in route_res
    assert "openstreetmap.org/directions" in route_res["external_osm_directions_url"]
