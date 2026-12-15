# Access-Checker Automated Test Report

**Test Runner:** `pytest 9.2.0` (Python 3.14.8 on Windows 11)  
**Command:** `python -m pytest -v`  
**Result:** **36 passed** (0 failed, 0 skipped — see latest run confirmation)

## Test Scope & Database Harness Transparency
- **API, Discovery, Universal Research, Karnataka Expansion, YTA Journey, Provenance & Workflow Tests (31 tests):** Executed against the full Flask application (`create_app("testing")`) backed by an isolated in-memory SQLite test harness (`tests/conftest.py`) mirroring the updated 20-table schema (including `accessibility_journey_observations`, `places.local_name`, `places.survey_status`, `places.last_survey_date`). Network providers and external websites/PDFs are mocked in automated Pytest runs.
- **Unit, Pipeline, Geo, Tag Mapping, Website/PDF Extractor, SSRF/NAT64, Upload & Schema Tests:** Executed directly against production validation, coordinate/polygon geometry, Karnataka 31-district normalization, KSDMA privacy sanitization, query normalizer (`text_search.py`), OSM tag-to-facility mapper, SSRF-guarded website & `pypdf` PDF extractor, deduplication, Pillow upload validation, and `database/schema.sql` / `database/seed.sql`.
- **Live MySQL 8 + Real KGIS + Real OSM + Live Website Verification (`access_checker`):**
  - Applied `scripts/apply_karnataka_expansion_migration.py` safely (registered `Karnataka State Remote Sensing Applications Centre (KGIS)` data source, created `idx_dae_place_status`, normalized 246 legacy `'Bangalore'` district rows to `'Bengaluru Urban'`).
  - Downloaded 17 KGIS GIS layers (`data/raw/karnataka/kgis/`), 31 KGIS official Karnataka district polygons (`data/raw/boundaries/karnataka_districts_kgis.geojson`), and all 31 OSM Karnataka districts (`data/raw/karnataka/osm_districts/`).
  - Ran `scripts/process_and_import_karnataka.py` dry-run (`valid_geo=5749, rejected=1148, duplicates_skipped=568, ready_for_import=5181`) followed by `--commit` (`imported=5181, skipped_existing=0` across all 31 districts and 11 categories).
  - Researched all `5,181` newly imported Karnataka places (`evidence_inserted=32` from OSM tags) + live HTML/PDF extraction on Karnataka official websites (`Government Engineering College, Hassan`, `KSRTC`, `India Post`, `SJCIT`), reaching `7,480` total active places (`5,442` in Karnataka across `31 / 31` districts) and `165` total discovered evidence records (`80` in Karnataka, 100% `pending_review`, `0` auto-verified observations, and original `2,240` external references untouched).

## Executed Test Cases
1. `tests/test_auth_and_rbac.py::test_register_login_logout_and_duplicate_prevention` — PASSED
2. `tests/test_auth_and_rbac.py::test_backend_rbac_enforced` — PASSED
3. `tests/test_data_accuracy_policy.py::test_osm_tag_mapping_strict_single_facility_and_not_verified` — PASSED
4. `tests/test_data_accuracy_policy.py::test_place_detail_separates_osm_hints_from_verified_and_rejects_missing_evidence` — PASSED
5. `tests/test_data_accuracy_policy.py::test_conflicting_and_outdated_evidence_policies` — PASSED
6. `tests/test_discovery_intelligence.py::test_website_extractor_ssrf_guard_and_old_doc_policy` — PASSED
7. `tests/test_discovery_intelligence.py::test_discovery_pipeline_cache_dedup_and_api_failure_resilience` — PASSED
8. `tests/test_discovery_intelligence.py::test_website_enrichment_refresh_and_moderator_approval` — PASSED
9. `tests/test_india_wide_discovery.py::test_query_normalization_and_city_spelling_variants` — PASSED
10. `tests/test_india_wide_discovery.py::test_spaced_initials_search_finds_local_sjcit_and_rejects_sqli` — PASSED
11. `tests/test_india_wide_discovery.py::test_all_11_categories_mapping_and_misclassification_guard` — PASSED
12. `tests/test_india_wide_discovery.py::test_discovery_pagination_cache_expiry_and_category_relevance` — PASSED
13. `tests/test_india_wide_discovery.py::test_api_key_never_leaked_and_unauthorized_moderation_blocked` — PASSED
14. `tests/test_pages_and_security.py::test_all_17_frontend_pages_served` — PASSED
15. `tests/test_pages_and_security.py::test_health_contact_and_forgot_password_honesty` — PASSED
16. `tests/test_pages_and_security.py::test_rate_limiter_enforces_limit` — PASSED
17. `tests/test_pipeline_and_geo.py::test_india_coordinate_and_state_validation` — PASSED
18. `tests/test_pipeline_and_geo.py::test_polygon_containment_and_dataset_validation` — PASSED
19. `tests/test_pipeline_and_geo.py::test_duplicate_detection` — PASSED
20. `tests/test_pipeline_and_geo.py::test_invalid_file_upload_rejected` — PASSED
21. `tests/test_pipeline_and_geo.py::test_schema_and_seed_sql_integrity` — PASSED
22. `tests/test_places_and_map.py::test_place_search_filters_and_strict_not_verified_defaults` — PASSED
23. `tests/test_places_and_map.py::test_admin_direct_facility_verification_and_history` — PASSED
24. `tests/test_workflows_and_assistant.py::test_community_submission_moderation_and_evidence_upload` — PASSED
25. `tests/test_workflows_and_assistant.py::test_institution_submission_and_help_assistant` — PASSED
26. `tests/test_universal_research.py::test_pdf_extraction_maps_facilities_and_flags_old_documents` — PASSED
27. `tests/test_universal_research.py::test_universal_research_dedup_conflicts_and_failed_website` — PASSED
28. `tests/test_universal_research.py::test_auto_research_triggered_for_all_place_entry_methods_and_moderator_filters` — PASSED
29. `tests/test_universal_research.py::test_all_14_facilities_keyword_rules_coverage` — PASSED
30. `tests/test_universal_research.py::test_concurrent_discovery_calls_and_backfill_safety` — PASSED
31. `tests/test_karnataka_expansion.py::test_karnataka_31_districts_and_aliases` — PASSED
32. `tests/test_karnataka_expansion.py::test_kgis_sanitization_and_test_record_rejection` — PASSED
33. `tests/test_karnataka_expansion.py::test_karnataka_coverage_endpoint_and_district_alias_filtering` — PASSED
34. `tests/test_karnataka_expansion.py::test_ssrf_guard_unwraps_nat64_safely` — PASSED
35. `tests/test_yta_integration.py::test_yta_question_to_facility_mapping_conservative` — PASSED
36. `tests/test_yta_integration.py::test_yta_authorized_export_importer_and_journey_detail` — PASSED
