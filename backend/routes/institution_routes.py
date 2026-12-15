"""Institution dashboard endpoints for profile, places, facility updates, and verification requests."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from flask import Blueprint, current_app, g, jsonify, request

from backend.db import execute_write, query_all, query_one
from backend.middleware.auth_middleware import csrf_required, rate_limit, role_required
from backend.models.audit_model import log_audit_event
from backend.models.submission_model import create_institution_submission, list_institution_submissions
from backend.models.user_model import get_institution_by_user
from backend.utils.constants import ACCESSIBILITY_STATUSES
from backend.utils.geo import normalize_state_name, validate_india_coordinates
from backend.utils.security import sanitize_text
from backend.utils.uploads import validate_and_save_image

institution_bp = Blueprint("institution", __name__, url_prefix="/api/institution")


def _extract_payload() -> Dict[str, Any]:
    if request.content_type and "multipart/form-data" in request.content_type:
        raw = request.form.get("payload")
        if raw:
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {}
        return dict(request.form)
    return request.get_json(silent=True) or {}


def _save_evidence() -> tuple[bool, List[Dict[str, Any]] | str]:
    files = request.files.getlist("evidence")
    if not files:
        return True, []
    if len(files) > 5:
        return False, "Maximum 5 evidence files per submission."

    saved: List[Dict[str, Any]] = []
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    allowed_ext = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    max_bytes = int(current_app.config["MAX_UPLOAD_SIZE_MB"]) * 1024 * 1024

    for f in files:
        if not f or not f.filename:
            continue
        ok, res = validate_and_save_image(f, upload_dir, allowed_ext, max_bytes)
        if not ok:
            return False, str(res)
        assert isinstance(res, dict)
        res["caption"] = sanitize_text(request.form.get("caption"), 300) or None
        saved.append(res)
    return True, saved


@institution_bp.get("/profile")
@role_required("institution", "admin")
def get_profile():
    inst = get_institution_by_user(g.current_user["id"])
    return jsonify({"institution": inst})


@institution_bp.put("/profile")
@rate_limit("general")
@role_required("institution")
@csrf_required
def update_profile():
    data = request.get_json(silent=True) or {}
    org_name = sanitize_text(data.get("organization_name"), 200)
    inst_type = sanitize_text(data.get("institution_type"), 100)
    official_email = sanitize_text(data.get("official_email"), 190).lower()
    if len(org_name) < 2 or len(inst_type) < 2:
        return jsonify({"error": "Organization name and type are required."}), 400

    state = normalize_state_name(data.get("state")) if data.get("state") else None
    existing = get_institution_by_user(g.current_user["id"])
    if existing:
        execute_write(
            """
            UPDATE institutions
            SET organization_name = %s, institution_type = %s, registration_number = %s,
                official_email = %s, phone = %s, website = %s, address = %s,
                city = %s, district = %s, state = %s
            WHERE user_id = %s
            """,
            (
                org_name,
                inst_type,
                sanitize_text(data.get("registration_number"), 100) or None,
                official_email or g.current_user["email"],
                sanitize_text(data.get("phone"), 40) or None,
                sanitize_text(data.get("website"), 300) or None,
                sanitize_text(data.get("address"), 500) or None,
                sanitize_text(data.get("city"), 120) or None,
                sanitize_text(data.get("district"), 120) or None,
                state,
                g.current_user["id"],
            ),
        )
    else:
        execute_write(
            """
            INSERT INTO institutions (
                user_id, organization_name, institution_type, registration_number,
                official_email, phone, website, address, city, district, state, verification_status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            """,
            (
                g.current_user["id"],
                org_name,
                inst_type,
                sanitize_text(data.get("registration_number"), 100) or None,
                official_email or g.current_user["email"],
                sanitize_text(data.get("phone"), 40) or None,
                sanitize_text(data.get("website"), 300) or None,
                sanitize_text(data.get("address"), 500) or None,
                sanitize_text(data.get("city"), 120) or None,
                sanitize_text(data.get("district"), 120) or None,
                state,
            ),
        )

    log_audit_event(
        action="institution_profile_updated",
        entity_type="institution",
        entity_id=g.current_user["id"],
        actor_user_id=g.current_user["id"],
        actor_role="institution",
        ip_address=request.remote_addr,
    )
    return jsonify({"message": "Institution profile saved.", "institution": get_institution_by_user(g.current_user["id"])})


@institution_bp.get("/places")
@role_required("institution", "admin")
def my_institution_places():
    rows = query_all(
        """
        SELECT p.id, p.name, p.city, p.district, p.state, p.verification_status, p.updated_at,
               c.name AS category_name
        FROM places p
        JOIN categories c ON c.id = p.category_id
        WHERE p.created_by = %s AND p.is_active = 1
        ORDER BY p.updated_at DESC
        """,
        (g.current_user["id"],),
    )
    return jsonify({"items": rows})


@institution_bp.get("/submissions")
@role_required("institution", "admin")
def my_submissions():
    inst = get_institution_by_user(g.current_user["id"])
    if not inst:
        return jsonify({"items": [], "notice": "Complete your institution profile first."})
    items = list_institution_submissions(institution_id=inst["id"])
    return jsonify({"items": items})


@institution_bp.post("/submissions")
@rate_limit("general")
@role_required("institution")
@csrf_required
def create_submission():
    inst = get_institution_by_user(g.current_user["id"])
    if not inst:
        return jsonify({"error": "Please complete your institution profile before submitting."}), 400

    data = _extract_payload()
    sub_type = sanitize_text(data.get("submission_type"), 40)
    notes = sanitize_text(data.get("notes"), 2000)

    if sub_type not in {"new_place", "facility_update", "verification_request"}:
        return jsonify({"error": "Invalid submission_type."}), 400

    place_id = None
    if sub_type == "new_place":
        name = sanitize_text(data.get("name"), 255)
        state = normalize_state_name(data.get("state"))
        category_id = data.get("category_id")
        ok_coords, lat, lon, coord_err = validate_india_coordinates(data.get("latitude"), data.get("longitude"))
        if len(name) < 2 or not state or not category_id or not str(category_id).isdigit() or not ok_coords:
            return jsonify({"error": coord_err or "Valid place name, category_id, Indian state, and coordinates are required."}), 400
        data["latitude"] = lat
        data["longitude"] = lon
        data["state"] = state
    else:
        raw_pid = data.get("place_id")
        if not raw_pid or not str(raw_pid).isdigit():
            return jsonify({"error": "A valid place_id is required."}), 400
        place_id = int(raw_pid)
        if not query_one("SELECT id FROM places WHERE id = %s AND is_active = 1", (place_id,)):
            return jsonify({"error": "Referenced place not found."}), 404

    facilities = data.get("facilities") or []
    if facilities:
        for item in facilities:
            if item.get("status") not in ACCESSIBILITY_STATUSES:
                return jsonify({"error": "Facility status must be AVAILABLE, UNAVAILABLE, or NOT VERIFIED."}), 400

    ok_ev, ev_res = _save_evidence()
    if not ok_ev:
        return jsonify({"error": str(ev_res)}), 400
    assert isinstance(ev_res, list)

    sub_id = create_institution_submission(
        institution_id=inst["id"],
        submitted_by=g.current_user["id"],
        submission_type=sub_type,
        payload=data,
        notes=notes,
        place_id=place_id,
        evidence_items=ev_res,
    )
    return jsonify({
        "message": "Institution submission created and queued for administrator verification.",
        "submission_id": sub_id,
        "status": "pending",
    }), 201
