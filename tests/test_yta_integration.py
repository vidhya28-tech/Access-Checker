"""Tests for 5-stage YTA accessibility journeys, safe entity matching, authorized YTA importer, and Explore/Analytics APIs."""

from __future__ import annotations

from backend.services.yta_journey_service import JOURNEY_CATEGORIES, map_yta_question_to_facility
from scripts.import_yta_export import import_yta_records


def test_yta_question_to_facility_mapping_conservative():
    assert map_yta_question_to_facility("Parking", "Is designated wheelchair parking available?") == "accessible-parking"
    assert map_yta_question_to_facility("Approach", "Are tactile guiding tiles provided on the footpath?") == "tactile-indicators"
    assert map_yta_question_to_facility("Entrance", "Is a safe-gradient ramp provided at main entrance?") == "ramps"
    assert map_yta_question_to_facility("Entrance", "Is the entrance step-free with adequate door width?") == "wheelchair-entrance"
    assert map_yta_question_to_facility("Internal Routes", "Is an elevator / passenger lift functional?") == "elevators-lifts"
    assert map_yta_question_to_facility("Toilet", "Are grab bars installed inside accessible washroom?") == "accessible-toilets"
    # Generic / ambiguous question must NOT guess one of the 14 facilities
    assert map_yta_question_to_facility("Internal Routes", "Overall cleanliness rating") is None


def test_yta_authorized_export_importer_and_journey_detail(app_ctx, client):
    from backend.db import query_all

    sample_yta_records = [
        {
            "uuid": "yta-ka-test-001",
            "name": "District General Hospital Ballari",
            "local_name": "ಜಿಲ್ಲಾ ಆಸ್ಪತ್ರೆ ಬಳ್ಳಾರಿ",
            "address": "Station Road, Ballari, Karnataka",
            "city": "Ballari",
            "district": "Bellary",
            "state": "Karnataka",
            "location_type": "Healthcare",
            "audit_status": "partial",
            "survey_date": "2026-11-20",
            "latitude": 15.14302,
            "longitude": 76.91733,
            "aggregated_surveys": {
                "Parking - Access": {
                    "survey": {
                        "survey_template": {
                            "questions": [
                                {"text": "Is designated accessible parking available?", "answer": "Yes"},
                            ]
                        }
                    }
                },
                "Entrance - Door width": {
                    "survey": {
                        "survey_template": {
                            "questions": [
                                {"text": "Is entrance door step-free?", "answer": "No"},
                                {"text": "What is clear door width in cm?", "answer": None},
                            ]
                        }
                    }
                },
            },
        },
        {
            "uuid": "yta-non-ka-skip",
            "name": "Outside Karnataka Place",
            "state": "Tamil Nadu",
            "district": "Chennai",
            "latitude": 13.0827,
            "longitude": 80.2707,
        },
    ]

    # Dry-run first
    dry = import_yta_records(sample_yta_records, commit=False, state_filter="Karnataka", checkpoint_path=None)
    assert dry["valid_locations"] == 1
    assert dry["rejected"] == 1
    assert dry["by_district"]["Ballari"] == 1

    # Commit inside isolated test DB
    res = import_yta_records(sample_yta_records, commit=True, state_filter="Karnataka", checkpoint_path=None)
    assert res["new_places_created"] == 1
    assert res["observations_imported"] == 3
    assert res["evidence_queued"] == 2  # Missing answer is NOT queued as evidence

    # Re-run idempotently: matches existing reference, zero duplicate observations
    res2 = import_yta_records(sample_yta_records, commit=True, state_filter="Karnataka", checkpoint_path=None)
    assert res2["matched_existing_places"] == 1
    assert res2["observations_imported"] == 0

    # Strict verification policy: zero facility_observations auto-verified!
    assert len(query_all("SELECT * FROM facility_observations")) == 0

    # Verify Explore date-range + survey_status + map loaded vs total counts + 5-stage Place Detail journey
    exp = client.get("/api/places?state=Karnataka&district=Ballari&survey_status=partial&date_from=2026-11-01&date_to=2026-12-01")
    assert exp.status_code == 200
    items = exp.get_json()["items"]
    assert len(items) == 1
    pid = items[0]["id"]
    assert items[0]["local_name"] == "ಜಿಲ್ಲಾ ಆಸ್ಪತ್ರೆ ಬಳ್ಳಾರಿ"

    m_resp = client.get("/api/places/map?state=Karnataka&limit=1")
    assert m_resp.status_code == 200
    m_data = m_resp.get_json()
    assert m_data["loaded_count"] == 1
    assert m_data["total_matching"] >= 1

    det_resp = client.get(f"/api/places/{pid}")
    assert det_resp.status_code == 200
    place = det_resp.get_json()["place"]
    assert place["survey_status_label"] == "Partial"
    assert [s["journey_category"] for s in place["accessibility_journey"]] == list(JOURNEY_CATEGORIES)
    by_cat = {s["journey_category"]: s for s in place["accessibility_journey"]}
    assert by_cat["Parking"]["status"] == "Partial"
    assert by_cat["Parking"]["questions"][0]["answer_value"] == "Yes"
    assert by_cat["Approach"]["status"] == "Information unavailable"
    assert by_cat["Toilet"]["status"] == "Information unavailable"
    assert by_cat["Entrance"]["questions"][1]["answer_value"] == "Information unavailable"

    # Verify Analytics API
    cov = client.get("/api/places/karnataka-coverage").get_json()
    assert cov["survey_analytics"]["partial_journeys"] >= 1
    assert cov["survey_analytics"]["total_journey_observations"] == 3
    assert cov["source_specific_coverage"]["yta_records"] == 1
    assert len(cov["survey_analytics"]["recent_survey_activity"]) == 1
