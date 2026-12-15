"""Apply idempotent, backward-compatible migration 009 without touching existing records."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import execute_write, query_one

MIGRATION_SQL = ROOT_DIR / "database" / "migrations" / "009_final_workflow_and_201_support.sql"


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


def _column_type(table_name: str, col_name: str) -> str:
    row = query_one(
        """
        SELECT COLUMN_TYPE AS ctype FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s
        """,
        (table_name, col_name),
    )
    return str((row or {}).get("ctype") or "")


def apply_migration() -> None:
    app = create_app()
    with app.app_context():
        # 1. Seed 201 dataset data_source safely
        existing_ds = query_one(
            "SELECT id FROM data_sources WHERE name = %s",
            ("Karnataka Accessibility 201 Dataset (User Provided)",),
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
                    "Karnataka Accessibility 201 Dataset (User Provided)",
                    "Access-Checker Project Owner / Multi-Source Karnataka Audits",
                    "User-Provided Curated Accessibility Dataset",
                    "Curated 201-place Karnataka dataset preserving original audit sources.",
                    "Imported verbatim from data/user_provided/karnataka_places_201.csv.",
                ),
            )

        # 2. Traceability columns on places
        if not _column_exists("places", "source_label"):
            execute_write("ALTER TABLE places ADD COLUMN source_label VARCHAR(180) NULL AFTER data_source_id")
        if not _column_exists("places", "dataset_verified_label"):
            execute_write("ALTER TABLE places ADD COLUMN dataset_verified_label VARCHAR(40) NULL AFTER verification_status")

        # 3. Expand community_reports enums & add current_displayed_status
        rt_type = _column_type("community_reports", "report_type")
        if "missing_info" not in rt_type:
            execute_write(
                """
                ALTER TABLE community_reports
                MODIFY COLUMN report_type ENUM(
                    'new_place',
                    'accessibility_observation',
                    'incorrect_info',
                    'missing_info',
                    'accessibility_barrier',
                    'photo_evidence',
                    'accessibility_suggestion'
                ) NOT NULL
                """
            )
        st_type = _column_type("community_reports", "status")
        if "under_review" not in st_type or "more_info_needed" not in st_type:
            execute_write(
                """
                ALTER TABLE community_reports
                MODIFY COLUMN status ENUM(
                    'pending', 'under_review', 'approved', 'rejected', 'more_info_needed', 'withdrawn'
                ) NOT NULL DEFAULT 'pending'
                """
            )
        if not _column_exists("community_reports", "current_displayed_status"):
            execute_write(
                """
                ALTER TABLE community_reports
                ADD COLUMN current_displayed_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NULL
                AFTER facility_id
                """
            )

        # 4. Expand institution_submissions.status safely
        is_type = _column_type("institution_submissions", "status")
        if "under_review" not in is_type or "more_info_needed" not in is_type:
            execute_write(
                """
                ALTER TABLE institution_submissions
                MODIFY COLUMN status ENUM('pending', 'under_review', 'approved', 'rejected', 'more_info_needed') NOT NULL DEFAULT 'pending'
                """
            )

        # 5. Per-photo evidence review columns on report_evidence
        if not _column_exists("report_evidence", "review_status"):
            execute_write(
                """
                ALTER TABLE report_evidence
                ADD COLUMN review_status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending' AFTER caption
                """
            )
        if not _column_exists("report_evidence", "reviewed_by"):
            execute_write("ALTER TABLE report_evidence ADD COLUMN reviewed_by BIGINT UNSIGNED NULL AFTER review_status")
        if not _column_exists("report_evidence", "review_notes"):
            execute_write("ALTER TABLE report_evidence ADD COLUMN review_notes VARCHAR(500) NULL AFTER reviewed_by")
        if not _column_exists("report_evidence", "reviewed_at"):
            execute_write("ALTER TABLE report_evidence ADD COLUMN reviewed_at DATETIME NULL AFTER review_notes")

        # 6. Create community_suggestions table
        if not _table_exists("community_suggestions"):
            execute_write(
                """
                CREATE TABLE community_suggestions (
                    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    submitted_by BIGINT UNSIGNED NOT NULL,
                    place_id BIGINT UNSIGNED NULL,
                    suggestion_type ENUM(
                        'new_place',
                        'missing_facility',
                        'description_correction',
                        'accessibility_improvement',
                        'website_improvement',
                        'additional_evidence'
                    ) NOT NULL,
                    title VARCHAR(200) NOT NULL,
                    description TEXT NOT NULL,
                    proposed_payload_json JSON NULL,
                    status ENUM('pending', 'under_review', 'approved', 'rejected', 'more_info_needed') NOT NULL DEFAULT 'pending',
                    admin_response TEXT NULL,
                    reviewed_by BIGINT UNSIGNED NULL,
                    reviewed_at DATETIME NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT fk_csug_user FOREIGN KEY (submitted_by) REFERENCES users(id),
                    CONSTRAINT fk_csug_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE SET NULL,
                    CONSTRAINT fk_csug_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
                    INDEX idx_csug_status (status, created_at),
                    INDEX idx_csug_submitter (submitted_by)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )

    print("Migration 009 applied safely.")


if __name__ == "__main__":
    apply_migration()
