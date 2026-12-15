"""Tests for authentication, password hashing, CSRF, duplicate prevention, and backend RBAC."""

from __future__ import annotations

from backend.models.user_model import create_user
from tests.conftest import get_csrf_token


def test_register_login_logout_and_duplicate_prevention(client):
    csrf = get_csrf_token(client)

    # Register contributor
    r1 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Asha Rao",
            "email": "asha@example.org",
            "password": "Password123",
            "role": "contributor",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r1.status_code == 201
    data1 = r1.get_json()
    assert data1["user"]["role"] == "contributor"
    # Email is unconfigured in test mode; must honestly report email_sent=False
    assert data1["email_sent"] is False

    # Duplicate account prevention
    r_dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Asha Duplicate",
            "email": "asha@example.org",
            "password": "Password123",
            "role": "contributor",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_dup.status_code == 409

    # Self-registering as admin must be blocked
    r_admin = client.post(
        "/api/auth/register",
        json={
            "full_name": "Sneaky Admin",
            "email": "sneaky@example.org",
            "password": "Password123",
            "role": "admin",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_admin.status_code == 400

    # Login fails with wrong password
    r_bad = client.post(
        "/api/auth/login",
        json={"email": "asha@example.org", "password": "WrongPassword1"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad.status_code == 401

    # Login succeeds
    r_ok = client.post(
        "/api/auth/login",
        json={"email": "asha@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_ok.status_code == 200
    new_csrf = r_ok.get_json()["csrf_token"]

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "asha@example.org"

    # CSRF check: missing token must be rejected
    r_no_csrf = client.post("/api/auth/logout")
    assert r_no_csrf.status_code == 403

    # Logout succeeds with valid CSRF
    r_out = client.post("/api/auth/logout", headers={"X-CSRF-Token": new_csrf})
    assert r_out.status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False


def test_backend_rbac_enforced(app_ctx, client):
    create_user("Contributor User", "contrib@example.org", "Password123", role_name="contributor")
    create_user("Admin User", "admin@example.org", "Password123", role_name="admin")

    # Unauthenticated access to admin stats & community submit must fail
    assert client.get("/api/admin/stats").status_code == 401
    csrf = get_csrf_token(client)
    assert (
        client.post(
            "/api/community/reports",
            json={"report_type": "incorrect_info", "place_id": 1, "notes": "Test note"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 401
    )

    # Contributor cannot access admin or institution endpoints
    login_res = client.post(
        "/api/auth/login",
        json={"email": "contrib@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login_res.status_code == 200
    assert client.get("/api/admin/stats").status_code == 403
    assert client.get("/api/institution/profile").status_code == 403

    # Admin can access admin stats
    csrf2 = login_res.get_json()["csrf_token"]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf2})
    csrf3 = get_csrf_token(client)
    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.org", "password": "Password123"},
        headers={"X-CSRF-Token": csrf3},
    )
    assert admin_login.status_code == 200
    stats_res = client.get("/api/admin/stats")
    assert stats_res.status_code == 200
    assert stats_res.get_json()["stats"]["total_users"] == 2
