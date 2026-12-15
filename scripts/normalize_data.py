"""Normalize raw OpenStreetMap JSON and CSV datasets into a uniform tabular schema."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.utils.geo import normalize_state_name

RAW_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"

FOLDER_TO_CATEGORY = {
    "healthcare": "healthcare",
    "education": "education",
    "transport": "transport",
    "government": "government",
    "parks": "parks-recreation",
    "shopping": "shopping",
    "public_services": "public-services",
    "religious": "religious-places",
    "hospitality": "hospitality",
    "tourism": "tourism",
}

OSM_TAG_SUBCATEGORY_MAP = {
    "hospital": "hospitals",
    "clinic": "clinics",
    "doctors": "clinics",
    "school": "schools",
    "college": "colleges",
    "university": "universities",
    "station": "railway-stations",
    "subway_entrance": "metro-stations",
    "bus_station": "bus-terminals",
    "townhall": "municipal-offices",
    "courthouse": "courts",
    "public_building": "government-offices",
    "park": "parks",
    "garden": "gardens",
    "playground": "playgrounds",
    "mall": "shopping-malls",
    "department_store": "shopping-complexes",
    "library": "libraries",
    "police": "police-stations",
    "post_office": "post-offices",
    "community_centre": "community-centres",
    "place_of_worship": "other-religious-places",
    "hotel": "hotels",
    "restaurant": "restaurants",
    "cafe": "cafes",
    "museum": "museums",
    "monument": "heritage-sites",
    "attraction": "tourist-attractions",
}


def _infer_subcategory(tags: Dict[str, Any]) -> Optional[str]:
    for key in ("amenity", "railway", "leisure", "shop", "tourism"):
        val = str(tags.get(key, "")).strip().lower()
        if val in OSM_TAG_SUBCATEGORY_MAP:
            if val == "place_of_worship":
                rel = str(tags.get("religion", "")).lower()
                if rel in {"hindu", "jain", "sikh", "buddhist"}:
                    return "temples"
                if rel == "christian":
                    return "churches"
                if rel == "muslim":
                    return "mosques"
            return OSM_TAG_SUBCATEGORY_MAP[val]
    return None


def _extract_address(tags: Dict[str, Any]) -> str:
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:full"),
    ]
    return ", ".join(str(p).strip() for p in parts if p and str(p).strip())


def normalize_osm_element(el: Dict[str, Any], folder_name: str, reference_date: str) -> Optional[Dict[str, Any]]:
    tags = el.get("tags") or {}
    name = (tags.get("name") or tags.get("name:en") or "").strip()
    if not name:
        return None

    lat = el.get("lat")
    lon = el.get("lon")
    if (lat is None or lon is None) and isinstance(el.get("center"), dict):
        lat = el["center"].get("lat")
        lon = el["center"].get("lon")

    if lat is None or lon is None:
        return None

    ext_id = f"osm:{el.get('type', 'node')}/{el.get('id')}"
    cat_slug = FOLDER_TO_CATEGORY.get(folder_name, "other-public-places")
    subcat_slug = _infer_subcategory(tags)

    raw_wheelchair = str(tags.get("wheelchair", "")).strip().lower()
    # Strict policy: raw OSM wheelchair=* tags are NEVER auto-converted to AVAILABLE or UNAVAILABLE.
    # All external places start with wheelchair_entrance_status = 'NOT VERIFIED'; raw tags stay in raw_tags_json.
    wheelchair_status = "NOT VERIFIED"

    raw_state = tags.get("addr:state")
    norm_state = normalize_state_name(raw_state)

    return {
        "external_id": ext_id,
        "data_source": "OpenStreetMap Overpass API",
        "name": name[:255],
        "category_slug": cat_slug,
        "subcategory_slug": subcat_slug or "",
        "address": _extract_address(tags)[:500],
        "locality": str(tags.get("addr:suburb") or tags.get("addr:neighbourhood") or "").strip()[:160],
        "city": str(tags.get("addr:city") or tags.get("addr:town") or "").strip()[:120],
        "district": str(tags.get("addr:district") or "").strip()[:120],
        "state": norm_state or "",
        "pincode": str(tags.get("addr:postcode") or "").strip()[:12],
        "latitude": float(lat),
        "longitude": float(lon),
        "wheelchair_entrance_status": wheelchair_status,
        "osm_wheelchair_tag": raw_wheelchair,
        "reference_date": reference_date,
        "raw_tags_json": json.dumps(tags, ensure_ascii=False),
    }


def normalize_all_raw(chunk_size: int = 1000) -> Dict[str, int]:
    """Normalize all raw JSON category files into staged CSVs in data/processed/normalized/."""
    out_dir = PROCESSED_DIR / "normalized"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, int] = {}

    for folder_name, cat_slug in FOLDER_TO_CATEGORY.items():
        json_path = RAW_DIR / folder_name / f"osm_{folder_name}_india.json"
        if not json_path.exists():
            continue
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        ref_date = str(payload.get("downloaded_at", ""))[:10]
        elements = payload.get("elements") or []

        out_csv = out_dir / f"{cat_slug}.csv"
        if out_csv.exists():
            out_csv.unlink()

        written = 0
        for start in range(0, len(elements), chunk_size):
            chunk = elements[start : start + chunk_size]
            rows = []
            for el in chunk:
                norm = normalize_osm_element(el, folder_name, ref_date)
                if norm:
                    rows.append(norm)
            if rows:
                df = pd.DataFrame(rows)
                df.to_csv(out_csv, mode="a", header=(written == 0), index=False, encoding="utf-8")
                written += len(rows)

        summary[cat_slug] = written
        print(f"Normalized {cat_slug}: {written} named records -> {out_csv.name}")

    return summary


if __name__ == "__main__":
    normalize_all_raw()
