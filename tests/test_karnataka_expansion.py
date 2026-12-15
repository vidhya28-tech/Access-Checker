"""Tests for Karnataka district normalization, import validation, privacy sanitization, and coverage API."""

from __future__ import annotations

from backend.utils.constants import KARNATAKA_31_DISTRICTS
from backend.utils.geo import normalize_karnataka_district
from scripts.process_and_import_karnataka import _is_test_or_invalid_name, _sanitize_kgis_attrs


def test_karnataka_31_districts_and_aliases():
    assert len(KARNATAKA_31_DISTRICTS) == 31
    assert normalize_karnataka_district("Bangalore") == "Bengaluru Urban"
    assert normalize_karnataka_district("Bengaluru (Rural)") == "Bengaluru Rural"
    assert normalize_karnataka_district("Bengaluru South") == "Ramanagara"
    assert normalize_karnataka_district("Chamarajanagar") == "Chamarajanagara"
    assert normalize_karnataka_district("Mysore") == "Mysuru"
    assert normalize_karnataka_district("Bellary") == "Ballari"
    assert normalize_karnataka_district("Gulbarga") == "Kalaburagi"
    assert normalize_karnataka_district("Vijayanagar") == "Vijayanagara"


def test_kgis_sanitization_and_test_record_rejection():
    assert _is_test_or_invalid_name("ff", {"Remarks": "testing ksrsac"}) is not None
    assert _is_test_or_invalid_name("PHC Testing", {"Remarks": "testing ksrsac"}) is not None
    assert _is_test_or_invalid_name("Hosapete Junction") is None

    sanitized = _sanitize_kgis_attrs({
        "District": "Gadag",
        "Anganwadi_Name": "RAMAGIRI 78",
        "Head_Master_Contact": "9742537508",
        "MobileNumber": "9632340597",
        "Anganwadi_Incharge_Contact": "7795585098",
        "MacId": "4eae95e3",
    })
    assert "Head_Master_Contact" not in sanitized
    assert "MobileNumber" not in sanitized
    assert "Anganwadi_Incharge_Contact" not in sanitized
    assert "MacId" not in sanitized
    assert sanitized["Anganwadi_Name"] == "RAMAGIRI 78"


def test_karnataka_coverage_endpoint_and_district_alias_filtering(app_ctx, client):
    from backend.db import execute_write, query_one

    cat = query_one("SELECT id FROM categories WHERE slug = 'public-services'")
    sub = query_one("SELECT id FROM categories WHERE slug = 'libraries'")
    ds = query_one("SELECT id FROM data_sources LIMIT 1")
    execute_write(
        """
        INSERT INTO places (name, category_id, subcategory_id, city, district, state, latitude, longitude, record_origin, verification_status, data_source_id, is_active)
        VALUES ('Hosapete Public Library', %s, %s, 'Hosapete', 'Vijayanagara', 'Karnataka', 15.2689, 76.3909, 'external_dataset', 'unverified', %s, 1)
        """,
        (cat["id"], sub["id"], ds["id"]),
    )

    resp = client.get("/api/places/karnataka-coverage")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["state"] == "Karnataka"
    assert data["total_official_districts"] == 31
    assert data["total_karnataka_places"] >= 1
    vjn = [d for d in data["district_counts"] if d["district"] == "Vijayanagara"][0]
    assert vjn["place_count"] >= 1
    assert len(data["facility_verification_stats"]) == 14
    assert len(data["category_counts"]) == 11

    # Alias filter query: 'Vijayanagar' matches 'Vijayanagara'
    f_resp = client.get("/api/places?state=Karnataka&district=Vijayanagar")
    assert f_resp.status_code == 200
    assert any(p["name"] == "Hosapete Public Library" for p in f_resp.get_json()["items"])


def test_ssrf_guard_unwraps_nat64_safely():
    import ipaddress
    from backend.services.website_extractor_service import _is_disallowed_ip

    # NAT64 wrapping internal/loopback/metadata IPv4 stays blocked
    assert _is_disallowed_ip(ipaddress.ip_address("64:ff9b::7f00:1")) is True
    assert _is_disallowed_ip(ipaddress.ip_address("64:ff9b::a9fe:a9fe")) is True
    assert _is_disallowed_ip(ipaddress.ip_address("64:ff9b::c0a8:101")) is True
    # NAT64 wrapping public IPv4 (e.g. 64.185.167.238) is permitted
    assert _is_disallowed_ip(ipaddress.ip_address("64:ff9b::40b9:a7ee")) is False
