"""Idempotent, non-destructive MySQL migration for real-world data accuracy governance columns."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pymysql
from config import get_config


COLUMN_ADDITIONS = [
    ("facility_observations", "verification_method", "VARCHAR(80) NULL AFTER observation_source"),
    ("facility_observations", "confidence_level", "ENUM('verified_evidence', 'conditional', 'unverified', 'conflicting', 'outdated') NOT NULL DEFAULT 'unverified' AFTER verification_method"),
    ("facility_observations", "limitations_note", "VARCHAR(500) NULL AFTER verification_notes"),
    ("facility_observations", "is_conflicting", "TINYINT(1) NOT NULL DEFAULT 0 AFTER is_verified"),
    ("facility_observations", "conflict_notes", "VARCHAR(500) NULL AFTER is_conflicting"),
    ("verification_history", "verification_method", "VARCHAR(80) NULL AFTER action_type"),
    ("verification_history", "confidence_level", "VARCHAR(40) NULL AFTER verification_method"),
    ("verification_history", "evidence_reference", "VARCHAR(500) NULL AFTER source_reference"),
]


def apply_migration(cfg=None) -> int:
    cfg = cfg or get_config()
    conn = pymysql.connect(
        host=cfg.DB_HOST,
        port=int(cfg.DB_PORT),
        user=cfg.DB_USER,
        password=cfg.DB_PASSWORD,
        database=cfg.DB_NAME,
        charset="utf8mb4",
        autocommit=False,
    )
    added = 0
    try:
        with conn.cursor() as cur:
            for table_name, col_name, col_def in COLUMN_ADDITIONS:
                cur.execute(
                    """
                    SELECT COUNT(*) FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
                    """,
                    (cfg.DB_NAME, table_name, col_name),
                )
                exists = cur.fetchone()[0] > 0
                if not exists:
                    cur.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    added += 1
                    print(f"Added {table_name}.{col_name}")
        conn.commit()
        print(f"Migration complete ({added} new column(s) added; existing data preserved).")
        return added
    finally:
        conn.close()


if __name__ == "__main__":
    apply_migration()
