"""Non-destructive migration 008: Google Custom Search JSON API source, evidence fields, and research progress table."""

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
        # 1. Register Google Custom Search JSON API source cleanly
        existing_ds = query_one(
            "SELECT id FROM data_sources WHERE name = %s",
            ("Google Custom Search JSON API",),
        )
        if not existing_ds:
            execute_write(
                """
                INSERT INTO data_sources (
                    name, organization, source_url, license_name, attribution_text, source_type, is_active, notes
                )
                VALUES (%s, %s, %s, %s, %s, 'open_data', 1, %s)
                """,
                (
                    "Google Custom Search JSON API",
                    "Google LLC",
                    "https://developers.google.com/custom-search/v1/overview",
                    "Google APIs Terms of Service",
                    "Search snippets discovered via Google Custom Search JSON API; original third-party webpage URLs attributed directly.",
                    "Authorized Programmable Search Engine accessibility research. Snippets are unverified evidence requiring moderator review.",
                ),
            )

        # 2. Extend discovered_accessibility_evidence.source_type with 'google_search' and add metadata columns
        col_row = query_one(
            """
            SELECT COLUMN_TYPE AS ctype FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND table_name = 'discovered_accessibility_evidence'
              AND column_name = 'source_type'
            """
        )
        ctype = str((col_row or {}).get("ctype") or "")
        if "google_search" not in ctype:
            execute_write(
                """
                ALTER TABLE discovered_accessibility_evidence
                MODIFY COLUMN source_type ENUM('osm_tag','google_places','official_website','official_document','yta_survey','google_search') NOT NULL
                """
            )

        if not _column_exists("discovered_accessibility_evidence", "search_query"):
            execute_write("ALTER TABLE discovered_accessibility_evidence ADD COLUMN search_query VARCHAR(320) NULL AFTER document_title")
        if not _column_exists("discovered_accessibility_evidence", "source_domain"):
            execute_write("ALTER TABLE discovered_accessibility_evidence ADD COLUMN source_domain VARCHAR(190) NULL AFTER source_url")
        if not _column_exists("discovered_accessibility_evidence", "extracted_statement"):
            execute_write("ALTER TABLE discovered_accessibility_evidence ADD COLUMN extracted_statement TEXT NULL AFTER evidence_snippet")

        # 3. Create google_search_research_progress table for resumable 5,442 x 14 tracking
        if not _table_exists("google_search_research_progress"):
            execute_write(
                """
                CREATE TABLE google_search_research_progress (
                    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
                    place_id BIGINT UNSIGNED NOT NULL,
                    facility_id INT UNSIGNED NOT NULL,
                    search_status ENUM('not_started', 'completed', 'partial', 'failed', 'blocked_missing_credentials') NOT NULL DEFAULT 'not_started',
                    outcome_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
                    needs_review TINYINT(1) NOT NULL DEFAULT 0,
                    queries_executed INT UNSIGNED NOT NULL DEFAULT 0,
                    findings_count INT UNSIGNED NOT NULL DEFAULT 0,
                    last_error VARCHAR(500) NULL,
                    searched_at DATETIME NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    PRIMARY KEY (id),
                    UNIQUE KEY uq_gsrp_place_fac (place_id, facility_id),
                    KEY idx_gsrp_status (search_status, outcome_status),
                    CONSTRAINT fk_gsrp_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
                    CONSTRAINT fk_gsrp_fac FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

        print("Migration 008 complete: Google Custom Search JSON API source, evidence metadata columns, and google_search_research_progress ready.")


if __name__ == "__main__":
    apply_migration()
