"""Safely and idempotently import data/user_provided/bengaluru_hospitals_10.csv.

Rules enforced:
- Validates exact 10 rows and 16 columns without touching data/user_provided/karnataka_places_201.csv.
- Matches existing DB records via exact name, alias table, and fuzzy comparison to prevent duplicates.
- Preserves existing place ID and OSM external_place_references while updating place metadata cleanly.
- Preserves original source labels & verified_status label without silently promoting observations to verified (is_verified=0).
- Queues all 80 (10 x 8) mapped facility claims into discovered_accessibility_evidence with review_status='pending_review'.
- Keeps remaining 6 canonical facilities NOT VERIFIED.
- Idempotent: re-running skips existing supplementary references and avoids duplicate rows.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import db_transaction, query_all, query_one
from backend.models.audit_model import log_audit_event
from backend.utils.geo import validate_india_coordinates

HOSP_CSV_PATH = ROOT_DIR / "data" / "user_provided" / "bengaluru_hospitals_10.csv"
ORIG_201_PATH = ROOT_DIR / "data" / "user_provided" / "karnataka_places_201.csv"
DS_NAME = "Bengaluru 10 Hospitals Supplementary Dataset (User Supplied)"

EXPECTED_COLUMNS = [
    "place_name",
    "category",
    "city",
    "district",
    "latitude",
    "longitude",
    "wheelchair_entrance",
    "ramp_available",
    "accessible_restroom",
    "elevator_lift",
    "tactile_paving",
    "braille_signage",
    "audio_announcement",
    "accessible_parking",
    "verified_status",
    "source",
]

CSV_FACILITY_MAP: List[Tuple[str, str]] = [
    ("wheelchair_entrance", "wheelchair-entrance"),
    ("ramp_available", "ramps"),
    ("accessible_restroom", "accessible-toilets"),
    ("elevator_lift", "elevators-lifts"),
    ("tactile_paving", "tactile-indicators"),
    ("braille_signage", "braille-signage"),
    ("audio_announcement", "audio-assistance"),
    ("accessible_parking", "accessible-parking"),
]

# Explicit domain aliases between supplementary hospital names and existing OSM/Nominatim names
EXACT_ALIASES: Dict[str, List[str]] = {
    "NDR Multi Speciality Hospital": ["ndr multi speciality hospital"],
    "Manipal Hospital Hebbal (North)": ["manipal hospital hebbal (north)", "manipal hospital north"],
    "Sapthagiri Super Speciality Hospital": ["sapthagiri super speciality hospital", "sapthagiri hospital"],
    "Valens Hospital Yelahanka": ["valens hospital yelahanka", "valens hospitals", "valens hospital"],
    "KPCL / KPTCL Hospital Yelahanka": ["kpcl / kptcl hospital yelahanka", "kptcl hospital yelahanka"],
    "Om Shakthi Hospital Yelahanka": ["om shakthi hospital yelahanka", "om shakthi hospital"],
    "Saralaya (Saranalaya) Hospital Kattigenahalli": ["saralaya (saranalaya) hospital kattigenahalli", "saranalaya hospital"],
    "CRPF Composite Hospital Yelahanka": ["crpf composite hospital yelahanka", "crpf hospital"],
    "Cytecare Cancer Hospital Yelahanka": ["cytecare cancer hospital yelahanka", "cytecare"],
    "Brains Super Speciality Hospital": ["brains super speciality hospital", "brains hospital"],
}


def validate_hospitals_csv(csv_path: Path = HOSP_CSV_PATH) -> List[Dict[str, str]]:
    if not csv_path.exists():
        raise FileNotFoundError(f"Supplementary CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != EXPECTED_COLUMNS:
            raise ValueError(f"Unexpected CSV columns: {reader.fieldnames}")
        rows = list(reader)

    if len(rows) != 10:
        raise ValueError(f"Expected 10 hospital records, found {len(rows)}")

    empty_cells = sum(1 for r in rows for k in EXPECTED_COLUMNS if r.get(k) is None or str(r[k]).strip() == "")
    if empty_cells:
        raise ValueError(f"Found {empty_cells} empty cells in {csv_path}")

    seen = set()
    for r in rows:
        tup = tuple(r[k] for k in EXPECTED_COLUMNS)
        if tup in seen:
            raise ValueError("Duplicate row detected in bengaluru_hospitals_10.csv")
        seen.add(tup)
        ok_c, _lat, _lon, err_c = validate_india_coordinates(r["latitude"], r["longitude"])
        if not ok_c:
            raise ValueError(f"Invalid coordinates for {r['place_name']}: {err_c}")
        if r["category"].strip() != "Hospital":
            raise ValueError(f"Unexpected category '{r['category']}' for {r['place_name']}")
        if r["verified_status"] not in {"Available", "Not Verified"}:
            raise ValueError(f"Unexpected verified_status '{r['verified_status']}'")
        for csv_col, _ in CSV_FACILITY_MAP:
            if r[csv_col] not in {"Available", "Unavailable"}:
                raise ValueError(f"Unexpected facility status '{r[csv_col]}' in '{csv_col}'")

    return rows


def _find_matching_place(
    row: Dict[str, str],
    existing_places: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    target_name = row["place_name"].strip()
    aliases = [a.lower() for a in EXACT_ALIASES.get(target_name, [target_name.lower()])]

    # 1. Exact name / explicit alias match in Bengaluru / Karnataka
    for ep in existing_places:
        ep_name = ep["name"].strip().lower()
        if ep_name in aliases:
            return ep

    # 2. Careful fuzzy match inside healthcare in same city if ratio >= 0.88
    best = None
    best_score = 0.0
    for ep in existing_places:
        if ep.get("category_slug") != "healthcare":
            continue
        score = max(SequenceMatcher(None, a, ep["name"].strip().lower()).ratio() for a in aliases)
        if score > best_score and score >= 0.88:
            best_score = score
            best = ep
    return best


def run_import(commit: bool = False, app=None) -> Dict[str, Any]:
    rows = validate_hospitals_csv()
    app = app or create_app()
    stats: Dict[str, Any] = {
        "validated": len(rows),
        "new_places_created": 0,
        "existing_places_matched": 0,
        "duplicates_prevented": 0,
        "skipped_already_imported": 0,
        "observations_imported": 0,
        "evidence_queued": 0,
        "matched_details": [],
    }

    with app.app_context():
        ds_row = query_one("SELECT id FROM data_sources WHERE name = %s", (DS_NAME,))
        if not ds_row:
            raise RuntimeError("Missing data_sources entry. Run scripts/apply_hospitals_10_migration.py first.")
        ds_id = int(ds_row["id"])

        cat_health = query_one("SELECT id FROM categories WHERE slug = 'healthcare'")
        sub_hosp = query_one("SELECT id FROM categories WHERE slug = 'hospitals'")
        fac_rows = query_all("SELECT id, slug, name FROM accessibility_facilities ORDER BY id")
        fac_by_slug = {r["slug"]: r for r in fac_rows}

        existing_ka = query_all(
            """
            SELECT p.id, p.name, p.city, p.district, p.verification_status, p.data_source_id,
                   c.slug AS category_slug
            FROM places p
            JOIN categories c ON c.id = p.category_id
            WHERE p.is_active = 1 AND p.state = 'Karnataka'
            ORDER BY p.id ASC
            """
        )

        for idx, r in enumerate(rows, start=1):
            ext_id = f"user_hosp_10:{idx:02d}"
            already_ref = query_one(
                "SELECT id, place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                (ds_id, ext_id),
            )
            if already_ref:
                stats["skipped_already_imported"] += 1
                stats["duplicates_prevented"] += 1
                continue

            match = _find_matching_place(r, existing_ka)
            if not commit:
                if match:
                    stats["existing_places_matched"] += 1
                    stats["duplicates_prevented"] += 1
                    stats["matched_details"].append((r["place_name"], match["id"], match["name"]))
                else:
                    stats["new_places_created"] += 1
                stats["observations_imported"] += len(CSV_FACILITY_MAP)
                stats["evidence_queued"] += len(CSV_FACILITY_MAP)
                continue

            lat_f = round(float(r["latitude"]), 7)
            lon_f = round(float(r["longitude"]), 7)
            ver_label = r["verified_status"]
            source_val = r["source"].strip()
            city_val = r["city"].strip()
            dist_val = r["district"].strip()
            pname = r["place_name"].strip()

            with db_transaction() as cur:
                if match:
                    place_id = int(match["id"])
                    # Preserve existing place identity, original external refs, and public verified status if already verified;
                    # never silently promote unverified -> verified without Admin approval.
                    cur.execute(
                        """
                        UPDATE places
                        SET name = %s,
                            category_id = %s,
                            subcategory_id = %s,
                            city = %s,
                            district = %s,
                            latitude = %s,
                            longitude = %s,
                            source_label = %s,
                            dataset_verified_label = %s,
                            verification_status = CASE WHEN verification_status = 'verified' THEN 'verified' ELSE 'pending_review' END,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (
                            pname,
                            cat_health["id"],
                            sub_hosp["id"] if sub_hosp else None,
                            city_val,
                            dist_val,
                            lat_f,
                            lon_f,
                            source_val,
                            ver_label,
                            place_id,
                        ),
                    )
                    stats["existing_places_matched"] += 1
                    stats["duplicates_prevented"] += 1
                    stats["matched_details"].append((pname, place_id, match["name"]))
                else:
                    cur.execute(
                        """
                        INSERT INTO places (
                            name, category_id, subcategory_id, address, city, district, state,
                            latitude, longitude, record_origin, verification_status, dataset_verified_label,
                            data_source_id, source_label, last_discovered_at, research_status, is_active
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'Karnataka', %s, %s, 'external_dataset', 'pending_review', %s, %s, %s, CURRENT_TIMESTAMP, 'completed', 1)
                        """,
                        (
                            pname,
                            cat_health["id"],
                            sub_hosp["id"] if sub_hosp else None,
                            f"{city_val}, {dist_val}, Karnataka",
                            city_val,
                            dist_val,
                            lat_f,
                            lon_f,
                            ver_label,
                            ds_id,
                            source_val,
                        ),
                    )
                    place_id = cur.lastrowid
                    stats["new_places_created"] += 1

                raw_tags = dict(r)
                raw_tags["_import_file"] = "data/user_provided/bengaluru_hospitals_10.csv"
                raw_tags["_row_number"] = idx
                cur.execute(
                    """
                    INSERT INTO external_place_references (
                        place_id, data_source_id, external_id, raw_tags_json
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (place_id, ds_id, ext_id, json.dumps(raw_tags, ensure_ascii=False)),
                )

                for csv_col, fac_slug in CSV_FACILITY_MAP:
                    fac = fac_by_slug[fac_slug]
                    fac_id = int(fac["id"])
                    fac_name = fac["name"]
                    raw_val = r[csv_col]
                    mapped_status = "AVAILABLE" if raw_val == "Available" else "UNAVAILABLE"
                    ev_summary = f"User-supplied supplementary CSV (source: {source_val}; overall verified_status: {ver_label}) reports {fac_name} = {raw_val}."
                    limitation_txt = "User-supplied CSV value awaiting Admin evidence review; not independently verified."

                    # Preserve existing verified observation if one exists; otherwise record as pending (is_verified=0)
                    cur.execute(
                        "SELECT id, is_verified FROM facility_observations WHERE place_id = %s AND facility_id = %s",
                        (place_id, fac_id),
                    )
                    existing_obs = cur.fetchone()
                    if existing_obs and int(existing_obs["is_verified"]) == 1:
                        pass  # Never silently overwrite an existing verified observation
                    elif existing_obs:
                        cur.execute(
                            """
                            UPDATE facility_observations
                            SET status = %s, evidence_summary = %s, limitations_note = %s,
                                verification_notes = %s, confidence_level = 'unverified', is_verified = 0
                            WHERE id = %s
                            """,
                            (
                                mapped_status,
                                ev_summary[:500],
                                limitation_txt,
                                f"Pending Admin review ({source_val})",
                                existing_obs["id"],
                            ),
                        )
                        stats["observations_imported"] += 1
                    else:
                        cur.execute(
                            """
                            INSERT INTO facility_observations (
                                place_id, facility_id, status, observation_source, verification_method,
                                confidence_level, evidence_summary, verification_notes, limitations_note, is_verified
                            )
                            VALUES (%s, %s, %s, 'external_dataset', 'document_review', 'unverified', %s, %s, %s, 0)
                            """,
                            (
                                place_id,
                                fac_id,
                                mapped_status,
                                ev_summary[:500],
                                f"Pending Admin review ({source_val})",
                                limitation_txt,
                            ),
                        )
                        stats["observations_imported"] += 1

                    # Queue into discovered_accessibility_evidence for Admin review
                    ev_hash = hashlib.sha256(f"user_hosp_10:{place_id}:{fac_id}:{raw_val}:{source_val}".encode("utf-8")).hexdigest()
                    cur.execute(
                        """
                        SELECT id FROM discovered_accessibility_evidence
                        WHERE place_id = %s AND facility_id = %s AND evidence_hash = %s
                        """,
                        (place_id, fac_id, ev_hash),
                    )
                    if not cur.fetchone():
                        polarity = "present" if raw_val == "Available" else "absent"
                        cur.execute(
                            """
                            INSERT INTO discovered_accessibility_evidence (
                                place_id, facility_id, evidence_hash, source_type,
                                document_title, evidence_snippet,
                                suggested_status, reported_polarity, confidence_note, review_status
                            )
                            VALUES (%s, %s, %s, 'user_dataset', %s, %s, %s, %s, %s, 'pending_review')
                            """,
                            (
                                place_id,
                                fac_id,
                                ev_hash,
                                "bengaluru_hospitals_10.csv (User-Supplied Supplementary Dataset)",
                                ev_summary[:1000],
                                mapped_status,
                                polarity,
                                "User-supplied evidence awaiting Admin review; overall verified_status does not auto-verify individual facilities.",
                            ),
                        )
                        stats["evidence_queued"] += 1

                log_audit_event(
                    action="supplementary_hospital_merged" if match else "supplementary_hospital_created",
                    entity_type="place",
                    entity_id=place_id,
                    actor_role="system",
                    details={"place_name": pname, "source": source_val, "verified_status": ver_label},
                    cur=cur,
                )

        if commit:
            with db_transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO dataset_import_batches (
                        data_source_id, dataset_name, file_path, downloaded_count, valid_count,
                        rejected_count, imported_count, status, notes
                    )
                    VALUES (%s, %s, %s, %s, %s, 0, %s, 'completed', %s)
                    """,
                    (
                        ds_id,
                        "Bengaluru 10 Hospitals Supplementary CSV",
                        "data/user_provided/bengaluru_hospitals_10.csv",
                        stats["validated"],
                        stats["validated"],
                        stats["new_places_created"] + stats["existing_places_matched"],
                        (
                            f"Matched/updated {stats['existing_places_matched']} existing, created {stats['new_places_created']} new, "
                            f"skipped {stats['skipped_already_imported']}, queued {stats['evidence_queued']} evidence items for Admin review."
                        ),
                    ),
                )

    mode = "COMMIT" if commit else "DRY-RUN"
    print(f"[{mode} 10-HOSPITALS] {json.dumps(stats, ensure_ascii=False)}")
    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Import supplementary 10 Bengaluru hospitals cleanly.")
    parser.add_argument("--commit", action="store_true", help="Commit to MySQL (default is dry-run)")
    args = parser.parse_args()
    run_import(commit=args.commit)
