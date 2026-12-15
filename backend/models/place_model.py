"""Place, category, location, and accessibility observation models."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from backend.db import db_transaction, query_all, query_one
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints
from backend.services.yta_journey_service import JOURNEY_CATEGORIES, build_place_accessibility_journey
from backend.utils.constants import (
    ACCESSIBILITY_STATUSES,
    CONFIDENCE_LEVELS,
    EVIDENCE_MAX_AGE_DAYS,
    KARNATAKA_31_DISTRICTS,
    VERIFICATION_METHODS,
)
from backend.utils.geo import haversine_km, normalize_karnataka_district
from backend.utils.text_search import CITY_SYNONYMS, collapse_spaced_initials, extract_significant_tokens, matches_acronym_or_tokens


def list_categories() -> List[Dict[str, Any]]:
    rows = query_all(
        """
        SELECT id, slug, name, parent_id, description, sort_order
        FROM categories
        ORDER BY CASE WHEN parent_id IS NULL THEN 0 ELSE 1 END, sort_order ASC, name ASC
        """
    )
    parents: Dict[int, Dict[str, Any]] = {}
    tree: List[Dict[str, Any]] = []
    for row in rows:
        if row["parent_id"] is None:
            node = dict(row)
            node["subcategories"] = []
            parents[row["id"]] = node
            tree.append(node)
    for row in rows:
        if row["parent_id"] is not None and row["parent_id"] in parents:
            parents[row["parent_id"]]["subcategories"].append(dict(row))
    return tree


def list_facilities() -> List[Dict[str, Any]]:
    return query_all(
        "SELECT id, slug, name, description, sort_order FROM accessibility_facilities WHERE is_active = 1 ORDER BY sort_order ASC"
    )


def list_distinct_districts(state: Optional[str] = None) -> List[Dict[str, Any]]:
    if state:
        return query_all(
            """
            SELECT DISTINCT state, district
            FROM places
            WHERE is_active = 1 AND district IS NOT NULL AND district <> '' AND LOWER(state) = LOWER(%s)
            ORDER BY district ASC
            """,
            (state.strip(),),
        )
    return query_all(
        """
        SELECT DISTINCT state, district
        FROM places
        WHERE is_active = 1 AND district IS NOT NULL AND district <> ''
        ORDER BY state ASC, district ASC
        """
    )


def _build_place_filters(filters: Dict[str, Any]) -> Tuple[str, List[Any]]:
    clauses: List[str] = ["p.is_active = 1"]
    params: List[Any] = []

    q = (filters.get("q") or "").strip()
    if q:
        collapsed_q = collapse_spaced_initials(q)
        tokens = [t for t in extract_significant_tokens(q) if len(t) >= 3]
        phrase_clauses = []
        for variant in {q, collapsed_q}:
            like = f"%{variant}%"
            phrase_clauses.append(
                "(p.name LIKE %s OR p.address LIKE %s OR p.locality LIKE %s OR p.city LIKE %s OR COALESCE(p.website, '') LIKE %s)"
            )
            params.extend([like, like, like, like, like])

        # Multi-token AND match on longer words (e.g. 'Institute' AND 'Technology') to catch full institutional names
        if len(tokens) >= 2:
            tok_parts = []
            for tok in tokens[:4]:
                t_like = f"%{tok}%"
                tok_parts.append(
                    "(p.name LIKE %s OR COALESCE(p.address, '') LIKE %s OR COALESCE(p.city, '') LIKE %s OR COALESCE(p.district, '') LIKE %s OR COALESCE(p.website, '') LIKE %s)"
                )
                params.extend([t_like, t_like, t_like, t_like, t_like])
            phrase_clauses.append("(" + " AND ".join(tok_parts) + ")")

        clauses.append("(" + " OR ".join(phrase_clauses) + ")")

    state = (filters.get("state") or "").strip()
    if state:
        clauses.append("LOWER(p.state) = LOWER(%s)")
        params.append(state)

    district = (filters.get("district") or "").strip()
    if district:
        norm_dist = normalize_karnataka_district(district)
        if norm_dist and norm_dist.lower() != district.lower():
            clauses.append("(LOWER(p.district) = LOWER(%s) OR LOWER(p.district) = LOWER(%s))")
            params.extend([district, norm_dist])
        else:
            clauses.append("LOWER(p.district) = LOWER(%s)")
            params.append(district)

    city = (filters.get("city") or "").strip()
    if city:
        alt_city = CITY_SYNONYMS.get(city.lower())
        if alt_city:
            clauses.append("(LOWER(p.city) LIKE LOWER(%s) OR LOWER(p.city) LIKE LOWER(%s))")
            params.extend([f"%{city}%", f"%{alt_city}%"])
        else:
            clauses.append("LOWER(p.city) LIKE LOWER(%s)")
            params.append(f"%{city}%")

    category = (filters.get("category") or "").strip()
    if category:
        if category.isdigit():
            clauses.append("(p.category_id = %s OR p.subcategory_id = %s)")
            params.extend([int(category), int(category)])
        else:
            clauses.append("(c.slug = %s OR sc.slug = %s)")
            params.extend([category, category])

    record_origin = (filters.get("record_origin") or "").strip()
    if record_origin:
        clauses.append("p.record_origin = %s")
        params.append(record_origin)

    if str(filters.get("verified_only", "")).lower() in {"1", "true", "yes"}:
        clauses.append("p.verification_status = 'verified'")

    facility = (filters.get("facility") or "").strip()
    acc_status = (filters.get("status") or "").strip().upper()
    if facility and acc_status in {"AVAILABLE", "UNAVAILABLE", "NOT VERIFIED"}:
        if acc_status == "NOT VERIFIED":
            clauses.append(
                """
                (EXISTS (
                    SELECT 1 FROM facility_observations fo
                    JOIN accessibility_facilities af ON af.id = fo.facility_id
                    WHERE fo.place_id = p.id AND af.slug = %s AND fo.status = 'NOT VERIFIED'
                ) OR NOT EXISTS (
                    SELECT 1 FROM facility_observations fo
                    JOIN accessibility_facilities af ON af.id = fo.facility_id
                    WHERE fo.place_id = p.id AND af.slug = %s
                ))
                """
            )
            params.extend([facility, facility])
        else:
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM facility_observations fo
                    JOIN accessibility_facilities af ON af.id = fo.facility_id
                    WHERE fo.place_id = p.id AND af.slug = %s AND fo.status = %s
                )
                """
            )
            params.extend([facility, acc_status])
    elif facility:
        clauses.append(
            """
            EXISTS (
                SELECT 1 FROM facility_observations fo
                JOIN accessibility_facilities af ON af.id = fo.facility_id
                WHERE fo.place_id = p.id AND af.slug = %s AND fo.status = 'AVAILABLE'
            )
            """
        )
        params.append(facility)
    elif acc_status in {"AVAILABLE", "UNAVAILABLE"}:
        clauses.append(
            """
            EXISTS (
                SELECT 1 FROM facility_observations fo
                WHERE fo.place_id = p.id AND fo.status = %s
            )
            """
        )
        params.append(acc_status)
    elif acc_status == "NOT VERIFIED":
        clauses.append("p.verification_status <> 'verified'")

    survey_status = (filters.get("survey_status") or "").strip().lower()
    if survey_status in {"completed", "partial", "none"}:
        clauses.append("p.survey_status = %s")
        params.append(survey_status)

    date_from = (filters.get("date_from") or "").strip()
    if date_from:
        clauses.append("DATE(COALESCE(p.last_survey_date, p.last_discovered_at, p.updated_at)) >= %s")
        params.append(date_from[:10])

    date_to = (filters.get("date_to") or "").strip()
    if date_to:
        clauses.append("DATE(COALESCE(p.last_survey_date, p.last_discovered_at, p.updated_at)) <= %s")
        params.append(date_to[:10])

    return " AND ".join(clauses), params


def search_places(filters: Dict[str, Any], page: int = 1, page_size: int = 20) -> Dict[str, Any]:
    page = max(1, page)
    page_size = min(100, max(1, page_size))
    offset = (page - 1) * page_size

    where_sql, params = _build_place_filters(filters)

    sort_key = (filters.get("sort") or "updated_desc").strip()
    order_map = {
        "updated_desc": "p.updated_at DESC, p.id DESC",
        "name_asc": "p.name ASC, p.id ASC",
        "name_desc": "p.name DESC, p.id DESC",
        "verified_first": "CASE WHEN p.verification_status = 'verified' THEN 0 ELSE 1 END, p.updated_at DESC",
    }
    order_sql = order_map.get(sort_key, order_map["updated_desc"])

    count_sql = f"""
        SELECT COUNT(*) AS total
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        WHERE {where_sql}
    """
    total_row = query_one(count_sql, params)
    total = int(total_row["total"]) if total_row else 0

    rows_sql = f"""
        SELECT p.id, p.name, p.local_name, p.address, p.locality, p.city, p.district, p.state, p.pincode,
               p.website, p.phone, p.email, p.opening_hours, p.google_rating,
               p.latitude, p.longitude, p.record_origin, p.verification_status, p.dataset_verified_label,
               p.survey_status, p.last_survey_date,
               p.last_discovered_at, p.updated_at, c.slug AS category_slug, c.name AS category_name,
               sc.slug AS subcategory_slug, sc.name AS subcategory_name,
               COALESCE(p.source_label, ds.name) AS data_source_name, p.source_label,
               (SELECT COUNT(*) FROM facility_observations fo WHERE fo.place_id = p.id AND fo.status = 'AVAILABLE') AS available_count,
               (SELECT COUNT(*) FROM facility_observations fo WHERE fo.place_id = p.id AND fo.status = 'UNAVAILABLE') AS unavailable_count,
               (SELECT COUNT(*) FROM facility_observations fo WHERE fo.place_id = p.id AND fo.is_verified = 1) AS verified_facility_count,
               (SELECT COUNT(*) FROM accessibility_journey_observations ajo WHERE ajo.place_id = p.id) AS journey_observation_count
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        LEFT JOIN data_sources ds ON ds.id = p.data_source_id
        WHERE {where_sql}
        ORDER BY {order_sql}
        LIMIT %s OFFSET %s
    """
    rows = query_all(rows_sql, params + [page_size, offset])
    q_raw = (filters.get("q") or "").strip()
    for row in rows:
        row["latitude"] = float(row["latitude"])
        row["longitude"] = float(row["longitude"])
        if row.get("google_rating") is not None:
            row["google_rating"] = float(row["google_rating"])
        avail = int(row.get("available_count") or 0)
        unavail = int(row.get("unavailable_count") or 0)
        ver_fac = int(row.get("verified_facility_count") or 0)
        row["not_verified_count"] = max(0, 14 - avail - unavail)
        ds_label = str(row.get("data_source_name") or "")
        if ver_fac > 0 or row.get("verification_status") == "verified":
            row["origin_tier"] = "verified_accessibility"
        elif row.get("source_label") or "201" in ds_label or "Supplementary" in ds_label or "Yes to Access" in ds_label or avail > 0 or unavail > 0:
            row["origin_tier"] = "accessibility_dataset"
        else:
            row["origin_tier"] = "external_osm_discovery"

    # Prioritize exact/acronym matches when q is present (e.g. 'S J C Institute of Technology' -> SJCIT first)
    if q_raw and len(rows) > 1:
        rows.sort(
            key=lambda r: (
                0 if matches_acronym_or_tokens(q_raw, r["name"], r.get("website")) else 1,
            )
        )

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


def search_nearby_places(lat: float, lon: float, radius_km: float = 10.0, filters: Optional[Dict[str, Any]] = None, limit: int = 50) -> List[Dict[str, Any]]:
    """Find places within radius_km using bounding-box SQL pre-filter + exact Haversine distance."""
    radius_km = min(100.0, max(0.5, radius_km))
    lat_delta = radius_km / 111.0
    lon_delta = radius_km / max(20.0, 111.0 * 0.85)

    where_sql, params = _build_place_filters(filters or {})
    sql = f"""
        SELECT p.id, p.name, p.address, p.locality, p.city, p.district, p.state,
               p.latitude, p.longitude, p.record_origin, p.verification_status,
               c.slug AS category_slug, c.name AS category_name,
               sc.name AS subcategory_name,
               COALESCE(p.source_label, ds.name) AS data_source_name, p.source_label, p.dataset_verified_label
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        LEFT JOIN data_sources ds ON ds.id = p.data_source_id
        WHERE {where_sql}
          AND p.latitude BETWEEN %s AND %s
          AND p.longitude BETWEEN %s AND %s
        LIMIT 500
    """
    candidates = query_all(sql, params + [lat - lat_delta, lat + lat_delta, lon - lon_delta, lon + lon_delta])
    results: List[Dict[str, Any]] = []
    for row in candidates:
        plat = float(row["latitude"])
        plon = float(row["longitude"])
        dist = haversine_km(lat, lon, plat, plon)
        if dist <= radius_km:
            row["latitude"] = plat
            row["longitude"] = plon
            row["distance_km"] = round(dist, 2)
            results.append(row)
    results.sort(key=lambda r: r["distance_km"])
    return results[:limit]


def count_matching_places(filters: Dict[str, Any]) -> int:
    where_sql, params = _build_place_filters(filters)
    row = query_one(
        f"""
        SELECT COUNT(*) AS total
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        WHERE {where_sql}
        """,
        params,
    )
    return int(row["total"]) if row else 0


def get_map_markers(filters: Dict[str, Any], limit: int = 400) -> List[Dict[str, Any]]:
    where_sql, params = _build_place_filters(filters)
    sql = f"""
        SELECT p.id, p.name, p.local_name, p.city, p.district, p.state, p.latitude, p.longitude,
               p.record_origin, p.verification_status, p.survey_status, p.last_survey_date,
               c.slug AS category_slug, c.name AS category_name
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        WHERE {where_sql}
        ORDER BY CASE WHEN p.verification_status = 'verified' THEN 0 ELSE 1 END, p.updated_at DESC
        LIMIT %s
    """
    rows = query_all(sql, params + [min(1000, max(1, limit))])
    for r in rows:
        r["latitude"] = float(r["latitude"])
        r["longitude"] = float(r["longitude"])
        if r.get("last_survey_date") is not None:
            r["last_survey_date"] = str(r["last_survey_date"])
    return rows


def get_place_detail(place_id: int) -> Optional[Dict[str, Any]]:
    place = query_one(
        """
        SELECT p.*, c.slug AS category_slug, c.name AS category_name,
               sc.slug AS subcategory_slug, sc.name AS subcategory_name,
               COALESCE(p.source_label, ds.name) AS data_source_name,
               ds.name AS data_source_catalog_name, ds.organization AS data_source_org,
               ds.license_name AS data_source_license, ds.attribution_text AS data_source_attribution
        FROM places p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories sc ON sc.id = p.subcategory_id
        LEFT JOIN data_sources ds ON ds.id = p.data_source_id
        WHERE p.id = %s AND p.is_active = 1
        """,
        (place_id,),
    )
    if not place:
        return None
    place["latitude"] = float(place["latitude"])
    place["longitude"] = float(place["longitude"])
    if place.get("google_rating") is not None:
        place["google_rating"] = float(place["google_rating"])

    # Always return all 14 facilities; missing observations MUST remain 'NOT VERIFIED'
    all_facilities = list_facilities()
    obs_rows = query_all(
        """
        SELECT fo.*, af.slug AS facility_slug, af.name AS facility_name,
               cu.full_name AS contributor_name, ru.full_name AS reviewer_name
        FROM facility_observations fo
        JOIN accessibility_facilities af ON af.id = fo.facility_id
        LEFT JOIN users cu ON cu.id = fo.contributor_id
        LEFT JOIN users ru ON ru.id = fo.reviewer_id
        WHERE fo.place_id = %s
        """,
        (place_id,),
    )
    obs_by_facility = {row["facility_id"]: row for row in obs_rows}

    ext_refs = query_all(
        """
        SELECT epr.external_id, epr.external_url, epr.raw_tags_json, epr.last_seen_at,
               ds.name AS source_name, ds.license_name
        FROM external_place_references epr
        JOIN data_sources ds ON ds.id = epr.data_source_id
        WHERE epr.place_id = %s
        """,
        (place_id,),
    )
    merged_osm_hints: Dict[str, Dict[str, Any]] = {}
    for ref in ext_refs:
        hints = map_osm_tags_to_facility_hints(ref.get("raw_tags_json"))
        for slug, hint in hints.items():
            merged_osm_hints[slug] = hint

    provenance_labels = {
        "admin_verified": "Moderator-Verified Information",
        "institution_approved": "Official Institution-Provided Information (Moderator-Reviewed)",
        "community_approved": "Community-Submitted Observation (Moderator-Approved)",
        "external_dataset": "OSM-Reported Information (Unverified)",
    }

    discovered_rows = query_all(
        """
        SELECT de.id, de.facility_id, af.slug AS facility_slug, af.name AS facility_name,
               de.source_type, de.source_url, de.document_title, de.retrieval_date,
               de.document_date_hint, de.evidence_snippet, de.suggested_status,
               de.reported_polarity, de.confidence_note, de.review_status,
               de.is_conflicting, de.review_comments, de.reviewed_at
        FROM discovered_accessibility_evidence de
        LEFT JOIN accessibility_facilities af ON af.id = de.facility_id
        WHERE de.place_id = %s
        ORDER BY de.retrieval_date DESC, de.id DESC
        LIMIT 60
        """,
        (place_id,),
    )
    disc_by_fac: Dict[int, List[Dict[str, Any]]] = {}
    for de in discovered_rows:
        if de.get("facility_id"):
            disc_by_fac.setdefault(int(de["facility_id"]), []).append(de)

    source_type_names = {
        "osm_tag": "OpenStreetMap Tag (Unverified)",
        "google_places": "Google Places API (Unverified)",
        "official_website": "Official Institutional Website (Unverified)",
        "official_document": "Official Institutional Document / PDF (Unverified)",
    }

    facilities_matrix = []
    for fac in all_facilities:
        obs = obs_by_facility.get(fac["id"])
        osm_hint = merged_osm_hints.get(fac["slug"])
        fac_disc = disc_by_fac.get(fac["id"], [])
        primary_disc = fac_disc[0] if fac_disc else None
        disc_conflict = any(bool(d.get("is_conflicting")) or d.get("review_status") == "conflicting" for d in fac_disc)

        # Check outdated document hint on discovered evidence
        disc_outdated = False
        if primary_disc and primary_disc.get("document_date_hint"):
            try:
                if int(str(primary_disc["document_date_hint"])[:4]) <= date.today().year - 2:
                    disc_outdated = True
            except ValueError:
                pass

        if obs:
            obs_date_str = str(obs["observation_date"]) if obs["observation_date"] else None
            is_outdated = False
            if obs_date_str and obs["status"] in {"AVAILABLE", "UNAVAILABLE"}:
                try:
                    obs_d = datetime.strptime(obs_date_str[:10], "%Y-%m-%d").date()
                    if (date.today() - obs_d).days > EVIDENCE_MAX_AGE_DAYS:
                        is_outdated = True
                except ValueError:
                    pass

            confidence = obs.get("confidence_level") or ("verified_evidence" if obs["is_verified"] else "unverified")
            if is_outdated and confidence == "verified_evidence":
                confidence = "outdated"

            limitation = obs.get("limitations_note")
            if is_outdated:
                age_note = "Observation date is older than 24 months; re-verification recommended."
                limitation = f"{limitation} | {age_note}" if limitation else age_note

            is_conf = bool(obs.get("is_conflicting")) or disc_conflict
            if is_conf:
                display_label = "Conflicting evidence — Review required."
            elif is_outdated:
                display_label = "Evidence outdated — Review required."
            elif obs["status"] == "AVAILABLE" and obs["is_verified"]:
                display_label = "Verified available."
            elif obs["status"] == "UNAVAILABLE" and obs["is_verified"]:
                display_label = "Verified unavailable."
            elif obs["status"] in {"AVAILABLE", "UNAVAILABLE"}:
                display_label = "Reported / Pending Admin verification."
            elif fac_disc or osm_hint:
                display_label = "Evidence discovered — Pending verification."
            else:
                display_label = "No evidence found in available sources."

            facilities_matrix.append({
                "facility_id": fac["id"],
                "slug": fac["slug"],
                "name": fac["name"],
                "facility_name": fac["name"],
                "description": fac["description"],
                "status": obs["status"],
                "display_label": display_label,
                "is_verified": bool(obs["is_verified"]),
                "is_conflicting": is_conf,
                "conflict_notes": obs.get("conflict_notes"),
                "is_outdated": is_outdated,
                "observation_source": obs["observation_source"],
                "provenance_label": (
                    "User-Supplied Dataset (Pending Admin Review)"
                    if (obs["observation_source"] == "external_dataset" and not obs["is_verified"])
                    else (
                        "Curated / Dataset Observation"
                        if obs["observation_source"] == "external_dataset"
                        else provenance_labels.get(obs["observation_source"], obs["observation_source"])
                    )
                ),
                "evidence_source": (
                    place.get("source_label")
                    or provenance_labels.get(obs["observation_source"], obs["observation_source"])
                ),
                "source_url": obs["evidence_url"] or (primary_disc.get("source_url") if primary_disc else None),
                "retrieval_date": str(primary_disc["retrieval_date"]) if primary_disc else str(obs["created_at"]),
                "evidence_date": obs_date_str or (primary_disc.get("document_date_hint") if primary_disc else None),
                "discovered_information": primary_disc["evidence_snippet"] if primary_disc else (osm_hint["interpretation"] if osm_hint else "Verified observation recorded."),
                "evidence_description": obs["evidence_summary"] or (primary_disc["evidence_snippet"] if primary_disc else None),
                "moderator_review_status": "conflicting" if is_conf else ("approved" if obs["is_verified"] else "not_reviewed"),
                "verification_method": obs.get("verification_method"),
                "confidence_level": confidence,
                "limitations_note": limitation,
                "evidence_summary": obs["evidence_summary"],
                "evidence_url": obs["evidence_url"],
                "observation_date": obs_date_str,
                "contributor_name": obs["contributor_name"],
                "reviewer_name": obs["reviewer_name"],
                "reviewed_at": str(obs["reviewed_at"]) if obs["reviewed_at"] else None,
                "last_verified_date": str(obs["reviewed_at"]) if (obs["is_verified"] and obs["reviewed_at"]) else None,
                "verification_notes": obs["verification_notes"],
                "osm_tag_hint": osm_hint,
                "discovered_evidence_items": fac_disc,
                "updated_at": str(obs["updated_at"]),
            })
        else:
            has_any_disc = bool(fac_disc or osm_hint)
            if disc_conflict:
                display_label = "Conflicting evidence — Review required."
                mod_status = "conflicting"
            elif disc_outdated:
                display_label = "Evidence outdated — Review required."
                mod_status = primary_disc["review_status"] if primary_disc else "pending_review"
            elif has_any_disc:
                display_label = "Evidence discovered — Pending verification."
                mod_status = primary_disc["review_status"] if primary_disc else "pending_review"
            else:
                display_label = "No evidence found in available sources."
                mod_status = "not_reviewed"

            disc_source = (
                source_type_names.get(primary_disc["source_type"], primary_disc["source_type"])
                if primary_disc
                else ("OpenStreetMap Tag (Unverified)" if osm_hint else "None")
            )
            disc_info = (
                primary_disc["evidence_snippet"]
                if primary_disc
                else (osm_hint["interpretation"] if osm_hint else "No evidence found in available sources.")
            )
            disc_desc = (
                primary_disc["confidence_note"]
                if primary_disc
                else (
                    osm_hint["limitation"]
                    if osm_hint
                    else "Missing evidence does NOT mean this facility is absent or unavailable."
                )
            )
            disc_url = (
                primary_disc.get("source_url")
                if primary_disc
                else (ext_refs[0].get("external_url") if (osm_hint and ext_refs) else None)
            )

            facilities_matrix.append({
                "facility_id": fac["id"],
                "slug": fac["slug"],
                "name": fac["name"],
                "facility_name": fac["name"],
                "description": fac["description"],
                "status": "NOT VERIFIED",
                "display_label": display_label,
                "is_verified": False,
                "is_conflicting": disc_conflict,
                "conflict_notes": "Conflicting information found across sources; moderator review required." if disc_conflict else None,
                "is_outdated": disc_outdated,
                "observation_source": primary_disc["source_type"] if primary_disc else ("external_dataset" if osm_hint else None),
                "provenance_label": disc_source if has_any_disc else "No Verified Observation",
                "evidence_source": disc_source,
                "source_url": disc_url,
                "retrieval_date": str(primary_disc["retrieval_date"]) if primary_disc else (str(ext_refs[0]["last_seen_at"]) if (osm_hint and ext_refs) else None),
                "evidence_date": primary_disc.get("document_date_hint") if primary_disc else None,
                "discovered_information": disc_info,
                "evidence_description": disc_desc,
                "moderator_review_status": mod_status,
                "verification_method": None,
                "confidence_level": "conflicting" if disc_conflict else ("outdated" if disc_outdated else "unverified"),
                "limitations_note": disc_desc,
                "evidence_summary": disc_info if has_any_disc else None,
                "evidence_url": disc_url,
                "observation_date": None,
                "contributor_name": None,
                "reviewer_name": None,
                "reviewed_at": None,
                "last_verified_date": None,
                "verification_notes": "No moderator-approved verification recorded yet.",
                "osm_tag_hint": osm_hint,
                "discovered_evidence_items": fac_disc,
                "updated_at": None,
            })

    place["facilities"] = facilities_matrix
    place["verified_facility_count"] = sum(1 for f in facilities_matrix if f.get("is_verified"))
    place["has_verified_accessibility"] = place["verified_facility_count"] > 0
    place["has_any_facility_observations"] = any(f.get("status") in {"AVAILABLE", "UNAVAILABLE"} for f in facilities_matrix)
    journey_rows = query_all(
        """
        SELECT ajo.*, ds.name AS source_name, af.slug AS mapped_facility_slug, af.name AS mapped_facility_name
        FROM accessibility_journey_observations ajo
        JOIN data_sources ds ON ds.id = ajo.data_source_id
        LEFT JOIN accessibility_facilities af ON af.id = ajo.mapped_facility_id
        WHERE ajo.place_id = %s
        ORDER BY ajo.id ASC
        """,
        (place_id,),
    )
    journey_sections, journey_status_label = build_place_accessibility_journey(
        journey_rows,
        place_survey_status=str(place.get("survey_status") or "none"),
    )
    place["accessibility_journey"] = journey_sections
    place["survey_status_label"] = journey_status_label
    place["osm_tag_hints"] = list(merged_osm_hints.values())
    place["external_references"] = ext_refs
    place["discovered_evidence"] = discovered_rows
    place["latest_research_job"] = query_one(
        """
        SELECT id, trigger_source, status, attempts, sources_checked_json,
               evidence_found_count, error_message, started_at, finished_at
        FROM accessibility_research_jobs
        WHERE place_id = %s
        ORDER BY id DESC LIMIT 1
        """,
        (place_id,),
    )

    place["approved_community_reports"] = query_all(
        """
        SELECT cr.id, cr.report_type, cr.proposed_status, cr.observation_date, cr.notes,
               cr.reviewed_at, cr.review_comments, af.name AS facility_name, u.full_name AS contributor_name
        FROM community_reports cr
        LEFT JOIN accessibility_facilities af ON af.id = cr.facility_id
        JOIN users u ON u.id = cr.submitted_by
        WHERE cr.place_id = %s AND cr.status = 'approved'
        ORDER BY cr.reviewed_at DESC, cr.created_at DESC
        LIMIT 25
        """,
        (place_id,),
    )

    place["evidence_files"] = query_all(
        """
        SELECT id, file_name, stored_path, mime_type, caption, review_status, created_at
        FROM report_evidence
        WHERE place_id = %s AND review_status IN ('approved', 'pending')
        ORDER BY CASE WHEN review_status = 'approved' THEN 0 ELSE 1 END, created_at DESC
        LIMIT 20
        """,
        (place_id,),
    )

    place["verification_history"] = query_all(
        """
        SELECT vh.id, vh.previous_status, vh.new_status, vh.action_type, vh.verification_method,
               vh.confidence_level, vh.source_reference, vh.evidence_reference,
               vh.notes, vh.created_at, af.name AS facility_name,
               cu.full_name AS changed_by_name, ru.full_name AS reviewer_name
        FROM verification_history vh
        LEFT JOIN accessibility_facilities af ON af.id = vh.facility_id
        LEFT JOIN users cu ON cu.id = vh.changed_by
        LEFT JOIN users ru ON ru.id = vh.reviewer_id
        WHERE vh.place_id = %s
        ORDER BY vh.created_at DESC
        LIMIT 50
        """,
        (place_id,),
    )

    return place


def upsert_facility_observation(
    place_id: int,
    facility_id: int,
    new_status: str,
    observation_source: str,
    reviewer_id: int,
    contributor_id: Optional[int] = None,
    evidence_summary: Optional[str] = None,
    evidence_url: Optional[str] = None,
    observation_date: Optional[str] = None,
    verification_notes: Optional[str] = None,
    action_type: str = "admin_verification",
    verification_method: str = "admin_site_audit",
    confidence_level: Optional[str] = None,
    limitations_note: Optional[str] = None,
    is_conflicting: bool = False,
    conflict_notes: Optional[str] = None,
    has_attached_evidence: bool = False,
) -> None:
    """Update authoritative facility observation and record immutable verification history.

    Enforces strict verification policy:
    - External OSM tags cannot directly verify AVAILABLE or UNAVAILABLE.
    - AVAILABLE and UNAVAILABLE require traceable evidence, verification_method, and reviewer approval.
    - Conflicting observations are forced to NOT VERIFIED and flagged for moderator review.
    """
    if new_status not in ACCESSIBILITY_STATUSES:
        raise ValueError("Invalid accessibility status.")
    if observation_source == "external_dataset" and new_status in {"AVAILABLE", "UNAVAILABLE"}:
        raise ValueError("External OSM datasets cannot directly produce AVAILABLE or UNAVAILABLE statuses.")
    if verification_method not in VERIFICATION_METHODS:
        raise ValueError(f"Invalid verification_method. Allowed: {', '.join(VERIFICATION_METHODS)}")

    if is_conflicting:
        new_status = "NOT VERIFIED"
        confidence_level = "conflicting"

    has_traceable_evidence = bool(
        (evidence_summary and len(evidence_summary.strip()) >= 5)
        or (evidence_url and evidence_url.strip())
        or has_attached_evidence
    )
    if new_status in {"AVAILABLE", "UNAVAILABLE"}:
        if not has_traceable_evidence:
            raise ValueError(
                "Traceable evidence (evidence summary >= 5 chars, URL, or attached photo) is required "
                "before marking a facility AVAILABLE or UNAVAILABLE."
            )
        if not reviewer_id:
            raise ValueError("Moderator approval (reviewer_id) is required.")
        if not observation_date:
            observation_date = date.today().isoformat()

    if confidence_level is None:
        confidence_level = "verified_evidence" if new_status in {"AVAILABLE", "UNAVAILABLE"} else "unverified"
    if confidence_level not in CONFIDENCE_LEVELS:
        raise ValueError(f"Invalid confidence_level. Allowed: {', '.join(CONFIDENCE_LEVELS)}")

    with db_transaction() as cur:
        cur.execute(
            "SELECT status FROM facility_observations WHERE place_id = %s AND facility_id = %s",
            (place_id, facility_id),
        )
        existing = cur.fetchone()
        prev_status = existing["status"] if existing else "NOT VERIFIED"
        is_verified = 1 if (new_status in {"AVAILABLE", "UNAVAILABLE"} and not is_conflicting) else 0
        conflict_flag = 1 if is_conflicting else 0

        if existing:
            cur.execute(
                """
                UPDATE facility_observations
                SET status = %s, observation_source = %s, verification_method = %s,
                    confidence_level = %s, evidence_summary = %s, evidence_url = %s,
                    observation_date = %s, contributor_id = COALESCE(%s, contributor_id),
                    reviewer_id = %s, reviewed_at = CURRENT_TIMESTAMP,
                    verification_notes = %s, limitations_note = %s,
                    is_verified = %s, is_conflicting = %s, conflict_notes = %s
                WHERE place_id = %s AND facility_id = %s
                """,
                (
                    new_status,
                    observation_source,
                    verification_method,
                    confidence_level,
                    evidence_summary,
                    evidence_url,
                    observation_date,
                    contributor_id,
                    reviewer_id,
                    verification_notes,
                    limitations_note,
                    is_verified,
                    conflict_flag,
                    conflict_notes,
                    place_id,
                    facility_id,
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO facility_observations (
                    place_id, facility_id, status, observation_source, verification_method,
                    confidence_level, evidence_summary, evidence_url, observation_date,
                    contributor_id, reviewer_id, reviewed_at, verification_notes,
                    limitations_note, is_verified, is_conflicting, conflict_notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s, %s, %s, %s, %s)
                """,
                (
                    place_id,
                    facility_id,
                    new_status,
                    observation_source,
                    verification_method,
                    confidence_level,
                    evidence_summary,
                    evidence_url,
                    observation_date,
                    contributor_id,
                    reviewer_id,
                    verification_notes,
                    limitations_note,
                    is_verified,
                    conflict_flag,
                    conflict_notes,
                ),
            )

        cur.execute(
            """
            INSERT INTO verification_history (
                place_id, facility_id, previous_status, new_status, action_type,
                verification_method, confidence_level, source_reference, evidence_reference,
                changed_by, reviewer_id, notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                place_id,
                facility_id,
                prev_status,
                new_status,
                action_type,
                verification_method,
                confidence_level,
                observation_source,
                (evidence_url or evidence_summary or "")[:490] or None,
                contributor_id or reviewer_id,
                reviewer_id,
                verification_notes,
            ),
        )

        # Update place-level verification_status based on verified observations
        cur.execute(
            "SELECT COUNT(*) AS cnt FROM facility_observations WHERE place_id = %s AND is_verified = 1 AND is_conflicting = 0",
            (place_id,),
        )
        cnt_row = cur.fetchone()
        place_ver_status = "verified" if (cnt_row and int(cnt_row["cnt"]) > 0) else "unverified"
        cur.execute("UPDATE places SET verification_status = %s WHERE id = %s", (place_ver_status, place_id))


def get_karnataka_coverage_stats() -> Dict[str, Any]:
    """Compute live MySQL statistics for Karnataka district, category, facility, evidence, and source coverage."""
    tot_row = query_one(
        "SELECT COUNT(*) AS total, SUM(CASE WHEN verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_places FROM places WHERE is_active = 1 AND state = 'Karnataka'"
    )
    total_ka = int((tot_row or {}).get("total") or 0)
    verified_places = int((tot_row or {}).get("verified_places") or 0)

    raw_dist_rows = query_all(
        """
        SELECT district,
               COUNT(*) AS cnt,
               SUM(CASE WHEN verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_cnt
        FROM places
        WHERE is_active = 1 AND state = 'Karnataka' AND district IS NOT NULL AND district <> ''
        GROUP BY district
        """
    )
    dist_map: Dict[str, Dict[str, int]] = {d: {"place_count": 0, "verified_count": 0} for d in KARNATAKA_31_DISTRICTS}
    for row in raw_dist_rows:
        canon = normalize_karnataka_district(row["district"]) or row["district"]
        if canon not in dist_map:
            dist_map[canon] = {"place_count": 0, "verified_count": 0}
        dist_map[canon]["place_count"] += int(row["cnt"] or 0)
        dist_map[canon]["verified_count"] += int(row["verified_cnt"] or 0)

    district_counts = [
        {"district": d, "place_count": dist_map[d]["place_count"], "verified_count": dist_map[d]["verified_count"]}
        for d in sorted(dist_map.keys())
    ]
    districts_covered = sum(1 for item in district_counts if item["place_count"] > 0)

    cat_rows = query_all(
        """
        SELECT c.id, c.slug, c.name,
               COUNT(p.id) AS place_count,
               SUM(CASE WHEN p.verification_status = 'verified' THEN 1 ELSE 0 END) AS verified_count
        FROM categories c
        LEFT JOIN places p ON p.category_id = c.id AND p.is_active = 1 AND p.state = 'Karnataka'
        WHERE c.parent_id IS NULL
        GROUP BY c.id, c.slug, c.name
        ORDER BY c.sort_order ASC, c.name ASC
        """
    )
    category_counts = [
        {
            "id": int(r["id"]),
            "slug": r["slug"],
            "name": r["name"],
            "place_count": int(r["place_count"] or 0),
            "verified_count": int(r["verified_count"] or 0),
        }
        for r in cat_rows
    ]

    fac_obs_rows = query_all(
        """
        SELECT af.id, af.slug, af.name,
               SUM(CASE WHEN fo.status = 'AVAILABLE' AND fo.is_verified = 1 THEN 1 ELSE 0 END) AS available_count,
               SUM(CASE WHEN fo.status = 'UNAVAILABLE' AND fo.is_verified = 1 THEN 1 ELSE 0 END) AS unavailable_count,
               SUM(CASE WHEN fo.is_verified = 1 THEN 1 ELSE 0 END) AS verified_count
        FROM accessibility_facilities af
        LEFT JOIN (
            SELECT fo2.facility_id, fo2.status, fo2.is_verified
            FROM facility_observations fo2
            JOIN places p ON p.id = fo2.place_id
            WHERE p.is_active = 1 AND p.state = 'Karnataka'
        ) fo ON fo.facility_id = af.id
        WHERE af.is_active = 1
        GROUP BY af.id, af.slug, af.name
        ORDER BY af.sort_order ASC
        """
    )
    fac_ev_rows = query_all(
        """
        SELECT de.facility_id,
               COUNT(*) AS total_evidence,
               SUM(CASE WHEN de.review_status = 'pending_review' THEN 1 ELSE 0 END) AS pending_review,
               SUM(CASE WHEN de.review_status = 'conflicting' OR de.is_conflicting = 1 THEN 1 ELSE 0 END) AS conflicting
        FROM discovered_accessibility_evidence de
        JOIN places p ON p.id = de.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka' AND de.facility_id IS NOT NULL
        GROUP BY de.facility_id
        """
    )
    fac_ev_map = {int(r["facility_id"]): r for r in fac_ev_rows}
    facility_verification_stats = []
    for r in fac_obs_rows:
        fid = int(r["id"])
        verified_cnt = int(r["verified_count"] or 0)
        ev = fac_ev_map.get(fid, {})
        facility_verification_stats.append(
            {
                "id": fid,
                "slug": r["slug"],
                "name": r["name"],
                "available_count": int(r["available_count"] or 0),
                "unavailable_count": int(r["unavailable_count"] or 0),
                "verified_count": verified_cnt,
                "not_verified_count": max(0, total_ka - verified_cnt),
                "discovered_evidence_count": int(ev.get("total_evidence") or 0),
                "pending_evidence_count": int(ev.get("pending_review") or 0),
                "conflicting_evidence_count": int(ev.get("conflicting") or 0),
            }
        )

    ev_status_rows = query_all(
        """
        SELECT de.review_status, COUNT(*) AS cnt
        FROM discovered_accessibility_evidence de
        JOIN places p ON p.id = de.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka'
        GROUP BY de.review_status
        """
    )
    ev_src_rows = query_all(
        """
        SELECT de.source_type, COUNT(*) AS cnt
        FROM discovered_accessibility_evidence de
        JOIN places p ON p.id = de.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka'
        GROUP BY de.source_type
        """
    )
    ev_status_map = {r["review_status"]: int(r["cnt"] or 0) for r in ev_status_rows}
    ev_total = sum(ev_status_map.values())

    ds_rows = query_all(
        """
        SELECT ds.id, ds.name, ds.organization, ds.source_url, ds.license_name, ds.source_type,
               COUNT(p.id) AS place_count,
               MAX(COALESCE(p.last_discovered_at, p.updated_at, p.created_at)) AS last_updated
        FROM data_sources ds
        JOIN places p ON p.data_source_id = ds.id AND p.is_active = 1 AND p.state = 'Karnataka'
        GROUP BY ds.id, ds.name, ds.organization, ds.source_url, ds.license_name, ds.source_type
        ORDER BY place_count DESC
        """
    )
    last_row = query_one(
        "SELECT MAX(COALESCE(last_researched_at, last_discovered_at, updated_at, created_at)) AS last_update FROM places WHERE is_active = 1 AND state = 'Karnataka'"
    )
    last_batch_row = query_one("SELECT MAX(created_at) AS last_batch_at FROM dataset_import_batches WHERE status = 'completed'")
    last_ts = (last_row or {}).get("last_update") or (last_batch_row or {}).get("last_batch_at")
    if isinstance(last_ts, (datetime, date)):
        last_ts = last_ts.isoformat()

    # Survey Journey Analytics (5 journey categories + completed/partial/none counts)
    surv_row = query_one(
        """
        SELECT
            SUM(CASE WHEN survey_status = 'completed' THEN 1 ELSE 0 END) AS completed_journeys,
            SUM(CASE WHEN survey_status = 'partial' THEN 1 ELSE 0 END) AS partial_journeys,
            SUM(CASE WHEN survey_status = 'none' OR survey_status IS NULL THEN 1 ELSE 0 END) AS no_survey_locations
        FROM places
        WHERE is_active = 1 AND state = 'Karnataka'
        """
    )
    jcat_rows = query_all(
        """
        SELECT ajo.journey_category,
               COUNT(*) AS obs_count,
               SUM(CASE WHEN ajo.answer_value IS NOT NULL AND ajo.answer_value <> '' THEN 1 ELSE 0 END) AS answered_count
        FROM accessibility_journey_observations ajo
        JOIN places p ON p.id = ajo.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka'
        GROUP BY ajo.journey_category
        """
    )
    jcat_map = {r["journey_category"]: r for r in jcat_rows}
    obs_by_journey_category = [
        {
            "journey_category": jcat,
            "observation_count": int((jcat_map.get(jcat) or {}).get("obs_count") or 0),
            "answered_count": int((jcat_map.get(jcat) or {}).get("answered_count") or 0),
        }
        for jcat in JOURNEY_CATEGORIES
    ]
    recent_survey_rows = query_all(
        """
        SELECT p.last_survey_date AS survey_date, COUNT(*) AS places_surveyed
        FROM places p
        WHERE p.is_active = 1 AND p.state = 'Karnataka' AND p.last_survey_date IS NOT NULL
        GROUP BY p.last_survey_date
        ORDER BY p.last_survey_date DESC
        LIMIT 14
        """
    )

    # Source-specific coverage breakdown across Karnataka
    src_cov_row = query_one(
        """
        SELECT
            SUM(CASE WHEN ds.name LIKE 'OpenStreetMap%%' THEN 1 ELSE 0 END) AS osm_places,
            SUM(CASE WHEN ds.name LIKE 'Karnataka State Remote Sensing%%' THEN 1 ELSE 0 END) AS kgis_places,
            SUM(CASE WHEN ds.name LIKE 'Yes to Access%%' THEN 1 ELSE 0 END) AS yta_places,
            SUM(CASE WHEN p.record_origin = 'community_submission' THEN 1 ELSE 0 END) AS community_places
        FROM places p
        LEFT JOIN data_sources ds ON ds.id = p.data_source_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka'
        """
    )
    yta_ref_cnt = query_one(
        """
        SELECT COUNT(DISTINCT er.place_id) AS cnt
        FROM external_place_references er
        JOIN data_sources ds ON ds.id = er.data_source_id
        JOIN places p ON p.id = er.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka' AND ds.name LIKE 'Yes to Access%%'
        """
    )
    web_research_cnt = query_one(
        """
        SELECT COUNT(DISTINCT de.place_id) AS cnt
        FROM discovered_accessibility_evidence de
        JOIN places p ON p.id = de.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka' AND de.source_type IN ('official_website', 'official_document')
        """
    )
    comm_obs_cnt = query_one(
        """
        SELECT COUNT(DISTINCT cr.place_id) AS cnt
        FROM community_reports cr
        JOIN places p ON p.id = cr.place_id
        WHERE p.is_active = 1 AND p.state = 'Karnataka'
        """
    )

    return {
        "state": "Karnataka",
        "total_karnataka_places": total_ka,
        "verified_places": verified_places,
        "districts_covered": districts_covered,
        "total_official_districts": len(KARNATAKA_31_DISTRICTS),
        "district_counts": district_counts,
        "category_counts": category_counts,
        "facility_verification_stats": facility_verification_stats,
        "survey_analytics": {
            "total_locations": total_ka,
            "completed_journeys": int((surv_row or {}).get("completed_journeys") or 0),
            "partial_journeys": int((surv_row or {}).get("partial_journeys") or 0),
            "no_survey_locations": int((surv_row or {}).get("no_survey_locations") or 0),
            "total_journey_observations": sum(x["observation_count"] for x in obs_by_journey_category),
            "observations_by_journey_category": obs_by_journey_category,
            "recent_survey_activity": [
                {"survey_date": str(r["survey_date"]), "places_surveyed": int(r["places_surveyed"] or 0)}
                for r in recent_survey_rows
            ],
            "analytics_note": "Recorded accessibility journeys reflect contributor/community survey entries and are distinct from moderator-verified accessibility compliance.",
        },
        "source_specific_coverage": {
            "existing_access_checker_osm": int((src_cov_row or {}).get("osm_places") or 0),
            "karnataka_kgis_government": int((src_cov_row or {}).get("kgis_places") or 0),
            "yta_records": int((yta_ref_cnt or {}).get("cnt") or 0),
            "official_source_research_places": int((web_research_cnt or {}).get("cnt") or 0),
            "community_submitted_places": int((src_cov_row or {}).get("community_places") or 0) + int((comm_obs_cnt or {}).get("cnt") or 0),
        },
        "evidence_summary": {
            "total_discovered_evidence": ev_total,
            "pending_review": ev_status_map.get("pending_review", 0),
            "approved": ev_status_map.get("approved", 0),
            "rejected": ev_status_map.get("rejected", 0),
            "conflicting": ev_status_map.get("conflicting", 0),
            "by_source_type": {r["source_type"]: int(r["cnt"] or 0) for r in ev_src_rows},
        },
        "data_sources": [
            {
                **r,
                "place_count": int(r["place_count"] or 0),
                "last_updated": r["last_updated"].isoformat() if isinstance(r["last_updated"], (datetime, date)) else str(r["last_updated"] or ""),
            }
            for r in ds_rows
        ],
        "last_successful_update": str(last_ts or ""),
    }
