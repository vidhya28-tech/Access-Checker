
"""MySQL 8 database access layer using PyMySQL connection pooling."""

from __future__ import annotations

from contextlib import contextmanager
from threading import Lock
from typing import Any, Dict, Iterable, List, Optional
import time
import pymysql
from flask import current_app
from pymysql.cursors import DictCursor
from dbutils.pooled_db import PooledDB


class DatabaseError(Exception):
    """Base exception for database errors."""


class DatabaseUnavailableError(DatabaseError):
    """Raised when MySQL is unreachable or credentials are not configured."""


_pools: Dict[tuple, PooledDB] = {}
_pool_lock = Lock()


def _get_pool(cfg: Dict[str, Any]) -> PooledDB:
    """Return a reusable, thread-safe pool for the configured database."""

    host = cfg.get("DB_HOST", "127.0.0.1")
    port = int(cfg.get("DB_PORT", 3306))
    user = cfg.get("DB_USER", "root")
    password = cfg.get("DB_PASSWORD", "")
    database = cfg.get("DB_NAME", "access_checker")

    ssl_options = {
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    }

    # Credentials are used internally as a pool key and never logged.
    pool_key = (host, port, user, password, database)

    with _pool_lock:
        pool = _pools.get(pool_key)

        if pool is None:
            try:
                pool = PooledDB(
                    creator=pymysql,
                    maxconnections=5,
                    mincached=1,
                    maxcached=3,
                    maxshared=0,
                    blocking=True,
                    ping=1,
                    host=host,
                    port=port,
                    user=user,
                    password=password,
                    database=database,
                    charset="utf8mb4",
                    cursorclass=DictCursor,
                    autocommit=False,
                    connect_timeout=5,
                    ssl=ssl_options,
                )
                _pools[pool_key] = pool

            except pymysql.MySQLError as exc:
                raise DatabaseUnavailableError(
                    "Database is not configured or unreachable. "
                    "Check DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, and DB_NAME."
                ) from exc

        return pool


def get_connection(cfg: Optional[Dict[str, Any]] = None):
    """Get a pooled MySQL connection and log slow connection acquisition."""

    if cfg is None:
        cfg = current_app.config

    custom_connector = cfg.get("DB_CONNECTOR")
    if callable(custom_connector):
        return custom_connector(cfg)

    started = time.perf_counter()

    try:
        conn = _get_pool(cfg).connection()
        elapsed = time.perf_counter() - started

        if elapsed >= 0.5:
            current_app.logger.warning(
                "DB_POOL_WAIT_SLOW seconds=%.3f", elapsed
            )

        return conn

    except DatabaseUnavailableError:
        raise
    except pymysql.MySQLError as exc:
        raise DatabaseUnavailableError(
            "Database is not configured or unreachable. "
            "Check DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, and DB_NAME."
        ) from exc


@contextmanager
def db_transaction(cfg: Optional[Dict[str, Any]] = None):
    """Execute writes inside an atomic transaction."""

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


def query_all(
    sql: str,
    params: Optional[Iterable[Any]] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Execute a SELECT query and return all rows as dictionaries."""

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


def query_one(
    sql: str,
    params: Optional[Iterable[Any]] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Execute a SELECT query and return one row."""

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


def execute_write(
    sql: str,
    params: Optional[Iterable[Any]] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> int:
    """Execute an INSERT, UPDATE, or DELETE transaction."""

    with db_transaction(cfg) as cur:
        cur.execute(sql, tuple(params or ()))
        return cur.lastrowid or cur.rowcount


def check_db_health(
    cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Check MySQL connectivity and the places table."""

    try:
        row = query_one("SELECT 1 AS ok", cfg=cfg)
        places_row = query_one(
            "SELECT COUNT(*) AS cnt FROM places",
            cfg=cfg,
        )

        return {
            "connected": bool(row and row.get("ok") == 1),
            "places_count": int(places_row["cnt"]) if places_row else 0,
            "message": "MySQL 8 connected and schema verified.",
        }

    except DatabaseUnavailableError as exc:
        return {
            "connected": False,
            "places_count": 0,
            "message": str(exc),
        }

    except Exception as exc:
        return {
            "connected": False,
            "places_count": 0,
            "message": f"Database check failed: {exc}",
        }
