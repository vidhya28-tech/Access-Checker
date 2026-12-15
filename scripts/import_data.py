"""Import validated & deduplicated CSV datasets into MySQL 8 with mandatory dry-run support."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import db_transaction, query_all
from backend.utils.geo import normalize_state_name, validate_india_coordinates


def run_import(csv_path: Path, commit: bool = False, chunk_size: int = 500) -> Dict[str, int]:
    if not csv_path.exists():
        raise FileNotFoundError(f"Processed dataset not found: {csv_path}")

    app = create_app()
    stats = {"read": 0, "valid": 0, "rejected": 0, "imported": 0, "skipped_existing": 0}

    with app.app_context():
        cat_rows = query_all("SELECT id, slug FROM categories")
        cat_map = {r["slug"]: r["id"] for r in cat_rows}
        ds_rows = query_all("SELECT id, name FROM data_sources")
        ds_map = {r["name"]: r["id"] for r in ds_rows}

        default_ds_id = ds_map.get("OpenStreetMap Overpass API")
        if not default_ds_id:
            raise RuntimeError("Data source 'OpenStreetMap Overpass API' is missing. Run seed.sql first.")

        for chunk_df in pd.read_csv(csv_path, chunksize=chunk_size, dtype=str, keep_default_na=False):
            valid_batch = []
            for row in chunk_df.to_dict(orient="records"):
                stats["read"] += 1
                ok_coords, lat, lon, _ = validate_india_coordinates(row.get("latitude"), row.get("longitude"))
                norm_state = normalize_state_name(row.get("state"))
                cat_id = cat_map.get(row.get("category_slug", ""))
                if not ok_coords or not norm_state or not cat_id or len(row.get("name", "").strip()) < 2:
                    stats["rejected"] += 1
                    continue
                stats["valid"] += 1
                row["_lat"] = lat
                row["_lon"] = lon
                row["_state"] = norm_state
                row["_cat_id"] = cat_id
                row["_subcat_id"] = cat_map.get(row.get("subcategory_slug", ""))
                row["_ds_id"] = ds_map.get(row.get("data_source", ""), default_ds_id)
                valid_batch.append(row)

            if commit and valid_batch:
                with db_transaction() as cur:
                    for item in valid_batch:
                        ext_id = item.get("external_id", "").strip()
                        if ext_id:
                            cur.execute(
                                "SELECT place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                                (item["_ds_id"], ext_id),
                            )
                            existing = cur.fetchone()
                            if existing:
                                stats["skipped_existing"] += 1
                                continue

                        cur.execute(
                            """
                            INSERT INTO places (
                                name, category_id, subcategory_id, address, locality, city, district, state,
                                pincode, latitude, longitude, record_origin, verification_status,
                                data_source_id, is_active
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, 1)
                            """,
                            (
                                item["name"].strip()[:255],
                                item["_cat_id"],
                                item["_subcat_id"],
                                item.get("address") or None,
                                item.get("locality") or None,
                                item.get("city") or None,
                                item.get("district") or None,
                                item["_state"],
                                item.get("pincode") or None,
                                item["_lat"],
                                item["_lon"],
                                item["_ds_id"],
                            ),
                        )
                        place_id = cur.lastrowid
                        if ext_id:
                            cur.execute(
                                """
                                INSERT INTO external_place_references (place_id, data_source_id, external_id, raw_tags_json)
                                VALUES (%s, %s, %s, %s)
                                """,
                                (place_id, item["_ds_id"], ext_id, item.get("raw_tags_json") or None),
                            )
                        stats["imported"] += 1

        with db_transaction() as cur:
            cur.execute(
                """
                INSERT INTO dataset_import_batches (
                    data_source_id, dataset_name, file_path, downloaded_count, valid_count,
                    rejected_count, imported_count, status, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    default_ds_id,
                    csv_path.name,
                    str(csv_path.relative_to(ROOT_DIR)).replace("\\", "/"),
                    stats["read"],
                    stats["valid"],
                    stats["rejected"],
                    stats["imported"],
                    "completed" if commit else "dry_run",
                    "Dry-run validation completed." if not commit else "Committed unique validated places; facilities kept NOT VERIFIED.",
                ),
            )

    mode = "COMMIT" if commit else "DRY-RUN"
    print(f"[{mode}] Read={stats['read']}, Valid={stats['valid']}, Rejected={stats['rejected']}, Imported={stats['imported']}, SkippedExisting={stats['skipped_existing']}")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Import processed places CSV into MySQL 8.")
    parser.add_argument(
        "--file",
        default=str(ROOT_DIR / "data" / "processed" / "all_public_places.csv"),
        help="Path to processed CSV file",
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Commit records into MySQL (omit for dry-run validation)",
    )
    args = parser.parse_args()
    run_import(Path(args.file), commit=args.commit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
