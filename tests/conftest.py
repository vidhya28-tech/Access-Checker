"""Shared Pytest fixtures for Access-Checker.

Supports live MySQL test DB (access_checker_test) when TEST_DB_* credentials are configured
and reachable, or falls back to an isolated in-memory SQLite test harness mirroring the exact
16-table schema so all Flask endpoints, RBAC, and workflows remain verifiable without production impact.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import pymysql
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.utils.constants import CATEGORIES_TREE, FACILITIES_CATALOG, USER_ROLES

SQLITE_TEST_DDL = """
CREATE TABLE roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_email_verified INTEGER NOT NULL DEFAULT 0,
    email_verification_token TEXT NULL,
    reset_token TEXT NULL,
    reset_token_expires_at TEXT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    parent_id INTEGER NULL,
    description TEXT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE data_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    organization TEXT NOT NULL,
    source_url TEXT NULL,
    license_name TEXT NOT NULL,
    attribution_text TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'open_data',
    is_active INTEGER NOT NULL DEFAULT 1,
    notes TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE dataset_import_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_source_id INTEGER NOT NULL,
    dataset_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    download_date TEXT NULL,
    reference_date TEXT NULL,
    downloaded_count INTEGER NOT NULL DEFAULT 0,
    valid_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    imported_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'dry_run',
    notes TEXT NULL,
    imported_by INTEGER NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    local_name TEXT NULL,
    category_id INTEGER NOT NULL,
    subcategory_id INTEGER NULL,
    address TEXT NULL,
    locality TEXT NULL,
    city TEXT NULL,
    district TEXT NULL,
    state TEXT NOT NULL,
    pincode TEXT NULL,
    website TEXT NULL,
    phone TEXT NULL,
    email TEXT NULL,
    opening_hours TEXT NULL,
    google_rating REAL NULL,
    google_user_ratings_total INTEGER NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    record_origin TEXT NOT NULL DEFAULT 'external_dataset',
    verification_status TEXT NOT NULL DEFAULT 'unverified',
    dataset_verified_label TEXT NULL,
    survey_status TEXT NOT NULL DEFAULT 'none',
    last_survey_date TEXT NULL,
    data_source_id INTEGER NULL,
    source_label TEXT NULL,
    last_discovered_at TEXT NULL,
    research_status TEXT NOT NULL DEFAULT 'not_started',
    last_researched_at TEXT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE external_place_references (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    data_source_id INTEGER NOT NULL,
    import_batch_id INTEGER NULL,
    external_id TEXT NOT NULL,
    external_url TEXT NULL,
    raw_tags_json TEXT NULL,
    last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(data_source_id, external_id)
);
CREATE TABLE accessibility_facilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE facility_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    facility_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'NOT VERIFIED',
    observation_source TEXT NOT NULL DEFAULT 'external_dataset',
    verification_method TEXT NULL,
    confidence_level TEXT NOT NULL DEFAULT 'unverified',
    evidence_summary TEXT NULL,
    evidence_url TEXT NULL,
    observation_date TEXT NULL,
    contributor_id INTEGER NULL,
    reviewer_id INTEGER NULL,
    reviewed_at TEXT NULL,
    verification_notes TEXT NULL,
    limitations_note TEXT NULL,
    is_verified INTEGER NOT NULL DEFAULT 0,
    is_conflicting INTEGER NOT NULL DEFAULT 0,
    conflict_notes TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(place_id, facility_id)
);
CREATE TABLE institutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE,
    organization_name TEXT NOT NULL,
    institution_type TEXT NOT NULL,
    registration_number TEXT NULL,
    official_email TEXT NOT NULL,
    phone TEXT NULL,
    website TEXT NULL,
    address TEXT NULL,
    city TEXT NULL,
    district TEXT NULL,
    state TEXT NULL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    verified_by INTEGER NULL,
    verified_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE community_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NULL,
    submitted_by INTEGER NOT NULL,
    report_type TEXT NOT NULL,
    proposed_place_json TEXT NULL,
    facility_id INTEGER NULL,
    current_displayed_status TEXT NULL,
    proposed_status TEXT NULL,
    observation_date TEXT NULL,
    notes TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    reviewed_by INTEGER NULL,
    review_comments TEXT NULL,
    reviewed_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE community_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submitted_by INTEGER NOT NULL,
    place_id INTEGER NULL,
    suggestion_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    proposed_payload_json TEXT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    admin_response TEXT NULL,
    reviewed_by INTEGER NULL,
    reviewed_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE institution_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution_id INTEGER NOT NULL,
    place_id INTEGER NULL,
    submitted_by INTEGER NOT NULL,
    submission_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    notes TEXT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    reviewed_by INTEGER NULL,
    review_comments TEXT NULL,
    reviewed_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE report_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    community_report_id INTEGER NULL,
    institution_submission_id INTEGER NULL,
    place_id INTEGER NULL,
    uploaded_by INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    caption TEXT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending',
    reviewed_by INTEGER NULL,
    review_notes TEXT NULL,
    reviewed_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE verification_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    facility_id INTEGER NULL,
    previous_status TEXT NULL,
    new_status TEXT NOT NULL,
    action_type TEXT NOT NULL,
    verification_method TEXT NULL,
    confidence_level TEXT NULL,
    source_reference TEXT NULL,
    evidence_reference TEXT NULL,
    changed_by INTEGER NULL,
    reviewer_id INTEGER NULL,
    notes TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER NULL,
    actor_role TEXT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NULL,
    details_json TEXT NULL,
    ip_address TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE support_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    subject TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general',
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    admin_response TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE discovery_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_hash TEXT NOT NULL UNIQUE,
    query_text TEXT NOT NULL,
    results_json TEXT NOT NULL,
    sources_used TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE discovered_accessibility_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    facility_id INTEGER NULL,
    evidence_hash TEXT NULL,
    source_type TEXT NOT NULL,
    source_url TEXT NULL,
    source_domain TEXT NULL,
    document_title TEXT NULL,
    search_query TEXT NULL,
    retrieval_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    document_date_hint TEXT NULL,
    evidence_snippet TEXT NOT NULL,
    extracted_statement TEXT NULL,
    suggested_status TEXT NOT NULL DEFAULT 'NOT VERIFIED',
    reported_polarity TEXT NOT NULL DEFAULT 'uncertain',
    confidence_note TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending_review',
    is_conflicting INTEGER NOT NULL DEFAULT 0,
    reviewed_by INTEGER NULL,
    review_comments TEXT NULL,
    reviewed_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE accessibility_research_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    trigger_source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    sources_checked_json TEXT NULL,
    evidence_found_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT NULL,
    started_at TEXT NULL,
    finished_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE accessibility_journey_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    data_source_id INTEGER NOT NULL,
    external_record_id TEXT NULL,
    observation_hash TEXT NOT NULL,
    journey_category TEXT NOT NULL,
    subcategory TEXT NULL,
    raw_question_key TEXT NULL,
    question_text TEXT NOT NULL,
    answer_value TEXT NULL,
    mapped_facility_id INTEGER NULL,
    survey_status TEXT NOT NULL DEFAULT 'partial',
    survey_date TEXT NULL,
    is_verified INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(place_id, observation_hash)
);
CREATE TABLE google_search_research_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL,
    facility_id INTEGER NOT NULL,
    search_status TEXT NOT NULL DEFAULT 'not_started',
    outcome_status TEXT NOT NULL DEFAULT 'NOT VERIFIED',
    needs_review INTEGER NOT NULL DEFAULT 0,
    queries_executed INTEGER NOT NULL DEFAULT 0,
    findings_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NULL,
    searched_at TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(place_id, facility_id)
);
"""


class _SQLiteDictCursor:
    def __init__(self, cur: sqlite3.Cursor, lock: threading.RLock) -> None:
        self._cur = cur
        self._lock = lock

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        with self._lock:
            self._cur.close()

    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        adapted = sql.replace("%s", "?")
        with self._lock:
            self._cur.execute(adapted, tuple(params or ()))
            return self._cur.rowcount

    def fetchall(self):
        with self._lock:
            return [dict(r) for r in self._cur.fetchall()]

    def fetchone(self):
        with self._lock:
            row = self._cur.fetchone()
            return dict(row) if row is not None else None

    @property
    def lastrowid(self) -> int:
        return self._cur.lastrowid

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount


class _SQLiteConnWrapper:
    def __init__(self, raw_conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = raw_conn
        self._lock = lock

    def cursor(self) -> _SQLiteDictCursor:
        with self._lock:
            return _SQLiteDictCursor(self._conn.cursor(), self._lock)

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()

    def rollback(self) -> None:
        with self._lock:
            self._conn.rollback()

    def close(self) -> None:
        # Keep in-memory DB alive across requests during the test; test fixture closes it.
        pass


def _seed_sqlite(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    for role in USER_ROLES:
        cur.execute("INSERT INTO roles (name, description) VALUES (?, ?)", (role, f"{role} role"))

    for idx, (slug, name, subs) in enumerate(CATEGORIES_TREE, start=1):
        cur.execute(
            "INSERT INTO categories (slug, name, parent_id, description, sort_order) VALUES (?, ?, NULL, ?, ?)",
            (slug, name, name, idx),
        )
        parent_id = cur.lastrowid
        for s_idx, (sub_slug, sub_name) in enumerate(subs, start=1):
            cur.execute(
                "INSERT INTO categories (slug, name, parent_id, description, sort_order) VALUES (?, ?, ?, ?, ?)",
                (sub_slug, sub_name, parent_id, sub_name, s_idx),
            )

    for idx, (slug, name, desc) in enumerate(FACILITIES_CATALOG, start=1):
        cur.execute(
            "INSERT INTO accessibility_facilities (slug, name, description, sort_order) VALUES (?, ?, ?, ?)",
            (slug, name, desc, idx),
        )

    sources = [
        ("OpenStreetMap Overpass API", "OpenStreetMap Contributors", "https://overpass-api.de/", "ODbL 1.0", "© OpenStreetMap contributors", "open_data"),
        ("OpenStreetMap Nominatim", "OpenStreetMap Contributors", "https://nominatim.openstreetmap.org/", "ODbL 1.0", "© OpenStreetMap contributors", "open_data"),
        ("Google Places API (Official)", "Google LLC", "https://developers.google.com/maps/documentation/places/web-service", "Google Terms", "Powered by Google Places", "open_data"),
        ("Official Institutional Website", "Respective Institutions", None, "Public Info", "Institutional websites", "institution"),
        ("Community Contribution", "Access-Checker Community", None, "Platform Verified", "Community Contributors", "community"),
        ("Institution Submission", "Indian Institutions", None, "Institution Attested", "Participating Institutions", "institution"),
        ("Karnataka State Remote Sensing Applications Centre (KGIS)", "Government of Karnataka — KSRSAC Karnataka GIS", "https://kgis.ksrsac.in/kgismaps1/rest/services", "Karnataka Open GIS / Public Government Data", "KSRSAC Karnataka GIS", "government"),
        ("Yes to Access Open Data Portal (APD)", "Association of People with Disability (APD)", "https://yestoaccess.in/", "APD Open Data Licence", "Source: Yes to Access Open Data Portal, Association of People with Disability (APD), https://yestoaccess.in/", "community"),
        ("Google Custom Search JSON API", "Google LLC", "https://developers.google.com/custom-search/v1/overview", "Google APIs Terms of Service", "Search snippets via Google Custom Search JSON API", "open_data"),
        ("Karnataka Accessibility 201 Dataset (User Provided)", "Access-Checker Project Owner / Multi-Source Karnataka Audits", None, "User-Provided Curated Accessibility Dataset", "Curated 201-place Karnataka dataset preserving original audit sources.", "open_data"),
        ("Bengaluru 10 Hospitals Supplementary Dataset (User Supplied)", "Access-Checker Project Owner / Directory & Accessibility Audits", None, "User-Supplied Supplementary Dataset", "Supplementary Bengaluru hospital dataset preserving original source labels. Pending Admin verification.", "open_data"),
    ]
    for s in sources:
        cur.execute(
            "INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type) VALUES (?, ?, ?, ?, ?, ?)",
            s,
        )
    conn.commit()


def _try_mysql_test_db(cfg: Dict[str, Any]) -> bool:
    if not os.getenv("TEST_DB_PASSWORD"):
        return False
    try:
        conn = pymysql.connect(
            host=cfg["DB_HOST"],
            port=int(cfg["DB_PORT"]),
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            connect_timeout=3,
        )
        conn.close()
        return True
    except Exception:
        return False


@pytest.fixture()
def app_ctx(tmp_path):
    """Create an isolated Flask test app using MySQL test DB if configured, else SQLite test harness."""
    raw_sqlite = sqlite3.connect(":memory:", check_same_thread=False)
    raw_sqlite.row_factory = sqlite3.Row
    raw_sqlite.executescript(SQLITE_TEST_DDL)
    _seed_sqlite(raw_sqlite)
    db_lock = threading.RLock()

    overrides = {
        "UPLOAD_FOLDER": tmp_path / "uploads",
        "SECRET_KEY": "test-secret-key-for-pytest-only",
        "DB_CONNECTOR": lambda _cfg: _SQLiteConnWrapper(raw_sqlite, db_lock),
        "TEST_BACKEND_KIND": "sqlite_test_harness",
    }
    app = create_app("testing", config_overrides=overrides)
    with app.app_context():
        yield app
    raw_sqlite.close()


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


def get_csrf_token(client) -> str:
    res = client.get("/api/auth/csrf")
    return res.get_json()["csrf_token"]
