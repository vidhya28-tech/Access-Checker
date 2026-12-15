"""Idempotent migration 004: add places.opening_hours and additional subcategories."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pymysql
from config import get_config

NEW_SUBCATEGORIES = [
    ("nursing-homes", "Nursing homes", "healthcare", "Nursing homes and maternity care centres", 5),
    ("educational-institutions", "Educational institutions", "education", "Polytechnics, research institutes, and specialized academies", 5),
    ("public-administration-offices", "Public administration offices", "government", "Tehsil, taluk, block, and public administration offices", 5),
    ("recreation-centres", "Recreation centres", "parks-recreation", "Civic recreation centres and sports complexes", 5),
    ("public-shopping-areas", "Public shopping areas", "shopping", "High-street shopping districts and commercial zones", 4),
    ("public-service-centres", "Public service centres", "public-services", "Citizen service centres and e-governance kendras", 5),
    ("public-accommodation", "Public accommodation facilities", "hospitality", "Dharamshalas, circuit houses, and public lodges", 4),
    ("visitor-centres", "Visitor centres", "tourism", "Tourist information and visitor centres", 4),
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
            cur.execute(
                """
                SELECT COUNT(*) FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'places' AND COLUMN_NAME = 'opening_hours'
                """,
                (cfg.DB_NAME,),
            )
            if cur.fetchone()[0] == 0:
                cur.execute("ALTER TABLE places ADD COLUMN opening_hours VARCHAR(255) NULL AFTER email")
                print("Added places.opening_hours")

            for slug, name, parent_slug, desc, sort_order in NEW_SUBCATEGORIES:
                cur.execute("SELECT id FROM categories WHERE slug = %s", (parent_slug,))
                parent_row = cur.fetchone()
                if parent_row:
                    cur.execute(
                        """
                        INSERT INTO categories (slug, name, parent_id, description, sort_order)
                        VALUES (%s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE name = VALUES(name), parent_id = VALUES(parent_id), description = VALUES(description)
                        """,
                        (slug, name, parent_row[0], desc, sort_order),
                    )
        conn.commit()
        print("Migration 004 applied safely.")
    finally:
        conn.close()


if __name__ == "__main__":
    apply_migration()
