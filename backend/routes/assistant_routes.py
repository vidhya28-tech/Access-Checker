"""Help assistant, contact/support tickets, and health check routes."""

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from backend.db import check_db_health, execute_write
from backend.middleware.auth_middleware import csrf_required, rate_limit
from backend.services.assistant_service import answer_help_question
from backend.utils.security import sanitize_text, validate_email

assistant_bp = Blueprint("assistant", __name__, url_prefix="/api")


@assistant_bp.get("/health")
def api_health():
    db_status = check_db_health(current_app.config)
    return jsonify({
        "status": "ok" if db_status["connected"] else "degraded",
        "app": current_app.config.get("APP_NAME", "Access-Checker"),
        "database": db_status,
        "mail_configured": current_app.config.is_mail_configured() if hasattr(current_app.config, "is_mail_configured") else False,
    })


@assistant_bp.post("/assistant/ask")
@rate_limit("general")
def api_assistant_ask():
    data = request.get_json(silent=True) or {}
    question = sanitize_text(data.get("question"), 500)
    result = answer_help_question(question)
    return jsonify(result)


@assistant_bp.post("/contact")
@rate_limit("general")
@csrf_required
def api_contact():
    data = request.get_json(silent=True) or {}
    name = sanitize_text(data.get("name"), 120)
    email = sanitize_text(data.get("email"), 190).lower()
    subject = sanitize_text(data.get("subject"), 200)
    category = sanitize_text(data.get("category") or "general", 80)
    message = sanitize_text(data.get("message"), 3000)

    if len(name) < 2 or not validate_email(email) or len(subject) < 3 or len(message) < 10:
        return jsonify({"error": "Please provide your name, valid email, subject, and message (at least 10 characters)."}), 400

    user = getattr(g, "current_user", None)
    ticket_id = execute_write(
        """
        INSERT INTO support_tickets (user_id, name, email, subject, category, message, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'open')
        """,
        (user["id"] if user else None, name, email, subject, category, message),
    )
    return jsonify({"message": "Your message has been recorded.", "ticket_id": ticket_id}), 201
