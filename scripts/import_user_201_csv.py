"""Safely and idempotently import the user-provided 201 Karnataka places CSV.

Authoritative CSV: data/user_provided/karnataka_places_201.csv
Rules enforced:
- Verifies exact 16 columns, 201 records, 0 duplicate rows, and 0 empty cells before import.
- Preserves original place_name, category, city, district, latitude, longitude, verified_status, and source.
- Maps ONLY the 8 explicit accessibility facility columns; leaves the other 6 canonical facilities NOT VERIFIED.
- Preserves verified_status ('Available': 152, 'Not Verified': 49) without promoting unverified rows to is_verified=1.
- Idempotent via external_place_references (data_source_id, external_id='user_201:<1..201>'). Never imports twice.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import db_transaction, query_all, query_one
from backend.utils.geo import validate_india_coordinates

CSV_PATH = ROOT_DIR / "data" / "user_provided" / "karnataka_places_201.csv"
DS_NAME = "Karnataka Accessibility 201 Dataset (User Provided)"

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

# Explicit genuine mapping from 8 CSV facility columns to canonical accessibility_facilities slugs.
# Remaining 6 facilities (accessible-pathways, visual-alerts, hearing-assistance,
# accessible-signage, accessible-seating, staff-assistance) are NOT in the CSV and remain NOT VERIFIED.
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

CATEGORY_MAP: Dict[str, Tuple[str, str | None]] = {
    "Railway Station": ("transport", "railway-stations"),
    "Airport": ("transport", "airports"),
    "Bus Stand": ("transport", "bus-terminals"),
    "Metro Station": ("transport", "metro-stations"),
    "Government Office": ("government", "government-offices"),
    "Hospital": ("healthcare", "hospitals"),
    "Park": ("parks-recreation", "parks"),
    "Museum": ("tourism", "museums"),
    "Shopping Mall": ("shopping", "shopping-malls"),
    "College": ("education", "colleges"),
    "Tourist Place": ("tourism", "tourist-attractions"),
    "Heritage Site": ("tourism", "heritage-sites"),
    "Library": ("public-services", "libraries"),
    "Tech Park / Campus": ("other-public-places", None),
}


def validate_csv(csv_path: Path = CSV_PATH) -> List[Dict[str, str]]:
    if not csv_path.exists():
        raise FileNotFoundError(f"Authoritative 201 CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != EXPECTED_COLUMNS:
            raise ValueError(f"Unexpected CSV columns: {reader.fieldnames}")
        rows = list(reader)

    if len(rows) != 201:
        raise ValueError(f"Expected 201 records, found {len(rows)}")

    empty_cells = sum(1 for r in rows for k in EXPECTED_COLUMNS if r.get(k) is None or str(r[k]).strip() == "")
    if empty_cells:
        raise ValueError(f"Found {empty_cells} empty cells in {csv_path}")

    seen = set()
    for r in rows:
        tup = tuple(r[k] for k in EXPECTED_COLUMNS)
        if tup in seen:
            raise ValueError("Duplicate row detected in 201 CSV.")
        seen.add(tup)
        ok_c, _lat, _lon, err_c = validate_india_coordinates(r["latitude"], r["longitude"])
        if not ok_c:
            raise ValueError(f"Invalid coordinates for {r['place_name']}: {err_c}")
        if r["category"] not in CATEGORY_MAP:
            raise ValueError(f"Unmapped category '{r['category']}'")
        if r["verified_status"] not in {"Available", "Not Verified"}:
            raise ValueError(f"Unexpected verified_status '{r['verified_status']}'")
        for csv_col, _ in CSV_FACILITY_MAP:
            if r[csv_col] not in {"Available", "Unavailable"}:
                raise ValueError(f"Unexpected facility status '{r[csv_col]}' in column '{csv_col}'")

    return rows


def run_import(commit: bool = False) -> Dict[str, int]:
    rows = validate_csv()
    app = create_app()
    stats = {"validated": len(rows), "imported": 0, "skipped_existing": 0, "observations_written": 0}

    with app.app_context():
        cat_map = {r["slug"]: int(r["id"]) for r in query_all("SELECT id, slug FROM categories")}
        fac_map = {r["slug"]: int(r["id"]) for r in query_all("SELECT id, slug FROM accessibility_facilities")}
        ds_row = query_one("SELECT id FROM data_sources WHERE name = %s", (DS_NAME,))
        if not ds_row:
            raise RuntimeError("Data source for 201 CSV is missing. Run scripts/apply_final_migration.py first.")
        ds_id = int(ds_row["id"])

        for _csv_col, fac_slug in CSV_FACILITY_MAP:
            if fac_slug not in fac_map:
                raise RuntimeError(f"Missing canonical facility slug '{fac_slug}' in accessibility_facilities.")

        if not commit:
            for idx, r in enumerate(rows, start=1):
                ext_id = f"user_201:{idx:03d}"
                exists = query_one(
                    "SELECT id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                    (ds_id, ext_id),
                )
                if exists:
                    stats["skipped_existing"] += 1
                else:
                    stats["imported"] += 1
                    stats["observations_written"] += len(CSV_FACILITY_MAP)
            print(f"[DRY-RUN 201 CSV] validated={stats['validated']}, would_import={stats['imported']}, already_present={stats['skipped_existing']}")
            return stats

        with db_transaction() as cur:
            for idx, r in enumerate(rows, start=1):
                ext_id = f"user_201:{idx:03d}"
                cur.execute(
                    "SELECT place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                    (ds_id, ext_id),
                )
                if cur.fetchone():
                    stats["skipped_existing"] += 1
                    continue

                cat_slug, subcat_slug = CATEGORY_MAP[r["category"]]
                cat_id = cat_map[cat_slug]
                subcat_id = cat_map.get(subcat_slug) if subcat_slug else None
                ver_label = r["verified_status"]
                ver_status = "verified" if ver_label == "Available" else "unverified"
                source_val = r["source"].strip()
                lat_f = round(float(r["latitude"]), 7)
                lon_f = round(float(r["longitude"]), 7)

                cur.execute(
                    """
                    INSERT INTO places (
                        name, category_id, subcategory_id, address, city, district, state,
                        latitude, longitude, record_origin, verification_status, dataset_verified_label,
                        data_source_id, source_label, last_discovered_at, research_status, is_active
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, 'Karnataka', %s, %s, 'external_dataset', %s, %s, %s, %s, CURRENT_TIMESTAMP, 'completed', 1)
                    """,
                    (
                        r["place_name"].strip()[:255],
                        cat_id,
                        subcat_id,
                        f"{r['city'].strip()}, {r['district'].strip()}, Karnataka"[:500],
                        r["city"].strip()[:120],
                        r["district"].strip()[:120],
                        lat_f,
                        lon_f,
                        ver_status,
                        ver_label,
                        ds_id,
                        source_val[:180],
                    ),
                )
                place_id = cur.lastrowid

                raw_tags = dict(r)
                raw_tags["_import_file"] = "data/user_provided/karnataka_places_201.csv"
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

                obs_verified = 1 if ver_label == "Available" else 0
                obs_conf = "verified_evidence" if ver_label == "Available" else "unverified"
                limitation_txt = (
                    None
                    if ver_label == "Available"
                    else "CSV verified_status is 'Not Verified'; facility status preserved from source CSV pending moderator review."
                )
                ev_summary = f"Recorded in karnataka_places_201.csv (source: {source_val}; dataset verified_status: {ver_label})."

                for csv_col, fac_slug in CSV_FACILITY_MAP:
                    fac_id = fac_map[fac_slug]
                    fac_status = "AVAILABLE" if r[csv_col] == "Available" else "UNAVAILABLE"
                    cur.execute(
                        """
                        INSERT INTO facility_observations (
                            place_id, facility_id, status, observation_source, verification_method,
                            confidence_level, evidence_summary, verification_notes, limitations_note,
                            is_verified
                        )
                        VALUES (%s, %s, %s, 'external_dataset', 'document_review', %s, %s, %s, %s, %s)
                        """,
                        (
                            place_id,
                            fac_id,
                            fac_status,
                            obs_conf,
                            ev_summary[:500],
                            f"Authoritative 201 CSV import ({source_val})",
                            limitation_txt,
                            obs_verified,
                        ),
                    )
                    stats["observations_written"] += 1

                stats["imported"] += 1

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
                    "User-Provided 201 Karnataka Places CSV",
                    "data/user_provided/karnataka_places_201.csv",
                    stats["validated"],
                    stats["validated"],
                    stats["imported"],
                    "Verbatim import of 201 places and 8 mapped facilities; 6 unmapped facilities remain NOT VERIFIED.",
                ),
            )

    print(
        f"[COMMIT 201 CSV] validated={stats['validated']}, imported={stats['imported']}, "
        f"skipped_existing={stats['skipped_existing']}, observations_written={stats['observations_written']}"
    )
    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Import data/user_provided/karnataka_places_201.csv cleanly.")
    parser.add_argument("--commit", action="store_true", help="Commit records to MySQL (default is dry-run)")
    args = parser.parse_args()
    run_import(commit=args.commit)
