"""Authentication, role-based access control, CSRF protection, and rate limiting."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Callable, Deque, Dict

from flask import current_app, g, jsonify, request, session

from backend.db import DatabaseUnavailableError, query_one
from backend.utils.security import verify_csrf_token


class RateLimiter:
    """Lightweight thread-safe sliding-window rate limiter."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(q[0] + window_seconds - now))
                return False, retry_after
            q.append(now)
            return True, 0


rate_limiter = RateLimiter()


def load_current_user() -> None:
    """Load the authenticated user from session into flask.g if present."""
    g.current_user = None
    user_id = session.get("user_id")
    if not user_id:
        return
    try:
        user = query_one(
            """
            SELECT u.id, u.full_name, u.email, u.is_email_verified, u.is_active,
                   r.name AS role
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.id = %s
            """,
            (user_id,),
        )
        if user and user.get("is_active"):
            g.current_user = user
        else:
            session.pop("user_id", None)
    except DatabaseUnavailableError:
        g.current_user = None


def rate_limit(bucket: str = "general") -> Callable:
    """Apply rate limiting per client IP and bucket."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            window = int(current_app.config.get("RATE_LIMIT_WINDOW_SECONDS", 60))
            if bucket == "auth":
                limit = int(current_app.config.get("AUTH_RATE_LIMIT_MAX_REQUESTS", 15))
            else:
                limit = int(current_app.config.get("RATE_LIMIT_MAX_REQUESTS", 120))
            ip = request.remote_addr or "unknown"
            allowed, retry_after = rate_limiter.allow(f"{bucket}:{ip}", limit, window)
            if not allowed:
                resp = jsonify({"error": "Too many requests. Please try again shortly."})
                resp.status_code = 429
                resp.headers["Retry-After"] = str(retry_after)
                return resp
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def csrf_required(fn: Callable) -> Callable:
    """Verify CSRF token for state-changing requests."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            token = request.headers.get("X-CSRF-Token") or request.form.get("_csrf_token")
            if not verify_csrf_token(token):
                return jsonify({"error": "Invalid or missing CSRF token. Refresh the page and try again."}), 403
        return fn(*args, **kwargs)

    return wrapper


def login_required(fn: Callable) -> Callable:
    """Require an authenticated active user session."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not getattr(g, "current_user", None):
            return jsonify({"error": "Authentication required. Please sign in."}), 401
        return fn(*args, **kwargs)

    return wrapper


def role_required(*allowed_roles: str) -> Callable:
    """Enforce backend role-based access control."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if not user:
                return jsonify({"error": "Authentication required. Please sign in."}), 401
            if user.get("role") not in allowed_roles:
                return jsonify({"error": "You do not have permission to perform this action."}), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator
