"""Download real public place datasets across India via OpenStreetMap Overpass API.

Uses one combined union Overpass query per region (12 Indian regional hubs) so all 10
categories are collected reliably in ~30 seconds without overloading Overpass servers.
Preserves OSM element IDs and raw tags without inventing missing accessibility attributes.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

RAW_DIR = ROOT_DIR / "data" / "raw"
REPORTS_DIR = ROOT_DIR / "data" / "reports"
MANIFEST_PATH = REPORTS_DIR / "download_manifest.json"

OVERPASS_ENDPOINTS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

INDIA_REGIONS = [
    {"name": "Delhi_NCR", "bbox": "28.55,77.12,28.70,77.28"},
    {"name": "Bengaluru_Karnataka", "bbox": "12.91,77.53,13.03,77.66"},
    {"name": "Mumbai_Maharashtra", "bbox": "18.93,72.81,19.12,72.93"},
    {"name": "Chennai_TamilNadu", "bbox": "12.98,80.18,13.11,80.29"},
    {"name": "Kolkata_WestBengal", "bbox": "22.50,88.31,22.61,88.41"},
    {"name": "Hyderabad_Telangana", "bbox": "17.36,78.40,17.48,78.53"},
    {"name": "Jaipur_Rajasthan", "bbox": "26.85,75.76,26.96,75.86"},
    {"name": "Kochi_Kerala", "bbox": "9.92,76.25,10.03,76.33"},
    {"name": "Ahmedabad_Gujarat", "bbox": "22.99,72.53,23.08,72.63"},
    {"name": "Bhopal_MadhyaPradesh", "bbox": "23.20,77.37,23.29,77.46"},
    {"name": "Lucknow_UttarPradesh", "bbox": "26.80,80.89,26.90,80.98"},
    {"name": "Guwahati_Assam", "bbox": "26.13,91.70,26.20,91.80"},
]

CATEGORY_LABELS = {
    "healthcare": "Healthcare",
    "education": "Education",
    "transport": "Transport",
    "government": "Government",
    "parks": "Parks and Recreation",
    "shopping": "Shopping",
    "public_services": "Public Services",
    "religious": "Religious Places",
    "hospitality": "Hospitality",
    "tourism": "Tourism",
}


def _classify_element(tags: Dict[str, Any]) -> Optional[str]:
    amenity = str(tags.get("amenity", "")).lower()
    railway = str(tags.get("railway", "")).lower()
    aeroway = str(tags.get("aeroway", "")).lower()
    leisure = str(tags.get("leisure", "")).lower()
    shop = str(tags.get("shop", "")).lower()
    tourism = str(tags.get("tourism", "")).lower()

    if amenity in {"hospital", "clinic", "doctors"}:
        return "healthcare"
    if amenity in {"school", "college", "university"}:
        return "education"
    if railway in {"station", "subway_entrance"} or aeroway == "aerodrome" or amenity == "bus_station":
        return "transport"
    if amenity in {"townhall", "courthouse", "public_building"} or tags.get("office") == "government":
        return "government"
    if leisure in {"park", "garden", "playground"}:
        return "parks"
    if shop in {"mall", "department_store", "supermarket"}:
        return "shopping"
    if amenity in {"library", "police", "post_office", "community_centre"}:
        return "public_services"
    if amenity == "place_of_worship":
        return "religious"
    if amenity in {"hotel", "restaurant", "cafe"} or tourism == "hotel":
        return "hospitality"
    if tourism in {"museum", "attraction", "monument"}:
        return "tourism"
    return None


def _load_manifest() -> Dict[str, Any]:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"datasets": {}}


def _save_manifest(manifest: Dict[str, Any]) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def _query_overpass(ql: str, timeout: int = 30) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, 3):
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                resp = requests.post(
                    endpoint,
                    data={"data": ql},
                    timeout=timeout,
                    headers={"User-Agent": "Access-Checker-DataPipeline/1.0"},
                )
                if resp.status_code in {429, 502, 503, 504}:
                    raise requests.HTTPError(f"HTTP {resp.status_code}")
                resp.raise_for_status()
                payload = resp.json()
                if "error" in payload:
                    raise RuntimeError(f"Overpass API error: {payload['error']}")
                return payload
            except Exception as exc:
                last_err = exc
        time.sleep(2 * attempt)
    raise RuntimeError(f"Overpass query failed: {last_err}")


def download_category_places(categories: Optional[List[str]] = None, limit_per_region: int = 250) -> List[Dict[str, Any]]:
    manifest = _load_manifest()
    buckets: Dict[str, List[Dict[str, Any]]] = {k: [] for k in CATEGORY_LABELS}
    seen_ids: set[str] = set()
    region_errors: List[str] = []

    for region in INDIA_REGIONS:
        b = region["bbox"]
        ql = f"""
        [out:json][timeout:25];
        (
          node["amenity"~"^(hospital|clinic|school|college|university|townhall|courthouse|public_building|library|police|post_office|community_centre|place_of_worship|bus_station|restaurant|cafe)$"]["name"]({b});
          way["amenity"~"^(hospital|clinic|school|college|university|townhall|courthouse|public_building|library|police|post_office|community_centre|place_of_worship|bus_station)$"]["name"]({b});
          nwr["railway"~"^(station|subway_entrance)$"]["name"]({b});
          node["leisure"~"^(park|garden)$"]["name"]({b});
          way["leisure"~"^(park|garden)$"]["name"]({b});
          nwr["shop"~"^(mall|department_store)$"]["name"]({b});
          nwr["tourism"~"^(museum|attraction|hotel)$"]["name"]({b});
        );
        out center {limit_per_region};
        """
        print(f"Querying Overpass for region {region['name']} ...", flush=True)
        try:
            payload = _query_overpass(ql)
            elements = payload.get("elements", [])
            added = 0
            for el in elements:
                tags = el.get("tags") or {}
                cat = _classify_element(tags)
                if not cat or (categories and cat not in categories):
                    continue
                key = f"{el.get('type')}/{el.get('id')}"
                if key in seen_ids:
                    continue
                seen_ids.add(key)
                el["_region_hint"] = region["name"]
                buckets[cat].append(el)
                added += 1
            print(f"  -> {region['name']}: {len(elements)} raw, {added} categorized", flush=True)
            time.sleep(0.8)
        except Exception as exc:
            msg = f"{region['name']}: {exc}"
            region_errors.append(msg)
            print(f"  -> WARNING {msg}", flush=True)

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    results: List[Dict[str, Any]] = []

    for folder_name, cat_label in CATEGORY_LABELS.items():
        if categories and folder_name not in categories:
            continue
        cat_dir = RAW_DIR / folder_name
        cat_dir.mkdir(parents=True, exist_ok=True)
        out_file = cat_dir / f"osm_{folder_name}_india.json"

        elems = buckets[folder_name]
        out_payload = {
            "category": folder_name,
            "category_label": cat_label,
            "downloaded_at": now_str,
            "regions_queried": [r["name"] for r in INDIA_REGIONS],
            "errors": region_errors,
            "elements": elems,
        }
        out_file.write_text(json.dumps(out_payload, ensure_ascii=False), encoding="utf-8")

        record = {
            "dataset_name": f"OSM India {cat_label} POIs",
            "source_organization": "OpenStreetMap Contributors (Overpass API)",
            "original_source_url": OVERPASS_ENDPOINTS[0],
            "licence": "ODbL 1.0",
            "attribution": "© OpenStreetMap contributors (ODbL)",
            "download_date": now_str,
            "reference_date": now_str[:10],
            "geographic_coverage": f"{len(INDIA_REGIONS)} Indian city/state regions",
            "important_fields": "id, type, lat/lon/center, tags.name, tags.amenity/railway/leisure/shop/tourism, tags.wheelchair",
            "downloaded_record_count": len(elems),
            "valid_record_count": 0,
            "rejected_record_count": 0,
            "processing_status": "downloaded" if elems else "empty_or_failed",
            "validation_status": "pending_validation",
            "file_path": str(out_file.relative_to(ROOT_DIR)).replace("\\", "/"),
            "notes": f"Collected {len(elems)} unique OSM elements." + (f" Region errors: {'; '.join(region_errors)}" if region_errors else ""),
        }
        manifest["datasets"][out_file.name] = record
        results.append(record)
        print(f"Saved {cat_label}: {len(elems)} elements -> {out_file.name}", flush=True)

    _save_manifest(manifest)
    return results


if __name__ == "__main__":
    download_category_places()
