"""Non-destructive migration 007: Yes to Access (YTA) source registration, place survey columns, and journey observations table."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import execute_write, query_one


def _column_exists(table_name: str, col_name: str) -> bool:
    row = query_one(
        """
        SELECT COUNT(*) AS cnt FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s
        """,
        (table_name, col_name),
    )
    return bool(row and int(row["cnt"]) > 0)


def _table_exists(table_name: str) -> bool:
    row = query_one(
        """
        SELECT COUNT(*) AS cnt FROM information_schema.tables
        WHERE table_schema = DATABASE() AND table_name = %s
        """,
        (table_name,),
    )
    return bool(row and int(row["cnt"]) > 0)


def apply_migration() -> None:
    app = create_app()
    with app.app_context():
        # 1. Register Yes to Access (APD) data source cleanly
        existing_ds = query_one(
            "SELECT id FROM data_sources WHERE name = %s",
            ("Yes to Access Open Data Portal (APD)",),
        )
        if not existing_ds:
            execute_write(
                """
                INSERT INTO data_sources (
                    name, organization, source_url, license_name, attribution_text, source_type, is_active, notes
                )
                VALUES (%s, %s, %s, %s, %s, 'community', 1, %s)
                """,
                (
                    "Yes to Access Open Data Portal (APD)",
                    "Association of People with Disability (APD)",
                    "https://yestoaccess.in/",
                    "APD Open Data Licence",
                    "Source: Yes to Access Open Data Portal, Association of People with Disability (APD), https://yestoaccess.in/, licensed under the APD Open Data Licence.",
                    "Crowdsourced public building accessibility journeys (Parking, Approach, Entrance, Internal Routes, Toilet); requires completing APD Dataset Download Form (Clause 4.2) prior to bulk export.",
                ),
            )

        # 2. Add non-destructive survey metadata columns to places
        if not _column_exists("places", "local_name"):
            execute_write("ALTER TABLE places ADD COLUMN local_name VARCHAR(255) NULL AFTER name")
        if not _column_exists("places", "survey_status"):
            execute_write(
                "ALTER TABLE places ADD COLUMN survey_status ENUM('none','partial','completed') NOT NULL DEFAULT 'none' AFTER verification_status"
            )
        if not _column_exists("places", "last_survey_date"):
            execute_write("ALTER TABLE places ADD COLUMN last_survey_date DATE NULL AFTER survey_status")

        # 3. Allow 'yta_survey' in discovered_accessibility_evidence.source_type non-destructively
        col_row = query_one(
            """
            SELECT COLUMN_TYPE AS ctype FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND table_name = 'discovered_accessibility_evidence'
              AND column_name = 'source_type'
            """
        )
        ctype = str((col_row or {}).get("ctype") or "")
        if "yta_survey" not in ctype:
            execute_write(
                """
                ALTER TABLE discovered_accessibility_evidence
                MODIFY COLUMN source_type ENUM('osm_tag','google_places','official_website','official_document','yta_survey') NOT NULL
                """
            )

        # 4. Create accessibility_journey_observations table
        if not _table_exists("accessibility_journey_observations"):
            execute_write(
                """
                CREATE TABLE accessibility_journey_observations (
                    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                    place_id BIGINT UNSIGNED NOT NULL,
                    data_source_id INT UNSIGNED NOT NULL,
                    external_record_id VARCHAR(190) NULL,
                    observation_hash CHAR(64) NOT NULL,
                    journey_category ENUM('Parking', 'Approach', 'Entrance', 'Internal Routes', 'Toilet') NOT NULL,
                    subcategory VARCHAR(120) NULL,
                    raw_question_key VARCHAR(160) NULL,
                    question_text VARCHAR(500) NOT NULL,
                    answer_value VARCHAR(500) NULL,
                    mapped_facility_id INT UNSIGNED NULL,
                    survey_status ENUM('completed', 'partial', 'unavailable') NOT NULL DEFAULT 'partial',
                    survey_date DATE NULL,
                    is_verified TINYINT(1) NOT NULL DEFAULT 0,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (id),
                    UNIQUE KEY uq_journey_place_hash (place_id, observation_hash),
                    KEY idx_journey_place_cat (place_id, journey_category),
                    KEY idx_journey_cat_date (journey_category, survey_date),
                    CONSTRAINT fk_ajo_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
                    CONSTRAINT fk_ajo_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id) ON DELETE RESTRICT,
                    CONSTRAINT fk_ajo_facility FOREIGN KEY (mapped_facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

        print("Migration 007 complete: YTA source, survey metadata columns on places, and accessibility_journey_observations ready.")


if __name__ == "__main__":
    apply_migration()
