"""Community contributor endpoints for place suggestions, reports, edits, and evidence uploads."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from flask import Blueprint, current_app, g, jsonify, request

from backend.db import query_all, query_one
from backend.middleware.auth_middleware import csrf_required, rate_limit, role_required
from backend.models.submission_model import (
    REPORT_TYPES,
    SUGGESTION_TYPES,
    create_community_report,
    create_community_suggestion,
    list_public_suggestions,
    list_user_community_reports,
    list_user_suggestions,
    update_user_community_report,
    withdraw_user_community_report,
)
from backend.utils.constants import ACCESSIBILITY_STATUSES
from backend.utils.geo import haversine_km, normalize_state_name, validate_india_coordinates
from backend.utils.security import sanitize_text
from backend.utils.uploads import validate_and_save_image

community_bp = Blueprint("community", __name__, url_prefix="/api/community")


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


def _process_uploaded_evidence() -> tuple[bool, List[Dict[str, Any]] | str]:
    files = request.files.getlist("evidence")
    if not files:
        return True, []
    if len(files) > 3:
        return False, "You can upload up to 3 evidence images per submission."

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


@community_bp.get("/feed")
def public_community_feed():
    rows = query_all(
        """
        SELECT cr.id, cr.report_type, cr.proposed_status, cr.observation_date, cr.notes,
               cr.reviewed_at, cr.place_id, p.name AS place_name, p.city, p.state,
               af.name AS facility_name, u.full_name AS contributor_name
        FROM community_reports cr
        LEFT JOIN places p ON p.id = cr.place_id
        LEFT JOIN accessibility_facilities af ON af.id = cr.facility_id
        JOIN users u ON u.id = cr.submitted_by
        WHERE cr.status = 'approved'
        ORDER BY cr.reviewed_at DESC, cr.created_at DESC
        LIMIT 30
        """
    )
    return jsonify({"items": rows})


@community_bp.get("/reports/mine")
@role_required("contributor", "institution", "admin")
def my_reports():
    reports = list_user_community_reports(g.current_user["id"])
    return jsonify({"items": reports})


@community_bp.post("/reports")
@rate_limit("general")
@role_required("contributor", "institution", "admin")
@csrf_required
def submit_report():
    data = _extract_payload()
    report_type = sanitize_text(data.get("report_type"), 40)
    notes = sanitize_text(data.get("notes"), 2000)

    if report_type not in REPORT_TYPES:
        return jsonify({"error": f"Invalid report_type. Allowed: {', '.join(sorted(REPORT_TYPES))}"}), 400
    if len(notes) < 5:
        return jsonify({"error": "Please provide clear observation or description notes (at least 5 characters)."}), 400

    place_id = None
    proposed_place = None
    facility_id = None
    current_displayed_status = None
    proposed_status = None
    observation_date = sanitize_text(data.get("observation_date"), 20) or None

    if report_type == "new_place":
        name = sanitize_text(data.get("name"), 255)
        state = normalize_state_name(data.get("state"))
        category_id = data.get("category_id")
        ok_coords, lat, lon, coord_err = validate_india_coordinates(data.get("latitude"), data.get("longitude"))
        if len(name) < 2:
            return jsonify({"error": "Place name is required."}), 400
        if not state:
            return jsonify({"error": "Please select a valid Indian state or Union Territory."}), 400
        if not category_id or not str(category_id).isdigit():
            return jsonify({"error": "Valid category_id is required."}), 400
        if not ok_coords or lat is None or lon is None:
            return jsonify({"error": coord_err}), 400

        # Prevent duplicate submissions for same name within 100m
        nearby_existing = query_all(
            """
            SELECT id, name, latitude, longitude FROM places
            WHERE is_active = 1 AND LOWER(name) = LOWER(%s)
              AND latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s
            LIMIT 5
            """,
            (name, lat - 0.002, lat + 0.002, lon - 0.002, lon + 0.002),
        )
        for ex in nearby_existing:
            if haversine_km(lat, lon, float(ex["latitude"]), float(ex["longitude"])) <= 0.12:
                return jsonify({"error": f"A matching place '{ex['name']}' (#{ex['id']}) already exists at these coordinates."}), 409

        pending_dups = query_all(
            "SELECT id, proposed_place_json FROM community_reports WHERE report_type = 'new_place' AND status IN ('pending', 'under_review', 'more_info_needed') LIMIT 200"
        )
        for pd_row in pending_dups:
            raw_j = pd_row.get("proposed_place_json")
            p_obj = json.loads(raw_j) if isinstance(raw_j, str) else (raw_j or {})
            if str(p_obj.get("name", "")).strip().lower() == name.lower() and p_obj.get("latitude") is not None:
                if haversine_km(lat, lon, float(p_obj["latitude"]), float(p_obj["longitude"])) <= 0.12:
                    return jsonify({"error": f"A duplicate pending submission (#{pd_row['id']}) for this place is already under review."}), 409

        proposed_place = {
            "name": name,
            "category_id": int(category_id),
            "subcategory_id": int(data["subcategory_id"]) if str(data.get("subcategory_id", "")).isdigit() else None,
            "address": sanitize_text(data.get("address"), 500) or None,
            "locality": sanitize_text(data.get("locality"), 160) or None,
            "city": sanitize_text(data.get("city"), 120) or None,
            "district": sanitize_text(data.get("district"), 120) or None,
            "state": state,
            "pincode": sanitize_text(data.get("pincode"), 12) or None,
            "latitude": lat,
            "longitude": lon,
            "source": sanitize_text(data.get("source"), 180) or None,
            "facility_info": sanitize_text(data.get("facility_info"), 1000) or None,
        }
    else:
        raw_pid = data.get("place_id")
        if not raw_pid or not str(raw_pid).isdigit():
            return jsonify({"error": "A valid place_id is required."}), 400
        place_id = int(raw_pid)
        exists = query_one("SELECT id FROM places WHERE id = %s AND is_active = 1", (place_id,))
        if not exists:
            return jsonify({"error": "Referenced place does not exist."}), 404

        raw_fid = data.get("facility_id")
        if raw_fid is not None and str(raw_fid).strip() != "":
            if not str(raw_fid).isdigit():
                return jsonify({"error": "Invalid facility_id."}), 400
            facility_id = int(raw_fid)
            fac = query_one("SELECT id FROM accessibility_facilities WHERE id = %s", (facility_id,))
            if not fac:
                return jsonify({"error": "Referenced facility does not exist."}), 404

        raw_curr = sanitize_text(data.get("current_displayed_status"), 20).upper()
        if raw_curr:
            if raw_curr not in ACCESSIBILITY_STATUSES:
                return jsonify({"error": "current_displayed_status must be AVAILABLE, UNAVAILABLE, or NOT VERIFIED."}), 400
            current_displayed_status = raw_curr

        raw_prop = sanitize_text(data.get("proposed_status"), 20).upper()
        if report_type == "accessibility_observation":
            if not facility_id:
                return jsonify({"error": "Valid facility_id is required for accessibility observations."}), 400
            if raw_prop not in ACCESSIBILITY_STATUSES:
                return jsonify({"error": "proposed_status must be AVAILABLE, UNAVAILABLE, or NOT VERIFIED."}), 400
            proposed_status = raw_prop
        elif raw_prop:
            if raw_prop not in ACCESSIBILITY_STATUSES:
                return jsonify({"error": "proposed_status must be AVAILABLE, UNAVAILABLE, or NOT VERIFIED."}), 400
            proposed_status = raw_prop

    ok_ev, ev_res = _process_uploaded_evidence()
    if not ok_ev:
        return jsonify({"error": str(ev_res)}), 400
    assert isinstance(ev_res, list)

    if report_type == "photo_evidence" and not ev_res:
        return jsonify({"error": "Please attach at least one photograph for a photo evidence report."}), 400

    report_id = create_community_report(
        submitted_by=g.current_user["id"],
        report_type=report_type,
        notes=notes,
        place_id=place_id,
        proposed_place=proposed_place,
        facility_id=facility_id,
        current_displayed_status=current_displayed_status,
        proposed_status=proposed_status,
        observation_date=observation_date,
        evidence_items=ev_res,
    )

    return jsonify({
        "message": "Submission received and queued for administrator review. Pending reports do not overwrite verified data.",
        "report_id": report_id,
        "status": "pending",
        "evidence_uploaded": len(ev_res),
    }), 201


@community_bp.patch("/reports/<int:report_id>")
@rate_limit("general")
@role_required("contributor", "institution", "admin")
@csrf_required
def edit_my_report(report_id: int):
    data = request.get_json(silent=True) or {}
    notes = sanitize_text(data.get("notes"), 2000)
    if len(notes) < 5:
        return jsonify({"error": "Notes must be at least 5 characters."}), 400

    fac_id = int(data["facility_id"]) if str(data.get("facility_id", "")).isdigit() else None
    prop_status = sanitize_text(data.get("proposed_status"), 20).upper() or None
    if prop_status and prop_status not in ACCESSIBILITY_STATUSES:
        return jsonify({"error": "Invalid proposed_status."}), 400
    obs_date = sanitize_text(data.get("observation_date"), 20) or None

    try:
        res = update_user_community_report(
            report_id=report_id,
            user_id=g.current_user["id"],
            notes=notes,
            facility_id=fac_id,
            proposed_status=prop_status,
            observation_date=obs_date,
        )
        return jsonify({"message": "Report updated.", **res})
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@community_bp.post("/reports/<int:report_id>/withdraw")
@rate_limit("general")
@role_required("contributor", "institution", "admin")
@csrf_required
def withdraw_my_report(report_id: int):
    try:
        res = withdraw_user_community_report(report_id=report_id, user_id=g.current_user["id"])
        return jsonify({"message": "Report withdrawn.", **res})
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@community_bp.get("/suggestions/public")
def public_suggestions():
    return jsonify({"items": list_public_suggestions()})


@community_bp.get("/suggestions/mine")
@role_required("contributor", "institution", "admin")
def my_suggestions():
    return jsonify({"items": list_user_suggestions(g.current_user["id"])})


@community_bp.post("/suggestions")
@rate_limit("general")
@role_required("contributor", "institution", "admin")
@csrf_required
def submit_suggestion():
    data = request.get_json(silent=True) or {}
    suggestion_type = sanitize_text(data.get("suggestion_type"), 40)
    title = sanitize_text(data.get("title"), 200)
    description = sanitize_text(data.get("description"), 2500)

    if suggestion_type not in SUGGESTION_TYPES:
        return jsonify({"error": f"Invalid suggestion_type. Allowed: {', '.join(sorted(SUGGESTION_TYPES))}"}), 400
    if len(title) < 3 or len(description) < 8:
        return jsonify({"error": "Title (min 3 chars) and description (min 8 chars) are required."}), 400

    place_id = None
    raw_pid = data.get("place_id")
    if raw_pid is not None and str(raw_pid).strip() != "":
        if not str(raw_pid).isdigit():
            return jsonify({"error": "place_id must be numeric."}), 400
        place_id = int(raw_pid)
        if not query_one("SELECT id FROM places WHERE id = %s AND is_active = 1", (place_id,)):
            return jsonify({"error": "Referenced place not found."}), 404

    payload = data.get("proposed_payload") if isinstance(data.get("proposed_payload"), dict) else None
    sug_id = create_community_suggestion(
        submitted_by=g.current_user["id"],
        suggestion_type=suggestion_type,
        title=title,
        description=description,
        place_id=place_id,
        proposed_payload=payload,
    )
    return jsonify({
        "message": "Suggestion submitted for administrator review. Suggestions never automatically alter verified records.",
        "suggestion_id": sug_id,
        "status": "pending",
    }), 201
