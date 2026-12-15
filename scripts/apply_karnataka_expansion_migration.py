"""Non-destructive migration 006: register KGIS data source, add safe indexes, and standardize Karnataka district aliases."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import execute_write, query_all, query_one
from backend.utils.geo import BoundaryIndex, normalize_karnataka_district


def apply_migration() -> None:
    app = create_app()
    with app.app_context():
        # 1. Register KSRSAC KGIS data source cleanly
        existing = query_one(
            "SELECT id FROM data_sources WHERE name = %s",
            ("Karnataka State Remote Sensing Applications Centre (KGIS)",),
        )
        if not existing:
            execute_write(
                """
                INSERT INTO data_sources (
                    name, organization, source_url, license_name, attribution_text, source_type, is_active, notes
                )
                VALUES (%s, %s, %s, %s, %s, 'government', 1, %s)
                """,
                (
                    "Karnataka State Remote Sensing Applications Centre (KGIS)",
                    "Government of Karnataka — KSRSAC Karnataka GIS",
                    "https://kgis.ksrsac.in/kgismaps1/rest/services",
                    "Karnataka Open GIS / Public Government Data",
                    "Public GIS layers published by Karnataka State Remote Sensing Applications Centre (KSRSAC)",
                    "Official Karnataka public infrastructure GIS layers; accessibility remains unverified without moderator-reviewed evidence.",
                ),
            )

        # 2. Ensure index on discovered_accessibility_evidence(place_id, review_status)
        idx = query_one(
            """
            SELECT COUNT(*) AS cnt FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND table_name = 'discovered_accessibility_evidence'
              AND index_name = 'idx_dae_place_status'
            """
        )
        if not idx or int(idx["cnt"]) == 0:
            execute_write(
                "CREATE INDEX idx_dae_place_status ON discovered_accessibility_evidence (place_id, review_status)"
            )

        # 3. Safely standardize legacy 'Bangalore' district rows using polygon containment where possible
        kgis_geo = ROOT_DIR / "data" / "raw" / "boundaries" / "karnataka_districts_kgis.geojson"
        dist_idx = BoundaryIndex.from_geojson(kgis_geo, ("KGISDistrictName",))
        legacy_rows = query_all(
            "SELECT id, district, latitude, longitude FROM places WHERE state = 'Karnataka' AND district IS NOT NULL"
        )
        updated = 0
        for r in legacy_rows:
            cur_d = (r.get("district") or "").strip()
            new_d = normalize_karnataka_district(cur_d)
            if dist_idx.features:
                m = dist_idx.find_match(float(r["latitude"]), float(r["longitude"]))
                if m:
                    poly_d = normalize_karnataka_district(m["name"])
                    if poly_d:
                        new_d = poly_d
            if new_d and new_d != cur_d:
                execute_write("UPDATE places SET district = %s WHERE id = %s", (new_d, int(r["id"])))
                updated += 1

        print(f"Migration 006 complete: KGIS data source ensured, district names standardized on {updated} existing Karnataka rows.")


if __name__ == "__main__":
    apply_migration()
