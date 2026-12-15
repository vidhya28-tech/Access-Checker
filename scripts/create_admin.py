"""Safely create an administrator user without storing credentials in source code."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import query_one
from backend.models.user_model import create_user, get_user_by_email
from backend.utils.security import validate_email, validate_password_strength


def has_existing_admin() -> bool:
    row = query_one(
        """
        SELECT COUNT(*) AS cnt
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE r.name = 'admin'
        """
    )
    return bool(row and int(row["cnt"]) > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an Access-Checker admin account.")
    parser.add_argument("--email", help="Admin email address")
    parser.add_argument("--name", help="Admin full name")
    parser.add_argument("--from-env", action="store_true", help="Read INITIAL_ADMIN_NAME, INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD from .env")
    parser.add_argument("--allow-additional", action="store_true", help="Allow creating another admin if one already exists")
    args = parser.parse_args()

    if args.from_env:
        name = (os.getenv("INITIAL_ADMIN_NAME") or "").strip()
        email = (os.getenv("INITIAL_ADMIN_EMAIL") or "").strip()
        pw = os.getenv("INITIAL_ADMIN_PASSWORD") or ""
        if not name or not email or not pw:
            print("Error: INITIAL_ADMIN_NAME, INITIAL_ADMIN_EMAIL, and INITIAL_ADMIN_PASSWORD must be configured in .env.")
            return 1
    else:
        if not args.email or not args.name:
            print("Error: --email and --name are required unless using --from-env.")
            return 1
        name = args.name.strip()
        email = args.email.strip()
        pw = getpass.getpass("Enter admin password (min 8 chars, letter + number): ")

    if not validate_email(email):
        print("Error: Invalid email address.")
        return 1

    ok, err = validate_password_strength(pw)
    if not ok:
        print(f"Error: {err}")
        return 1

    app = create_app()
    with app.app_context():
        if has_existing_admin() and not args.allow_additional:
            print("Error: An administrator account already exists. Pass --allow-additional to create another explicitly.")
            return 1
        if get_user_by_email(email):
            print("Error: An account with this email already exists.")
            return 1
        user = create_user(name, email, pw, role_name="admin")
        print(f"Admin user created (id={user['id']}, email={user['email']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
