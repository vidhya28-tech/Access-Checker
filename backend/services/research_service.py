"""Universal automatic accessibility research & background job orchestration for all Indian places."""

from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests
from flask import current_app

from backend.db import db_transaction, query_all, query_one
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints
from backend.services.website_extractor_service import extract_website_accessibility_evidence

logger = logging.getLogger(__name__)

# Bounded background worker suitable for Windows 11 / Intel i3 / 8GB RAM
_RESEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="access-research")

GOOGLE_PLACE_DETAIL_URL = "https://places.googleapis.com/v1/places"


def _compute_evidence_hash(
    place_id: int,
    facility_id: Optional[int],
    source_type: str,
    source_url: Optional[str],
    snippet: str,
) -> str:
    raw = f"{place_id}|{facility_id or 0}|{source_type}|{source_url or ''}|{' '.join(snippet.lower().split())[:180]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _osm_tag_polarity(raw_tags: Dict[str, str]) -> str:
    val = " ".join(str(v).lower() for v in raw_tags.values())
    if any(w in val for w in ("no", "0")):
        return "absent"
    if any(w in val for w in ("limited", "partial")):
        return "limited"
    if any(w in val for w in ("yes", "designated")) or any(v.isdigit() and int(v) > 0 for v in raw_tags.values()):
        return "present"
    return "uncertain"


def _insert_dedup_evidence(cur, place_id: int, fac_id: Optional[int], item: Dict[str, Any]) -> bool:
    ev_hash = _compute_evidence_hash(
        place_id,
        fac_id,
        item["source_type"],
        item.get("source_url"),
        item["evidence_snippet"],
    )
    cur.execute(
        "SELECT id FROM discovered_accessibility_evidence WHERE place_id = %s AND evidence_hash = %s",
        (place_id, ev_hash),
    )
    if cur.fetchone():
        return False

    cur.execute(
        """
        INSERT INTO discovered_accessibility_evidence (
            place_id, facility_id, evidence_hash, source_type, source_url, document_title,
            retrieval_date, document_date_hint, evidence_snippet, suggested_status,
            reported_polarity, confidence_note, review_status, is_conflicting
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'NOT VERIFIED', %s, %s, 'pending_review', 0)
        """,
        (
            place_id,
            fac_id,
            ev_hash,
            item["source_type"],
            (item.get("source_url") or "")[:500] or None,
            (item.get("document_title") or "")[:300] or None,
            item["retrieval_date"],
            item.get("document_date_hint"),
            item["evidence_snippet"],
            item.get("reported_polarity", "uncertain"),
            item["confidence_note"][:300],
        ),
    )
    return True


def _detect_and_flag_evidence_conflicts(cur, place_id: int) -> int:
    """Detect opposing polarities across discovered evidence or against verified observations."""
    cur.execute(
        """
        SELECT id, facility_id, reported_polarity, review_status
        FROM discovered_accessibility_evidence
        WHERE place_id = %s AND facility_id IS NOT NULL AND review_status IN ('pending_review', 'conflicting')
        """,
        (place_id,),
    )
    rows = list(cur.fetchall())
    by_fac: Dict[int, List[Dict[str, Any]]] = {}
    for r in rows:
        by_fac.setdefault(int(r["facility_id"]), []).append(r)

    cur.execute(
        "SELECT facility_id, status FROM facility_observations WHERE place_id = %s AND is_verified = 1",
        (place_id,),
    )
    verified_map = {int(r["facility_id"]): r["status"] for r in cur.fetchall()}

    flagged = 0
    for fac_id, fac_rows in by_fac.items():
        pols = {r["reported_polarity"] for r in fac_rows if r["reported_polarity"] in {"present", "absent", "limited"}}
        has_conflict = ("present" in pols and "absent" in pols)
        ver_status = verified_map.get(fac_id)
        if ver_status == "AVAILABLE" and "absent" in pols:
            has_conflict = True
        if ver_status == "UNAVAILABLE" and "present" in pols:
            has_conflict = True

        if has_conflict:
            for r in fac_rows:
                cur.execute(
                    """
                    UPDATE discovered_accessibility_evidence
                    SET is_conflicting = 1, review_status = 'conflicting',
                        confidence_note = 'Conflicting evidence across sources — moderator review required.'
                    WHERE id = %s
                    """,
                    (r["id"],),
                )
                flagged += 1
    return flagged


def _fetch_google_accessibility_hints(google_ext_id: str) -> List[Dict[str, Any]]:
    """Fetch permitted Google Places accessibilityOptions if API key is configured and place has google: ID."""
    api_key = current_app.config.get("GOOGLE_PLACES_API_KEY", "").strip()
    if not api_key or not google_ext_id.startswith("google:"):
        return []
    raw_id = google_ext_id.split("google:", 1)[1].strip()
    if not raw_id:
        return []
    retrieval_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        resp = requests.get(
            f"{GOOGLE_PLACE_DETAIL_URL}/{raw_id}",
            headers={
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "id,displayName,accessibilityOptions",
            },
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        opts = data.get("accessibilityOptions") or {}
        mapping = {
            "wheelchairAccessibleEntrance": "wheelchair-entrance",
            "wheelchairAccessibleRestroom": "accessible-toilets",
            "wheelchairAccessibleParking": "accessible-parking",
            "wheelchairAccessibleSeating": "accessible-seating",
        }
        items = []
        for g_key, fac_slug in mapping.items():
            if g_key in opts and isinstance(opts[g_key], bool):
                val = opts[g_key]
                items.append({
                    "facility_slug": fac_slug,
                    "source_type": "google_places",
                    "source_url": None,
                    "document_title": "Google Places Accessibility Options",
                    "retrieval_date": retrieval_date,
                    "document_date_hint": None,
                    "evidence_snippet": f"Google Places API reports {g_key}={val}. External metadata requires moderator verification.",
                    "reported_polarity": "present" if val else "absent",
                    "confidence_note": "Retrieved via official Google Places API; remains NOT VERIFIED until moderator review.",
                })
        return items
    except Exception:
        return []


def run_place_research(
    place_id: int,
    trigger_source: str = "discovery",
    force_refresh: bool = False,
    job_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Execute universal accessibility research across all permitted sources for a single place."""
    place = query_one("SELECT * FROM places WHERE id = %s AND is_active = 1", (place_id,))
    if not place:
        return {"place_id": place_id, "status": "failed", "error": "Place not found."}

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    with db_transaction() as cur:
        cur.execute("UPDATE places SET research_status = 'running' WHERE id = %s", (place_id,))
        if job_id:
            cur.execute(
                "UPDATE accessibility_research_jobs SET status = 'running', attempts = attempts + 1, started_at = %s WHERE id = %s",
                (now_str, job_id),
            )

    sources_checked: List[str] = []
    errors: List[str] = []
    collected: List[Dict[str, Any]] = []

    # 1. Extract OSM tag evidence from external_place_references
    ext_refs = query_all(
        "SELECT external_id, external_url, raw_tags_json, last_seen_at FROM external_place_references WHERE place_id = %s",
        (place_id,),
    )
    if ext_refs:
        sources_checked.append("openstreetmap_tags")
        for ref in ext_refs:
            hints = map_osm_tags_to_facility_hints(ref.get("raw_tags_json"))
            for slug, h in hints.items():
                snippet = f"OSM tags {json.dumps(h['raw_tags'])}: {h['interpretation']}"
                if h.get("description_note"):
                    snippet += f" ({h['description_note']})"
                collected.append({
                    "facility_slug": slug,
                    "source_type": "osm_tag",
                    "source_url": ref.get("external_url") or f"https://www.openstreetmap.org/{str(ref['external_id']).replace('osm:', '')}",
                    "document_title": f"OpenStreetMap Element ({ref['external_id']})",
                    "retrieval_date": str(ref.get("last_seen_at") or now_str)[:19],
                    "document_date_hint": None,
                    "evidence_snippet": snippet,
                    "reported_polarity": _osm_tag_polarity(h["raw_tags"]),
                    "confidence_note": h["limitation"],
                })
            if str(ref.get("external_id", "")).startswith("google:"):
                g_items = _fetch_google_accessibility_hints(str(ref["external_id"]))
                if g_items:
                    sources_checked.append("google_places_api")
                    collected.extend(g_items)

    # 2. Extract official website & PDF evidence if website is present
    if place.get("website"):
        sources_checked.append("official_website")
        timeout = int(current_app.config.get("WEBSITE_FETCH_TIMEOUT_SECONDS", 10))
        web_res = extract_website_accessibility_evidence(place["website"], timeout_seconds=timeout)
        if web_res.get("success"):
            collected.extend(web_res.get("evidence", []))
        elif web_res.get("error"):
            errors.append(f"website: {web_res['error']}")

    # 3. Map canonical facility IDs, deduplicate, and flag conflicts
    fac_rows = query_all("SELECT id, slug FROM accessibility_facilities")
    fac_map = {r["slug"]: r["id"] for r in fac_rows}

    inserted = 0
    conflicts_flagged = 0
    with db_transaction() as cur:
        for item in collected:
            fac_id = fac_map.get(item.get("facility_slug"))
            if _insert_dedup_evidence(cur, place_id, fac_id, item):
                inserted += 1
        conflicts_flagged = _detect_and_flag_evidence_conflicts(cur, place_id)

        final_status = "partial" if (errors and collected) else ("failed" if (errors and not collected and place.get("website")) else "completed")
        cur.execute(
            "UPDATE places SET research_status = %s, last_researched_at = CURRENT_TIMESTAMP WHERE id = %s",
            (final_status, place_id),
        )
        if job_id:
            cur.execute(
                """
                UPDATE accessibility_research_jobs
                SET status = %s, sources_checked_json = %s, evidence_found_count = %s,
                    error_message = %s, finished_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (
                    final_status,
                    json.dumps(sources_checked),
                    inserted,
                    "; ".join(errors)[:490] if errors else None,
                    job_id,
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO accessibility_research_jobs (
                    place_id, trigger_source, status, attempts, sources_checked_json,
                    evidence_found_count, error_message, started_at, finished_at
                )
                VALUES (%s, %s, %s, 1, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                """,
                (
                    place_id,
                    trigger_source,
                    final_status,
                    json.dumps(sources_checked),
                    inserted,
                    "; ".join(errors)[:490] if errors else None,
                    now_str,
                ),
            )

    return {
        "place_id": place_id,
        "status": final_status,
        "sources_checked": sources_checked,
        "evidence_inserted": inserted,
        "total_evidence_scanned": len(collected),
        "conflicts_flagged": conflicts_flagged,
        "errors": errors,
    }


def enqueue_place_research(
    place_id: int,
    trigger_source: str = "discovery",
    run_async: bool = True,
) -> Optional[int]:
    """Queue universal 14-facility accessibility research for a place and run asynchronously."""
    existing_active = query_one(
        """
        SELECT id FROM accessibility_research_jobs
        WHERE place_id = %s AND status IN ('queued', 'running')
        ORDER BY id DESC LIMIT 1
        """,
        (place_id,),
    )
    if existing_active:
        return int(existing_active["id"])

    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO accessibility_research_jobs (place_id, trigger_source, status)
            VALUES (%s, %s, 'queued')
            """,
            (place_id, trigger_source),
        )
        job_id = cur.lastrowid
        cur.execute("UPDATE places SET research_status = 'queued' WHERE id = %s", (place_id,))

    app_obj = current_app._get_current_object()
    if run_async and not app_obj.config.get("TESTING"):
        def _worker():
            with app_obj.app_context():
                try:
                    run_place_research(place_id, trigger_source=trigger_source, job_id=job_id)
                except Exception as exc:
                    logger.warning("Background research failed for place %s: %s", place_id, exc)
                    try:
                        with db_transaction() as c2:
                            c2.execute(
                                "UPDATE accessibility_research_jobs SET status = 'failed', error_message = %s, finished_at = CURRENT_TIMESTAMP WHERE id = %s",
                                (str(exc)[:490], job_id),
                            )
                            c2.execute("UPDATE places SET research_status = 'failed' WHERE id = %s", (place_id,))
                    except Exception:
                        pass

        _RESEARCH_EXECUTOR.submit(_worker)
    elif app_obj.config.get("SYNC_RESEARCH_IN_TESTS"):
        run_place_research(place_id, trigger_source=trigger_source, job_id=job_id)

    return job_id
