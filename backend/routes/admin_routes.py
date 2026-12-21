
"""Administrator dashboard, moderation, verification, user, place, and dataset endpoints."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from backend.db import db_transaction, execute_write, query_all, query_one
from backend.middleware.auth_middleware import csrf_required, rate_limit, role_required
from backend.models.audit_model import log_audit_event
from backend.models.place_model import upsert_facility_observation
from backend.models.submission_model import (
    list_community_reports_admin,
    list_evidence_admin,
    list_institution_submissions,
    list_suggestions_admin,
    moderate_community_suggestion,
    moderate_evidence_photo,
)
from backend.models.user_model import list_users_admin
from backend.services.moderation_service import (
    moderate_community_report,
    moderate_institution_submission,
)
from backend.services.research_service import (
    enqueue_place_research,
    run_place_research,
)
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints
from backend.utils.constants import ACCESSIBILITY_STATUSES, USER_ROLES
from backend.utils.geo import normalize_state_name, validate_india_coordinates
from backend.utils.security import sanitize_text

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@admin_bp.get("/stats")
@role_required("admin")
def admin_stats():
    """Return database-calculated admin statistics using one DB query."""

    row = query_one(
        """
        SELECT
            (SELECT COUNT(*) FROM users) AS total_users,

            (SELECT COUNT(*) FROM places
             WHERE is_active = 1) AS total_places,

            (SELECT COUNT(*) FROM places
             WHERE is_active = 1
             AND verification_status = 'verified') AS verified_places,

            (SELECT COUNT(*) FROM community_reports) AS total_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'pending') AS pending_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'under_review') AS under_review_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'approved') AS approved_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'rejected') AS rejected_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'more_info_needed') AS more_info_needed_reports,

            (SELECT COUNT(*) FROM community_reports
             WHERE status = 'withdrawn') AS withdrawn_reports,

            (SELECT COUNT(*) FROM institution_submissions
             WHERE status = 'pending') AS institution_pending,

            (SELECT COUNT(*) FROM institution_submissions
             WHERE status = 'approved') AS institution_approved,

            (SELECT COUNT(*) FROM institution_submissions
             WHERE status = 'rejected') AS institution_rejected,

            (SELECT COUNT(*) FROM community_suggestions)
                AS total_suggestions,

            (SELECT COUNT(*) FROM community_suggestions
             WHERE status IN ('pending', 'under_review'))
                AS pending_suggestions,

            (SELECT COUNT(*) FROM report_evidence)
                AS total_uploaded_photos,

            (SELECT COUNT(*) FROM report_evidence
             WHERE review_status = 'pending') AS pending_photos,

            (SELECT COUNT(*) FROM report_evidence
             WHERE review_status = 'approved') AS approved_photos,

            (SELECT COUNT(*) FROM report_evidence
             WHERE review_status = 'rejected') AS rejected_photos,

            (SELECT COUNT(*) FROM facility_observations
             WHERE is_verified = 1) AS verified_observations,

            (SELECT COUNT(*) FROM verification_history)
                AS verification_activity_count,

            (SELECT COUNT(*) FROM dataset_import_batches)
                AS dataset_import_batches,

            (SELECT COUNT(*) FROM places
             WHERE is_active = 1
             AND (district IS NULL OR district = ''
                  OR city IS NULL OR city = ''))
                AS places_missing_city_or_district
        """
    )

    if not row:
        return jsonify({"error": "Unable to load admin statistics."}), 500

    return jsonify({
        "stats": {
            "total_users": int(row["total_users"] or 0),
            "total_places": int(row["total_places"] or 0),
            "verified_places": int(row["verified_places"] or 0),
            "total_reports": int(row["total_reports"] or 0),
            "pending_reports": int(row["pending_reports"] or 0),
            "under_review_reports": int(row["under_review_reports"] or 0),
            "approved_reports": int(row["approved_reports"] or 0),
            "rejected_reports": int(row["rejected_reports"] or 0),
            "more_info_needed_reports": int(
                row["more_info_needed_reports"] or 0
            ),
            "withdrawn_reports": int(row["withdrawn_reports"] or 0),
            "pending_submissions": (
                int(row["pending_reports"] or 0)
                + int(row["institution_pending"] or 0)
            ),
            "approved_submissions": (
                int(row["approved_reports"] or 0)
                + int(row["institution_approved"] or 0)
            ),
            "rejected_submissions": (
                int(row["rejected_reports"] or 0)
                + int(row["institution_rejected"] or 0)
            ),
            "community_pending": int(row["pending_reports"] or 0),
            "institution_pending": int(row["institution_pending"] or 0),
            "total_suggestions": int(row["total_suggestions"] or 0),
            "pending_suggestions": int(row["pending_suggestions"] or 0),
            "total_uploaded_photos": int(row["total_uploaded_photos"] or 0),
            "pending_photos": int(row["pending_photos"] or 0),
            "approved_photos": int(row["approved_photos"] or 0),
            "rejected_photos": int(row["rejected_photos"] or 0),
            "verified_observations": int(
                row["verified_observations"] or 0
            ),
            "verification_activity_count": int(
                row["verification_activity_count"] or 0
            ),
            "dataset_import_batches": int(
                row["dataset_import_batches"] or 0
            ),
            "places_missing_city_or_district": int(
                row["places_missing_city_or_district"] or 0
            ),
        }
    })


@admin_bp.get("/users")
@role_required("admin")
def admin_users():
    page = max(1, int(request.args.get("page", 1)))
    return jsonify(list_users_admin(page=page))


@admin_bp.patch("/users/<int:user_id>")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_update_user(user_id: int):
    data = request.get_json(silent=True) or {}

    if user_id == g.current_user["id"] and data.get("is_active") is False:
        return jsonify({
            "error": "You cannot deactivate your own active admin session."
        }), 400

    updates = []
    params = []

    if "is_active" in data:
        updates.append("is_active = %s")
        params.append(1 if data["is_active"] else 0)

    if "role" in data:
        role_name = str(data["role"]).strip().lower()

        if role_name not in USER_ROLES:
            return jsonify({"error": "Invalid role name."}), 400

        role_row = query_one(
            "SELECT id FROM roles WHERE name = %s",
            (role_name,),
        )

        if not role_row:
            return jsonify({
                "error": "Role not found in database."
            }), 404

        updates.append("role_id = %s")
        params.append(role_row["id"])

    if not updates:
        return jsonify({
            "error": "No valid user updates provided."
        }), 400

    params.append(user_id)

    execute_write(
        f"UPDATE users SET {', '.join(updates)} WHERE id = %s",
        params,
    )

    log_audit_event(
        action="admin_user_updated",
        entity_type="user",
        entity_id=user_id,
        actor_user_id=g.current_user["id"],
        actor_role="admin",
        details=data,
        ip_address=request.remote_addr,
    )

    return jsonify({"message": "User updated successfully."})


@admin_bp.post("/places")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_create_place():
    data = request.get_json(silent=True) or {}

    name = sanitize_text(data.get("name"), 255)
    state = normalize_state_name(data.get("state"))
    category_id = data.get("category_id")

    ok_coords, lat, lon, coord_err = validate_india_coordinates(
        data.get("latitude"),
        data.get("longitude"),
    )

    if (
        len(name) < 2
        or not state
        or not category_id
        or not str(category_id).isdigit()
        or not ok_coords
    ):
        return jsonify({
            "error": coord_err or (
                "Valid place name, category_id, Indian state, "
                "and coordinates are required."
            )
        }), 400

    place_id = execute_write(
        """
        INSERT INTO places (
            name, category_id, subcategory_id, address, locality,
            city, district, state, pincode, website, phone, email,
            latitude, longitude, record_origin, verification_status,
            is_active, created_by
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, 'admin_entry', 'unverified', 1, %s
        )
        """,
        (
            name,
            int(category_id),
            (
                int(data["subcategory_id"])
                if str(data.get("subcategory_id", "")).isdigit()
                else None
            ),
            sanitize_text(data.get("address"), 500) or None,
            sanitize_text(data.get("locality"), 160) or None,
            sanitize_text(data.get("city"), 120) or None,
            sanitize_text(data.get("district"), 120) or None,
            state,
            sanitize_text(data.get("pincode"), 12) or None,
            sanitize_text(data.get("website"), 500) or None,
            sanitize_text(data.get("phone"), 60) or None,
            sanitize_text(data.get("email"), 190) or None,
            lat,
            lon,
            g.current_user["id"],
        ),
    )

    enqueue_place_research(
        place_id,
        trigger_source="admin_entry",
    )

    log_audit_event(
        action="admin_place_created",
        entity_type="place",
        entity_id=place_id,
        actor_user_id=g.current_user["id"],
        actor_role="admin",
        details={"name": name, "state": state},
        ip_address=request.remote_addr,
    )

    return jsonify({
        "message": "Place created.",
        "place_id": place_id,
    }), 201


@admin_bp.patch("/places/<int:place_id>")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_update_place(place_id: int):
    data = request.get_json(silent=True) or {}

    updates = []
    params = []

    for field in (
        "name",
        "address",
        "locality",
        "city",
        "district",
        "pincode",
    ):
        if field in data:
            updates.append(f"{field} = %s")
            params.append(sanitize_text(data[field], 255) or None)

    if "state" in data:
        st = normalize_state_name(data["state"])

        if not st:
            return jsonify({
                "error": "Invalid Indian state or UT."
            }), 400

        updates.append("state = %s")
        params.append(st)

    if "is_active" in data:
        updates.append("is_active = %s")
        params.append(1 if data["is_active"] else 0)

    if not updates:
        return jsonify({
            "error": "No valid updates provided."
        }), 400

    params.append(place_id)

    execute_write(
        f"UPDATE places SET {', '.join(updates)} WHERE id = %s",
        params,
    )

    log_audit_event(
        action="admin_place_updated",
        entity_type="place",
        entity_id=place_id,
        actor_user_id=g.current_user["id"],
        actor_role="admin",
        details=data,
        ip_address=request.remote_addr,
    )

    return jsonify({"message": "Place updated."})


@admin_bp.get("/reports")
@role_required("admin")
def admin_list_reports():
    status = request.args.get("status")
    return jsonify({"items": list_community_reports_admin(status)})


@admin_bp.post("/reports/<int:report_id>/moderate")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_moderate_report(report_id: int):
    data = request.get_json(silent=True) or {}

    decision = sanitize_text(data.get("decision"), 30).lower()
    comments = sanitize_text(data.get("review_comments"), 1000)

    try:
        result = moderate_community_report(
            report_id=report_id,
            decision=decision,
            reviewer_id=g.current_user["id"],
            review_comments=comments,
            ip_address=request.remote_addr,
            verification_method=(
                sanitize_text(data.get("verification_method"), 80)
                or None
            ),
            confidence_level=(
                sanitize_text(data.get("confidence_level"), 40)
                or None
            ),
            limitations_note=(
                sanitize_text(data.get("limitations_note"), 500)
                or None
            ),
            approved_status=(
                sanitize_text(data.get("approved_status"), 20)
                or None
            ),
        )

        return jsonify({
            "message": f"Report {result['status']}.",
            **result,
        })

    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@admin_bp.get("/evidence")
@role_required("admin")
def admin_list_evidence():
    status = (
        sanitize_text(request.args.get("status", ""), 20).lower()
        or None
    )

    return jsonify({
        "items": list_evidence_admin(status_filter=status)
    })


@admin_bp.post("/evidence/<int:ev_id>/moderate")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_moderate_evidence(ev_id: int):
    data = request.get_json(silent=True) or {}

    decision = sanitize_text(data.get("decision"), 20).lower()
    notes = sanitize_text(data.get("review_notes"), 500)

    try:
        res = moderate_evidence_photo(
            evidence_id=ev_id,
            decision=decision,
            reviewer_id=g.current_user["id"],
            review_notes=notes,
            ip_address=request.remote_addr,
        )

        return jsonify({
            "message": (
                f"Photo evidence marked as {res['review_status']}."
            ),
            **res,
        })

    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@admin_bp.get("/suggestions")
@role_required("admin")
def admin_list_suggestions():
    status = (
        sanitize_text(request.args.get("status", ""), 25).lower()
        or None
    )

    return jsonify({
        "items": list_suggestions_admin(status_filter=status)
    })


@admin_bp.post("/suggestions/<int:sug_id>/moderate")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_moderate_suggestion(sug_id: int):
    data = request.get_json(silent=True) or {}

    decision = sanitize_text(data.get("decision"), 25).lower()
    resp = sanitize_text(data.get("admin_response"), 1500)

    try:
        res = moderate_community_suggestion(
            suggestion_id=sug_id,
            decision=decision,
            reviewer_id=g.current_user["id"],
            admin_response=resp,
            ip_address=request.remote_addr,
        )

        return jsonify({
            "message": f"Suggestion marked as {res['status']}.",
            **res,
        })

    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@admin_bp.get("/institution-submissions")
@role_required("admin")
def admin_list_inst_submissions():
    status = request.args.get("status")

    return jsonify({
        "items": list_institution_submissions(status_filter=status)
    })


@admin_bp.post("/institution-submissions/<int:submission_id>/moderate")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_moderate_inst_submission(submission_id: int):
    data = request.get_json(silent=True) or {}

    decision = sanitize_text(data.get("decision"), 20).lower()
    comments = sanitize_text(data.get("review_comments"), 1000)

    try:
        result = moderate_institution_submission(
            submission_id=submission_id,
            decision=decision,
            reviewer_id=g.current_user["id"],
            review_comments=comments,
            ip_address=request.remote_addr,
        )

        return jsonify({
            "message": (
                f"Institution submission {result['status']}."
            ),
            **result,
        })

    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@admin_bp.get("/institutions")
@role_required("admin")
def admin_list_institutions():
    rows = query_all(
        """
        SELECT i.*, u.full_name, u.email AS user_email
        FROM institutions i
        JOIN users u ON u.id = i.user_id
        ORDER BY i.created_at DESC
        """
    )

    return jsonify({"items": rows})


@admin_bp.patch("/institutions/<int:institution_id>")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_verify_institution(institution_id: int):
    data = request.get_json(silent=True) or {}

    status = sanitize_text(
        data.get("verification_status"),
        20,
    ).lower()

    if status not in {"pending", "verified", "rejected"}:
        return jsonify({
            "error": (
                "verification_status must be pending, verified, or rejected."
            )
        }), 400

    execute_write(
        """
        UPDATE institutions
        SET verification_status = %s,
            verified_by = %s,
            verified_at = CURRENT_TIMESTAMP
        WHERE id = %s
        """,
        (status, g.current_user["id"], institution_id),
    )

    log_audit_event(
        action="admin_institution_status_updated",
        entity_type="institution",
        entity_id=institution_id,
        actor_user_id=g.current_user["id"],
        actor_role="admin",
        details={"verification_status": status},
        ip_address=request.remote_addr,
    )

    return jsonify({
        "message": f"Institution marked as {status}."
    })


@admin_bp.post("/observations/verify")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_verify_observation():
    data = request.get_json(silent=True) or {}

    place_id = data.get("place_id")
    facility_id = data.get("facility_id")
    new_status = sanitize_text(data.get("status"), 20).upper()

    if (
        not str(place_id).isdigit()
        or not str(facility_id).isdigit()
    ):
        return jsonify({
            "error": "Valid place_id and facility_id are required."
        }), 400

    if new_status not in ACCESSIBILITY_STATUSES:
        return jsonify({
            "error": (
                "status must be AVAILABLE, UNAVAILABLE, or NOT VERIFIED."
            )
        }), 400

    place_exists = query_one(
        "SELECT id FROM places WHERE id = %s AND is_active = 1",
        (int(place_id),),
    )

    fac_exists = query_one(
        "SELECT id FROM accessibility_facilities WHERE id = %s",
        (int(facility_id),),
    )

    if not place_exists or not fac_exists:
        return jsonify({
            "error": "Referenced place or facility not found."
        }), 404

    try:
        upsert_facility_observation(
            place_id=int(place_id),
            facility_id=int(facility_id),
            new_status=new_status,
            observation_source="admin_verified",
            reviewer_id=g.current_user["id"],
            evidence_summary=(
                sanitize_text(data.get("evidence_summary"), 500)
                or None
            ),
            evidence_url=(
                sanitize_text(data.get("evidence_url"), 500)
                or None
            ),
            observation_date=(
                sanitize_text(data.get("observation_date"), 20)
                or None
            ),
            verification_notes=(
                sanitize_text(data.get("verification_notes"), 500)
                or "Verified by administrator."
            ),
            action_type="admin_verification",
            verification_method=sanitize_text(
                data.get("verification_method")
                or "admin_site_audit",
                80,
            ),
            confidence_level=(
                sanitize_text(data.get("confidence_level"), 40)
                or None
            ),
            limitations_note=(
                sanitize_text(data.get("limitations_note"), 500)
                or None
            ),
            is_conflicting=bool(data.get("is_conflicting", False)),
            conflict_notes=(
                sanitize_text(data.get("conflict_notes"), 500)
                or None
            ),
        )

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    log_audit_event(
        action="admin_observation_verified",
        entity_type="facility_observation",
        entity_id=f"{place_id}:{facility_id}",
        actor_user_id=g.current_user["id"],
        actor_role="admin",
        details={
            "status": new_status,
            "verification_method": data.get(
                "verification_method",
                "admin_site_audit",
            ),
        },
        ip_address=request.remote_addr,
    )

    return jsonify({
        "message": "Facility observation updated and logged."
    })


@admin_bp.get("/osm-candidates")
@role_required("admin")
def admin_osm_candidates():
    """Return external OSM places with raw accessibility tags for moderator review."""

    rows = query_all(
        """
        SELECT
            p.id AS place_id,
            p.name,
            p.city,
            p.district,
            p.state,
            p.verification_status,
            epr.external_id,
            epr.raw_tags_json
        FROM external_place_references epr
        JOIN places p ON p.id = epr.place_id
        WHERE p.is_active = 1
          AND epr.raw_tags_json IS NOT NULL
        ORDER BY p.id ASC
        LIMIT 500
        """
    )

    candidates = []

    for r in rows:
        hints = map_osm_tags_to_facility_hints(
            r.get("raw_tags_json")
        )

        if hints:
            candidates.append({
                "place_id": r["place_id"],
                "name": r["name"],
                "city": r["city"],
                "district": r["district"],
                "state": r["state"],
                "verification_status": r["verification_status"],
                "external_id": r["external_id"],
                "osm_tag_hints": list(hints.values()),
            })

    return jsonify({
        "items": candidates[:100],
        "total_candidates_scanned": len(candidates),
    })


@admin_bp.get("/conflicts")
@role_required("admin")
def admin_conflicts():
    """List conflicting or outdated facility observations awaiting review."""

    rows = query_all(
        """
        SELECT
            fo.*,
            p.name AS place_name,
            p.city,
            p.state,
            af.name AS facility_name
        FROM facility_observations fo
        JOIN places p ON p.id = fo.place_id
        JOIN accessibility_facilities af
            ON af.id = fo.facility_id
        WHERE fo.is_conflicting = 1
           OR fo.confidence_level IN ('conflicting', 'outdated')
        ORDER BY fo.updated_at DESC
        LIMIT 100
        """
    )

    return jsonify({"items": rows})


@admin_bp.get("/discovered-evidence")
@role_required("admin")
def admin_discovered_evidence():
    """List discovered accessibility evidence with filters and batched references."""

    status = sanitize_text(
        request.args.get("status", "pending_review"),
        30,
    )
    state = sanitize_text(request.args.get("state", ""), 120)
    district = sanitize_text(request.args.get("district", ""), 120)
    category = sanitize_text(request.args.get("category", ""), 80)
    facility = sanitize_text(request.args.get("facility", ""), 80)
    q = sanitize_text(request.args.get("q", ""), 120)

    clauses = ["p.is_active = 1"]
    params = []

    if status and status != "all":
        clauses.append("de.review_status = %s")
        params.append(status)

    if state:
        clauses.append("LOWER(p.state) = LOWER(%s)")
        params.append(state)

    if district:
        clauses.append("LOWER(p.district) LIKE LOWER(%s)")
        params.append(f"%{district}%")

    if category:
        clauses.append("(c.slug = %s OR sc.slug = %s)")
        params.extend([category, category])

    if facility:
        clauses.append("af.slug = %s")
        params.append(facility)

    if q:
        like = f"%{q}%"
        clauses.append(
            "(p.name LIKE %s OR de.evidence_snippet LIKE %s)"
        )
        params.extend([like, like])

    where_sql = " AND ".join(clauses)

    rows = query_all(
        f"""
        SELECT
            de.*,
            p.name AS place_name,
            p.city,
            p.district,
            p.state,
            c.name AS category_name,
            af.name AS facility_name,
            af.slug AS facility_slug
        FROM discovered_accessibility_evidence de
        JOIN places p ON p.id = de.place_id
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        LEFT JOIN accessibility_facilities af
            ON af.id = de.facility_id
        WHERE {where_sql}
        ORDER BY
            de.is_conflicting DESC,
            de.retrieval_date DESC,
            de.id DESC
        LIMIT 120
        """,
        params,
    )

    # Fetch external references in one query instead of one query per row.
    if rows:
        place_ids = list(
            dict.fromkeys(r["place_id"] for r in rows)
        )

        placeholders = ", ".join(
            ["%s"] * len(place_ids)
        )

        ext_refs = query_all(
            f"""
            SELECT place_id, external_id, raw_tags_json
            FROM external_place_references
            WHERE place_id IN ({placeholders})
            """,
            place_ids,
        )

        ext_ref_map = {}

        for ext_ref in ext_refs:
            ext_ref_map.setdefault(
                ext_ref["place_id"],
                ext_ref,
            )

        for r in rows:
            ext_ref = ext_ref_map.get(r["place_id"])

            r["raw_tags_json"] = (
                ext_ref["raw_tags_json"] if ext_ref else None
            )

            r["external_id"] = (
                ext_ref["external_id"] if ext_ref else None
            )

    return jsonify({"items": rows})


@admin_bp.get("/research-jobs")
@role_required("admin")
def admin_research_jobs():
    rows = query_all(
        """
        SELECT
            j.*,
            p.name AS place_name,
            p.state,
            p.category_id
        FROM accessibility_research_jobs j
        JOIN places p ON p.id = j.place_id
        ORDER BY j.created_at DESC
        LIMIT 100
        """
    )

    return jsonify({"items": rows})


@admin_bp.post("/research-jobs/<int:place_id>/run")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_run_research_job(place_id: int):
    res = run_place_research(
        place_id,
        trigger_source="manual_refresh",
        force_refresh=True,
    )

    return jsonify(res)


@admin_bp.post("/discovered-evidence/<int:ev_id>/moderate")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_moderate_discovered_evidence(ev_id: int):
    data = request.get_json(silent=True) or {}

    decision = sanitize_text(
        data.get("decision"),
        20,
    ).lower()

    if decision not in {"approve", "reject", "flag_conflict"}:
        return jsonify({
            "error": (
                "decision must be approve, reject, or flag_conflict."
            )
        }), 400

    ev = query_one(
        """
        SELECT *
        FROM discovered_accessibility_evidence
        WHERE id = %s
        """,
        (ev_id,),
    )

    if not ev:
        return jsonify({
            "error": "Discovered evidence item not found."
        }), 404

    comments = sanitize_text(
        data.get("review_comments"),
        500,
    )

    if decision == "approve":
        target_status = sanitize_text(
            data.get("status") or "NOT VERIFIED",
            20,
        ).upper()

        fac_id = data.get("facility_id") or ev.get("facility_id")

        if target_status in {"AVAILABLE", "UNAVAILABLE"} and fac_id:
            try:
                upsert_facility_observation(
                    place_id=int(ev["place_id"]),
                    facility_id=int(fac_id),
                    new_status=target_status,
                    observation_source="admin_verified",
                    reviewer_id=g.current_user["id"],
                    evidence_summary=ev["evidence_snippet"][:480],
                    evidence_url=ev.get("source_url"),
                    observation_date=str(
                        ev["retrieval_date"]
                    )[:10],
                    verification_notes=(
                        comments
                        or f"Approved from {ev['source_type']}."
                    ),
                    action_type="discovered_evidence_approved",
                    verification_method=sanitize_text(
                        data.get("verification_method")
                        or "document_review",
                        80,
                    ),
                    confidence_level=sanitize_text(
                        data.get("confidence_level")
                        or "verified_evidence",
                        40,
                    ),
                    limitations_note=(
                        sanitize_text(
                            data.get("limitations_note"),
                            500,
                        )
                        or ev.get("confidence_note")
                    ),
                )

            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

        new_rev_status = "approved"

    elif decision == "flag_conflict":
        new_rev_status = "conflicting"

    else:
        new_rev_status = "rejected"

    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE discovered_accessibility_evidence
            SET
                review_status = %s,
                reviewed_by = %s,
                review_comments = %s,
                reviewed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (
                new_rev_status,
                g.current_user["id"],
                comments or None,
                ev_id,
            ),
        )

        log_audit_event(
            action=f"discovered_evidence_{new_rev_status}",
            entity_type="discovered_accessibility_evidence",
            entity_id=ev_id,
            actor_user_id=g.current_user["id"],
            actor_role="admin",
            details={"place_id": ev["place_id"]},
            ip_address=request.remote_addr,
            cur=cur,
        )

    return jsonify({
        "message": f"Evidence marked as {new_rev_status}.",
        "review_status": new_rev_status,
    })


@admin_bp.get("/datasets")
@role_required("admin")
def admin_datasets():
    sources = query_all(
        "SELECT * FROM data_sources ORDER BY id ASC"
    )

    batches = query_all(
        """
        SELECT
            b.*,
            ds.name AS data_source_name
        FROM dataset_import_batches b
        JOIN data_sources ds
            ON ds.id = b.data_source_id
        ORDER BY b.created_at DESC
        LIMIT 100
        """
    )

    return jsonify({
        "data_sources": sources,
        "import_batches": batches,
    })


@admin_bp.get("/audit-logs")
@role_required("admin")
def admin_audit_logs():
    rows = query_all(
        """
        SELECT
            a.*,
            u.email AS actor_email
        FROM audit_logs a
        LEFT JOIN users u
            ON u.id = a.actor_user_id
        ORDER BY a.created_at DESC
        LIMIT 200
        """
    )

    return jsonify({"items": rows})


@admin_bp.get("/tickets")
@role_required("admin")
def admin_tickets():
    rows = query_all(
        """
        SELECT *
        FROM support_tickets
        ORDER BY created_at DESC
        LIMIT 100
        """
    )

    return jsonify({"items": rows})


@admin_bp.patch("/tickets/<int:ticket_id>")
@rate_limit("general")
@role_required("admin")
@csrf_required
def admin_update_ticket(ticket_id: int):
    data = request.get_json(silent=True) or {}

    status = sanitize_text(
        data.get("status"),
        20,
    ).lower()

    if status not in {
        "open",
        "in_progress",
        "resolved",
        "closed",
    }:
        return jsonify({
            "error": "Invalid ticket status."
        }), 400

    execute_write(
        """
        UPDATE support_tickets
        SET status = %s,
            admin_response = %s
        WHERE id = %s
        """,
        (
            status,
            sanitize_text(
                data.get("admin_response"),
                2000,
            ) or None,
            ticket_id,
        ),
    )

    return jsonify({
        "message": "Support ticket updated."
    })
