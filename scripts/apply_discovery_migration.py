"""Idempotent, non-destructive MySQL migration for Automatic Place Discovery & Intelligence."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pymysql
from config import get_config

PLACE_COLUMNS = [
    ("website", "VARCHAR(500) NULL AFTER pincode"),
    ("phone", "VARCHAR(60) NULL AFTER website"),
    ("email", "VARCHAR(190) NULL AFTER phone"),
    ("google_rating", "DECIMAL(3, 2) NULL AFTER email"),
    ("google_user_ratings_total", "INT UNSIGNED NULL AFTER google_rating"),
    ("last_discovered_at", "DATETIME NULL AFTER data_source_id"),
]

NEW_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS discovery_cache (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        query_hash CHAR(64) NOT NULL UNIQUE,
        query_text VARCHAR(255) NOT NULL,
        results_json JSON NOT NULL,
        sources_used VARCHAR(255) NOT NULL,
        expires_at DATETIME NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_dc_expires (expires_at)
    ) ENGINE=InnoDB
    """,
    """
    CREATE TABLE IF NOT EXISTS discovered_accessibility_evidence (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        place_id BIGINT UNSIGNED NOT NULL,
        facility_id INT UNSIGNED NULL,
        source_type ENUM('osm_tag', 'google_places', 'official_website', 'official_document') NOT NULL,
        source_url VARCHAR(500) NULL,
        document_title VARCHAR(300) NULL,
        retrieval_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        document_date_hint VARCHAR(40) NULL,
        evidence_snippet TEXT NOT NULL,
        suggested_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
        confidence_note VARCHAR(300) NOT NULL,
        review_status ENUM('pending_review', 'approved', 'rejected', 'conflicting') NOT NULL DEFAULT 'pending_review',
        reviewed_by BIGINT UNSIGNED NULL,
        review_comments VARCHAR(500) NULL,
        reviewed_at DATETIME NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT fk_dae_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
        CONSTRAINT fk_dae_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL,
        CONSTRAINT fk_dae_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
        INDEX idx_dae_place_status (place_id, review_status)
    ) ENGINE=InnoDB
    """,
]

NEW_DATA_SOURCES = [
    (
        "OpenStreetMap Nominatim",
        "OpenStreetMap Contributors",
        "https://nominatim.openstreetmap.org/",
        "ODbL 1.0",
        "© OpenStreetMap contributors (ODbL)",
        "open_data",
        "Live geocoding and POI discovery; accessibility tags remain unverified hints.",
    ),
    (
        "Google Places API (Official)",
        "Google LLC",
        "https://developers.google.com/maps/documentation/places/web-service",
        "Google Maps Platform Terms",
        "Powered by Google Places API (when configured)",
        "open_data",
        "Optional official API integration; never scraped and never required.",
    ),
    (
        "Official Institutional Website",
        "Respective Public Institutions",
        None,
        "Public Institutional Information",
        "Extracted from official institutional web pages and public documents",
        "institution",
        "Extracted snippets remain NOT VERIFIED until reviewed by a moderator.",
    ),
]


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
    try:
        with conn.cursor() as cur:
            for col_name, col_def in PLACE_COLUMNS:
                cur.execute(
                    """
                    SELECT COUNT(*) FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'places' AND COLUMN_NAME = %s
                    """,
                    (cfg.DB_NAME, col_name),
                )
                if cur.fetchone()[0] == 0:
                    cur.execute(f"ALTER TABLE places ADD COLUMN {col_name} {col_def}")
                    print(f"Added places.{col_name}")

            for ddl in NEW_TABLES:
                cur.execute(ddl)

            for ds in NEW_DATA_SOURCES:
                cur.execute(
                    """
                    INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, notes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE source_url = VALUES(source_url), attribution_text = VALUES(attribution_text)
                    """,
                    ds,
                )
        conn.commit()
        print("Automatic place discovery migration completed safely.")
    finally:
        conn.close()


if __name__ == "__main__":
    apply_migration()
