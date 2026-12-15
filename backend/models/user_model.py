
"""User, role, and institution profile models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from backend.db import db_transaction, execute_write, query_all, query_one
from backend.utils.security import generate_secure_token, hash_password


def get_role_by_name(role_name: str) -> Optional[Dict[str, Any]]:
    return query_one(
        "SELECT id, name, description FROM roles WHERE name = %s",
        (role_name,),
    )


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    return query_one(
        """
        SELECT u.id, u.role_id, r.name AS role, u.full_name, u.email,
               u.password_hash, u.is_email_verified,
               u.email_verification_token, u.reset_token,
               u.reset_token_expires_at, u.is_active, u.created_at
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE LOWER(u.email) = LOWER(%s)
        """,
        (email.strip(),),
    )


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    return query_one(
        """
        SELECT u.id, u.role_id, r.name AS role, u.full_name, u.email,
               u.is_email_verified, u.is_active, u.created_at
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.id = %s
        """,
        (user_id,),
    )


def create_user(
    full_name: str,
    email: str,
    password: str,
    role_name: str = "contributor",
    institution_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a normal user or institution account.

    Public registration must never create administrator accounts.
    """

    allowed_roles = {"contributor", "institution", "public_visitor"}

    if role_name not in allowed_roles:
        raise ValueError("Invalid or unauthorized registration role.")

    full_name = full_name.strip()
    email = email.strip().lower()

    if not full_name or not email or not password:
        raise ValueError("Name, email and password are required.")

    if len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")

    if get_user_by_email(email):
        raise ValueError("An account with this email already exists.")

    role = get_role_by_name(role_name)

    if not role:
        raise ValueError(f"Role '{role_name}' is not seeded in the database.")

    verification_token = generate_secure_token(24)
    pw_hash = hash_password(password)

    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO users (
                role_id, full_name, email, password_hash,
                is_email_verified, email_verification_token, is_active
            )
            VALUES (%s, %s, %s, %s, 0, %s, 1)
            """,
            (
                role["id"],
                full_name,
                email,
                pw_hash,
                verification_token,
            ),
        )

        user_id = cur.lastrowid

        if role_name == "institution" and institution_data:
            cur.execute(
                """
                INSERT INTO institutions (
                    user_id, organization_name, institution_type,
                    registration_number, official_email, phone, website,
                    address, city, district, state, verification_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                """,
                (
                    user_id,
                    institution_data.get("organization_name", full_name).strip(),
                    institution_data.get("institution_type", "Public Institution").strip(),
                    institution_data.get("registration_number"),
                    (institution_data.get("official_email") or email).strip().lower(),
                    institution_data.get("phone"),
                    institution_data.get("website"),
                    institution_data.get("address"),
                    institution_data.get("city"),
                    institution_data.get("district"),
                    institution_data.get("state"),
                ),
            )

    return {
        "id": user_id,
        "full_name": full_name,
        "email": email,
        "role": role_name,
        "email_verification_token": verification_token,
    }


def verify_user_email(token: str) -> bool:
    if not token:
        return False

    updated = execute_write(
        """
        UPDATE users
        SET is_email_verified = 1,
            email_verification_token = NULL
        WHERE email_verification_token = %s
          AND is_email_verified = 0
          AND is_active = 1
        """,
        (token,),
    )

    return updated == 1


def get_or_refresh_email_verification_token(
    email: str,
) -> Optional[Dict[str, Any]]:

    user = get_user_by_email(email)

    if not user or not user.get("is_active") or user.get("is_email_verified"):
        return None

    token = generate_secure_token(24)

    updated = execute_write(
        """
        UPDATE users
        SET email_verification_token = %s
        WHERE id = %s
          AND is_email_verified = 0
          AND is_active = 1
        """,
        (token, user["id"]),
    )

    if updated != 1:
        return None

    return {
        "full_name": user["full_name"],
        "email": user["email"],
        "email_verification_token": token,
    }


def create_password_reset_token(email: str) -> Optional[str]:
    user = get_user_by_email(email)

    if not user or not user.get("is_active"):
        return None

    token = generate_secure_token(24)

    expires_at = (
        datetime.now(timezone.utc) + timedelta(minutes=30)
    ).strftime("%Y-%m-%d %H:%M:%S")

    updated = execute_write(
        """
        UPDATE users
        SET reset_token = %s,
            reset_token_expires_at = %s
        WHERE id = %s AND is_active = 1
        """,
        (token, expires_at, user["id"]),
    )

    return token if updated == 1 else None


def reset_password_with_token(token: str, new_password: str) -> bool:
    if not token or len(new_password) < 8:
        return False

    user = query_one(
        """
        SELECT id, reset_token_expires_at
        FROM users
        WHERE reset_token = %s AND is_active = 1
        """,
        (token,),
    )

    if not user or not user.get("reset_token_expires_at"):
        return False

    exp = user["reset_token_expires_at"]

    if isinstance(exp, str):
        exp = datetime.strptime(
            exp, "%Y-%m-%d %H:%M:%S"
        ).replace(tzinfo=timezone.utc)
    elif exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > exp:
        return False

    pw_hash = hash_password(new_password)

    updated = execute_write(
        """
        UPDATE users
        SET password_hash = %s,
            reset_token = NULL,
            reset_token_expires_at = NULL
        WHERE id = %s
          AND reset_token = %s
          AND is_active = 1
        """,
        (pw_hash, user["id"], token),
    )

    return updated == 1


def get_institution_by_user(user_id: int) -> Optional[Dict[str, Any]]:
    return query_one(
        "SELECT * FROM institutions WHERE user_id = %s",
        (user_id,),
    )


def list_users_admin(
    page: int = 1,
    page_size: int = 25,
) -> Dict[str, Any]:

    offset = max(0, (page - 1) * page_size)

    total_row = query_one("SELECT COUNT(*) AS cnt FROM users")
    total = int(total_row["cnt"]) if total_row else 0

    rows = query_all(
        """
        SELECT u.id, u.full_name, u.email, r.name AS role,
               u.is_email_verified, u.is_active, u.created_at
        FROM users u
        JOIN roles r ON r.id = u.role_id
        ORDER BY u.created_at DESC
        LIMIT %s OFFSET %s
        """,
        (page_size, offset),
    )

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }
