"""Admin moderation workflows for community reports and institution submissions."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from backend.db import db_transaction, query_one
from backend.models.audit_model import log_audit_event
from backend.models.place_model import upsert_facility_observation
from backend.services.research_service import enqueue_place_research
from backend.utils.constants import ACCESSIBILITY_STATUSES
from backend.utils.geo import normalize_state_name, validate_india_coordinates


def _get_or_default_data_source(source_name: str) -> Optional[int]:
    row = query_one("SELECT id FROM data_sources WHERE name = %s", (source_name,))
    return row["id"] if row else None


def moderate_community_report(
    report_id: int,
    decision: str,
    reviewer_id: int,
    review_comments: str = "",
    ip_address: Optional[str] = None,
    verification_method: Optional[str] = None,
    confidence_level: Optional[str] = None,
    limitations_note: Optional[str] = None,
    approved_status: Optional[str] = None,
) -> Dict[str, Any]:
    """Moderate a community report through PENDING -> UNDER REVIEW -> APPROVED / REJECTED / MORE INFO NEEDED.

    Pending community submissions never overwrite approved data until a moderator explicitly approves.
    Rejections and more-info requests preserve existing facility statuses untouched.
    """
    valid_decisions = {"under_review", "approve", "reject", "more_info_needed", "flag_conflict"}
    if decision not in valid_decisions:
        raise ValueError("Decision must be one of: under_review, approve, reject, more_info_needed, flag_conflict.")

    report = query_one("SELECT * FROM community_reports WHERE id = %s", (report_id,))
    if not report:
        raise LookupError("Community report not found.")
    if report["status"] not in {"pending", "under_review", "more_info_needed"}:
        raise ValueError(f"Report is already finalized as '{report['status']}'.")

    if decision in {"reject", "more_info_needed"} and len(review_comments.strip()) < 5:
        raise ValueError("Please provide clear reason or feedback for the contributor (at least 5 characters).")

    if decision in {"under_review", "more_info_needed"}:
        target_state = decision
        with db_transaction() as cur:
            cur.execute(
                """
                UPDATE community_reports
                SET status = %s, reviewed_by = %s,
                    review_comments = COALESCE(NULLIF(%s, ''), review_comments),
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (target_state, reviewer_id, review_comments.strip(), report_id),
            )
            log_audit_event(
                action=f"community_report_{target_state}",
                entity_type="community_report",
                entity_id=report_id,
                actor_user_id=reviewer_id,
                actor_role="admin",
                details={"review_comments": review_comments},
                ip_address=ip_address,
                cur=cur,
            )
        return {"report_id": report_id, "status": target_state, "place_id": report.get("place_id")}

    ev_row = query_one(
        "SELECT COUNT(*) AS cnt FROM report_evidence WHERE community_report_id = %s",
        (report_id,),
    )
    has_attached_ev = bool(ev_row and int(ev_row["cnt"]) > 0)

    if decision == "flag_conflict":
        if report.get("place_id") and report.get("facility_id"):
            upsert_facility_observation(
                place_id=int(report["place_id"]),
                facility_id=int(report["facility_id"]),
                new_status="NOT VERIFIED",
                observation_source="admin_verified",
                reviewer_id=reviewer_id,
                contributor_id=int(report["submitted_by"]),
                evidence_summary=report.get("notes", "")[:480],
                observation_date=str(report["observation_date"]) if report.get("observation_date") else None,
                verification_notes=review_comments or "Flagged due to conflicting/ambiguous community evidence.",
                action_type="conflict_flagged",
                verification_method="conflict_review",
                confidence_level="conflicting",
                limitations_note=limitations_note or "Conflicting observations reported; reverted to NOT VERIFIED.",
                is_conflicting=True,
                conflict_notes=review_comments or report.get("notes", "")[:480],
                has_attached_evidence=has_attached_ev,
            )
        with db_transaction() as cur:
            cur.execute(
                """
                UPDATE community_reports
                SET status = 'approved', reviewed_by = %s, review_comments = %s, reviewed_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (reviewer_id, review_comments or "Confirmed conflict; facility flagged NOT VERIFIED.", report_id),
            )
            log_audit_event(
                action="community_report_conflict_flagged",
                entity_type="community_report",
                entity_id=report_id,
                actor_user_id=reviewer_id,
                actor_role="admin",
                details={"place_id": report.get("place_id"), "facility_id": report.get("facility_id")},
                ip_address=ip_address,
                cur=cur,
            )
        return {"report_id": report_id, "status": "approved", "conflict_flagged": True, "place_id": report.get("place_id")}

    new_report_status = "approved" if decision == "approve" else "rejected"
    created_place_id = None

    if decision == "approve":
        if report["report_type"] == "new_place":
            raw_json = report.get("proposed_place_json")
            place_data = json.loads(raw_json) if isinstance(raw_json, str) else (raw_json or {})
            ok_coords, lat, lon, err = validate_india_coordinates(
                place_data.get("latitude"), place_data.get("longitude")
            )
            if not ok_coords:
                raise ValueError(f"Cannot approve place with invalid coordinates: {err}")

            norm_state = normalize_state_name(place_data.get("state"))
            if not norm_state:
                raise ValueError("Cannot approve place without a valid Indian state or Union Territory.")

            cat_id = int(place_data.get("category_id"))
            subcat_id = int(place_data["subcategory_id"]) if place_data.get("subcategory_id") else None
            ds_id = _get_or_default_data_source("Community Contribution")
            source_lbl = place_data.get("source") or None

            with db_transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO places (
                        name, category_id, subcategory_id, address, locality, city, district, state,
                        pincode, latitude, longitude, record_origin, verification_status,
                        data_source_id, source_label, is_active, created_by
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'community_submission', 'unverified', %s, %s, 1, %s)
                    """,
                    (
                        place_data.get("name", "Unnamed Place").strip(),
                        cat_id,
                        subcat_id,
                        place_data.get("address"),
                        place_data.get("locality"),
                        place_data.get("city"),
                        place_data.get("district"),
                        norm_state,
                        place_data.get("pincode"),
                        lat,
                        lon,
                        ds_id,
                        source_lbl,
                        report["submitted_by"],
                    ),
                )
                created_place_id = cur.lastrowid
                cur.execute(
                    """
                    UPDATE community_reports
                    SET status = 'approved', place_id = %s, reviewed_by = %s,
                        review_comments = %s, reviewed_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (created_place_id, reviewer_id, review_comments, report_id),
                )
                cur.execute(
                    """
                    UPDATE report_evidence
                    SET place_id = %s,
                        review_status = CASE WHEN review_status = 'pending' THEN 'approved' ELSE review_status END,
                        reviewed_by = COALESCE(reviewed_by, %s),
                        reviewed_at = COALESCE(reviewed_at, CURRENT_TIMESTAMP)
                    WHERE community_report_id = %s
                    """,
                    (created_place_id, reviewer_id, report_id),
                )
                cur.execute(
                    """
                    INSERT INTO verification_history (
                        place_id, facility_id, previous_status, new_status, action_type,
                        source_reference, changed_by, reviewer_id, notes
                    )
                    VALUES (%s, NULL, NULL, 'NOT VERIFIED', 'place_approved', %s, %s, %s, %s)
                    """,
                    (
                        created_place_id,
                        f"community_report:{report_id}",
                        report["submitted_by"],
                        reviewer_id,
                        review_comments or "New place approved; all facilities start as NOT VERIFIED.",
                    ),
                )
                log_audit_event(
                    action="community_new_place_approved",
                    entity_type="place",
                    entity_id=created_place_id,
                    actor_user_id=reviewer_id,
                    actor_role="admin",
                    details={"report_id": report_id},
                    ip_address=ip_address,
                    cur=cur,
                )
            enqueue_place_research(created_place_id, trigger_source="community_submission")
            return {"report_id": report_id, "status": "approved", "place_id": created_place_id}

        # Facility-specific reports (observation, missing_info, accessibility_barrier, photo_evidence, incorrect_info, suggestion)
        target_status = (approved_status or report.get("proposed_status") or "").strip().upper()
        if report["report_type"] == "accessibility_observation":
            if not report.get("place_id") or not report.get("facility_id"):
                raise ValueError("Observation report must reference a valid place and facility.")
            if target_status not in ACCESSIBILITY_STATUSES:
                raise ValueError("Invalid proposed accessibility status.")

        if report.get("place_id") and report.get("facility_id") and target_status in ACCESSIBILITY_STATUSES:
            chosen_method = verification_method or (
                "photo_evidence_review" if has_attached_ev else "community_corroborated"
            )
            upsert_facility_observation(
                place_id=int(report["place_id"]),
                facility_id=int(report["facility_id"]),
                new_status=target_status,
                observation_source="community_approved",
                reviewer_id=reviewer_id,
                contributor_id=int(report["submitted_by"]),
                evidence_summary=report.get("notes", "")[:480],
                observation_date=str(report["observation_date"]) if report.get("observation_date") else None,
                verification_notes=review_comments or f"Approved from community {report['report_type']} report.",
                action_type=f"community_{report['report_type']}_approved",
                verification_method=chosen_method,
                confidence_level=confidence_level,
                limitations_note=limitations_note,
                is_conflicting=False,
                has_attached_evidence=has_attached_ev,
            )
        elif report["report_type"] == "incorrect_info" and report.get("place_id") and report.get("facility_id"):
            upsert_facility_observation(
                place_id=int(report["place_id"]),
                facility_id=int(report["facility_id"]),
                new_status="NOT VERIFIED",
                observation_source="admin_verified",
                reviewer_id=reviewer_id,
                contributor_id=int(report["submitted_by"]),
                evidence_summary=report.get("notes", "")[:480],
                verification_notes=review_comments or "Incorrect-info report confirmed; facility reset to NOT VERIFIED.",
                action_type="incorrect_info_confirmed",
                verification_method="conflict_review",
                confidence_level="conflicting",
                limitations_note=limitations_note or "Flagged due to reported inaccuracy; awaiting re-verification.",
                is_conflicting=True,
                conflict_notes=review_comments or report.get("notes", "")[:480],
                has_attached_evidence=has_attached_ev,
            )

    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE community_reports
            SET status = %s, reviewed_by = %s, review_comments = %s, reviewed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (new_report_status, reviewer_id, review_comments, report_id),
        )
        if decision == "approve" and has_attached_ev:
            cur.execute(
                """
                UPDATE report_evidence
                SET review_status = 'approved', reviewed_by = COALESCE(reviewed_by, %s),
                    reviewed_at = COALESCE(reviewed_at, CURRENT_TIMESTAMP)
                WHERE community_report_id = %s AND review_status = 'pending'
                """,
                (reviewer_id, report_id),
            )
        log_audit_event(
            action=f"community_report_{new_report_status}",
            entity_type="community_report",
            entity_id=report_id,
            actor_user_id=reviewer_id,
            actor_role="admin",
            details={"review_comments": review_comments},
            ip_address=ip_address,
            cur=cur,
        )
    return {"report_id": report_id, "status": new_report_status, "place_id": report.get("place_id")}


def moderate_institution_submission(
    submission_id: int,
    decision: str,
    reviewer_id: int,
    review_comments: str = "",
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """Moderate an institution submission cleanly."""
    if decision not in {"under_review", "more_info_needed", "approve", "reject"}:
        raise ValueError("Decision must be 'under_review', 'more_info_needed', 'approve', or 'reject'.")

    sub = query_one("SELECT * FROM institution_submissions WHERE id = %s", (submission_id,))
    if not sub:
        raise LookupError("Institution submission not found.")
    if sub["status"] not in {"pending", "under_review", "more_info_needed"}:
        raise ValueError(f"Submission is already '{sub['status']}'.")
    if decision in {"reject", "more_info_needed"} and len(review_comments.strip()) < 5:
        raise ValueError("Please provide clear review feedback (at least 5 characters).")

    if decision in {"under_review", "more_info_needed"}:
        with db_transaction() as cur:
            cur.execute(
                """
                UPDATE institution_submissions
                SET status = %s, reviewed_by = %s,
                    review_comments = COALESCE(NULLIF(%s, ''), review_comments),
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (decision, reviewer_id, review_comments.strip(), submission_id),
            )
            log_audit_event(
                action=f"institution_submission_{decision}",
                entity_type="institution_submission",
                entity_id=submission_id,
                actor_user_id=reviewer_id,
                actor_role="admin",
                details={"review_comments": review_comments},
                ip_address=ip_address,
                cur=cur,
            )
        return {"submission_id": submission_id, "status": decision, "place_id": sub.get("place_id")}

    new_status = "approved" if decision == "approve" else "rejected"
    payload = json.loads(sub["payload_json"]) if isinstance(sub["payload_json"], str) else (sub["payload_json"] or {})
    target_place_id = sub.get("place_id")

    if decision == "approve":
        if sub["submission_type"] == "new_place":
            ok_coords, lat, lon, err = validate_india_coordinates(payload.get("latitude"), payload.get("longitude"))
            if not ok_coords:
                raise ValueError(f"Invalid coordinates: {err}")
            norm_state = normalize_state_name(payload.get("state"))
            if not norm_state:
                raise ValueError("Invalid Indian state or UT.")
            ds_id = _get_or_default_data_source("Institution Submission")

            with db_transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO places (
                        name, category_id, subcategory_id, address, locality, city, district, state,
                        pincode, latitude, longitude, record_origin, verification_status,
                        data_source_id, is_active, created_by
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'institution_submission', 'unverified', %s, 1, %s)
                    """,
                    (
                        payload.get("name", "Institution Place").strip(),
                        int(payload["category_id"]),
                        int(payload["subcategory_id"]) if payload.get("subcategory_id") else None,
                        payload.get("address"),
                        payload.get("locality"),
                        payload.get("city"),
                        payload.get("district"),
                        norm_state,
                        payload.get("pincode"),
                        lat,
                        lon,
                        ds_id,
                        sub["submitted_by"],
                    ),
                )
                target_place_id = cur.lastrowid
                cur.execute(
                    "UPDATE report_evidence SET place_id = %s WHERE institution_submission_id = %s",
                    (target_place_id, submission_id),
                )
            enqueue_place_research(target_place_id, trigger_source="institution_submission")

        if target_place_id and isinstance(payload.get("facilities"), list):
            ev_row = query_one(
                "SELECT COUNT(*) AS cnt FROM report_evidence WHERE institution_submission_id = %s",
                (submission_id,),
            )
            has_inst_ev = bool(ev_row and int(ev_row["cnt"]) > 0)
            for fac_item in payload["facilities"]:
                fac_id = fac_item.get("facility_id")
                fac_status = fac_item.get("status", "NOT VERIFIED")
                if fac_id and fac_status in ACCESSIBILITY_STATUSES:
                    upsert_facility_observation(
                        place_id=int(target_place_id),
                        facility_id=int(fac_id),
                        new_status=fac_status,
                        observation_source="institution_approved",
                        reviewer_id=reviewer_id,
                        contributor_id=int(sub["submitted_by"]),
                        evidence_summary=fac_item.get("notes") or sub.get("notes"),
                        observation_date=fac_item.get("observation_date"),
                        verification_notes=review_comments or "Approved institution submission.",
                        action_type="institution_submission_approved",
                        verification_method="photo_evidence_review" if has_inst_ev else "institution_attestation",
                        confidence_level=fac_item.get("confidence_level"),
                        limitations_note=fac_item.get("limitations_note"),
                        has_attached_evidence=has_inst_ev,
                    )

    with db_transaction() as cur:
        cur.execute(
            """
            UPDATE institution_submissions
            SET status = %s, place_id = COALESCE(%s, place_id), reviewed_by = %s,
                review_comments = %s, reviewed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (new_status, target_place_id, reviewer_id, review_comments, submission_id),
        )
        if decision == "approve":
            cur.execute(
                """
                UPDATE report_evidence
                SET review_status = 'approved', reviewed_by = COALESCE(reviewed_by, %s),
                    reviewed_at = COALESCE(reviewed_at, CURRENT_TIMESTAMP)
                WHERE institution_submission_id = %s AND review_status = 'pending'
                """,
                (reviewer_id, submission_id),
            )
        log_audit_event(
            action=f"institution_submission_{new_status}",
            entity_type="institution_submission",
            entity_id=submission_id,
            actor_user_id=reviewer_id,
            actor_role="admin",
            details={"place_id": target_place_id, "review_comments": review_comments},
            ip_address=ip_address,
            cur=cur,
        )

    return {"submission_id": submission_id, "status": new_status, "place_id": target_place_id}
