"""Flask application factory for Access-Checker."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from flask import Flask, jsonify, request

from backend.db import DatabaseError, DatabaseUnavailableError
from backend.middleware.auth_middleware import load_current_user
from backend.routes.admin_routes import admin_bp
from backend.routes.assistant_routes import assistant_bp
from backend.routes.auth_routes import auth_bp
from backend.routes.community_routes import community_bp
from backend.routes.frontend_routes import frontend_bp
from backend.routes.institution_routes import institution_bp
from backend.routes.place_routes import places_bp
from config import get_config


def create_app(config_name: Optional[str] = None, config_overrides: Optional[Dict[str, Any]] = None) -> Flask:
    """Create and configure the Access-Checker Flask application."""
    cfg_cls = get_config(config_name)
    app = Flask(
        __name__,
        static_folder=None,
        template_folder=None,
    )
    app.config.from_object(cfg_cls)
    if config_overrides:
        app.config.update(config_overrides)

    app.permanent_session_lifetime = timedelta(
        seconds=int(app.config.get("PERMANENT_SESSION_LIFETIME_SECONDS", 86400))
    )
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    app.before_request(load_current_user)

    @app.after_request
    def apply_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    # Register API and Frontend blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(places_bp)
    app.register_blueprint(community_bp)
    app.register_blueprint(institution_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(assistant_bp)
    app.register_blueprint(frontend_bp)

    # Safe JSON error handlers
    @app.errorhandler(DatabaseUnavailableError)
    def handle_db_unavailable(err):
        return jsonify({"error": str(err)}), 503

    @app.errorhandler(DatabaseError)
    def handle_db_error(err):
        app.logger.error("Database error: %s", err)
        return jsonify({"error": "A database error occurred while processing the request."}), 500

    @app.errorhandler(413)
    def handle_too_large(_err):
        return jsonify({"error": f"Uploaded file exceeds maximum size of {app.config.get('MAX_UPLOAD_SIZE_MB', 5)} MB."}), 413

    @app.errorhandler(404)
    def handle_not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "API endpoint not found."}), 404
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(500)
    def handle_server_error(err):
        app.logger.error("Unhandled error: %s", err)
        return jsonify({"error": "An unexpected internal error occurred."}), 500

    return app
