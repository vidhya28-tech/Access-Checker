"""Idempotent migration 005: Universal accessibility research queue, evidence hashing, and conflict tracking."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pymysql
from config import get_config


def apply_migration(cfg=None) -> None:
    cfg = cfg or get_config()
    conn = pymysql.connect(
        host=cfg.DB_HOST,
        port=int(cfg.DB_PORT),
        user=cfg.DB_USER,
        password=cfg.DB_PASSWORD,
        database=cfg.DB_NAME,
        charset="utf8mb4",
        use_unicode=True,
        autocommit=False,
    )
    columns_to_add = [
        ("places", "research_status", "ENUM('not_started', 'queued', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'not_started' AFTER last_discovered_at"),
        ("places", "last_researched_at", "DATETIME NULL AFTER research_status"),
        ("discovered_accessibility_evidence", "evidence_hash", "CHAR(64) NULL AFTER facility_id"),
        ("discovered_accessibility_evidence", "reported_polarity", "ENUM('present', 'absent', 'limited', 'uncertain') NOT NULL DEFAULT 'uncertain' AFTER suggested_status"),
        ("discovered_accessibility_evidence", "is_conflicting", "TINYINT(1) NOT NULL DEFAULT 0 AFTER review_status"),
    ]
    try:
        with conn.cursor() as cur:
            for tbl, col, ddl in columns_to_add:
                cur.execute(
                    """
                    SELECT COUNT(*) FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
                    """,
                    (cfg.DB_NAME, tbl, col),
                )
                if cur.fetchone()[0] == 0:
                    cur.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}")
                    print(f"Added {tbl}.{col}")

            cur.execute(
                """
                SELECT COUNT(*) FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'discovered_accessibility_evidence' AND INDEX_NAME = 'idx_dae_place_hash'
                """,
                (cfg.DB_NAME,),
            )
            if cur.fetchone()[0] == 0:
                cur.execute("ALTER TABLE discovered_accessibility_evidence ADD INDEX idx_dae_place_hash (place_id, evidence_hash)")
                print("Added idx_dae_place_hash")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS accessibility_research_jobs (
                    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    place_id BIGINT UNSIGNED NOT NULL,
                    trigger_source ENUM('discovery', 'community_submission', 'institution_submission', 'admin_entry', 'manual_refresh', 'backfill') NOT NULL,
                    status ENUM('queued', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'queued',
                    attempts INT UNSIGNED NOT NULL DEFAULT 0,
                    sources_checked_json JSON NULL,
                    evidence_found_count INT UNSIGNED NOT NULL DEFAULT 0,
                    error_message VARCHAR(500) NULL,
                    started_at DATETIME NULL,
                    finished_at DATETIME NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT fk_arj_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
                    INDEX idx_arj_place (place_id, created_at),
                    INDEX idx_arj_status (status, created_at)
                ) ENGINE=InnoDB
                """
            )
        conn.commit()
        print("Migration 005 applied safely.")
    finally:
        conn.close()


if __name__ == "__main__":
    apply_migration()
