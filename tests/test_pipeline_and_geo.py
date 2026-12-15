"""Tests for India geographic coordinate validation, deduplication, schema integrity, and uploads."""

from __future__ import annotations

import io
from pathlib import Path

from backend.utils.geo import normalize_state_name, point_in_geojson_geometry, validate_india_coordinates
from backend.utils.uploads import validate_and_save_image
from scripts.deduplicate_data import is_duplicate_record
from scripts.normalize_data import normalize_osm_element
from scripts.validate_data import validate_record_row


def test_india_coordinate_and_state_validation():
    ok, lat, lon, _ = validate_india_coordinates(12.9716, 77.5946)
    assert ok and lat == 12.9716 and lon == 77.5946

    bad, _, _, _ = validate_india_coordinates(51.5074, -0.1278)  # London
    assert not bad

    bad_nan, _, _, _ = validate_india_coordinates("not-a-num", 77.5)
    assert not bad_nan

    assert normalize_state_name("Orissa") == "Odisha"
    assert normalize_state_name("NCT of Delhi") == "Delhi"
    assert normalize_state_name("Mahārāshtra") == "Maharashtra"
    assert normalize_state_name("Tamil Nādu") == "Tamil Nadu"
    assert normalize_state_name("Karnātaka") == "Karnataka"
    assert normalize_state_name("Atlantis") is None


def test_polygon_containment_and_dataset_validation():
    square = {
        "type": "Polygon",
        "coordinates": [[[77.0, 12.0], [78.0, 12.0], [78.0, 13.0], [77.0, 13.0], [77.0, 12.0]]],
    }
    assert point_in_geojson_geometry(77.5, 12.5, square) is True
    assert point_in_geojson_geometry(79.5, 12.5, square) is False

    # OSM normalization preserves missing wheelchair as NOT VERIFIED
    el = {"type": "node", "id": 12345, "lat": 12.97, "lon": 77.59, "tags": {"name": "Test Park", "leisure": "park"}}
    norm = normalize_osm_element(el, "parks", "2026-12-13")
    assert norm is not None
    assert norm["wheelchair_entrance_status"] == "NOT VERIFIED"
    assert norm["external_id"] == "osm:node/12345"

    ok, _ = validate_record_row(norm)
    assert ok is True

    bad_row = dict(norm, latitude=51.5, longitude=-0.12)
    ok_bad, reason = validate_record_row(bad_row)
    assert ok_bad is False and "India" in reason


def test_duplicate_detection():
    seen_ids = set()
    buckets = {}
    r1 = {"external_id": "osm:node/1", "name": "Apollo Hospital", "latitude": 12.9716, "longitude": 77.5946}
    r2 = {"external_id": "osm:node/1", "name": "Apollo Hospital", "latitude": 12.9716, "longitude": 77.5946}
    r3 = {"external_id": "osm:node/2", "name": "Apollo Hospital!", "latitude": 12.9717, "longitude": 77.5946}

    assert is_duplicate_record(r1, seen_ids, buckets)[0] is False
    assert is_duplicate_record(r2, seen_ids, buckets)[0] is True
    assert is_duplicate_record(r3, seen_ids, buckets)[0] is True


def test_invalid_file_upload_rejected(tmp_path):
    from werkzeug.datastructures import FileStorage

    fake_img = FileStorage(stream=io.BytesIO(b"not an image at all"), filename="evil.png")
    ok, msg = validate_and_save_image(fake_img, tmp_path, {"png", "jpg", "jpeg", "webp"}, 5 * 1024 * 1024)
    assert ok is False
    assert "not a valid image" in str(msg).lower()


def test_schema_and_seed_sql_integrity():
    root = Path(__file__).resolve().parent.parent
    schema = (root / "database" / "schema.sql").read_text(encoding="utf-8")
    seed = (root / "database" / "seed.sql").read_text(encoding="utf-8")
    non_comment_sql = "\n".join(
        line for line in schema.splitlines() if not line.strip().startswith("--")
    ).upper()
    assert "DROP DATABASE" not in non_comment_sql
    assert "TRUNCATE " not in non_comment_sql
    for tbl in (
        "users", "roles", "places", "categories", "accessibility_facilities",
        "facility_observations", "data_sources", "external_place_references",
        "dataset_import_batches", "community_reports", "report_evidence",
        "institutions", "institution_submissions", "verification_history",
        "audit_logs", "support_tickets",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in schema
    assert "wheelchair-entrance" in seed
    assert "staff-assistance" in seed
