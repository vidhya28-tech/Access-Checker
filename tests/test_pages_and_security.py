"""Tests for all 17 frontend HTML routes, health/contact endpoints, forgot-password honesty, and rate limiting."""

from __future__ import annotations

from backend.middleware.auth_middleware import rate_limiter
from backend.models.user_model import create_user
from tests.conftest import get_csrf_token


def test_all_17_frontend_pages_served(client):
    pages = [
        "/",
        "/pages/explore.html",
        "/pages/place-details.html",
        "/pages/accessibility-guide.html",
        "/pages/community.html",
        "/pages/submit-place.html",
        "/pages/submit-report.html",
        "/pages/sign-in.html",
        "/pages/create-account.html",
        "/pages/forgot-password.html",
        "/pages/user-dashboard.html",
        "/pages/institution-dashboard.html",
        "/pages/admin-dashboard.html",
        "/pages/about.html",
        "/pages/contact.html",
        "/pages/privacy.html",
        "/pages/terms.html",
    ]
    for path in pages:
        res = client.get(path)
        assert res.status_code == 200, f"Failed serving {path}"


def test_health_contact_and_forgot_password_honesty(app_ctx, client):
    health = client.get("/api/health").get_json()
    assert health["status"] == "ok"
    assert health["mail_configured"] is False

    csrf = get_csrf_token(client)
    contact = client.post(
        "/api/contact",
        json={
            "name": "Ravi Kumar",
            "email": "ravi@example.org",
            "category": "general",
            "subject": "Ramp inquiry",
            "message": "How do I verify an accessible toilet photo?",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert contact.status_code == 201
    assert contact.get_json()["ticket_id"] >= 1

    # Forgot password must not pretend an email was sent when MAIL_SERVER is unset
    create_user("Ravi", "ravi@example.org", "Password123", role_name="contributor")
    fp = client.post(
        "/api/auth/forgot-password",
        json={"email": "ravi@example.org"},
        headers={"X-CSRF-Token": csrf},
    )
    assert fp.status_code == 200
    assert fp.get_json()["email_sent"] is False
    assert "not configured" in fp.get_json()["message"].lower()


def test_rate_limiter_enforces_limit():
    rate_limiter._hits.clear()
    for _ in range(3):
        allowed, _ = rate_limiter.allow("test_bucket:127.0.0.1", limit=3, window_seconds=60)
        assert allowed is True
    allowed, retry = rate_limiter.allow("test_bucket:127.0.0.1", limit=3, window_seconds=60)
    assert allowed is False
    assert retry >= 1
