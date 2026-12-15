"""Prepare, validate, deduplicate, and dry-run verify the 3 recommended Karnataka datasets.

STRICT SAFETY:
- Read-only queries (SELECT only) against live MySQL `access_checker`.
- Zero INSERT, UPDATE, DELETE, DROP, TRUNCATE, or ALTER statements.
- Never modifies original source files on Desktop.
- Never infers accessibility from ordinary place inventory data; keeps all
  accessibility statuses strictly NOT VERIFIED.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import query_all
from backend.utils.geo import (
    BoundaryIndex,
    haversine_km,
    normalize_karnataka_district,
    validate_india_coordinates,
)

DESKTOP_DIR = Path(r"C:\Users\vidhy\Desktop\AccessChecker_Datasets")
NIC_PATH = DESKTOP_DIR / "INDIA_HEALTH_FACILITIES_NIC.geojson"
HOTOSM_PATH = DESKTOP_DIR / "hotosm_ind_education_facilities_polygons_geojson.geojson"
OSM_HEALTH_ZIP_PATH = DESKTOP_DIR / "osm-healthcare-2026-11-27.geojson.zip"

KGIS_DIST_GEOJSON = ROOT_DIR / "data" / "raw" / "boundaries" / "karnataka_districts_kgis.geojson"
OUT_DIR = ROOT_DIR / "data" / "processed" / "karnataka_2026_prep"

# Loose Karnataka bbox (degrees) for fast O(1) prefilter before polygon containment
KA_LAT_MIN, KA_LAT_MAX = 11.4, 18.6
KA_LON_MIN, KA_LON_MAX = 73.9, 78.7

BOGUS_NAMES = {
    "ff", "test", "testing", "sample", "na", "n/a", "none", "null", "xxx",
    "abc", "qwerty", "unknown", "unnamed", "nil", "-", "--", ".",
}

GENERIC_STOPWORDS = {
    "government", "govt", "private", "public", "primary", "high", "higher",
    "secondary", "senior", "junior", "school", "college", "university",
    "hospital", "clinic", "centre", "center", "health", "medical", "sub",
    "phc", "chc", "sce", "sc", "tho", "dho", "phu", "uphc", "ufwc", "uchc",
    "rh", "fwc", "24x7", "24", "7", "care", "rural",
    "institute", "institution", "karnataka", "bengaluru", "bangalore",
    "new", "old", "the", "of", "and", "for", "in", "at", "shri", "sri",
    "smt", "dr", "st", "vidyalaya", "academy", "education", "educational",
    "society", "trust",
}

DS_NIC = "Data.gov.in Open Government Data"
DS_OSM = "OpenStreetMap Overpass API"


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    return " ".join(str(val).strip().split())


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _meaningful_tokens(norm_name: str) -> set[str]:
    return {t for t in norm_name.split() if len(t) >= 2 and t not in GENERIC_STOPWORDS}


def _stem_text(norm_name: str) -> str:
    toks = [t for t in norm_name.split() if t not in GENERIC_STOPWORDS]
    return " ".join(toks) if toks else norm_name


def _polygon_centroid(geometry: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Return (lat, lon) centroid using shoelace outer-ring area (largest polygon)."""
    if not geometry:
        return None
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if not coords:
        return None

    if gtype == "Point":
        return (float(coords[1]), float(coords[0]))

    rings: List[List[List[float]]] = []
    if gtype == "Polygon":
        if coords and coords[0]:
            rings.append(coords[0])
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly and poly[0]:
                rings.append(poly[0])
    if not rings:
        return None

    best_ring = max(rings, key=len)
    if len(best_ring) < 3:
        lons = [p[0] for p in best_ring]
        lats = [p[1] for p in best_ring]
        return (sum(lats) / len(lats), sum(lons) / len(lons))

    area2 = 0.0
    cx = 0.0
    cy = 0.0
    n = len(best_ring)
    for i in range(n):
        x0, y0 = best_ring[i][0], best_ring[i][1]
        x1, y1 = best_ring[(i + 1) % n][0], best_ring[(i + 1) % n][1]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross

    if abs(area2) > 1e-12:
        return (cy / (3.0 * area2), cx / (3.0 * area2))

    lons = [p[0] for p in best_ring]
    lats = [p[1] for p in best_ring]
    return (sum(lats) / len(lats), sum(lons) / len(lons))


def _is_valid_place_name(name: str) -> Optional[str]:
    if not name or len(name) < 2:
        return "missing_or_short_name"
    low = name.lower()
    if low in BOGUS_NAMES or low.isdigit():
        return "placeholder_or_bogus_name"
    if len(name) < 3 and not any(ch.isalpha() for ch in name):
        return "invalid_short_name"
    return None


def _classify_nic_health(props: Dict[str, Any]) -> Tuple[str, str]:
    ftype = _clean_text(props.get("type")).upper()
    layer = _clean_text(props.get("layer")).lower()
    if ftype in {"PHC", "CHC"} or "primary_health" in layer or "community_health" in layer:
        return ("healthcare", "primary-health-centres")
    if ftype in {"DH", "SDH", "DHO", "THO", "MC"} or "hospital" in layer:
        return ("healthcare", "hospitals")
    return ("healthcare", "medical-centres")


def _classify_hotosm_education(props: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    amenity = _clean_text(props.get("amenity")).lower()
    building = _clean_text(props.get("building")).lower()

    if amenity in {"school", "kindergarten", "childcare"}:
        return ("education", "schools")
    if amenity == "college":
        return ("education", "colleges")
    if amenity == "university":
        return ("education", "universities")
    if amenity in {"research_institute", "training", "music_school", "language_school", "driving_school"}:
        return ("education", "training-centres")
    if not amenity:
        if building in {"school", "kindergarten"}:
            return ("education", "schools")
        if building == "college":
            return ("education", "colleges")
        if building == "university":
            return ("education", "universities")
        return ("education", "educational-institutions")
    return None


def _classify_osm_healthcare(props: Dict[str, Any]) -> Tuple[str, str]:
    fclass = _clean_text(props.get("fclass")).lower()
    if fclass == "clinic":
        return ("healthcare", "clinics")
    return ("healthcare", "hospitals")


def _match_candidate(
    cand: Dict[str, Any],
    seen_ext_keys: Dict[Tuple[str, str], Dict[str, Any]],
    seen_osm_ids: Dict[str, Dict[str, Any]],
    spatial_grid: Dict[Tuple[int, int], List[Dict[str, Any]]],
    name_dist_index: Dict[Tuple[str, str], List[Dict[str, Any]]],
) -> Tuple[str, Optional[Dict[str, Any]], Optional[float], str]:
    """Classify candidate as 'unique', 'exact_duplicate', 'probable_duplicate', or 'conflict'."""
    ds_ext_key = (cand["data_source"], cand["external_id"])
    if ds_ext_key in seen_ext_keys:
        ref = seen_ext_keys[ds_ext_key]
        d = haversine_km(cand["latitude"], cand["longitude"], ref["lat"], ref["lon"]) * 1000.0
        return ("exact_duplicate", ref, round(d, 1), "exact_external_id")

    raw_osm_id = cand.get("_raw_osm_id")
    if raw_osm_id and raw_osm_id in seen_osm_ids:
        ref = seen_osm_ids[raw_osm_id]
        d = haversine_km(cand["latitude"], cand["longitude"], ref["lat"], ref["lon"]) * 1000.0
        return ("exact_duplicate", ref, round(d, 1), "exact_osm_id_match")

    lat = cand["latitude"]
    lon = cand["longitude"]
    norm = cand["_norm_name"]
    stem = cand["_stem"]
    toks = cand["_tokens"]
    cand_cat = cand["category_slug"]
    c_lat = int(lat * 100)
    c_lon = int(lon * 100)

    best_probable: Optional[Tuple[Dict[str, Any], float, str]] = None
    best_conflict: Optional[Tuple[Dict[str, Any], float, str]] = None

    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for ref in spatial_grid.get((c_lat + dx, c_lon + dy), []):
                ref_cat = ref.get("category_slug") or ""
                if cand_cat != ref_cat and "other-public-places" not in (cand_cat, ref_cat):
                    continue

                dist_km = haversine_km(lat, lon, ref["lat"], ref["lon"])
                dist_m = dist_km * 1000.0
                if dist_m > 150.0:
                    continue

                onorm = ref["norm_name"]
                ostem = ref["stem"]
                if dist_m <= 50.0 and (norm == onorm or (len(stem) >= 4 and stem == ostem)):
                    return ("exact_duplicate", ref, round(dist_m, 1), "exact_name_within_50m")

                # Check probable duplicate signals within 150m in the same category
                sub_match = (
                    (min(len(norm), len(onorm)) >= 6 and (norm in onorm or onorm in norm))
                    or (min(len(stem), len(ostem)) >= 4 and (stem in ostem or ostem in stem))
                )
                otoks = ref["tokens"]
                union = toks | otoks
                inter = toks & otoks
                jacc = (len(inter) / len(union)) if union else 0.0
                seq = max(
                    SequenceMatcher(None, norm, onorm).ratio(),
                    SequenceMatcher(None, stem.replace(" ", ""), ostem.replace(" ", "")).ratio()
                    if min(len(stem), len(ostem)) >= 4 else 0.0,
                )

                if sub_match or jacc >= 0.50 or seq >= 0.72:
                    reason = (
                        "substring_within_150m"
                        if sub_match
                        else ("token_overlap_within_150m" if jacc >= 0.50 else "fuzzy_name_within_150m")
                    )
                    if best_probable is None or dist_m < best_probable[1]:
                        best_probable = (ref, round(dist_m, 1), reason)
                elif dist_m <= 50.0:
                    # Same category very close point (<=50m) with clearly different name
                    if best_conflict is None or dist_m < best_conflict[1]:
                        best_conflict = (ref, round(dist_m, 1), "close_coords_within_50m_different_name")

    if best_probable:
        return ("probable_duplicate", best_probable[0], best_probable[1], best_probable[2])

    # Also check same exact substantive name in same category & district with distant coordinates (0.15km..2.5km)
    if len(norm) >= 10 and len(norm.split()) >= 2:
        for ref in name_dist_index.get((cand["district"], norm), []):
            if cand_cat != (ref.get("category_slug") or ""):
                continue
            dist_m = haversine_km(lat, lon, ref["lat"], ref["lon"]) * 1000.0
            if 150.0 < dist_m <= 2500.0:
                if best_conflict is None or dist_m < best_conflict[1]:
                    best_conflict = (ref, round(dist_m, 1), "same_name_same_district_coord_offset_150m_2500m")

    if best_conflict:
        return ("conflict", best_conflict[0], best_conflict[1], best_conflict[2])

    return ("unique", None, None, "")


def _register_entry(
    entry: Dict[str, Any],
    seen_ext_keys: Dict[Tuple[str, str], Dict[str, Any]],
    seen_osm_ids: Dict[str, Dict[str, Any]],
    spatial_grid: Dict[Tuple[int, int], List[Dict[str, Any]]],
    name_dist_index: Dict[Tuple[str, str], List[Dict[str, Any]]],
) -> None:
    if entry.get("data_source") and entry.get("external_id"):
        seen_ext_keys[(entry["data_source"], entry["external_id"])] = entry
    if entry.get("raw_osm_id"):
        seen_osm_ids[entry["raw_osm_id"]] = entry
    cell = (int(entry["lat"] * 100), int(entry["lon"] * 100))
    spatial_grid[cell].append(entry)
    name_dist_index[(entry["district"], entry["norm_name"])].append(entry)


def _format_match_row(cand: Dict[str, Any], ref: Dict[str, Any], dist_m: Optional[float], reason: str) -> Dict[str, Any]:
    return {
        "candidate_dataset": cand["source_dataset"],
        "candidate_external_id": cand["external_id"],
        "candidate_name": cand["name"],
        "candidate_district": cand["district"],
        "candidate_category": f"{cand['category_slug']}/{cand['subcategory_slug']}",
        "candidate_lat": cand["latitude"],
        "candidate_lon": cand["longitude"],
        "matched_origin": ref["origin"],
        "matched_db_place_id": ref.get("place_id") or "",
        "matched_external_id": ref.get("external_id") or "",
        "matched_name": ref["name"],
        "matched_district": ref["district"],
        "matched_lat": ref["lat"],
        "matched_lon": ref["lon"],
        "distance_meters": dist_m if dist_m is not None else "",
        "match_reason": reason,
    }


def _export_fields(cand: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": cand["name"],
        "local_name": cand.get("local_name") or "",
        "category_slug": cand["category_slug"],
        "subcategory_slug": cand["subcategory_slug"],
        "address": cand["address"],
        "locality": cand.get("locality") or "",
        "city": cand.get("city") or "",
        "district": cand["district"],
        "state": "Karnataka",
        "pincode": cand.get("pincode") or "",
        "latitude": cand["latitude"],
        "longitude": cand["longitude"],
        "data_source": cand["data_source"],
        "external_id": cand["external_id"],
        "external_url": cand.get("external_url") or "",
        "source_dataset": cand["source_dataset"],
        "source_organization": cand["source_organization"],
        "license_name": cand["license_name"],
        "attribution_text": cand["attribution_text"],
        "snapshot_or_reference_date": cand["snapshot_or_reference_date"],
        "record_origin": "external_dataset",
        "verification_status": "unverified",
        "accessibility_default_status": "NOT VERIFIED",
        "raw_tags_json": cand["raw_tags_json"],
    }


def run_preparation() -> Dict[str, Any]:
    for required_file in (NIC_PATH, HOTOSM_PATH, OSM_HEALTH_ZIP_PATH, KGIS_DIST_GEOJSON):
        if not required_file.exists():
            raise FileNotFoundError(f"Required input file not found: {required_file}")

    dist_idx = BoundaryIndex.from_geojson(KGIS_DIST_GEOJSON, ("KGISDistrictName",))
    if not dist_idx.features:
        raise RuntimeError(f"Failed to load Karnataka district polygons from {KGIS_DIST_GEOJSON}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Strictly READ-ONLY inspection of live MySQL schema, taxonomy, places, and external IDs
    app = create_app()
    with app.app_context():
        cat_rows = query_all("SELECT id, slug, name, parent_id FROM categories")
        cat_slugs = {r["slug"]: r["id"] for r in cat_rows}
        ds_rows = query_all("SELECT id, name, license_name, attribution_text FROM data_sources")
        ds_map = {r["name"]: r for r in ds_rows}

        db_places = query_all(
            "SELECT p.id, p.name, c.slug AS category_slug, p.district, p.state, p.latitude, p.longitude "
            "FROM places p JOIN categories c ON c.id = p.category_id WHERE p.is_active = 1"
        )
        db_ext_refs = query_all(
            "SELECT er.place_id, ds.name AS ds_name, er.external_id "
            "FROM external_place_references er "
            "JOIN data_sources ds ON ds.id = er.data_source_id"
        )

    if DS_NIC not in ds_map or DS_OSM not in ds_map:
        raise RuntimeError("Required seeded data_sources missing in live MySQL.")

    seen_ext_keys: Dict[Tuple[str, str], Dict[str, Any]] = {}
    seen_osm_ids: Dict[str, Dict[str, Any]] = {}
    spatial_grid: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    name_dist_index: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)

    place_by_id: Dict[int, Dict[str, Any]] = {}
    for p in db_places:
        lat_f = float(p["latitude"])
        lon_f = float(p["longitude"])
        norm = _norm_key(p["name"])
        dist_clean = normalize_karnataka_district(p["district"]) or _clean_text(p["district"])
        entry = {
            "origin": "mysql_existing_place",
            "place_id": int(p["id"]),
            "external_id": "",
            "data_source": "",
            "raw_osm_id": "",
            "category_slug": p["category_slug"],
            "name": p["name"],
            "norm_name": norm,
            "stem": _stem_text(norm),
            "tokens": _meaningful_tokens(norm),
            "district": dist_clean,
            "lat": lat_f,
            "lon": lon_f,
        }
        place_by_id[int(p["id"])] = entry
        if (p["state"] == "Karnataka") or (KA_LAT_MIN <= lat_f <= KA_LAT_MAX and KA_LON_MIN <= lon_f <= KA_LON_MAX):
            cell = (int(lat_f * 100), int(lon_f * 100))
            spatial_grid[cell].append(entry)
            name_dist_index[(dist_clean, norm)].append(entry)

    for er in db_ext_refs:
        pid = int(er["place_id"])
        p_entry = place_by_id.get(pid)
        if not p_entry:
            continue
        ext_id = er["external_id"]
        if not p_entry["external_id"]:
            p_entry["external_id"] = ext_id
            p_entry["data_source"] = er["ds_name"]
        seen_ext_keys[(er["ds_name"], ext_id)] = p_entry
        if ext_id.startswith("osm:"):
            parts = ext_id.split("/", 1)
            if len(parts) == 2 and parts[1].isdigit():
                seen_osm_ids[parts[1]] = p_entry

    # 2. Parse and filter each dataset cleanly in strict deterministic order:
    #    (1) NIC Health  (official govt layer)
    #    (2) OSM Healthcare 2026-11-27 (.geojson.zip only)
    #    (3) HOTOSM India Education Polygons (named KA features only)
    dataset_stats: Dict[str, Dict[str, Any]] = {}
    ready_by_ds: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    exact_dups: List[Dict[str, Any]] = []
    prob_dups: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    rejected_rows: List[Dict[str, Any]] = []

    def handle_candidate(ds_key: str, cand: Dict[str, Any]) -> None:
        cat_ok = cand["category_slug"] in cat_slugs
        subcat_ok = (not cand.get("subcategory_slug")) or (cand["subcategory_slug"] in cat_slugs)
        if not (cat_ok and subcat_ok):
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"]["unmapped_category_slug"] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": cand["external_id"],
                "name": cand["name"],
                "district": cand["district"],
                "latitude": cand["latitude"],
                "longitude": cand["longitude"],
                "reason": "unmapped_category_slug",
            })
            return

        status, ref, dist_m, reason = _match_candidate(
            cand, seen_ext_keys, seen_osm_ids, spatial_grid, name_dist_index
        )
        if status == "exact_duplicate":
            dataset_stats[ds_key]["exact_duplicates"] += 1
            if ref and str(ref.get("origin", "")).startswith("mysql"):
                dataset_stats[ds_key]["exact_dup_vs_mysql"] += 1
            else:
                dataset_stats[ds_key]["exact_dup_cross_dataset"] += 1
            exact_dups.append(_format_match_row(cand, ref, dist_m, reason))
        elif status == "probable_duplicate":
            dataset_stats[ds_key]["probable_duplicates"] += 1
            if ref and str(ref.get("origin", "")).startswith("mysql"):
                dataset_stats[ds_key]["prob_dup_vs_mysql"] += 1
            else:
                dataset_stats[ds_key]["prob_dup_cross_dataset"] += 1
            prob_dups.append(_format_match_row(cand, ref, dist_m, reason))
        elif status == "conflict":
            dataset_stats[ds_key]["conflicts"] += 1
            if ref and str(ref.get("origin", "")).startswith("mysql"):
                dataset_stats[ds_key]["conflict_vs_mysql"] += 1
            else:
                dataset_stats[ds_key]["conflict_cross_dataset"] += 1
            conflicts.append(_format_match_row(cand, ref, dist_m, reason))
        else:
            dataset_stats[ds_key]["new_unique_ready"] += 1
            exported = _export_fields(cand)
            ready_by_ds[ds_key].append(exported)
            reg = {
                "origin": f"prepared:{ds_key}",
                "place_id": "",
                "external_id": cand["external_id"],
                "data_source": cand["data_source"],
                "raw_osm_id": cand.get("_raw_osm_id") or "",
                "category_slug": cand["category_slug"],
                "name": cand["name"],
                "norm_name": cand["_norm_name"],
                "stem": cand["_stem"],
                "tokens": cand["_tokens"],
                "district": cand["district"],
                "lat": cand["latitude"],
                "lon": cand["longitude"],
            }
            _register_entry(reg, seen_ext_keys, seen_osm_ids, spatial_grid, name_dist_index)

    def init_stat() -> Dict[str, Any]:
        return {
            "source_records": 0,
            "outside_karnataka": 0,
            "karnataka_scope_records": 0,
            "rejected": 0,
            "rejection_reasons": Counter(),
            "valid_karnataka_candidates": 0,
            "exact_duplicates": 0,
            "exact_dup_vs_mysql": 0,
            "exact_dup_cross_dataset": 0,
            "probable_duplicates": 0,
            "prob_dup_vs_mysql": 0,
            "prob_dup_cross_dataset": 0,
            "conflicts": 0,
            "conflict_vs_mysql": 0,
            "conflict_cross_dataset": 0,
            "new_unique_ready": 0,
        }

    # ---- DATASET 1: INDIA_HEALTH_FACILITIES_NIC.geojson ----
    ds_key = "nic_health"
    dataset_stats[ds_key] = init_stat()
    with NIC_PATH.open("r", encoding="utf-8") as fh:
        nic_data = json.load(fh)

    for feat in nic_data.get("features") or []:
        dataset_stats[ds_key]["source_records"] += 1
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") or []
        state_prop = _clean_text(props.get("state"))
        if not coords or len(coords) < 2:
            if state_prop.upper() == "KARNATAKA":
                dataset_stats[ds_key]["karnataka_scope_records"] += 1
                dataset_stats[ds_key]["rejected"] += 1
                dataset_stats[ds_key]["rejection_reasons"]["missing_coordinates"] += 1
                rejected_rows.append({
                    "dataset": ds_key,
                    "external_id": f"nic:{props.get('layer')}:{props.get('source_id')}",
                    "name": _clean_text(props.get("name")),
                    "district": _clean_text(props.get("district")),
                    "latitude": "",
                    "longitude": "",
                    "reason": "missing_coordinates",
                })
            else:
                dataset_stats[ds_key]["outside_karnataka"] += 1
            continue

        lon_raw, lat_raw = coords[0], coords[1]
        ok_coord, lat_f, lon_f, err_c = validate_india_coordinates(lat_raw, lon_raw)
        if not ok_coord or lat_f is None or lon_f is None:
            if state_prop.upper() == "KARNATAKA":
                dataset_stats[ds_key]["karnataka_scope_records"] += 1
                dataset_stats[ds_key]["rejected"] += 1
                dataset_stats[ds_key]["rejection_reasons"]["invalid_india_coordinates"] += 1
                rejected_rows.append({
                    "dataset": ds_key,
                    "external_id": f"nic:{props.get('layer')}:{props.get('source_id')}",
                    "name": _clean_text(props.get("name")),
                    "district": _clean_text(props.get("district")),
                    "latitude": lat_raw,
                    "longitude": lon_raw,
                    "reason": err_c or "invalid_india_coordinates",
                })
            else:
                dataset_stats[ds_key]["outside_karnataka"] += 1
            continue

        in_bbox = (KA_LAT_MIN <= lat_f <= KA_LAT_MAX and KA_LON_MIN <= lon_f <= KA_LON_MAX)
        poly = dist_idx.find_match(lat_f, lon_f) if in_bbox else None

        if not poly and state_prop.upper() != "KARNATAKA":
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue

        dataset_stats[ds_key]["karnataka_scope_records"] += 1

        if poly and state_prop and state_prop.upper() != "KARNATAKA":
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"]["border_state_mismatch_non_karnataka_prop"] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": f"nic:{props.get('layer')}:{props.get('source_id')}",
                "name": _clean_text(props.get("name")),
                "district": f"{_clean_text(props.get('district'))} ({state_prop})",
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": "border_state_mismatch_non_karnataka_prop",
            })
            continue

        if not poly and state_prop.upper() == "KARNATAKA":
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"]["outside_kgis_simplified_polygon_border"] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": f"nic:{props.get('layer')}:{props.get('source_id')}",
                "name": _clean_text(props.get("name")),
                "district": _clean_text(props.get("district")),
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": "outside_kgis_simplified_polygon_border",
            })
            continue

        district = normalize_karnataka_district(poly["name"]) or poly["name"]
        name = _clean_text(props.get("name"))
        err_name = _is_valid_place_name(name)
        layer = _clean_text(props.get("layer")) or "health"
        sid = props.get("source_id")
        ext_id = f"nic:{layer}:{sid}" if sid is not None else f"nic:{layer}:{lat_f:.6f}_{lon_f:.6f}"
        if err_name:
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"][err_name] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": ext_id,
                "name": name,
                "district": district,
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": err_name,
            })
            continue

        cat_slug, subcat_slug = _classify_nic_health(props)
        place_txt = _clean_text(props.get("place"))
        city_txt = district
        if "bengaluru" in district.lower():
            city_txt = "Bengaluru"
        addr = ", ".join([x for x in (place_txt, district, "Karnataka") if x])[:490]
        raw_tags = {
            "source_dataset": "INDIA_HEALTH_FACILITIES_NIC.geojson",
            "nic_type": props.get("type"),
            "nic_layer": props.get("layer"),
            "nic_source": props.get("source"),
            "nic_village_id": props.get("village_id"),
            "nic_source_id": props.get("source_id"),
            "nic_place": props.get("place"),
            "nic_district": props.get("district"),
            "nic_state": props.get("state"),
            "accessibility_note": "Ordinary facility inventory; no accessibility survey data included.",
        }
        norm = _norm_key(name)
        cand = {
            "name": name[:255],
            "local_name": None,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": addr,
            "locality": place_txt[:160] or None,
            "city": city_txt[:120],
            "district": district[:120],
            "pincode": None,
            "latitude": lat_f,
            "longitude": lon_f,
            "data_source": DS_NIC,
            "external_id": ext_id[:180],
            "external_url": "https://data.gov.in/",
            "source_dataset": "INDIA_HEALTH_FACILITIES_NIC.geojson",
            "source_organization": "National Informatics Centre (NIC), Government of India",
            "license_name": "Government Open Data / Public NIC GIS Release (portal notice unbundled)",
            "attribution_text": "National Informatics Centre (NIC), Government of India (source=nic)",
            "snapshot_or_reference_date": "undated_archive",
            "raw_tags_json": json.dumps(raw_tags, ensure_ascii=False),
            "source_bucket": ds_key,
            "_norm_name": norm,
            "_stem": _stem_text(norm),
            "_tokens": _meaningful_tokens(norm),
            "_raw_osm_id": "",
        }
        dataset_stats[ds_key]["valid_karnataka_candidates"] += 1
        handle_candidate(ds_key, cand)

    # Free memory before next huge GeoJSON
    del nic_data

    # ---- DATASET 2: osm-healthcare-2026-11-27.geojson.zip (one copy only) ----
    ds_key = "osm_healthcare"
    dataset_stats[ds_key] = init_stat()
    with zipfile.ZipFile(OSM_HEALTH_ZIP_PATH) as zf:
        osm_health_data = json.loads(zf.read("osm-healthcare-2026-11-27.geojson").decode("utf-8"))
        prov_json = json.loads(zf.read("provenance.json").decode("utf-8"))
    snap_date = _clean_text(prov_json.get("snapshot_date")) or "2026-11-27"
    osm_attr = _clean_text(prov_json.get("credit")) or "OpenStreetMap contributors; extracts by Geofabrik"

    for feat in osm_health_data.get("features") or []:
        dataset_stats[ds_key]["source_records"] += 1
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        centroid = _polygon_centroid(geom)
        if not centroid:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        ok_coord, lat_f, lon_f, err_c = validate_india_coordinates(centroid[0], centroid[1])
        if not ok_coord or lat_f is None or lon_f is None:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        if not (KA_LAT_MIN <= lat_f <= KA_LAT_MAX and KA_LON_MIN <= lon_f <= KA_LON_MAX):
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        poly = dist_idx.find_match(lat_f, lon_f)
        if not poly:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue

        dataset_stats[ds_key]["karnataka_scope_records"] += 1
        district = normalize_karnataka_district(poly["name"]) or poly["name"]
        name = _clean_text(props.get("name"))
        raw_osm_id = _clean_text(props.get("osm_id"))
        b_id = _clean_text(props.get("boundary_id"))
        ext_id = f"osm_healthcare:{b_id or raw_osm_id}"
        err_name = _is_valid_place_name(name)
        if err_name:
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"][err_name] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": ext_id,
                "name": name,
                "district": district,
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": err_name,
            })
            continue

        cat_slug, subcat_slug = _classify_osm_healthcare(props)
        city_txt = "Bengaluru" if "bengaluru" in district.lower() else district
        raw_tags = {
            "source_dataset": "osm-healthcare-2026-11-27.geojson.zip",
            "boundary_id": b_id,
            "osm_id": raw_osm_id,
            "fclass": props.get("fclass"),
            "source_layer": props.get("source_layer"),
            "source_zone": props.get("source_zone"),
            "geometry_sha256": props.get("geometry_sha256"),
            "snapshot_date": props.get("snapshot_date") or snap_date,
            "license": "https://opendatacommons.org/licenses/odbl/1-0/",
            "accessibility_note": "OSM polygon boundary snapshot only; element type not inferred; no accessibility tags.",
        }
        norm = _norm_key(name)
        cand = {
            "name": name[:255],
            "local_name": None,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": f"{city_txt}, {district}, Karnataka"[:490],
            "locality": None,
            "city": city_txt[:120],
            "district": district[:120],
            "pincode": None,
            "latitude": lat_f,
            "longitude": lon_f,
            "data_source": DS_OSM,
            "external_id": ext_id[:180],
            "external_url": "https://download.geofabrik.de/asia/india/",
            "source_dataset": "osm-healthcare-2026-11-27.geojson.zip",
            "source_organization": osm_attr,
            "license_name": "ODbL 1.0 (https://opendatacommons.org/licenses/odbl/1-0/)",
            "attribution_text": osm_attr,
            "snapshot_or_reference_date": snap_date,
            "raw_tags_json": json.dumps(raw_tags, ensure_ascii=False),
            "source_bucket": ds_key,
            "_norm_name": norm,
            "_stem": _stem_text(norm),
            "_tokens": _meaningful_tokens(norm),
            "_raw_osm_id": raw_osm_id if raw_osm_id.isdigit() else "",
        }
        dataset_stats[ds_key]["valid_karnataka_candidates"] += 1
        handle_candidate(ds_key, cand)

    del osm_health_data

    # ---- DATASET 3: hotosm_ind_education_facilities_polygons_geojson.geojson ----
    ds_key = "hotosm_education"
    dataset_stats[ds_key] = init_stat()
    with HOTOSM_PATH.open("r", encoding="utf-8") as fh:
        hotosm_data = json.load(fh)

    for feat in hotosm_data.get("features") or []:
        dataset_stats[ds_key]["source_records"] += 1
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        centroid = _polygon_centroid(geom)
        if not centroid:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        ok_coord, lat_f, lon_f, err_c = validate_india_coordinates(centroid[0], centroid[1])
        if not ok_coord or lat_f is None or lon_f is None:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        if not (KA_LAT_MIN <= lat_f <= KA_LAT_MAX and KA_LON_MIN <= lon_f <= KA_LON_MAX):
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue
        poly = dist_idx.find_match(lat_f, lon_f)
        if not poly:
            dataset_stats[ds_key]["outside_karnataka"] += 1
            continue

        dataset_stats[ds_key]["karnataka_scope_records"] += 1
        district = normalize_karnataka_district(poly["name"]) or poly["name"]
        raw_osm_id = _clean_text(props.get("osm_id"))
        osm_type_raw = _clean_text(props.get("osm_type")) or "ways_poly"
        ext_id = f"hotosm:{osm_type_raw}/{raw_osm_id}" if raw_osm_id else f"hotosm:{lat_f:.6f}_{lon_f:.6f}"

        name_primary = _clean_text(props.get("name"))
        name_en = _clean_text(props.get("name:en"))
        name = name_primary or name_en
        if not name:
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"]["unnamed_polygon"] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": ext_id,
                "name": "",
                "district": district,
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": "unnamed_polygon",
            })
            continue

        err_name = _is_valid_place_name(name)
        if err_name:
            dataset_stats[ds_key]["rejected"] += 1
            dataset_stats[ds_key]["rejection_reasons"][err_name] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": ext_id,
                "name": name,
                "district": district,
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": err_name,
            })
            continue

        cat_pair = _classify_hotosm_education(props)
        if not cat_pair:
            dataset_stats[ds_key]["rejected"] += 1
            reason_tag = f"non_education_subfacility:{_clean_text(props.get('amenity'))}"
            dataset_stats[ds_key]["rejection_reasons"][reason_tag] += 1
            rejected_rows.append({
                "dataset": ds_key,
                "external_id": ext_id,
                "name": name,
                "district": district,
                "latitude": lat_f,
                "longitude": lon_f,
                "reason": reason_tag,
            })
            continue

        cat_slug, subcat_slug = cat_pair
        city_txt = _clean_text(props.get("addr:city")) or ("Bengaluru" if "bengaluru" in district.lower() else district)
        addr_full = _clean_text(props.get("addr:full"))
        addr = (addr_full or f"{city_txt}, {district}, Karnataka")[:490]
        local_name = _clean_text(props.get("name:hi") or props.get("name:ta")) or None
        raw_tags = {
            "source_dataset": "hotosm_ind_education_facilities_polygons_geojson.geojson",
            "osm_id": raw_osm_id,
            "osm_type": osm_type_raw,
            "amenity": props.get("amenity"),
            "building": props.get("building"),
            "operator:type": props.get("operator:type"),
            "capacity:persons": props.get("capacity:persons"),
            "addr:full": props.get("addr:full"),
            "addr:city": props.get("addr:city"),
            "source": props.get("source"),
            "license": "ODbL 1.0",
            "accessibility_note": "HOTOSM education polygon extract only; no accessibility tags present.",
        }
        norm = _norm_key(name)
        cand = {
            "name": name[:255],
            "local_name": local_name[:255] if local_name else None,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": addr,
            "locality": None,
            "city": city_txt[:120],
            "district": district[:120],
            "pincode": None,
            "latitude": lat_f,
            "longitude": lon_f,
            "data_source": DS_OSM,
            "external_id": ext_id[:180],
            "external_url": f"https://www.openstreetmap.org/way/{raw_osm_id}" if (osm_type_raw == "ways_poly" and raw_osm_id.isdigit()) else "https://hotosm.org/",
            "source_dataset": "hotosm_ind_education_facilities_polygons_geojson.geojson",
            "source_organization": "Humanitarian OpenStreetMap Team (HOTOSM) / OpenStreetMap Contributors",
            "license_name": "ODbL 1.0",
            "attribution_text": "© OpenStreetMap contributors; exported via Humanitarian OpenStreetMap Team (HOTOSM)",
            "snapshot_or_reference_date": "undated_hotosm_extract",
            "raw_tags_json": json.dumps(raw_tags, ensure_ascii=False),
            "source_bucket": ds_key,
            "_norm_name": norm,
            "_stem": _stem_text(norm),
            "_tokens": _meaningful_tokens(norm),
            "_raw_osm_id": raw_osm_id if raw_osm_id.isdigit() else "",
        }
        dataset_stats[ds_key]["valid_karnataka_candidates"] += 1
        handle_candidate(ds_key, cand)

    del hotosm_data

    # 3. Write cleaned datasets + dry-run review CSVs under data/processed/karnataka_2026_prep/
    file_map = {
        "nic_health": OUT_DIR / "nic_health_karnataka_ready.csv",
        "osm_healthcare": OUT_DIR / "osm_healthcare_karnataka_ready.csv",
        "hotosm_education": OUT_DIR / "hotosm_education_karnataka_ready.csv",
    }
    combined_ready: List[Dict[str, Any]] = []
    for ds_key, out_csv in file_map.items():
        rows = ready_by_ds[ds_key]
        pd.DataFrame(rows).to_csv(out_csv, index=False, encoding="utf-8")
        combined_ready.extend(rows)

    combined_csv = OUT_DIR / "karnataka_3datasets_import_ready.csv"
    pd.DataFrame(combined_ready).to_csv(combined_csv, index=False, encoding="utf-8")

    pd.DataFrame(exact_dups).to_csv(OUT_DIR / "karnataka_3datasets_exact_duplicates.csv", index=False, encoding="utf-8")
    pd.DataFrame(prob_dups).to_csv(OUT_DIR / "karnataka_3datasets_probable_duplicates.csv", index=False, encoding="utf-8")
    pd.DataFrame(conflicts).to_csv(OUT_DIR / "karnataka_3datasets_conflicts.csv", index=False, encoding="utf-8")
    pd.DataFrame(rejected_rows).to_csv(OUT_DIR / "karnataka_3datasets_rejected.csv", index=False, encoding="utf-8")

    # 4. Run zero-write schema & data validation on the generated CSVs
    validation_errors: List[str] = []
    seen_batch_ext_ids: set[Tuple[str, str]] = set()
    df_val = pd.read_csv(combined_csv, dtype=str, keep_default_na=False)
    for idx_row, r in enumerate(df_val.to_dict(orient="records")):
        ok_c, _, _, err_c = validate_india_coordinates(r["latitude"], r["longitude"])
        if not ok_c:
            validation_errors.append(f"row {idx_row}: invalid coords {err_c}")
        if r["state"] != "Karnataka" or not r["district"]:
            validation_errors.append(f"row {idx_row}: invalid state/district")
        if r["category_slug"] not in cat_slugs or (r["subcategory_slug"] and r["subcategory_slug"] not in cat_slugs):
            validation_errors.append(f"row {idx_row}: unknown category {r['category_slug']}/{r['subcategory_slug']}")
        if r["data_source"] not in ds_map:
            validation_errors.append(f"row {idx_row}: unknown data_source {r['data_source']}")
        key = (r["data_source"], r["external_id"])
        if key in seen_batch_ext_ids:
            validation_errors.append(f"row {idx_row}: duplicate batch external_id {key}")
        seen_batch_ext_ids.add(key)
        if r["accessibility_default_status"] != "NOT VERIFIED" or r["verification_status"] != "unverified":
            validation_errors.append(f"row {idx_row}: accessibility policy violation")
        try:
            json.loads(r["raw_tags_json"])
        except Exception as exc:
            validation_errors.append(f"row {idx_row}: invalid JSON {exc}")

    # Convert Counter objects to regular dicts for JSON serialization
    serial_stats = {}
    for k, v in dataset_stats.items():
        d_copy = dict(v)
        d_copy["rejection_reasons"] = dict(v["rejection_reasons"])
        serial_stats[k] = d_copy

    district_counts = dict(sorted(Counter(r["district"] for r in combined_ready).items()))
    category_counts = dict(sorted(Counter(f"{r['category_slug']}/{r['subcategory_slug']}" for r in combined_ready).items()))

    totals = {
        "source_records": sum(s["source_records"] for s in serial_stats.values()),
        "outside_karnataka": sum(s["outside_karnataka"] for s in serial_stats.values()),
        "karnataka_scope_records": sum(s["karnataka_scope_records"] for s in serial_stats.values()),
        "rejected": sum(s["rejected"] for s in serial_stats.values()),
        "valid_karnataka_candidates": sum(s["valid_karnataka_candidates"] for s in serial_stats.values()),
        "exact_duplicates": sum(s["exact_duplicates"] for s in serial_stats.values()),
        "probable_duplicates": sum(s["probable_duplicates"] for s in serial_stats.values()),
        "conflicts": sum(s["conflicts"] for s in serial_stats.values()),
        "new_unique_ready": sum(s["new_unique_ready"] for s in serial_stats.values()),
    }

    summary_payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "db_mode": "READ_ONLY_VERIFICATION",
        "existing_db_active_places": len(db_places),
        "existing_db_karnataka_places": sum(1 for p in db_places if p["state"] == "Karnataka"),
        "existing_db_external_refs": len(db_ext_refs),
        "totals": totals,
        "by_dataset": serial_stats,
        "district_counts_ready": district_counts,
        "districts_covered_count": len(district_counts),
        "category_counts_ready": category_counts,
        "dry_run_validation_rows_checked": len(df_val),
        "dry_run_validation_error_count": len(validation_errors),
        "dry_run_validation_errors_sample": validation_errors[:20],
        "output_files": {
            "nic_health_ready": str(file_map["nic_health"].relative_to(ROOT_DIR)).replace("\\", "/"),
            "osm_healthcare_ready": str(file_map["osm_healthcare"].relative_to(ROOT_DIR)).replace("\\", "/"),
            "hotosm_education_ready": str(file_map["hotosm_education"].relative_to(ROOT_DIR)).replace("\\", "/"),
            "combined_ready": str(combined_csv.relative_to(ROOT_DIR)).replace("\\", "/"),
            "exact_duplicates": str((OUT_DIR / "karnataka_3datasets_exact_duplicates.csv").relative_to(ROOT_DIR)).replace("\\", "/"),
            "probable_duplicates": str((OUT_DIR / "karnataka_3datasets_probable_duplicates.csv").relative_to(ROOT_DIR)).replace("\\", "/"),
            "conflicts": str((OUT_DIR / "karnataka_3datasets_conflicts.csv").relative_to(ROOT_DIR)).replace("\\", "/"),
            "rejected": str((OUT_DIR / "karnataka_3datasets_rejected.csv").relative_to(ROOT_DIR)).replace("\\", "/"),
        },
    }
    metrics_path = OUT_DIR / "preparation_dry_run_metrics.json"
    metrics_path.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary_payload


if __name__ == "__main__":
    res = run_preparation()
    print(json.dumps({
        "totals": res["totals"],
        "by_dataset": res["by_dataset"],
        "districts_covered": res["districts_covered_count"],
        "category_counts_ready": res["category_counts_ready"],
        "validation_rows_checked": res["dry_run_validation_rows_checked"],
        "validation_errors": res["dry_run_validation_error_count"],
    }, indent=2, ensure_ascii=False))
