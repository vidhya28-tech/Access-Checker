"""Community reports, evidence photos, suggestions, and institution submissions models."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from backend.db import db_transaction, execute_write, query_all, query_one
from backend.models.audit_model import log_audit_event
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints

REPORT_TYPES = {
    "new_place",
    "accessibility_observation",
    "incorrect_info",
    "missing_info",
    "accessibility_barrier",
    "photo_evidence",
    "accessibility_suggestion",
}

REPORT_STATUSES = {
    "pending",
    "under_review",
    "approved",
    "rejected",
    "more_info_needed",
    "withdrawn",
}

SUGGESTION_TYPES = {
    "new_place",
    "missing_facility",
    "description_correction",
    "accessibility_improvement",
    "website_improvement",
    "additional_evidence",
}

SUGGESTION_STATUSES = {
    "pending",
    "under_review",
    "approved",
    "rejected",
    "more_info_needed",
}


def create_community_report(
    submitted_by: int,
    report_type: str,
    notes: str,
    place_id: Optional[int] = None,
    proposed_place: Optional[Dict[str, Any]] = None,
    facility_id: Optional[int] = None,
    current_displayed_status: Optional[str] = None,
    proposed_status: Optional[str] = None,
    observation_date: Optional[str] = None,
    evidence_items: Optional[List[Dict[str, Any]]] = None,
) -> int:
    """Create a pending community report. Never modifies approved place/observation tables directly."""
    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO community_reports (
                place_id, submitted_by, report_type, proposed_place_json,
                facility_id, current_displayed_status, proposed_status, observation_date, notes, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
            """,
            (
                place_id,
                submitted_by,
                report_type,
                json.dumps(proposed_place, ensure_ascii=False) if proposed_place else None,
                facility_id,
                current_displayed_status or None,
                proposed_status,
                observation_date or None,
                notes,
            ),
        )
        report_id = cur.lastrowid

        for ev in evidence_items or []:
            cur.execute(
                """
                INSERT INTO report_evidence (
                    community_report_id, place_id, uploaded_by, file_name, stored_path,
                    mime_type, file_size_bytes, caption, review_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                """,
                (
                    report_id,
                    place_id,
                    submitted_by,
                    ev["file_name"],
                    ev["stored_path"],
                    ev["mime_type"],
                    ev["file_size_bytes"],
                    ev.get("caption"),
                ),
            )
        log_audit_event(
            action="community_report_submitted",
            entity_type="community_report",
            entity_id=report_id,
            actor_user_id=submitted_by,
            actor_role="contributor",
            details={"report_type": report_type, "place_id": place_id},
            cur=cur,
        )
    return report_id


def update_user_community_report(
    report_id: int,
    user_id: int,
    notes: str,
    facility_id: Optional[int] = None,
    proposed_status: Optional[str] = None,
    observation_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Allow contributor to edit their eligible pending/more_info_needed report."""
    rep = query_one("SELECT * FROM community_reports WHERE id = %s", (report_id,))
    if not rep:
        raise LookupError("Report not found.")
    if int(rep["submitted_by"]) != int(user_id):
        raise PermissionError("You can only edit your own reports.")
    if rep["status"] not in {"pending", "more_info_needed"}:
        raise ValueError(f"Only 'pending' or 'more_info_needed' reports can be edited (current: {rep['status']}).")

    # Resubmitting after admin requested more info returns it cleanly to pending review
    new_status = "pending" if rep["status"] == "more_info_needed" else rep["status"]
    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE community_reports
            SET notes = %s,
                facility_id = COALESCE(%s, facility_id),
                proposed_status = COALESCE(%s, proposed_status),
                observation_date = COALESCE(%s, observation_date),
                status = %s
            WHERE id = %s
            """,
            (notes, facility_id, proposed_status, observation_date, new_status, report_id),
        )
        log_audit_event(
            action="community_report_edited",
            entity_type="community_report",
            entity_id=report_id,
            actor_user_id=user_id,
            actor_role="contributor",
            details={"new_status": new_status},
            cur=cur,
        )
    return {"report_id": report_id, "status": new_status}


def withdraw_user_community_report(report_id: int, user_id: int) -> Dict[str, Any]:
    """Allow contributor to withdraw their pending or under_review/more_info_needed report."""
    rep = query_one("SELECT * FROM community_reports WHERE id = %s", (report_id,))
    if not rep:
        raise LookupError("Report not found.")
    if int(rep["submitted_by"]) != int(user_id):
        raise PermissionError("You can only withdraw your own reports.")
    if rep["status"] not in {"pending", "under_review", "more_info_needed"}:
        raise ValueError(f"Cannot withdraw a report with status '{rep['status']}'.")

    with db_transaction() as cur:
        cur.execute(
            "UPDATE community_reports SET status = 'withdrawn' WHERE id = %s",
            (report_id,),
        )
        log_audit_event(
            action="community_report_withdrawn",
            entity_type="community_report",
            entity_id=report_id,
            actor_user_id=user_id,
            actor_role="contributor",
            details={"previous_status": rep["status"]},
            cur=cur,
        )
    return {"report_id": report_id, "status": "withdrawn"}


def list_user_community_reports(user_id: int) -> List[Dict[str, Any]]:
    rows = query_all(
        """
        SELECT cr.*, p.name AS place_name, p.city, p.state, af.name AS facility_name
        FROM community_reports cr
        LEFT JOIN places p ON p.id = cr.place_id
        LEFT JOIN accessibility_facilities af ON af.id = cr.facility_id
        WHERE cr.submitted_by = %s
        ORDER BY cr.created_at DESC
        """,
        (user_id,),
    )
    for rep in rows:
        rep["evidence_files"] = query_all(
            """
            SELECT id, file_name, stored_path, mime_type, caption, review_status, review_notes, created_at
            FROM report_evidence
            WHERE community_report_id = %s
            ORDER BY created_at ASC
            """,
            (rep["id"],),
        )
    return rows


def _enrich_reports_for_moderation(reports: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Attach evidence files, raw OSM tag hints, and conflict indicators for moderators."""
    for rep in reports:
        rep["evidence_files"] = query_all(
            """
            SELECT id, file_name, stored_path, mime_type, caption, review_status, review_notes, created_at
            FROM report_evidence
            WHERE community_report_id = %s
            ORDER BY created_at ASC
            """,
            (rep["id"],),
        )
        rep["osm_tag_hints"] = []
        rep["existing_observation"] = None
        rep["has_conflict"] = False

        if rep.get("place_id"):
            ext_rows = query_all(
                "SELECT external_id, raw_tags_json FROM external_place_references WHERE place_id = %s",
                (rep["place_id"],),
            )
            hints: List[Dict[str, Any]] = []
            for er in ext_rows:
                mapped = map_osm_tags_to_facility_hints(er.get("raw_tags_json"))
                for h in mapped.values():
                    h["external_id"] = er["external_id"]
                    hints.append(h)
            rep["osm_tag_hints"] = hints

            if rep.get("facility_id"):
                existing = query_one(
                    """
                    SELECT status, observation_source, verification_method, observation_date,
                           is_verified, is_conflicting, conflict_notes, evidence_summary
                    FROM facility_observations
                    WHERE place_id = %s AND facility_id = %s
                    """,
                    (rep["place_id"], rep["facility_id"]),
                )
                rep["existing_observation"] = existing
                if existing and existing.get("status") in {"AVAILABLE", "UNAVAILABLE"}:
                    if rep.get("report_type") == "incorrect_info" or (
                        rep.get("proposed_status") and rep["proposed_status"] != existing["status"]
                    ):
                        rep["has_conflict"] = True
            elif rep.get("report_type") == "incorrect_info":
                rep["has_conflict"] = True
    return reports


def list_community_reports_admin(status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    if status_filter and status_filter in REPORT_STATUSES:
        rows = query_all(
            """
            SELECT cr.*, p.name AS place_name, p.city, p.state,
                   af.name AS facility_name, u.full_name AS submitter_name, u.email AS submitter_email
            FROM community_reports cr
            LEFT JOIN places p ON p.id = cr.place_id
            LEFT JOIN accessibility_facilities af ON af.id = cr.facility_id
            JOIN users u ON u.id = cr.submitted_by
            WHERE cr.status = %s
            ORDER BY cr.created_at DESC
            """,
            (status_filter,),
        )
        return _enrich_reports_for_moderation(rows)
    rows = query_all(
        """
        SELECT cr.*, p.name AS place_name, p.city, p.state,
               af.name AS facility_name, u.full_name AS submitter_name, u.email AS submitter_email
        FROM community_reports cr
        LEFT JOIN places p ON p.id = cr.place_id
        LEFT JOIN accessibility_facilities af ON af.id = cr.facility_id
        JOIN users u ON u.id = cr.submitted_by
        ORDER BY cr.created_at DESC
        LIMIT 250
        """
    )
    return _enrich_reports_for_moderation(rows)


def list_evidence_admin(status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses = []
    params: List[Any] = []
    if status_filter in {"pending", "approved", "rejected"}:
        clauses.append("re.review_status = %s")
        params.append(status_filter)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return query_all(
        f"""
        SELECT re.*, u.full_name AS uploader_name, u.email AS uploader_email,
               p.name AS place_name, p.city, p.state,
               cr.report_type, cr.status AS report_status,
               isub.submission_type, isub.status AS institution_sub_status
        FROM report_evidence re
        JOIN users u ON u.id = re.uploaded_by
        LEFT JOIN places p ON p.id = re.place_id
        LEFT JOIN community_reports cr ON cr.id = re.community_report_id
        LEFT JOIN institution_submissions isub ON isub.id = re.institution_submission_id
        {where_sql}
        ORDER BY re.created_at DESC
        LIMIT 200
        """,
        params,
    )


def moderate_evidence_photo(
    evidence_id: int,
    decision: str,
    reviewer_id: int,
    review_notes: str = "",
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    if decision not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'.")
    ev = query_one("SELECT * FROM report_evidence WHERE id = %s", (evidence_id,))
    if not ev:
        raise LookupError("Evidence file not found.")
    if decision == "reject" and len(review_notes.strip()) < 3:
        raise ValueError("Please provide a rejection reason for the uploaded photo.")

    new_status = "approved" if decision == "approve" else "rejected"
    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE report_evidence
            SET review_status = %s, reviewed_by = %s, review_notes = %s, reviewed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (new_status, reviewer_id, review_notes.strip() or None, evidence_id),
        )
        log_audit_event(
            action=f"evidence_photo_{new_status}",
            entity_type="report_evidence",
            entity_id=evidence_id,
            actor_user_id=reviewer_id,
            actor_role="admin",
            details={"place_id": ev.get("place_id"), "review_notes": review_notes},
            ip_address=ip_address,
            cur=cur,
        )
    return {"evidence_id": evidence_id, "review_status": new_status}


def create_community_suggestion(
    submitted_by: int,
    suggestion_type: str,
    title: str,
    description: str,
    place_id: Optional[int] = None,
    proposed_payload: Optional[Dict[str, Any]] = None,
) -> int:
    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO community_suggestions (
                submitted_by, place_id, suggestion_type, title, description, proposed_payload_json, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'pending')
            """,
            (
                submitted_by,
                place_id,
                suggestion_type,
                title,
                description,
                json.dumps(proposed_payload, ensure_ascii=False) if proposed_payload else None,
            ),
        )
        sug_id = cur.lastrowid
        log_audit_event(
            action="community_suggestion_submitted",
            entity_type="community_suggestion",
            entity_id=sug_id,
            actor_user_id=submitted_by,
            actor_role="contributor",
            details={"suggestion_type": suggestion_type, "place_id": place_id},
            cur=cur,
        )
    return sug_id


def list_user_suggestions(user_id: int) -> List[Dict[str, Any]]:
    return query_all(
        """
        SELECT s.*, p.name AS place_name, p.city, p.state
        FROM community_suggestions s
        LEFT JOIN places p ON p.id = s.place_id
        WHERE s.submitted_by = %s
        ORDER BY s.created_at DESC
        """,
        (user_id,),
    )


def list_public_suggestions() -> List[Dict[str, Any]]:
    return query_all(
        """
        SELECT s.id, s.suggestion_type, s.title, s.description, s.admin_response,
               s.reviewed_at, s.created_at, s.place_id, p.name AS place_name, p.city, p.state,
               u.full_name AS contributor_name
        FROM community_suggestions s
        LEFT JOIN places p ON p.id = s.place_id
        JOIN users u ON u.id = s.submitted_by
        WHERE s.status = 'approved'
        ORDER BY s.reviewed_at DESC, s.created_at DESC
        LIMIT 30
        """
    )


def list_suggestions_admin(status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses = []
    params: List[Any] = []
    if status_filter and status_filter in SUGGESTION_STATUSES:
        clauses.append("s.status = %s")
        params.append(status_filter)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return query_all(
        f"""
        SELECT s.*, p.name AS place_name, p.city, p.state,
               u.full_name AS submitter_name, u.email AS submitter_email
        FROM community_suggestions s
        LEFT JOIN places p ON p.id = s.place_id
        JOIN users u ON u.id = s.submitted_by
        {where_sql}
        ORDER BY s.created_at DESC
        LIMIT 200
        """,
        params,
    )


def moderate_community_suggestion(
    suggestion_id: int,
    decision: str,
    reviewer_id: int,
    admin_response: str = "",
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """Review a community suggestion without ever auto-modifying verified facility observations."""
    dec_map = {
        "under_review": "under_review",
        "approve": "approved",
        "reject": "rejected",
        "more_info_needed": "more_info_needed",
    }
    if decision not in dec_map:
        raise ValueError("Decision must be 'under_review', 'approve', 'reject', or 'more_info_needed'.")
    sug = query_one("SELECT * FROM community_suggestions WHERE id = %s", (suggestion_id,))
    if not sug:
        raise LookupError("Suggestion not found.")
    if decision in {"reject", "more_info_needed"} and len(admin_response.strip()) < 5:
        raise ValueError("Please provide an explanation or response for the contributor (min 5 characters).")

    new_status = dec_map[decision]
    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE community_suggestions
            SET status = %s, admin_response = %s, reviewed_by = %s, reviewed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (new_status, admin_response.strip() or None, reviewer_id, suggestion_id),
        )
        log_audit_event(
            action=f"community_suggestion_{new_status}",
            entity_type="community_suggestion",
            entity_id=suggestion_id,
            actor_user_id=reviewer_id,
            actor_role="admin",
            details={"admin_response": admin_response, "place_id": sug.get("place_id")},
            ip_address=ip_address,
            cur=cur,
        )
    return {"suggestion_id": suggestion_id, "status": new_status}


def create_institution_submission(
    institution_id: int,
    submitted_by: int,
    submission_type: str,
    payload: Dict[str, Any],
    notes: str = "",
    place_id: Optional[int] = None,
    evidence_items: Optional[List[Dict[str, Any]]] = None,
) -> int:
    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO institution_submissions (
                institution_id, place_id, submitted_by, submission_type, payload_json, notes, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'pending')
            """,
            (
                institution_id,
                place_id,
                submitted_by,
                submission_type,
                json.dumps(payload, ensure_ascii=False),
                notes,
            ),
        )
        sub_id = cur.lastrowid
        for ev in evidence_items or []:
            cur.execute(
                """
                INSERT INTO report_evidence (
                    institution_submission_id, place_id, uploaded_by, file_name, stored_path,
                    mime_type, file_size_bytes, caption, review_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                """,
                (
                    sub_id,
                    place_id,
                    submitted_by,
                    ev["file_name"],
                    ev["stored_path"],
                    ev["mime_type"],
                    ev["file_size_bytes"],
                    ev.get("caption"),
                ),
            )
        log_audit_event(
            action="institution_submission_created",
            entity_type="institution_submission",
            entity_id=sub_id,
            actor_user_id=submitted_by,
            actor_role="institution",
            details={"submission_type": submission_type, "institution_id": institution_id},
            cur=cur,
        )
    return sub_id



def list_institution_submissions(
    institution_id: Optional[int] = None,
    status_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List institution submissions and fetch all evidence files in one batch."""
    clauses = []
    params: List[Any] = []

    if institution_id is not None:
        clauses.append("s.institution_id = %s")
        params.append(institution_id)

    if status_filter in {"pending", "under_review", "approved", "rejected", "more_info_needed"}:
        clauses.append("s.status = %s")
        params.append(status_filter)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    rows = query_all(
        f"""
        SELECT s.*, i.organization_name,
               i.verification_status AS institution_verification_status,
               p.name AS place_name, u.full_name AS submitter_name
        FROM institution_submissions s
        JOIN institutions i ON i.id = s.institution_id
        LEFT JOIN places p ON p.id = s.place_id
        JOIN users u ON u.id = s.submitted_by
        {where_sql}
        ORDER BY s.created_at DESC
        LIMIT 200
        """,
        params,
    )

    if not rows:
        return rows

    submission_ids = [sub["id"] for sub in rows]
    placeholders = ", ".join(["%s"] * len(submission_ids))

    evidence_rows = query_all(
        f"""
        SELECT id, institution_submission_id, file_name, stored_path,
               mime_type, caption, review_status, review_notes, created_at
        FROM report_evidence
        WHERE institution_submission_id IN ({placeholders})
        ORDER BY created_at ASC
        """,
        submission_ids,
    )

    evidence_by_submission = {sub_id: [] for sub_id in submission_ids}

    for evidence in evidence_rows:
        evidence_by_submission[evidence["institution_submission_id"]].append({
            key: value
            for key, value in evidence.items()
            if key != "institution_submission_id"
        })

    for sub in rows:
        sub["evidence_files"] = evidence_by_submission[sub["id"]]

    return rows
