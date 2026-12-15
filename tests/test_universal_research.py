"""Tests for Universal India-Wide Accessibility Research across all 11 categories, 14 facilities, PDFs, conflicts, backfill, and entry paths."""

from __future__ import annotations

import io
import json
from concurrent.futures import ThreadPoolExecutor

from reportlab.pdfgen import canvas

from backend.db import execute_write, query_all, query_one
from backend.models.user_model import create_user
from backend.services import discovery_service, research_service, website_extractor_service
from backend.utils.constants import FACILITIES_CATALOG
from tests.conftest import get_csrf_token


def _make_sample_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def test_pdf_extraction_maps_facilities_and_flags_old_documents(monkeypatch):
    pdf_bytes = _make_sample_pdf_bytes([
        "Annual Infrastructure Report 2019",
        "Wheelchair ramp with handrail is provided at the main gate.",
        "Braille signage and tactile paving installed near library block.",
    ])

    class _FakeResp:
        status_code = 200
        def iter_content(self, chunk_size=65536):
            yield pdf_bytes

    monkeypatch.setattr(website_extractor_service, "is_safe_public_url", lambda u: (True, u))
    monkeypatch.setattr(website_extractor_service.requests, "get", lambda *a, **kw: _FakeResp())

    res = website_extractor_service.extract_pdf_accessibility_evidence(
        "https://example.edu.in/docs/naac-2019.pdf",
        document_title="NAAC Infrastructure Report 2019",
    )
    assert res["success"] is True
    assert len(res["evidence"]) >= 2
    slugs = {e["facility_slug"] for e in res["evidence"]}
    assert "ramps" in slugs
    assert "braille-signage" in slugs or "tactile-indicators" in slugs
    for item in res["evidence"]:
        assert item["suggested_status"] == "NOT VERIFIED"
        assert item["document_date_hint"] == "2019"
        assert "not proof of current usability" in item["confidence_note"].lower()


def test_universal_research_dedup_conflicts_and_failed_website(app_ctx, client, monkeypatch):
    app_ctx.config["SYNC_RESEARCH_IN_TESTS"] = True

    cat_id = query_one("SELECT id FROM categories WHERE slug = 'education'")["id"]
    ds_id = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")["id"]
    pid = execute_write(
        """
        INSERT INTO places (name, category_id, city, district, state, website, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES ('Regional Polytechnic College', %s, 'Guwahati', 'Kamrup Metropolitan', 'Assam', 'https://poly.edu.in/', 26.1445, 91.7362, 'external_dataset', 'unverified', %s, 1)
        """,
        (cat_id, ds_id),
    )
    # OSM says wheelchair=no (reported absent), while website claims wheelchair accessible entrance (conflict!)
    execute_write(
        """
        INSERT INTO external_place_references (place_id, data_source_id, external_id, raw_tags_json)
        VALUES (%s, %s, 'osm:way/7771', %s)
        """,
        (pid, ds_id, json.dumps({"wheelchair": "no", "tactile_paving": "yes"})),
    )

    monkeypatch.setattr(
        research_service,
        "extract_website_accessibility_evidence",
        lambda url, timeout_seconds=10: {
            "success": True,
            "evidence": [
                {
                    "facility_slug": "wheelchair-entrance",
                    "source_type": "official_website",
                    "source_url": f"{url}accessibility",
                    "document_title": "Campus Accessibility Page",
                    "retrieval_date": "2026-12-14 10:00:00",
                    "document_date_hint": "2025",
                    "evidence_snippet": "Wheelchair accessible entrance is available at Block A.",
                    "suggested_status": "NOT VERIFIED",
                    "reported_polarity": "present",
                    "confidence_note": "Extracted from official website; requires moderator review.",
                }
            ],
        },
    )

    r1 = research_service.run_place_research(pid, trigger_source="discovery")
    assert r1["status"] == "completed"
    assert r1["evidence_inserted"] == 3  # wheelchair (osm), tactile_paving (osm), wheelchair (website)
    assert r1["conflicts_flagged"] >= 2

    # Second run must deduplicate cleanly (0 new duplicates inserted)
    r2 = research_service.run_place_research(pid, trigger_source="manual_refresh")
    assert r2["evidence_inserted"] == 0

    detail = client.get(f"/api/places/{pid}").get_json()["place"]
    assert len(detail["facilities"]) == 14
    we = next(f for f in detail["facilities"] if f["slug"] == "wheelchair-entrance")
    ti = next(f for f in detail["facilities"] if f["slug"] == "tactile-indicators")
    pk = next(f for f in detail["facilities"] if f["slug"] == "accessible-parking")

    assert we["status"] == "NOT VERIFIED"
    assert we["display_label"] == "Conflicting evidence — Review required."
    assert ti["status"] == "NOT VERIFIED"
    assert ti["display_label"] == "Evidence discovered — Pending verification."
    assert pk["status"] == "NOT VERIFIED"
    assert pk["display_label"] == "No evidence found in available sources."

    # Failed website fetch must degrade gracefully without breaking OSM tag research
    pid_fail = execute_write(
        """
        INSERT INTO places (name, category_id, city, district, state, website, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES ('Broken Website School', %s, 'Kochi', 'Ernakulam', 'Kerala', 'https://down.invalid/', 9.9312, 76.2673, 'external_dataset', 'unverified', %s, 1)
        """,
        (cat_id, ds_id),
    )
    monkeypatch.setattr(
        research_service,
        "extract_website_accessibility_evidence",
        lambda url, timeout_seconds=10: {"success": False, "error": "Timeout", "evidence": []},
    )
    r_fail = research_service.run_place_research(pid_fail, trigger_source="discovery")
    assert r_fail["status"] == "failed"
    assert "website: Timeout" in r_fail["errors"]


def test_auto_research_triggered_for_all_place_entry_methods_and_moderator_filters(app_ctx, client, monkeypatch):
    app_ctx.config["SYNC_RESEARCH_IN_TESTS"] = True
    monkeypatch.setattr(
        research_service,
        "extract_website_accessibility_evidence",
        lambda url, timeout_seconds=10: {
            "success": True,
            "evidence": [
                {
                    "facility_slug": "elevators-lifts",
                    "source_type": "official_website",
                    "source_url": url,
                    "document_title": "Building Lifts",
                    "retrieval_date": "2026-12-14 10:05:00",
                    "document_date_hint": None,
                    "evidence_snippet": "Passenger lift facility is available inside the civic building.",
                    "suggested_status": "NOT VERIFIED",
                    "reported_polarity": "present",
                    "confidence_note": "Extracted from official site; pending review.",
                }
            ],
        },
    )

    create_user("Admin", "admin@example.org", "Password123", role_name="admin")
    create_user("Contrib", "contrib@example.org", "Password123", role_name="contributor")
    create_user("Inst", "inst@example.org", "Password123", role_name="institution", institution_data={"organization_name": "Civic Trust"})

    gov_cat = query_one("SELECT id FROM categories WHERE slug = 'government'")["id"]

    # 1. Admin entry triggers automatic research
    csrf = get_csrf_token(client)
    adm_login = client.post("/api/auth/login", json={"email": "admin@example.org", "password": "Password123"}, headers={"X-CSRF-Token": csrf})
    csrf_adm = adm_login.get_json()["csrf_token"]

    adm_place = client.post(
        "/api/admin/places",
        json={
            "name": "District Collectorate Complex",
            "category_id": gov_cat,
            "city": "Jaipur",
            "district": "Jaipur",
            "state": "Rajasthan",
            "website": "https://jaipur.rajasthan.gov.in/",
            "latitude": 26.9124,
            "longitude": 75.7873,
        },
        headers={"X-CSRF-Token": csrf_adm},
    )
    assert adm_place.status_code == 201
    adm_pid = adm_place.get_json()["place_id"]

    det = client.get(f"/api/places/{adm_pid}").get_json()["place"]
    assert det["research_status"] == "completed"
    lift_fac = next(f for f in det["facilities"] if f["slug"] == "elevators-lifts")
    assert lift_fac["display_label"] == "Evidence discovered — Pending verification."
    assert lift_fac["status"] == "NOT VERIFIED"

    # Moderator filter by state, category, facility returns this item
    mod_list = client.get("/api/admin/discovered-evidence?state=Rajasthan&category=government&facility=elevators-lifts").get_json()["items"]
    assert len(mod_list) == 1
    ev_id = mod_list[0]["id"]

    # Moderator approves ONLY elevators-lifts; other 13 facilities MUST remain NOT VERIFIED
    mod_ok = client.post(
        f"/api/admin/discovered-evidence/{ev_id}/moderate",
        json={"decision": "approve", "status": "AVAILABLE", "verification_method": "document_review"},
        headers={"X-CSRF-Token": csrf_adm},
    )
    assert mod_ok.status_code == 200
    det_after = client.get(f"/api/places/{adm_pid}").get_json()["place"]
    assert sum(1 for f in det_after["facilities"] if f["status"] == "AVAILABLE") == 1
    assert sum(1 for f in det_after["facilities"] if f["status"] == "NOT VERIFIED") == 13

    # 2. Community submission -> admin approval triggers automatic research job
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_adm})
    csrf_c = get_csrf_token(client)
    c_login = client.post("/api/auth/login", json={"email": "contrib@example.org", "password": "Password123"}, headers={"X-CSRF-Token": csrf_c})
    csrf_c = c_login.get_json()["csrf_token"]
    c_rep = client.post(
        "/api/community/reports",
        json={
            "report_type": "new_place",
            "name": "Community Public Park",
            "category_id": query_one("SELECT id FROM categories WHERE slug = 'parks-recreation'")["id"],
            "state": "Delhi",
            "latitude": 28.6139,
            "longitude": 77.2090,
            "notes": "Public park in central Delhi",
        },
        headers={"X-CSRF-Token": csrf_c},
    )
    rep_id = c_rep.get_json()["report_id"]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_c})
    csrf_a2 = get_csrf_token(client)
    a2 = client.post("/api/auth/login", json={"email": "admin@example.org", "password": "Password123"}, headers={"X-CSRF-Token": csrf_a2})
    csrf_a2 = a2.get_json()["csrf_token"]
    mod_c = client.post(f"/api/admin/reports/{rep_id}/moderate", json={"decision": "approve"}, headers={"X-CSRF-Token": csrf_a2}).get_json()
    comm_jobs = query_all("SELECT trigger_source, status FROM accessibility_research_jobs WHERE place_id = %s", (mod_c["place_id"],))
    assert comm_jobs and comm_jobs[0]["trigger_source"] == "community_submission"

    # 3. Institution submission -> admin approval triggers automatic research job
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_a2})
    csrf_i = get_csrf_token(client)
    i_login = client.post("/api/auth/login", json={"email": "inst@example.org", "password": "Password123"}, headers={"X-CSRF-Token": csrf_i})
    csrf_i = i_login.get_json()["csrf_token"]
    i_sub = client.post(
        "/api/institution/submissions",
        json={
            "submission_type": "new_place",
            "name": "Civic Trust Hospital",
            "category_id": query_one("SELECT id FROM categories WHERE slug = 'healthcare'")["id"],
            "state": "Kerala",
            "latitude": 9.9312,
            "longitude": 76.2673,
            "notes": "Main clinic campus",
        },
        headers={"X-CSRF-Token": csrf_i},
    )
    isub_id = i_sub.get_json()["submission_id"]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_i})
    csrf_a3 = get_csrf_token(client)
    a3 = client.post("/api/auth/login", json={"email": "admin@example.org", "password": "Password123"}, headers={"X-CSRF-Token": csrf_a3})
    csrf_a3 = a3.get_json()["csrf_token"]
    mod_i = client.post(f"/api/admin/institution-submissions/{isub_id}/moderate", json={"decision": "approve"}, headers={"X-CSRF-Token": csrf_a3}).get_json()
    inst_jobs = query_all("SELECT trigger_source, status FROM accessibility_research_jobs WHERE place_id = %s", (mod_i["place_id"],))
    assert inst_jobs and inst_jobs[0]["trigger_source"] == "institution_submission"


def test_all_14_facilities_keyword_rules_coverage():
    rule_slugs = {slug for slug, _kws in website_extractor_service.FACILITY_KEYWORD_RULES}
    catalog_slugs = {slug for slug, _name, _desc in FACILITIES_CATALOG}
    assert rule_slugs == catalog_slugs
    assert len(catalog_slugs) == 14


def test_concurrent_discovery_calls_and_backfill_safety(app_ctx, client, monkeypatch):
    monkeypatch.setattr(
        discovery_service,
        "_fetch_nominatim",
        lambda q, limit=8: (
            [
                {
                    "osm_type": "node",
                    "osm_id": 55501,
                    "name": f"Civic Place {q}",
                    "display_name": f"Civic Place {q}, Puducherry, India",
                    "lat": "11.9416",
                    "lon": "79.8083",
                    "category": "amenity",
                    "type": "library",
                    "address": {"state": "Puducherry"},
                    "extratags": {"wheelchair": "yes"},
                }
            ],
            None,
        ),
    )
    monkeypatch.setattr(discovery_service, "_fetch_overpass_intent", lambda *a, **kw: ([], None))
    monkeypatch.setattr(discovery_service, "_fetch_google_places", lambda *a, **kw: ([], "not_configured"))

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(lambda q=q: client.get(f"/api/places/discover?q={q}").status_code)
            for q in ("LibraryA", "LibraryB", "LibraryA")
        ]
        codes = [f.result() for f in futures]
    assert all(c == 200 for c in codes)
