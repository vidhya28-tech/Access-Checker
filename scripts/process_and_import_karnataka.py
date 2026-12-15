"""Validate, normalize, polygon-assign, deduplicate, and safely import Karnataka datasets into MySQL."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import db_transaction, query_all
from backend.utils.geo import BoundaryIndex, haversine_km, normalize_karnataka_district, validate_india_coordinates
from scripts.download_karnataka_data import KGIS_DISTRICT_CANONICAL, KGIS_LAYERS

RAW_KGIS_DIR = ROOT_DIR / "data" / "raw" / "karnataka" / "kgis"
RAW_OSM_DIST_DIR = ROOT_DIR / "data" / "raw" / "karnataka" / "osm_districts"
KGIS_DIST_GEOJSON = ROOT_DIR / "data" / "raw" / "boundaries" / "karnataka_districts_kgis.geojson"
PROCESSED_CSV = ROOT_DIR / "data" / "processed" / "karnataka_places_validated.csv"
REJECTED_CSV = ROOT_DIR / "data" / "reports" / "rejected" / "karnataka_rejected.csv"
REPORT_JSON = ROOT_DIR / "data" / "reports" / "karnataka_import_report.json"

KGIS_DS_NAME = "Karnataka State Remote Sensing Applications Centre (KGIS)"
OSM_DS_NAME = "OpenStreetMap Overpass API"

PII_KEYS = {
    "head_master_contact",
    "mobilenumber",
    "anganwadi_incharge_contact",
    "contactperson",
    "phc_doctor_name_and_mobile_number",
    "macid",
    "geo_stamped_photos",
    "photo1",
    "photo2",
    "photo1_timestamp",
    "photo2_timestamp",
    "photo3_timestamp",
}

BOGUS_NAMES = {"ff", "test", "testing", "sample", "na", "n/a", "none", "null", "xxx", "abc", "qwerty"}


def _clean_name(raw: Any) -> str:
    if raw is None:
        return ""
    return " ".join(str(raw).strip().split())


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def _sanitize_kgis_attrs(attrs: Dict[str, Any]) -> Dict[str, Any]:
    clean = {}
    for k, v in (attrs or {}).items():
        if k.lower() in PII_KEYS or v is None or v == "":
            continue
        clean[k] = v
    return clean


def _extract_kgis_name(key: str, attrs: Dict[str, Any]) -> str:
    for col in (
        "Name",
        "PHOName",
        "Railway_StationName",
        "Airp_LocName",
        "NameofBuil",
        "Mall_Name",
        "SchoolName",
        "Anganwadi_Name",
        "Name_of_the_Primary_Health_Center",
    ):
        val = _clean_name(attrs.get(col))
        if val:
            if key == "bgis_libraries" and val.lower() == "public library":
                oid = attrs.get("OBJECTID_1") or attrs.get("OBJECTID")
                return f"Public Library (BBMP #{oid})" if oid else val
            if key == "ksdma_anganwadi" and not val.lower().startswith("anganwadi"):
                return f"Anganwadi Centre - {val}"
            return val
    return ""


def _classify_osm(tags: Dict[str, Any]) -> Optional[Tuple[str, Optional[str]]]:
    amenity = str(tags.get("amenity", "")).lower()
    railway = str(tags.get("railway", "")).lower()
    aeroway = str(tags.get("aeroway", "")).lower()
    office = str(tags.get("office", "")).lower()
    leisure = str(tags.get("leisure", "")).lower()
    shop = str(tags.get("shop", "")).lower()
    tourism = str(tags.get("tourism", "")).lower()

    if amenity == "hospital":
        return ("healthcare", "hospitals")
    if amenity in {"clinic", "doctors"}:
        return ("healthcare", "clinics")
    if amenity == "primary_health_centre":
        return ("healthcare", "primary-health-centres")
    if amenity == "school":
        return ("education", "schools")
    if amenity == "college":
        return ("education", "colleges")
    if amenity == "university":
        return ("education", "universities")
    if railway in {"station", "halt"}:
        return ("transport", "railway-stations")
    if railway == "subway_entrance" or tags.get("station") == "subway":
        return ("transport", "metro-stations")
    if amenity == "bus_station":
        return ("transport", "bus-terminals")
    if aeroway == "aerodrome":
        return ("transport", "airports")
    if amenity == "townhall":
        return ("government", "municipal-offices")
    if amenity == "courthouse":
        return ("government", "courts")
    if amenity == "public_building" or office == "government":
        return ("government", "government-offices")
    if leisure == "park":
        return ("parks-recreation", "parks")
    if leisure == "garden":
        return ("parks-recreation", "gardens")
    if leisure == "playground":
        return ("parks-recreation", "playgrounds")
    if shop in {"mall", "department_store"}:
        return ("shopping", "shopping-malls")
    if shop in {"market", "marketplace", "supermarket"} or amenity == "marketplace":
        return ("shopping", "markets")
    if amenity == "library":
        return ("public-services", "libraries")
    if amenity == "police":
        return ("public-services", "police-stations")
    if amenity == "post_office":
        return ("public-services", "post-offices")
    if amenity == "community_centre":
        return ("public-services", "community-centres")
    if amenity == "place_of_worship":
        rel = str(tags.get("religion", "")).lower()
        if rel == "hindu":
            return ("religious-places", "temples")
        if rel == "christian":
            return ("religious-places", "churches")
        if rel == "muslim":
            return ("religious-places", "mosques")
        return ("religious-places", "other-religious-places")
    if amenity == "hotel" or tourism == "hotel":
        return ("hospitality", "hotels")
    if amenity == "restaurant":
        return ("hospitality", "restaurants")
    if amenity == "cafe":
        return ("hospitality", "cafes")
    if tourism == "museum":
        return ("tourism", "museums")
    if tourism == "heritage" or tags.get("historic"):
        return ("tourism", "heritage-sites")
    if tourism == "attraction":
        return ("tourism", "tourist-attractions")
    if amenity in {"toilets", "social_facility"}:
        return ("other-public-places", None)
    return None


def _is_test_or_invalid_name(name: str, attrs: Optional[Dict[str, Any]] = None) -> Optional[str]:
    if not name or len(name) < 3:
        return "missing_or_short_name"
    low = name.lower()
    if low in BOGUS_NAMES or low.isdigit():
        return "placeholder_or_bogus_name"
    if attrs:
        remarks = str(attrs.get("Remarks") or "").lower()
        if "testing" in remarks or remarks.strip() == "test":
            return "test_record_flag_in_remarks"
    return None


def collect_and_validate() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    dist_idx = BoundaryIndex.from_geojson(KGIS_DIST_GEOJSON, ("KGISDistrictName",))
    if not dist_idx.features:
        raise RuntimeError(f"Karnataka district GeoJSON missing or empty: {KGIS_DIST_GEOJSON}")

    raw_candidates: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    source_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"raw": 0, "valid": 0, "rejected": 0})

    layer_meta = {k: (svc, lid, desc, cat, subcat) for k, svc, lid, desc, cat, subcat in KGIS_LAYERS}

    # 1. Load KGIS JSON layers (official Government of Karnataka GIS)
    for kfile in sorted(RAW_KGIS_DIR.glob("*.json")):
        key = kfile.stem
        if key not in layer_meta:
            continue
        svc, lid, desc, cat_slug, subcat_slug = layer_meta[key]
        payload = json.loads(kfile.read_text(encoding="utf-8"))
        feats = payload.get("features") or []
        for ft in feats:
            source_stats[f"kgis:{key}"]["raw"] += 1
            attrs = ft.get("attributes") or {}
            geom = ft.get("geometry") or {}
            lat = geom.get("y")
            lon = geom.get("x")
            name = _extract_kgis_name(key, attrs)

            err_name = _is_test_or_invalid_name(name, attrs)
            if err_name:
                source_stats[f"kgis:{key}"]["rejected"] += 1
                rejected.append({"source": f"kgis:{key}", "name": name, "reason": err_name})
                continue

            ok_coord, lat_f, lon_f, err_coord = validate_india_coordinates(lat, lon)
            if not ok_coord or lat_f is None or lon_f is None:
                source_stats[f"kgis:{key}"]["rejected"] += 1
                rejected.append({"source": f"kgis:{key}", "name": name, "reason": err_coord or "invalid_coords"})
                continue

            poly = dist_idx.find_match(lat_f, lon_f)
            if not poly:
                source_stats[f"kgis:{key}"]["rejected"] += 1
                rejected.append({"source": f"kgis:{key}", "name": name, "reason": "outside_karnataka_polygon"})
                continue

            district = normalize_karnataka_district(poly["name"]) or poly["name"]
            oid = attrs.get("OBJECTID") or attrs.get("OBJECTID_1") or attrs.get("SNO") or f"{lat_f:.6f}_{lon_f:.6f}"
            ext_id = f"kgis:{key}/{oid}"
            city = _clean_name(attrs.get("TOWN_NAME") or attrs.get("GP_Town") or attrs.get("Taluk") or "")
            if not city and "bengaluru" in district.lower():
                city = "Bengaluru"
            locality = _clean_name(attrs.get("Village") or attrs.get("Village_Ward") or attrs.get("Zone") or "")

            clean_attrs = _sanitize_kgis_attrs(attrs)
            raw_candidates.append(
                {
                    "name": name[:255],
                    "category_slug": cat_slug,
                    "subcategory_slug": subcat_slug,
                    "address": ", ".join([x for x in (locality, city, district, "Karnataka") if x])[:490],
                    "locality": locality[:160] or None,
                    "city": (city or district)[:120],
                    "district": district[:120],
                    "state": "Karnataka",
                    "pincode": None,
                    "website": None,
                    "phone": None,
                    "opening_hours": None,
                    "latitude": lat_f,
                    "longitude": lon_f,
                    "data_source": KGIS_DS_NAME,
                    "external_id": ext_id[:190],
                    "external_url": f"https://kgis.ksrsac.in/kgismaps1/rest/services/{svc}/MapServer/{lid}",
                    "raw_tags_json": json.dumps(clean_attrs, ensure_ascii=False),
                    "source_bucket": f"kgis:{key}",
                }
            )
            source_stats[f"kgis:{key}"]["valid"] += 1

    # 2. Load OSM per-district Overpass JSONs
    for ofile in sorted(RAW_OSM_DIST_DIR.glob("*.json")):
        payload = json.loads(ofile.read_text(encoding="utf-8"))
        els = payload.get("elements") or []
        src_key = f"osm:{ofile.stem}"
        for el in els:
            source_stats[src_key]["raw"] += 1
            tags = el.get("tags") or {}
            name = _clean_name(tags.get("name") or tags.get("name:en"))
            err_name = _is_test_or_invalid_name(name)
            if err_name:
                source_stats[src_key]["rejected"] += 1
                rejected.append({"source": src_key, "name": name, "reason": err_name})
                continue

            cat_pair = _classify_osm(tags)
            if not cat_pair:
                source_stats[src_key]["rejected"] += 1
                rejected.append({"source": src_key, "name": name, "reason": "unmapped_category"})
                continue

            center = el.get("center") or {}
            lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
            lon = el.get("lon") if el.get("lon") is not None else center.get("lon")
            ok_coord, lat_f, lon_f, err_coord = validate_india_coordinates(lat, lon)
            if not ok_coord or lat_f is None or lon_f is None:
                source_stats[src_key]["rejected"] += 1
                rejected.append({"source": src_key, "name": name, "reason": err_coord or "invalid_coords"})
                continue

            poly = dist_idx.find_match(lat_f, lon_f)
            if not poly:
                source_stats[src_key]["rejected"] += 1
                rejected.append({"source": src_key, "name": name, "reason": "outside_karnataka_polygon"})
                continue

            district = normalize_karnataka_district(poly["name"]) or poly["name"]
            osm_type = el.get("type", "node")
            osm_id = el.get("id")
            if not osm_id:
                continue
            ext_id = f"osm:{osm_type}/{osm_id}"

            city = _clean_name(tags.get("addr:city") or tags.get("addr:town") or "") or district
            locality = _clean_name(tags.get("addr:suburb") or tags.get("addr:locality") or "")
            addr = _clean_name(
                tags.get("addr:full")
                or ", ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street"), locality, city, district, "Karnataka"]))
            )
            website = _clean_name(tags.get("website") or tags.get("contact:website") or tags.get("url"))
            if website and not website.startswith(("http://", "https://")):
                website = f"https://{website}"
            phone = _clean_name(tags.get("phone") or tags.get("contact:phone"))
            opening = _clean_name(tags.get("opening_hours"))
            pincode = _clean_name(tags.get("addr:postcode"))
            if pincode and not re.match(r"^\d{6}$", pincode):
                pincode = ""

            raw_candidates.append(
                {
                    "name": name[:255],
                    "category_slug": cat_pair[0],
                    "subcategory_slug": cat_pair[1],
                    "address": (addr or f"{city}, {district}, Karnataka")[:490],
                    "locality": locality[:160] or None,
                    "city": city[:120],
                    "district": district[:120],
                    "state": "Karnataka",
                    "pincode": pincode or None,
                    "website": website[:490] or None,
                    "phone": phone[:58] or None,
                    "opening_hours": opening[:250] or None,
                    "latitude": lat_f,
                    "longitude": lon_f,
                    "data_source": OSM_DS_NAME,
                    "external_id": ext_id[:190],
                    "external_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
                    "raw_tags_json": json.dumps(tags, ensure_ascii=False),
                    "source_bucket": src_key,
                }
            )
            source_stats[src_key]["valid"] += 1

    # 3. Cross-source + DB Deduplication
    app = create_app()
    accepted: List[Dict[str, Any]] = []
    seen_ext_ids: set[Tuple[str, str]] = set()
    spatial_grid: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)

    with app.app_context():
        existing_refs = query_all(
            "SELECT ds.name AS ds_name, er.external_id FROM external_place_references er JOIN data_sources ds ON ds.id = er.data_source_id"
        )
        for ref in existing_refs:
            seen_ext_ids.add((ref["ds_name"], ref["external_id"]))

        existing_places = query_all(
            "SELECT id, name, latitude, longitude FROM places WHERE is_active = 1 AND state = 'Karnataka'"
        )
        for ep in existing_places:
            lat_f = float(ep["latitude"])
            lon_f = float(ep["longitude"])
            cell = (int(lat_f * 100), int(lon_f * 100))
            spatial_grid[cell].append({"name_norm": _norm_key(ep["name"]), "lat": lat_f, "lon": lon_f})

    # Prioritize OSM over KGIS only when same POI has richer tags (websites/accessibility), else keep official KGIS too
    raw_candidates.sort(key=lambda r: (0 if r["data_source"] == OSM_DS_NAME else 1, 0 if r.get("website") else 1))

    dup_skipped = 0
    for cand in raw_candidates:
        ref_key = (cand["data_source"], cand["external_id"])
        if ref_key in seen_ext_ids:
            dup_skipped += 1
            continue

        norm_name = _norm_key(cand["name"])
        lat_f = float(cand["latitude"])
        lon_f = float(cand["longitude"])
        c_lat = int(lat_f * 100)
        c_lon = int(lon_f * 100)

        is_dup = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in spatial_grid.get((c_lat + dx, c_lon + dy), []):
                    oname = other["name_norm"]
                    if norm_name == oname or (len(norm_name) >= 8 and (norm_name in oname or oname in norm_name)):
                        if haversine_km(lat_f, lon_f, other["lat"], other["lon"]) <= 0.12:
                            is_dup = True
                            break
                if is_dup:
                    break
            if is_dup:
                break

        if is_dup:
            dup_skipped += 1
            continue

        seen_ext_ids.add(ref_key)
        spatial_grid[(c_lat, c_lon)].append({"name_norm": norm_name, "lat": lat_f, "lon": lon_f})
        accepted.append(cand)

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "raw_candidates_valid_geo": len(raw_candidates),
        "rejected_count": len(rejected),
        "duplicates_skipped": dup_skipped,
        "ready_for_import": len(accepted),
        "by_district": dict(sorted(Counter(r["district"] for r in accepted).items())),
        "by_category": dict(sorted(Counter(r["category_slug"] for r in accepted).items())),
        "by_data_source": dict(Counter(r["data_source"] for r in accepted)),
        "source_stats": dict(source_stats),
    }
    return accepted, rejected, summary


def write_outputs(accepted: List[Dict[str, Any]], rejected: List[Dict[str, Any]], summary: Dict[str, Any]) -> None:
    PROCESSED_CSV.parent.mkdir(parents=True, exist_ok=True)
    REJECTED_CSV.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)

    pd.DataFrame(accepted).to_csv(PROCESSED_CSV, index=False, encoding="utf-8")
    if rejected:
        pd.DataFrame(rejected).to_csv(REJECTED_CSV, index=False, encoding="utf-8")
    REPORT_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


def commit_import(accepted: List[Dict[str, Any]], summary: Dict[str, Any]) -> Dict[str, int]:
    app = create_app()
    imported_by_ds: Counter[str] = Counter()
    batch_stats = {"imported": 0, "skipped_existing": 0}

    with app.app_context():
        cat_map = {r["slug"]: r["id"] for r in query_all("SELECT id, slug FROM categories")}
        ds_map = {r["name"]: r["id"] for r in query_all("SELECT id, name FROM data_sources")}

        kgis_id = ds_map[KGIS_DS_NAME]
        osm_id = ds_map[OSM_DS_NAME]

        # Record completed batch entries per source cleanly
        chunk_size = 400
        for start in range(0, len(accepted), chunk_size):
            batch = accepted[start : start + chunk_size]
            with db_transaction() as cur:
                for item in batch:
                    ds_id = ds_map.get(item["data_source"], osm_id)
                    cur.execute(
                        "SELECT place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                        (ds_id, item["external_id"]),
                    )
                    if cur.fetchone():
                        batch_stats["skipped_existing"] += 1
                        continue

                    cat_id = cat_map.get(item["category_slug"]) or cat_map["other-public-places"]
                    subcat_id = cat_map.get(item.get("subcategory_slug") or "")
                    cur.execute(
                        """
                        INSERT INTO places (
                            name, category_id, subcategory_id, address, locality, city, district, state,
                            pincode, website, phone, opening_hours, latitude, longitude,
                            record_origin, verification_status, data_source_id,
                            last_discovered_at, research_status, is_active
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 'Karnataka', %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, CURRENT_TIMESTAMP, 'not_started', 1)
                        """,
                        (
                            item["name"],
                            cat_id,
                            subcat_id,
                            item.get("address"),
                            item.get("locality"),
                            item.get("city"),
                            item["district"],
                            item.get("pincode"),
                            item.get("website"),
                            item.get("phone"),
                            item.get("opening_hours"),
                            float(item["latitude"]),
                            float(item["longitude"]),
                            ds_id,
                        ),
                    )
                    place_id = cur.lastrowid
                    cur.execute(
                        """
                        INSERT INTO external_place_references (
                            place_id, data_source_id, external_id, external_url, raw_tags_json
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            place_id,
                            ds_id,
                            item["external_id"],
                            item.get("external_url"),
                            item["raw_tags_json"],
                        ),
                    )
                    batch_stats["imported"] += 1
                    imported_by_ds[item["data_source"]] += 1

        # Log import batches cleanly
        for ds_name, ds_id in ((OSM_DS_NAME, osm_id), (KGIS_DS_NAME, kgis_id)):
            cnt = imported_by_ds.get(ds_name, 0)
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
                        ds_id,
                        f"Karnataka Expansion ({ds_name})",
                        str(PROCESSED_CSV.relative_to(ROOT_DIR)).replace("\\", "/"),
                        summary["raw_candidates_valid_geo"] + summary["rejected_count"],
                        summary["ready_for_import"],
                        summary["rejected_count"],
                        cnt,
                        "Karnataka 31-district polygon-validated import; all 14 facilities remain NOT VERIFIED.",
                    ),
                )

    return batch_stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate, deduplicate, and import Karnataka public places.")
    parser.add_argument("--commit", action="store_true", help="Commit validated records to MySQL (default is dry-run).")
    args = parser.parse_args()

    accepted, rejected, summary = collect_and_validate()
    write_outputs(accepted, rejected, summary)
    print(f"[DRY-RUN SUMMARY] valid_geo={summary['raw_candidates_valid_geo']}, rejected={summary['rejected_count']}, duplicates_skipped={summary['duplicates_skipped']}, ready_for_import={summary['ready_for_import']}")
    print("Districts covered in import batch:", len(summary["by_district"]), summary["by_district"])
    print("Categories covered in import batch:", summary["by_category"])

    if args.commit:
        res = commit_import(accepted, summary)
        print(f"[COMMIT COMPLETE] imported={res['imported']}, skipped_existing={res['skipped_existing']}")


if __name__ == "__main__":
    main()
