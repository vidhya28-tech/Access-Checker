# Access-Checker Real-World Data Accuracy Audit & Implementation Plan

## 1. Live Database & Codebase Audit Findings

Inspected `Access-Checker` codebase and live MySQL 8 database (`access_checker` at `127.0.0.1:3306`):

- **Current Live Record Counts:**
  - `places`: **2,240** (`record_origin = 'external_dataset'`, `verification_status = 'unverified'`)
  - `external_place_references`: **2,240** (all original OSM `external_id` and `raw_tags_json` preserved)
  - `facility_observations`: **0** (no fabricated or auto-promoted observations exist)
  - `accessibility_facilities`: **14**, `categories`: **49**, `data_sources`: **5**
- **Raw OSM Accessibility Tags Present in `external_place_references.raw_tags_json`:**
  - `wheelchair=yes` (39), `wheelchair=no` (38), `wheelchair=limited` (21)
  - `toilets:wheelchair=yes` (9), `toilets:wheelchair=no` (6)
  - `tactile_paving=yes` (8)
  - `wheelchair:description=...` (1)

### Identified Gaps Against Mandatory Policy
1. **No Explicit Tag-to-Facility Hint Mapping Service:** Raw OSM tags (`wheelchair`, `toilets:wheelchair`, `tactile_paving`, `ramp`, `elevator`, `braille`, `hearing_loop`, `parking:disabled`) are stored in JSON but not mapped cleanly per individual facility with a strict **unverified hint** boundary (`wheelchair=yes` must never imply ramps, toilets, elevators, or parking).
2. **CSV Column Ambiguity in `scripts/normalize_data.py`:** `normalize_osm_element()` writes `"AVAILABLE"` / `"UNAVAILABLE"` into `wheelchair_entrance_status` from raw `wheelchair=yes/no` tags instead of preserving `"NOT VERIFIED"` and keeping raw tag values strictly in `osm_wheelchair_tag` / `raw_tags_json`.
3. **Missing Evidence & Method Enforcement:** `admin_verify_observation()` allows setting `AVAILABLE`/`UNAVAILABLE` without requiring traceable evidence summary, verification method, and observation/verification date.
4. **Missing Conflict, Ambiguity, & Outdated Evidence Governance:** `facility_observations` lacks `verification_method`, `confidence_level`, `limitations_note`, `is_conflicting`, and `conflict_notes`; community `incorrect_info` or opposing observations do not automatically flag conflicting facilities for moderator review.
5. **Moderator Queue Visibility Gaps:** `admin-dashboard.html` and `/api/admin/reports` do not display attached `report_evidence` photos, raw OSM `raw_tags_json` hints, or conflicting existing observations inside the review queue, nor can moderators filter places that have OSM accessibility hints awaiting verification.
6. **Frontend Provenance & Verification Metadata Gaps:** `place-details.js` does not show `verification_method`, `last_verified_date`, `confidence_level` / `limitations`, conflict warnings, or the four-way source distinction (`OSM-reported hint`, `Institution-provided`, `Community-submitted`, `Moderator-verified`).

---

## 2. Safe Implementation Plan (Zero Data Loss)

1. **Non-Destructive Schema Extension (`database/schema.sql`, `database/migrations/002_data_accuracy_policy.sql`, `scripts/apply_accuracy_migration.py`):**
   - Add `verification_method`, `confidence_level`, `limitations_note`, `is_conflicting`, and `conflict_notes` to `facility_observations`.
   - Add `verification_method`, `confidence_level`, and `evidence_reference` to `verification_history`.
   - Apply non-destructively via `ALTER TABLE` (preserving all 2,240 `places` and `external_place_references`).
2. **Strict Tag Mapping Service (`backend/services/tag_mapping_service.py` & `scripts/normalize_data.py`):**
   - Map specific OSM tags strictly to their corresponding single facility (e.g., `wheelchair` -> `wheelchair-entrance`, `toilets:wheelchair` -> `accessible-toilets`, `tactile_paving` -> `tactile-indicators`, `ramp` -> `ramps`, `elevator` -> `elevators-lifts`, `braille` -> `braille-signage`, `hearing_loop` -> `hearing-assistance`, `parking:disabled` -> `accessible-parking`).
   - Output `reported_hint` only as an **unverified OSM tag report** (`effective_status` always remains `NOT VERIFIED` until moderator-approved evidence exists).
   - Update `normalize_data.py` so `wheelchair_entrance_status` stays `NOT VERIFIED` unless approved evidence exists.
3. **Verification Policy Enforcement & Conflict Handling (`backend/models/place_model.py`, `backend/services/moderation_service.py`, `backend/routes/admin_routes.py`):**
   - Require non-empty traceable evidence (`evidence_summary` or attached `report_evidence` or `evidence_url`), valid `verification_method`, and date before approving `AVAILABLE` or `UNAVAILABLE`.
   - Detect opposing observations or `incorrect_info` reports, flag `is_conflicting=1`, and revert/keep status as `NOT VERIFIED` until resolved by a moderator.
   - Compute `is_outdated` / confidence limitations cleanly when `observation_date` is > 730 days old or conditional/ambiguous.
4. **Moderator Dashboard & Place Details UI Upgrades (`admin_routes.py`, `dashboards.js`, `admin-dashboard.html`, `place-details.js`, `explore.js`):**
   - Add `/api/admin/osm-candidates` so moderators can inspect the real 2,240 places that have OSM accessibility hints (`raw_tags_json`), view mapped facility hints, and review/verify only with real evidence.
   - Enrich `/api/admin/reports` and `/api/admin/institution-submissions` with attached `evidence_files`, `raw_tags_json`, and conflict status, plus a **Flag Conflict / Keep NOT VERIFIED** moderator action.
   - Update `place-details.js` to display **Status**, **Evidence Source**, **Last Verified Date**, **Verification Method**, **Confidence / Limitations**, and **Unverified OSM Tag Reports** clearly separated from verified observations.
5. **Automated Tests:**
   - Add comprehensive Pytest coverage in `tests/test_data_accuracy_policy.py` for provenance separation, strict single-facility OSM tag mapping (no cross-facility inference), missing evidence rejection, conflicting evidence flagging, outdated/ambiguous evidence limits, and moderator verification workflow.
