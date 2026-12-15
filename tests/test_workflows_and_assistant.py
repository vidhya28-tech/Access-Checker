"""Tests for community submissions, evidence uploads, institution submissions, moderation, and assistant."""

from __future__ import annotations

import io
import json
from PIL import Image

from backend.db import execute_write, query_one
from backend.models.user_model import create_user
from tests.conftest import get_csrf_token


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (16, 16), color=(30, 77, 59))
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_community_submission_moderation_and_evidence_upload(app_ctx, client):
    create_user("Contributor", "contrib@example.org", "Password123", role_name="contributor")
    create_user("Admin", "admin@example.org", "Password123", role_name="admin")

    hc_cat = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")["id"]
    ds_id = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")["id"]
    place_id = execute_write(
        """
        INSERT INTO places (name, category_id, city, district, state, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES ('City General Clinic', %s, 'Pune', 'Pune', 'Maharashtra', 18.5204, 73.8567, 'external_dataset', 'unverified', %s, 1)
        """,
        (hc_cat, ds_id),
    )
    fac_id = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'accessible-toilets'")["id"]

    # Contributor signs in and submits observation with PNG evidence
    csrf = get_csrf_token(client)
    login = client.post(
        "/api/auth/login",
        json={"email": "contrib@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf = login.get_json()["csrf_token"]

    payload = {
        "report_type": "accessibility_observation",
        "place_id": place_id,
        "facility_id": fac_id,
        "proposed_status": "UNAVAILABLE",
        "observation_date": "2026-12-01",
        "notes": "Ground floor restroom has narrow step and no grab bars.",
    }
    sub_res = client.post(
        "/api/community/reports",
        data={
            "payload": json.dumps(payload),
            "caption": "Restroom entrance photo",
            "evidence": (io.BytesIO(_make_png_bytes()), "ramp_check.png"),
        },
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert sub_res.status_code == 201
    report_id = sub_res.get_json()["report_id"]

    # Pending submission MUST NOT overwrite approved facility status
    before = client.get(f"/api/places/{place_id}").get_json()["place"]
    toilet_before = next(f for f in before["facilities"] if f["slug"] == "accessible-toilets")
    assert toilet_before["status"] == "NOT VERIFIED"

    # Admin approves submission
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    csrf_adm = get_csrf_token(client)
    adm_login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf_adm},
    )
    csrf_adm = adm_login.get_json()["csrf_token"]

    mod_res = client.post(
        f"/api/admin/reports/{report_id}/moderate",
        json={"decision": "approve", "review_comments": "Verified photo evidence."},
        headers={"X-CSRF-Token": csrf_adm},
    )
    assert mod_res.status_code == 200

    after = client.get(f"/api/places/{place_id}").get_json()["place"]
    toilet_after = next(f for f in after["facilities"] if f["slug"] == "accessible-toilets")
    assert toilet_after["status"] == "UNAVAILABLE"
    assert len(after["evidence_files"]) == 1


def test_institution_submission_and_help_assistant(app_ctx, client):
    csrf = get_csrf_token(client)
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Dr. Meera Nair",
            "email": "inst@hospital.org",
            "password": "Password123",
            "role": "institution",
            "organization_name": "Kerala Civic Hospital",
            "institution_type": "Hospital",
            "city": "Kochi",
            "state": "Kerala",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert reg.status_code == 201

    login = client.post(
        "/api/auth/login",
        json={"email": "inst@hospital.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf = login.get_json()["csrf_token"]

    hc_cat = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")["id"]
    fac_id = query_one("SELECT id FROM accessibility_facilities WHERE slug = 'wheelchair-entrance'")["id"]

    sub = client.post(
        "/api/institution/submissions",
        json={
            "submission_type": "new_place",
            "name": "Kerala Civic Hospital Main Wing",
            "category_id": hc_cat,
            "city": "Kochi",
            "state": "Kerala",
            "latitude": 9.9312,
            "longitude": 76.2673,
            "notes": "Main wing step-free entrance",
            "facilities": [{"facility_id": fac_id, "status": "AVAILABLE", "notes": "Step-free entry"}],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert sub.status_code == 201

    # Help assistant FAQ & database honesty check
    faq = client.post("/api/assistant/ask", json={"question": "What does NOT VERIFIED mean?"})
    assert faq.status_code == 200
    assert "NOT VERIFIED" in faq.get_json()["answer"]
    assert faq.get_json()["source"] == "faq"

    db_q = client.post("/api/assistant/ask", json={"question": "Find places in Goa"})
    assert db_q.status_code == 200
    assert db_q.get_json()["matched_places"] == []
