
"""Security utilities: password hashing, CSRF tokens, validation, and email helper."""

from __future__ import annotations

import hmac
import re
import secrets
import smtplib
from email.message import EmailMessage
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
    """Send email through configured SMTP settings without exposing server errors."""

    cfg = current_app.config

    server = str(cfg.get("MAIL_SERVER") or "").strip()
    username = str(cfg.get("MAIL_USERNAME") or "").strip()
    password = str(cfg.get("MAIL_PASSWORD") or "").strip()
    sender = str(cfg.get("MAIL_DEFAULT_SENDER") or "").strip()
    port = int(cfg.get("MAIL_PORT") or 587)
    use_tls = bool(cfg.get("MAIL_USE_TLS", True))

    if not all((server, username, password, sender)):
        current_app.logger.warning(
            "Email not sent because SMTP configuration is incomplete."
        )
        return False, "Email service is temporarily unavailable. Please try again later."

    if not validate_email(recipient) or not validate_email(sender):
        current_app.logger.warning(
            "Email not sent because recipient or sender address is invalid."
        )
        return False, "Email service is temporarily unavailable. Please try again later."

    if sender.lower() != username.lower():
        current_app.logger.warning(
            "MAIL_DEFAULT_SENDER does not match MAIL_USERNAME."
        )
        return False, "Email service is temporarily unavailable. Please try again later."

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)

    try:
        with smtplib.SMTP(server, port, timeout=20) as smtp:
            if use_tls:
                smtp.starttls()

            smtp.login(username, password)
            smtp.send_message(msg)

        current_app.logger.info("Email successfully sent to configured recipient.")
        return True, "Email sent successfully."

    except (smtplib.SMTPException, OSError, TimeoutError):
        current_app.logger.exception("SMTP email delivery failed.")
        return False, "We couldn't send the email right now. Please try again later."

    except Exception:
        current_app.logger.exception("Unexpected email delivery error.")
        return False, "We couldn't send the email right now. Please try again later."
