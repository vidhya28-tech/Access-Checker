"""Tests for Automatic Place Discovery, website extraction, caching, deduplication, and API resilience."""

from __future__ import annotations

from backend.models.user_model import create_user
from backend.services import discovery_service, research_service, website_extractor_service
from tests.conftest import get_csrf_token


def test_website_extractor_ssrf_guard_and_old_doc_policy():
    ok_local, msg = website_extractor_service.is_safe_public_url("http://127.0.0.1:5000/admin")
    assert ok_local is False and ("Localhost" in msg or "Private" in msg)

    # Extract snippets from institutional HTML text (including older infrastructure document mention)
    sample_text = (
        "Our campus has a wheelchair ramp at the main academic block constructed under NAAC SSR 2019.\n"
        "Elevator facility is available in the library building for students."
    )
    snippets = website_extractor_service._extract_snippets_from_text(
        sample_text,
        source_url="https://sjcit.ac.in/facilities",
        document_title="SJCIT Campus Facilities",
        retrieval_date="2026-12-13 17:00:00",
    )
    assert len(snippets) >= 2
    assert all(s["suggested_status"] == "NOT VERIFIED" for s in snippets)
    ramp_ev = next(s for s in snippets if s["facility_slug"] == "ramps")
    assert ramp_ev["document_date_hint"] == "2019"
    assert "not proof of current usability" in ramp_ev["confidence_note"].lower()


def test_discovery_pipeline_cache_dedup_and_api_failure_resilience(app_ctx, client, monkeypatch):
    # Simulate Nominatim returning SJCIT without hitting real network inside sandbox
    nom_calls = {"count": 0}

    def fake_nominatim(query, limit=8):
        nom_calls["count"] += 1
        return (
            [
                {
                    "osm_type": "way",
                    "osm_id": 990001,
                    "name": "Sri Jagadguru Chandrashekaranatha Swamiji Institute of Technology",
                    "display_name": "SJC Institute of Technology, Chikkaballapura, Karnataka, 562101, India",
                    "lat": "13.3951113",
                    "lon": "77.7298021",
                    "category": "amenity",
                    "type": "college",
                    "address": {"state": "Karnataka", "state_district": "Chikkaballapura", "postcode": "562101"},
                    "extratags": {"website": "https://sjcit.ac.in/", "wheelchair": "yes"},
                }
            ],
            None,
        )

    monkeypatch.setattr(discovery_service, "_fetch_nominatim", fake_nominatim)
    monkeypatch.setattr(discovery_service, "_fetch_overpass_intent", lambda *a, **kw: ([], None))
    monkeypatch.setattr(discovery_service, "_fetch_google_places", lambda q, limit=5: ([], "not_configured"))

    # First discovery hits fake Nominatim & persists 1 unverified place
    r1 = client.get("/api/places/discover?q=SJC+Institute+of+Technology")
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["total"] == 1
    assert d1["cached"] is False
    assert d1["items"][0]["website"] == "https://sjcit.ac.in/"
    assert d1["items"][0]["not_verified_count"] == 14
    assert nom_calls["count"] == 1
    place_id = d1["items"][0]["id"]

    # Second call uses cache (Nominatim not called again)
    r2 = client.get("/api/places/discover?q=SJC+Institute+of+Technology")
    assert r2.status_code == 200
    assert r2.get_json()["cached"] is True
    assert nom_calls["count"] == 1

    # Manual refresh=1 bypasses cache & deduplicates (still 1 place, not duplicated)
    r3 = client.get("/api/places/discover?q=SJC+Institute+of+Technology&refresh=1")
    assert r3.status_code == 200
    assert r3.get_json()["cached"] is False
    assert r3.get_json()["total"] == 1
    assert r3.get_json()["items"][0]["id"] == place_id
    assert nom_calls["count"] == 2

    # Failure resilience: Nominatim error does not crash app
    monkeypatch.setattr(discovery_service, "_fetch_nominatim", lambda q, limit=8: ([], "Nominatim lookup failed (Timeout)"))
    r_err = client.get("/api/places/discover?q=Another+College&refresh=1")
    assert r_err.status_code == 200
    assert "Nominatim lookup failed" in r_err.get_json()["errors"][0]


def test_website_enrichment_refresh_and_moderator_approval(app_ctx, client, monkeypatch):
    monkeypatch.setattr(
        discovery_service,
        "_fetch_nominatim",
        lambda q, limit=8: (
            [
                {
                    "osm_type": "node",
                    "osm_id": 880002,
                    "name": "Bengaluru Civic Hospital",
                    "display_name": "Bengaluru Civic Hospital, Bengaluru, Karnataka, India",
                    "lat": "12.9716",
                    "lon": "77.5946",
                    "category": "amenity",
                    "type": "hospital",
                    "address": {"state": "Karnataka", "city": "Bengaluru"},
                    "extratags": {"website": "https://example-hospital.org/"},
                }
            ],
            None,
        ),
    )
    monkeypatch.setattr(discovery_service, "_fetch_overpass_intent", lambda *a, **kw: ([], None))
    monkeypatch.setattr(discovery_service, "_fetch_google_places", lambda q, limit=5: ([], "not_configured"))

    d_res = client.get("/api/places/discover?q=Bengaluru+Civic+Hospital").get_json()
    place_id = d_res["items"][0]["id"]

    monkeypatch.setattr(
        research_service,
        "extract_website_accessibility_evidence",
        lambda url, timeout_seconds=10: {
            "success": True,
            "source_url": url,
            "pages_checked": [url],
            "evidence": [
                {
                    "facility_slug": "ramps",
                    "source_type": "official_website",
                    "source_url": f"{url}facilities",
                    "document_title": "Hospital Facilities Page",
                    "retrieval_date": "2026-12-13 17:10:00",
                    "document_date_hint": None,
                    "evidence_snippet": "Wheelchair ramp is installed at the casualty entrance.",
                    "suggested_status": "NOT VERIFIED",
                    "confidence_note": "Extracted from official website; requires moderator review.",
                    "review_status": "pending_review",
                }
            ],
        },
    )

    csrf = get_csrf_token(client)
    ref_res = client.post(f"/api/places/{place_id}/refresh-discovery?force=1", headers={"X-CSRF-Token": csrf})
    assert ref_res.status_code == 200
    place_detail = ref_res.get_json()["place"]
    assert len(place_detail["discovered_evidence"]) == 1
    # Must still be NOT VERIFIED before moderator review
    assert all(f["status"] == "NOT VERIFIED" for f in place_detail["facilities"])

    # Moderator logs in and approves extracted evidence with verification_method
    create_user("Mod", "mod@example.org", "Password123", role_name="admin")
    login = client.post(
        "/api/auth/login",
        json={"email": "mod@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    csrf_mod = login.get_json()["csrf_token"]
    ev_id = place_detail["discovered_evidence"][0]["id"]

    mod_res = client.post(
        f"/api/admin/discovered-evidence/{ev_id}/moderate",
        json={"decision": "approve", "status": "AVAILABLE", "verification_method": "document_review"},
        headers={"X-CSRF-Token": csrf_mod},
    )
    assert mod_res.status_code == 200

    after = client.get(f"/api/places/{place_id}").get_json()["place"]
    ramp = next(f for f in after["facilities"] if f["slug"] == "ramps")
    assert ramp["status"] == "AVAILABLE"
    assert ramp["verification_method"] == "document_review"
