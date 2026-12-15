"""Safely initialize MySQL 8 schema and reference seed data from .env without dropping databases."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import pymysql
from config import get_config


def split_sql_statements(sql_text: str) -> List[str]:
    """Split SQL text into statements while respecting quotes, escapes, and comments.

    Handles:
    - Single-quoted strings ('...') with '' and \\' escapes (and \\\\)
    - Double-quoted strings/identifiers ("...") with "" and \\" escapes
    - Backtick-quoted identifiers (`...`) with `` escapes
    - Single-line comments (-- ... and # ...) outside quotes
    - Block comments (/* ... */) outside quotes
    - Semicolons inside quoted literals without splitting
    """
    statements: List[str] = []
    buf: List[str] = []
    n = len(sql_text)
    i = 0

    in_single = False
    in_double = False
    in_backtick = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch in ("\n", "\r"):
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_single:
            buf.append(ch)
            if ch == "\\":
                if nxt:
                    buf.append(nxt)
                    i += 2
                    continue
            elif ch == "'":
                if nxt == "'":
                    buf.append(nxt)
                    i += 2
                    continue
                in_single = False
            i += 1
            continue

        if in_double:
            buf.append(ch)
            if ch == "\\":
                if nxt:
                    buf.append(nxt)
                    i += 2
                    continue
            elif ch == '"':
                if nxt == '"':
                    buf.append(nxt)
                    i += 2
                    continue
                in_double = False
            i += 1
            continue

        if in_backtick:
            buf.append(ch)
            if ch == "`":
                if nxt == "`":
                    buf.append(nxt)
                    i += 2
                    continue
                in_backtick = False
            i += 1
            continue

        # Outside all quotes and comments
        if ch == "-" and nxt == "-" and (i + 2 >= n or sql_text[i + 2] in (" ", "\t", "\r", "\n")):
            in_line_comment = True
            i += 2
            continue

        if ch == "#":
            in_line_comment = True
            i += 1
            continue

        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue

        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue

        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue

        if ch == "`":
            in_backtick = True
            buf.append(ch)
            i += 1
            continue

        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf.clear()
            i += 1
            continue

        buf.append(ch)
        i += 1

    trailing = "".join(buf).strip()
    if trailing:
        statements.append(trailing)

    return statements


def execute_sql_file(conn, sql_path: Path) -> int:
    """Safely parse and execute all SQL statements in a UTF-8 SQL file."""
    raw = sql_path.read_text(encoding="utf-8")
    statements = split_sql_statements(raw)
    destructive_re = re.compile(r"^\s*(DROP|TRUNCATE)\b", re.IGNORECASE)

    with conn.cursor() as cur:
        for idx, stmt in enumerate(statements, start=1):
            if destructive_re.match(stmt):
                conn.rollback()
                raise RuntimeError(
                    f"Refusing destructive SQL statement in {sql_path.name} at statement #{idx}: {stmt[:80]}"
                )
            try:
                cur.execute(stmt)
            except Exception as exc:
                conn.rollback()
                preview = " ".join(stmt.split())[:200]
                raise RuntimeError(
                    f"Failed executing {sql_path.name} at statement #{idx}/{len(statements)}: {exc}\n"
                    f"Statement preview: {preview}"
                ) from exc
    conn.commit()
    return len(statements)


def main() -> int:
    cfg = get_config()
    print(f"Connecting to MySQL at {cfg.DB_HOST}:{cfg.DB_PORT} as {cfg.DB_USER} (db={cfg.DB_NAME})...")
    conn = pymysql.connect(
        host=cfg.DB_HOST,
        port=cfg.DB_PORT,
        user=cfg.DB_USER,
        password=cfg.DB_PASSWORD,
        charset="utf8mb4",
        use_unicode=True,
        autocommit=False,
    )
    try:
        schema_path = ROOT_DIR / "database" / "schema.sql"
        seed_path = ROOT_DIR / "database" / "seed.sql"
        schema_count = execute_sql_file(conn, schema_path)
        print(f"Executed {schema_count} statement(s) from {schema_path.name}.")
        seed_count = execute_sql_file(conn, seed_path)
        print(f"Executed {seed_count} statement(s) from {seed_path.name}.")
        print("Schema and reference seed data applied successfully.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
