"""MySQL 8 database access layer using PyMySQL with parameterized queries."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, Iterable, List, Optional

import pymysql
from flask import current_app
from pymysql.cursors import DictCursor


class DatabaseError(Exception):
    """Base exception for database errors."""


class DatabaseUnavailableError(DatabaseError):
    """Raised when MySQL is unreachable or credentials are not configured."""


def get_connection(cfg: Optional[Dict[str, Any]] = None):
    """Create a new MySQL 8 connection (or use test connector if configured)."""
    if cfg is None:
        cfg = current_app.config

    custom_connector = cfg.get("DB_CONNECTOR")
    if callable(custom_connector):
        return custom_connector(cfg)

    try:
        conn = pymysql.connect(
            host=cfg.get("DB_HOST", "127.0.0.1"),
            port=int(cfg.get("DB_PORT", 3306)),
            user=cfg.get("DB_USER", "root"),
            password=cfg.get("DB_PASSWORD", ""),
            database=cfg.get("DB_NAME", "access_checker"),
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
            connect_timeout=5,
            ssl={"ssl_verify_cert": True, "ssl_verify_identity": True},
        )
        return conn
    except pymysql.MySQLError as exc:
        raise DatabaseUnavailableError(
            "Database is not configured or unreachable. Check DB_HOST, DB_PORT, DB_USER, "
            "DB_PASSWORD, and DB_NAME in .env and ensure MySQL 8 is running."
        ) from exc


@contextmanager
def db_transaction(cfg: Optional[Dict[str, Any]] = None):
    """Context manager yielding a cursor inside an atomic transaction."""
    conn = get_connection(cfg)
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except DatabaseError:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise DatabaseError(str(exc)) from exc
    finally:
        conn.close()


def query_all(sql: str, params: Optional[Iterable[Any]] = None, cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Execute a SELECT query and return all rows as dicts."""
    conn = get_connection(cfg)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params or ()))
            return list(cur.fetchall())
    except DatabaseError:
        raise
    except Exception as exc:
        raise DatabaseError(str(exc)) from exc
    finally:
        conn.close()


def query_one(sql: str, params: Optional[Iterable[Any]] = None, cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Execute a SELECT query and return a single row dict or None."""
    conn = get_connection(cfg)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params or ()))
            return cur.fetchone()
    except DatabaseError:
        raise
    except Exception as exc:
        raise DatabaseError(str(exc)) from exc
    finally:
        conn.close()


def execute_write(sql: str, params: Optional[Iterable[Any]] = None, cfg: Optional[Dict[str, Any]] = None) -> int:
    """Execute an INSERT/UPDATE/DELETE and return lastrowid (or affected rowcount if 0)."""
    with db_transaction(cfg) as cur:
        cur.execute(sql, tuple(params or ()))
        return cur.lastrowid or cur.rowcount


def check_db_health(cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Check whether MySQL is reachable and core schema tables exist."""
    try:
        row = query_one("SELECT 1 AS ok", cfg=cfg)
        places_row = query_one("SELECT COUNT(*) AS cnt FROM places", cfg=cfg)
        return {
            "connected": bool(row and row.get("ok") == 1),
            "places_count": int(places_row["cnt"]) if places_row else 0,
            "message": "MySQL 8 connected and schema verified.",
        }
    except DatabaseUnavailableError as exc:
        return {"connected": False, "places_count": 0, "message": str(exc)}
    except Exception as exc:
        return {"connected": False, "places_count": 0, "message": f"Database check failed: {exc}"}
