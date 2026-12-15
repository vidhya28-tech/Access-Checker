"""Apply non-destructive idempotent migration 010 for the 10 Bengaluru hospitals dataset."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import execute_write, query_one


def apply_migration() -> None:
    app = create_app()
    with app.app_context():
        existing_ds = query_one(
            "SELECT id FROM data_sources WHERE name = %s",
            ("Bengaluru 10 Hospitals Supplementary Dataset (User Supplied)",),
        )
        if not existing_ds:
            execute_write(
                """
                INSERT INTO data_sources (
                    name, organization, source_url, license_name, attribution_text, source_type, is_active, notes
                )
                VALUES (%s, %s, NULL, %s, %s, 'open_data', 1, %s)
                """,
                (
                    "Bengaluru 10 Hospitals Supplementary Dataset (User Supplied)",
                    "Access-Checker Project Owner / Directory & Accessibility Audits",
                    "User-Supplied Supplementary Dataset",
                    "Supplementary Bengaluru hospital dataset preserving original source labels. Pending Admin verification.",
                    "Imported from data/user_provided/bengaluru_hospitals_10.csv.",
                ),
            )

        col_row = query_one(
            """
            SELECT COLUMN_TYPE AS ctype FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND table_name = 'discovered_accessibility_evidence'
              AND column_name = 'source_type'
            """
        )
        ctype = str((col_row or {}).get("ctype") or "")
        if "user_dataset" not in ctype:
            execute_write(
                """
                ALTER TABLE discovered_accessibility_evidence
                MODIFY COLUMN source_type ENUM(
                    'osm_tag',
                    'google_places',
                    'official_website',
                    'official_document',
                    'yta_survey',
                    'google_search',
                    'user_dataset'
                ) NOT NULL
                """
            )
    print("Migration 010 applied safely.")


if __name__ == "__main__":
    apply_migration()
