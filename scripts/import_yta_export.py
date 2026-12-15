"""Resumable importer for user-downloaded Yes to Access (YTA) CSV or JSON exports.

IMPORTANT: YTA bulk dataset exports require completing APD's Dataset Download Form
(https://yestoaccess.in/, Clauses 4.2-4.4) with real user details, organization,
purpose, and acceptance of YTA's Privacy Policy & APD Open Data Licence. This script
ONLY processes authorized export files already downloaded locally by the user.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from flask import has_app_context

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import db_transaction, query_all, query_one
from backend.services.yta_journey_service import (
    YTA_LOCATION_TYPE_TO_CATEGORY,
    compute_journey_obs_hash,
    map_yta_question_to_facility,
    normalize_journey_category,
)
from backend.utils.geo import (
    BoundaryIndex,
    haversine_km,
    normalize_karnataka_district,
    normalize_state_name,
    validate_india_coordinates,
)

YTA_DS_NAME = "Yes to Access Open Data Portal (APD)"
KGIS_DIST_GEOJSON = ROOT_DIR / "data" / "raw" / "boundaries" / "karnataka_districts_kgis.geojson"
CHECKPOINT_PATH = ROOT_DIR / "data" / "reports" / "yta_import_checkpoint.json"
REJECTED_CSV = ROOT_DIR / "data" / "reports" / "rejected" / "yta_rejected.csv"


def _norm_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _token_overlap(a: str, b: str) -> float:
    ta = {t for t in _norm_name(a).split() if len(t) >= 3}
    tb = {t for t in _norm_name(b).split() if len(t) >= 3}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(len(ta), len(tb))


def _parse_survey_date(raw_date: Any) -> Optional[str]:
    if not raw_date:
        return None
    s = str(raw_date).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else None


def extract_journey_items_from_record(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract all 5 journey category Q&A rows from either nested YTA JSON or flat CSV columns."""
    items: List[Dict[str, Any]] = []

    # 1. Nested YTA JSON (`aggregated_surveys` dict)
    agg = rec.get("aggregated_surveys")
    if isinstance(agg, str) and agg.strip().startswith("{"):
        try:
            agg = json.loads(agg)
        except Exception:
            agg = None

    if isinstance(agg, dict):
        for key, block in agg.items():
            parts = re.split(r"\s*-\s*", str(key), maxsplit=1)
            j_cat = normalize_journey_category(parts[0])
            subcat = parts[1].strip() if len(parts) > 1 else None
            if not j_cat or not isinstance(block, dict):
                continue
            survey = block.get("survey") or {}
            tpl = survey.get("survey_template") or {}
            questions = tpl.get("questions") or block.get("questions") or []
            if isinstance(questions, list):
                for q in questions:
                    if not isinstance(q, dict):
                        continue
                    q_text = str(q.get("text") or q.get("question") or "").strip()
                    if not q_text:
                        continue
                    ans = q.get("answer")
                    if isinstance(ans, bool):
                        ans_str = "Yes" if ans else "No"
                    elif ans is None or str(ans).strip() == "":
                        ans_str = None
                    else:
                        ans_str = str(ans).strip()[:490]
                    items.append(
                        {
                            "journey_category": j_cat,
                            "subcategory": subcat,
                            "raw_question_key": str(key)[:160],
                            "question_text": q_text[:490],
                            "answer_value": ans_str,
                        }
                    )

    # 2. Explicit `journey_observations` array
    if isinstance(rec.get("journey_observations"), list):
        for obs in rec["journey_observations"]:
            j_cat = normalize_journey_category(obs.get("journey_category") or obs.get("category"))
            q_text = str(obs.get("question_text") or obs.get("question") or "").strip()
            if not j_cat or not q_text:
                continue
            ans = obs.get("answer_value") if obs.get("answer_value") is not None else obs.get("answer")
            ans_str = ("Yes" if ans else "No") if isinstance(ans, bool) else (str(ans).strip()[:490] if ans not in (None, "") else None)
            items.append(
                {
                    "journey_category": j_cat,
                    "subcategory": obs.get("subcategory"),
                    "raw_question_key": obs.get("raw_question_key"),
                    "question_text": q_text[:490],
                    "answer_value": ans_str,
                }
            )

    # 3. Flat CSV column convention (`parking: ...`, `approach: ...`, `entrance: ...`, `internal_routes: ...`, `toilet: ...`)
    for col, val in rec.items():
        if col in {"aggregated_surveys", "journey_observations"}:
            continue
        m = re.match(r"^(parking|approach|entrance|internal[ _]?routes?|toilet)\s*[:\-_]\s*(.+)$", str(col).strip(), re.I)
        if not m:
            continue
        j_cat = normalize_journey_category(m.group(1))
        q_label = m.group(2).replace("_", " ").strip()
        if not j_cat or not q_label:
            continue
        ans_str = None if val is None or str(val).strip() == "" else str(val).strip()[:490]
        items.append(
            {
                "journey_category": j_cat,
                "subcategory": None,
                "raw_question_key": str(col)[:160],
                "question_text": q_label[:490],
                "answer_value": ans_str,
            }
        )

    return items


def _load_records(file_path: Path) -> List[Dict[str, Any]]:
    if not file_path.exists():
        raise FileNotFoundError(f"Authorized YTA export file not found: {file_path}")
    suf = file_path.suffix.lower()
    if suf == ".json":
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            return payload.get("results") or payload.get("data", {}).get("results") or []
        return []
    df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
    return df.to_dict(orient="records")


def import_yta_records(
    records: List[Dict[str, Any]],
    commit: bool = False,
    state_filter: Optional[str] = "Karnataka",
    resume_from: int = 0,
    source_file_label: str = "manual_yta_export",
    checkpoint_path: Optional[Path] = CHECKPOINT_PATH,
) -> Dict[str, Any]:
    """Validate, match conservatively, and idempotently import authorized YTA records."""
    dist_idx = BoundaryIndex.from_geojson(KGIS_DIST_GEOJSON, ("KGISDistrictName",))
    stats: Dict[str, Any] = {
        "total_input": len(records),
        "processed": 0,
        "valid_locations": 0,
        "matched_existing_places": 0,
        "new_places_created": 0,
        "observations_imported": 0,
        "evidence_queued": 0,
        "rejected": 0,
        "by_district": Counter(),
        "by_journey_category": Counter(),
    }
    rejected_rows: List[Dict[str, Any]] = []

    ctx_mgr = nullcontext() if has_app_context() else create_app().app_context()
    with ctx_mgr:
        cat_map = {r["slug"]: int(r["id"]) for r in query_all("SELECT id, slug FROM categories")}
        fac_map = {r["slug"]: int(r["id"]) for r in query_all("SELECT id, slug FROM accessibility_facilities WHERE is_active = 1")}
        ds_row = query_one("SELECT id FROM data_sources WHERE name = %s", (YTA_DS_NAME,))
        if not ds_row:
            raise RuntimeError("Yes to Access data source missing. Run scripts/apply_yta_journey_migration.py first.")
        yta_ds_id = int(ds_row["id"])

        for idx in range(max(0, resume_from), len(records)):
            rec = records[idx]
            stats["processed"] += 1
            ext_uuid = str(rec.get("uuid") or rec.get("id") or "").strip()
            name = " ".join(str(rec.get("name") or "").split())
            local_name = " ".join(str(rec.get("local_name") or "").split()) or None
            if not name or len(name) < 2 or not ext_uuid:
                stats["rejected"] += 1
                rejected_rows.append({"index": idx, "uuid": ext_uuid, "name": name, "reason": "missing_uuid_or_name"})
                continue

            ok_coord, lat_f, lon_f, err_coord = validate_india_coordinates(rec.get("latitude"), rec.get("longitude"))
            if not ok_coord or lat_f is None or lon_f is None:
                stats["rejected"] += 1
                rejected_rows.append({"index": idx, "uuid": ext_uuid, "name": name, "reason": err_coord})
                continue

            norm_state = normalize_state_name(rec.get("state"))
            if state_filter and norm_state != state_filter:
                stats["rejected"] += 1
                rejected_rows.append({"index": idx, "uuid": ext_uuid, "name": name, "reason": f"filtered_state_{norm_state}"})
                continue
            if not norm_state:
                stats["rejected"] += 1
                rejected_rows.append({"index": idx, "uuid": ext_uuid, "name": name, "reason": "invalid_state"})
                continue

            district = normalize_karnataka_district(rec.get("district")) if norm_state == "Karnataka" else (rec.get("district") or None)
            if norm_state == "Karnataka" and dist_idx.features:
                poly = dist_idx.find_match(lat_f, lon_f)
                if poly:
                    district = normalize_karnataka_district(poly["name"]) or district

            raw_loc_type = str(rec.get("location_type") or "Others").strip().lower()
            cat_slug, sub_slug = YTA_LOCATION_TYPE_TO_CATEGORY.get(raw_loc_type, ("other-public-places", None))
            cat_id = cat_map.get(cat_slug) or cat_map["other-public-places"]
            sub_id = cat_map.get(sub_slug or "")

            raw_audit = str(rec.get("audit_status") or "partial").strip().lower()
            survey_status = "completed" if raw_audit == "completed" else "partial"
            survey_date = _parse_survey_date(rec.get("survey_date") or rec.get("updated_at") or rec.get("created_at"))
            journey_items = extract_journey_items_from_record(rec)
            if not journey_items:
                survey_status = "partial"

            stats["valid_locations"] += 1
            if district:
                stats["by_district"][district] += 1
            for ji in journey_items:
                stats["by_journey_category"][ji["journey_category"]] += 1

            if not commit:
                continue

            ext_id = f"yta:{ext_uuid}"
            with db_transaction() as cur:
                # Step A: Safe entity matching: exact YTA UUID reference first
                cur.execute(
                    "SELECT place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                    (yta_ds_id, ext_id),
                )
                ref_hit = cur.fetchone()
                place_id: Optional[int] = int(ref_hit["place_id"]) if ref_hit else None

                # Step B: Safe spatial + strong name token overlap within ~80m in same district (never merge merely by name!)
                if place_id is None:
                    cur.execute(
                        """
                        SELECT id, name, district FROM places
                        WHERE is_active = 1 AND state = %s
                          AND latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s
                        LIMIT 25
                        """,
                        (norm_state, lat_f - 0.001, lat_f + 0.001, lon_f - 0.001, lon_f + 0.001),
                    )
                    for cand in cur.fetchall():
                        same_dist = not district or not cand.get("district") or cand["district"].lower() == district.lower()
                        if same_dist and _token_overlap(name, cand["name"]) >= 0.75:
                            cand_row = query_one("SELECT latitude, longitude FROM places WHERE id = %s", (cand["id"],))
                            if cand_row and haversine_km(lat_f, lon_f, float(cand_row["latitude"]), float(cand_row["longitude"])) <= 0.08:
                                place_id = int(cand["id"])
                                break

                if place_id is not None:
                    stats["matched_existing_places"] += 1
                    cur.execute(
                        """
                        UPDATE places
                        SET local_name = COALESCE(local_name, %s),
                            survey_status = CASE WHEN %s = 'completed' THEN 'completed' WHEN survey_status = 'none' THEN %s ELSE survey_status END,
                            last_survey_date = COALESCE(%s, last_survey_date)
                        WHERE id = %s
                        """,
                        (local_name, survey_status, survey_status, survey_date, place_id),
                    )
                else:
                    stats["new_places_created"] += 1
                    cur.execute(
                        """
                        INSERT INTO places (
                            name, local_name, category_id, subcategory_id, address, city, district, state,
                            latitude, longitude, record_origin, verification_status, survey_status, last_survey_date,
                            data_source_id, last_discovered_at, is_active
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, %s, %s, CURRENT_TIMESTAMP, 1)
                        """,
                        (
                            name[:255],
                            local_name[:255] if local_name else None,
                            cat_id,
                            sub_id,
                            (str(rec.get("address") or "")[:490] or None),
                            (str(rec.get("city") or district or "")[:120] or None),
                            district[:120] if district else None,
                            norm_state,
                            lat_f,
                            lon_f,
                            survey_status,
                            survey_date,
                            yta_ds_id,
                        ),
                    )
                    place_id = cur.lastrowid

                # Record YTA source reference idempotently
                cur.execute(
                    "SELECT id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                    (yta_ds_id, ext_id),
                )
                if not cur.fetchone():
                    meta_snapshot = {k: rec.get(k) for k in ("uuid", "id", "location_type", "audit_status", "created_at", "updated_at") if rec.get(k) is not None}
                    cur.execute(
                        """
                        INSERT INTO external_place_references (place_id, data_source_id, external_id, external_url, raw_tags_json)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (place_id, yta_ds_id, ext_id, "https://yestoaccess.in/", json.dumps(meta_snapshot, ensure_ascii=False)),
                    )

                # Step C: Insert journey observations (is_verified=0, deduped by observation_hash)
                for ji in journey_items:
                    mapped_slug = map_yta_question_to_facility(ji["journey_category"], ji["question_text"], ji.get("subcategory"))
                    mapped_fac_id = fac_map.get(mapped_slug) if mapped_slug else None
                    obs_hash = compute_journey_obs_hash(
                        place_id, yta_ds_id, ji["journey_category"], ji["question_text"], ji["answer_value"], survey_date
                    )
                    cur.execute(
                        "SELECT id FROM accessibility_journey_observations WHERE place_id = %s AND observation_hash = %s",
                        (place_id, obs_hash),
                    )
                    if cur.fetchone():
                        continue

                    obs_status = "unavailable" if not ji["answer_value"] else ("completed" if survey_status == "completed" else "partial")
                    cur.execute(
                        """
                        INSERT INTO accessibility_journey_observations (
                            place_id, data_source_id, external_record_id, observation_hash,
                            journey_category, subcategory, raw_question_key, question_text,
                            answer_value, mapped_facility_id, survey_status, survey_date, is_verified
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)
                        """,
                        (
                            place_id,
                            yta_ds_id,
                            ext_uuid[:190],
                            obs_hash,
                            ji["journey_category"],
                            ji.get("subcategory"),
                            ji.get("raw_question_key"),
                            ji["question_text"],
                            ji["answer_value"],
                            mapped_fac_id,
                            obs_status,
                            survey_date,
                        ),
                    )
                    stats["observations_imported"] += 1

                    if mapped_fac_id and ji["answer_value"]:
                        ev_snippet = f"[YTA {ji['journey_category']}] {ji['question_text']} -> {ji['answer_value']}"[:900]
                        ev_hash = compute_journey_obs_hash(
                            place_id, yta_ds_id, ji["journey_category"], ev_snippet, ji["answer_value"], survey_date
                        )
                        cur.execute(
                            "SELECT id FROM discovered_accessibility_evidence WHERE place_id = %s AND evidence_hash = %s",
                            (place_id, ev_hash),
                        )
                        if not cur.fetchone():
                            cur.execute(
                                """
                                INSERT INTO discovered_accessibility_evidence (
                                    place_id, facility_id, evidence_hash, source_type, source_url,
                                    document_title, document_date_hint, evidence_snippet, suggested_status,
                                    reported_polarity, confidence_note, review_status
                                )
                                VALUES (%s, %s, %s, 'yta_survey', %s, %s, %s, %s, 'NOT VERIFIED', 'uncertain', %s, 'pending_review')
                                """,
                                (
                                    place_id,
                                    mapped_fac_id,
                                    ev_hash,
                                    "https://yestoaccess.in/",
                                    f"Yes to Access Survey ({ji['journey_category']})",
                                    survey_date[:4] if survey_date else None,
                                    ev_snippet,
                                    "YTA crowdsourced survey response — pending moderator review (APD Open Data Licence).",
                                ),
                            )
                            stats["evidence_queued"] += 1

        if commit:
            with db_transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO dataset_import_batches (
                        data_source_id, dataset_name, file_path, downloaded_count, valid_count,
                        rejected_count, imported_count, status, notes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'completed', %s)
                    """,
                    (
                        yta_ds_id,
                        "Authorized YTA Export Import",
                        source_file_label[:490],
                        stats["processed"],
                        stats["valid_locations"],
                        stats["rejected"],
                        stats["new_places_created"] + stats["matched_existing_places"],
                        "Resumable YTA import; crowdsourced responses stored unverified under APD Open Data Licence.",
                    ),
                )

    if checkpoint_path and commit:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint_path.write_text(
            json.dumps(
                {
                    "last_completed_index": len(records) - 1,
                    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "source_file": source_file_label,
                    "valid_locations": stats["valid_locations"],
                    "observations_imported": stats["observations_imported"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    if rejected_rows:
        REJECTED_CSV.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rejected_rows).to_csv(REJECTED_CSV, index=False, encoding="utf-8")

    stats["by_district"] = dict(stats["by_district"])
    stats["by_journey_category"] = dict(stats["by_journey_category"])
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Import authorized user-downloaded Yes to Access CSV/JSON export.")
    parser.add_argument("--file", required=True, help="Path to authorized YTA CSV or JSON export file.")
    parser.add_argument("--state", default="Karnataka", help="Filter by Indian State (default Karnataka).")
    parser.add_argument("--resume-from", type=int, default=0, help="Record index to resume from.")
    parser.add_argument("--commit", action="store_true", help="Commit records to MySQL (default is dry-run).")
    args = parser.parse_args()

    fp = Path(args.file)
    records = _load_records(fp)
    res = import_yta_records(
        records,
        commit=args.commit,
        state_filter=args.state or None,
        resume_from=args.resume_from,
        source_file_label=str(fp),
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
