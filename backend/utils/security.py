
"""Security utilities: password hashing, CSRF tokens, validation, and email helper."""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import urllib.error
import urllib.request
from typing import Tuple

from flask import current_app, session
from werkzeug.security import check_password_hash, generate_password_hash

EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Werkzeug's salted strong hash."""
    return generate_password_hash(password)


def verify_password(password_hash: str, candidate: str) -> bool:
    """Verify a candidate password against a stored password hash."""
    if not password_hash or not candidate:
        return False
    return check_password_hash(password_hash, candidate)


def validate_password_strength(password: str) -> Tuple[bool, str]:
    """Ensure passwords meet minimum length and complexity standards."""
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password) > 128:
        return False, "Password must not exceed 128 characters."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return False, "Password must include at least one letter and one number."
    return True, ""


def validate_email(email: str) -> bool:
    """Check basic email syntax."""
    if not email or len(email) > 190:
        return False
    return bool(EMAIL_REGEX.match(email.strip()))


def generate_secure_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe token."""
    return secrets.token_urlsafe(nbytes)


def get_or_create_csrf_token() -> str:
    """Return the active session CSRF token or create a new one."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verify_csrf_token(candidate: str | None) -> bool:
    """Verify a submitted CSRF token against the session token."""
    expected = session.get("_csrf_token")
    if not expected or not candidate:
        return False
    return hmac.compare_digest(str(expected), str(candidate))


def sanitize_text(value: str | None, max_length: int = 500) -> str:
    """Trim whitespace and control characters while preserving readable text."""
    if value is None:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(value)).strip()
    return cleaned[:max_length]


def send_email_if_configured(
    recipient: str,
    subject: str,
    body: str,
) -> Tuple[bool, str]:
    """Send transactional email through the Brevo HTTPS API."""

    cfg = current_app.config

    api_key = str(
        cfg.get("BREVO_API_KEY") or os.environ.get("BREVO_API_KEY") or ""
    ).strip()

    sender = str(
        cfg.get("BREVO_SENDER_EMAIL")
        or os.environ.get("BREVO_SENDER_EMAIL")
        or cfg.get("MAIL_DEFAULT_SENDER")
        or os.environ.get("MAIL_DEFAULT_SENDER")
        or ""
    ).strip()

    sender_name = str(
        cfg.get("BREVO_SENDER_NAME")
        or os.environ.get("BREVO_SENDER_NAME")
        or "Access-Checker"
    ).strip()

    if not api_key or not sender:
        current_app.logger.warning(
            "Email not sent because Brevo API configuration is incomplete."
        )
        return False, "Email service is temporarily unavailable. Please try again later."

    if not validate_email(recipient) or not validate_email(sender):
        current_app.logger.warning(
            "Email not sent because recipient or sender address is invalid."
        )
        return False, "Email service is temporarily unavailable. Please try again later."

    payload = {
        "sender": {
            "name": sender_name,
            "email": sender,
        },
        "to": [
            {
                "email": recipient.strip(),
            }
        ],
        "subject": subject,
        "textContent": body,
    }

    request = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if 200 <= response.status < 300:
                current_app.logger.info(
                    "Transactional email accepted by Brevo."
                )
                return True, "Email sent successfully."

            current_app.logger.error(
                "Brevo returned an unexpected HTTP status: %s",
                response.status,
            )
            return False, "We couldn't send the email right now. Please try again later."

    except urllib.error.HTTPError as exc:
        current_app.logger.error(
            "Brevo email API returned HTTP %s.",
            exc.code,
        )
        return False, "We couldn't send the email right now. Please try again later."

    except (urllib.error.URLError, TimeoutError, OSError):
        current_app.logger.exception("Brevo email delivery connection failed.")
        return False, "We couldn't send the email right now. Please try again later."

    except Exception:
        current_app.logger.exception("Unexpected Brevo email delivery error.")
        return False, "We couldn't send the email right now. Please try again later."
