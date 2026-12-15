"""Static frontend page and safe upload file serving routes."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, send_from_directory

frontend_bp = Blueprint("frontend", __name__)


@frontend_bp.get("/")
def serve_index():
    return send_from_directory(current_app.config["FRONTEND_DIR"], "index.html")


@frontend_bp.get("/pages/<path:filename>")
def serve_page(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"] / "pages", filename)


@frontend_bp.get("/css/<path:filename>")
def serve_css(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"] / "css", filename)


@frontend_bp.get("/js/<path:filename>")
def serve_js(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"] / "js", filename)


@frontend_bp.get("/images/<path:filename>")
def serve_images(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"] / "images", filename)


@frontend_bp.get("/assets/<path:filename>")
def serve_assets(filename: str):
    return send_from_directory(current_app.config["FRONTEND_DIR"] / "assets", filename)


@frontend_bp.get("/uploads/<path:filename>")
def serve_upload(filename: str):
    # Prevent directory traversal; send_from_directory already guards, plus check single segment
    if "/" in filename or "\\" in filename or ".." in filename:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
