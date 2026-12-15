"""Automatic Place Discovery pipeline: Local DB + OSM Nominatim/Overpass + Optional Google Places + Caching."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from flask import current_app

from backend.db import db_transaction, query_all, query_one
from backend.models.place_model import search_places
from backend.services.research_service import enqueue_place_research, run_place_research
from backend.services.tag_mapping_service import map_osm_tags_to_facility_hints
from backend.utils.constants import INDIA_STATES_AND_UTS
from backend.utils.geo import BoundaryIndex, haversine_km, normalize_state_name, validate_india_coordinates
from backend.utils.text_search import expand_query_variants

logger = logging.getLogger(__name__)

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_MIRROR_URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
GOOGLE_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

_STATE_BOUNDARY_INDEX: Optional[BoundaryIndex] = None
_DISTRICT_BOUNDARY_INDEX: Optional[BoundaryIndex] = None
_PERSIST_LOCK = threading.RLock()

# Map OSM category/type tags to Access-Checker (category_slug, subcategory_slug)
OSM_TYPE_CATEGORY_MAP = {
    "hospital": ("healthcare", "hospitals"),
    "clinic": ("healthcare", "clinics"),
    "doctors": ("healthcare", "clinics"),
    "nursing_home": ("healthcare", "nursing-homes"),
    "school": ("education", "schools"),
    "college": ("education", "colleges"),
    "university": ("education", "universities"),
    "kindergarten": ("education", "schools"),
    "training": ("education", "training-centres"),
    "station": ("transport", "railway-stations"),
    "halt": ("transport", "railway-stations"),
    "subway_entrance": ("transport", "metro-stations"),
    "bus_station": ("transport", "bus-terminals"),
    "bus_stop": ("transport", "bus-stops"),
    "aerodrome": ("transport", "airports"),
    "townhall": ("government", "municipal-offices"),
    "courthouse": ("government", "courts"),
    "public_building": ("government", "government-offices"),
    "government": ("government", "government-offices"),
    "park": ("parks-recreation", "parks"),
    "garden": ("parks-recreation", "gardens"),
    "playground": ("parks-recreation", "playgrounds"),
    "sports_centre": ("parks-recreation", "recreation-centres"),
    "mall": ("shopping", "shopping-malls"),
    "department_store": ("shopping", "shopping-complexes"),
    "marketplace": ("shopping", "markets"),
    "library": ("public-services", "libraries"),
    "police": ("public-services", "police-stations"),
    "post_office": ("public-services", "post-offices"),
    "community_centre": ("public-services", "community-centres"),
    "place_of_worship": ("religious-places", "other-religious-places"),
    "hotel": ("hospitality", "hotels"),
    "guest_house": ("hospitality", "public-accommodation"),
    "restaurant": ("hospitality", "restaurants"),
    "cafe": ("hospitality", "cafes"),
    "museum": ("tourism", "museums"),
    "monument": ("tourism", "heritage-sites"),
    "attraction": ("tourism", "tourist-attractions"),
    "information": ("tourism", "visitor-centres"),
}

CATEGORY_INTENT_OVERPASS = [
    (("hospital", "hospitals", "clinic", "clinics", "nursing home", "medical", "phc", "primary health"), 'nwr["amenity"~"^(hospital|clinic)$"]["name"]', "healthcare"),
    (("school", "schools"), 'nwr["amenity"="school"]["name"]', "education"),
    (("college", "colleges", "university", "universities", "institute", "training centre"), 'nwr["amenity"~"^(college|university)$"]["name"]', "education"),
    (("railway station", "railway stations", "train station"), 'nwr["railway"="station"]["name"]', "transport"),
    (("metro station", "metro stations"), 'nwr["station"="subway"]["name"]', "transport"),
    (("bus terminal", "bus stand", "bus stop", "bus stops"), 'nwr["amenity"="bus_station"]["name"]', "transport"),
    (("airport", "airports"), 'nwr["aeroway"="aerodrome"]["name"]', "transport"),
    (("government office", "municipal", "court", "courts", "administration"), 'nwr["amenity"~"^(townhall|courthouse|public_building)$"]["name"]', "government"),
    (("park", "parks", "garden", "gardens", "playground", "recreation"), 'nwr["leisure"~"^(park|garden|playground)$"]["name"]', "parks-recreation"),
    (("mall", "malls", "shopping", "market", "markets"), 'nwr["shop"~"^(mall|department_store)$"]["name"]', "shopping"),
    (("library", "libraries"), 'nwr["amenity"="library"]["name"]', "public-services"),
    (("police", "post office", "community centre"), 'nwr["amenity"~"^(police|post_office|community_centre)$"]["name"]', "public-services"),
    (("temple", "temples", "church", "churches", "mosque", "mosques", "worship"), 'nwr["amenity"="place_of_worship"]["name"]', "religious-places"),
    (("hotel", "hotels", "restaurant", "restaurants", "cafe", "cafes"), 'nwr["amenity"~"^(restaurant|cafe)$"]["name"]', "hospitality"),
    (("museum", "museums", "heritage", "tourist", "visitor centre"), 'nwr["tourism"~"^(museum|attraction|monument)$"]["name"]', "tourism"),
]

CATEGORY_SLUG_TO_OVERPASS = {
    "healthcare": 'nwr["amenity"~"^(hospital|clinic)$"]["name"]',
    "hospitals": 'nwr["amenity"="hospital"]["name"]',
    "clinics": 'nwr["amenity"="clinic"]["name"]',
    "education": 'nwr["amenity"~"^(school|college|university)$"]["name"]',
    "schools": 'nwr["amenity"="school"]["name"]',
    "colleges": 'nwr["amenity"="college"]["name"]',
    "universities": 'nwr["amenity"="university"]["name"]',
    "transport": 'nwr["railway"="station"]["name"]',
    "railway-stations": 'nwr["railway"="station"]["name"]',
    "metro-stations": 'nwr["station"="subway"]["name"]',
    "bus-terminals": 'nwr["amenity"="bus_station"]["name"]',
    "airports": 'nwr["aeroway"="aerodrome"]["name"]',
    "government": 'nwr["amenity"~"^(townhall|courthouse|public_building)$"]["name"]',
    "parks-recreation": 'nwr["leisure"~"^(park|garden|playground)$"]["name"]',
    "parks": 'nwr["leisure"="park"]["name"]',
    "shopping": 'nwr["shop"~"^(mall|department_store)$"]["name"]',
    "shopping-malls": 'nwr["shop"="mall"]["name"]',
    "public-services": 'nwr["amenity"~"^(library|police|post_office|community_centre)$"]["name"]',
    "libraries": 'nwr["amenity"="library"]["name"]',
    "religious-places": 'nwr["amenity"="place_of_worship"]["name"]',
    "temples": 'nwr["amenity"="place_of_worship"]["name"]',
    "hospitality": 'nwr["amenity"~"^(restaurant|cafe)$"]["name"]',
    "tourism": 'nwr["tourism"~"^(museum|attraction|monument)$"]["name"]',
}


def _get_boundary_indexes() -> Tuple[Optional[BoundaryIndex], Optional[BoundaryIndex]]:
    global _STATE_BOUNDARY_INDEX, _DISTRICT_BOUNDARY_INDEX
    base = Path(current_app.config["DATA_DIR"]) / "raw" / "boundaries"
    if _STATE_BOUNDARY_INDEX is None and (base / "india_states.geojson").exists():
        _STATE_BOUNDARY_INDEX = BoundaryIndex.from_geojson(
            base / "india_states.geojson", ("shapeName", "NAME_1", "ST_NM", "name")
        )
    if _DISTRICT_BOUNDARY_INDEX is None and (base / "india_districts.geojson").exists():
        _DISTRICT_BOUNDARY_INDEX = BoundaryIndex.from_geojson(
            base / "india_districts.geojson", ("shapeName", "NAME_2", "DISTRICT", "district")
        )
    return _STATE_BOUNDARY_INDEX, _DISTRICT_BOUNDARY_INDEX


def _resolve_category_slugs(osm_type: str, osm_category: str, name: str, tags: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    t_low = (osm_type or "").lower()
    if t_low in OSM_TYPE_CATEGORY_MAP:
        cat, sub = OSM_TYPE_CATEGORY_MAP[t_low]
        if t_low == "place_of_worship":
            rel = str(tags.get("religion", "")).lower()
            if rel in {"hindu", "jain", "sikh", "buddhist"}:
                sub = "temples"
            elif rel == "christian":
                sub = "churches"
            elif rel == "muslim":
                sub = "mosques"
        return cat, sub

    # Only infer from name if OSM category isn't conflicting (e.g. don't classify a bus_stop or hotel as a hospital/temple)
    if (osm_category or "").lower() in {"highway", "tourism"} and t_low in {"bus_stop", "hotel", "guest_house"}:
        if t_low == "bus_stop":
            return "transport", "bus-stops"
        return "hospitality", "hotels"

    combined = f"{osm_category} {osm_type} {name}".lower()
    if any(w in combined for w in ("hospital", "clinic", "medical", "phc", "nursing home")):
        return "healthcare", "hospitals"
    if any(w in combined for w in ("institute of technology", "college", "engineering", "polytechnic")):
        return "education", "colleges"
    if "university" in combined:
        return "education", "universities"
    if "school" in combined:
        return "education", "schools"
    if any(w in combined for w in ("railway", "junction", "central station")):
        return "transport", "railway-stations"
    if "metro" in combined:
        return "transport", "metro-stations"
    if "airport" in combined:
        return "transport", "airports"
    if "mall" in combined:
        return "shopping", "shopping-malls"
    if any(w in combined for w in ("park", "garden")):
        return "parks-recreation", "parks"
    if any(w in combined for w in ("library", "police", "post office")):
        return "public-services", None
    if any(w in combined for w in ("temple", "church", "mosque")):
        return "religious-places", "other-religious-places"
    if "museum" in combined:
        return "tourism", "museums"
    return "other-public-places", None


def _detect_query_category_intent(query: str, explicit_category: str = "") -> Optional[str]:
    if explicit_category:
        # Map subcategory slugs back to parent category for relevance filtering
        for keywords, _sel, parent_cat in CATEGORY_INTENT_OVERPASS:
            if explicit_category == parent_cat or explicit_category.replace("-", " ") in keywords:
                return parent_cat
        return explicit_category
    q_low = (query or "").lower()
    for keywords, _sel, parent_cat in CATEGORY_INTENT_OVERPASS:
        if any(re.search(r"\b" + re.escape(kw) + r"\b", q_low) for kw in keywords):
            return parent_cat
    return None


def _resolve_india_location(lat: float, lon: float, addr: Dict[str, Any]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    raw_state = addr.get("state") or addr.get("region")
    state = normalize_state_name(raw_state)
    district = addr.get("state_district") or addr.get("county")
    city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("municipality")

    st_idx, dist_idx = _get_boundary_indexes()
    if not state and st_idx and st_idx.features:
        m_st = st_idx.find_match(lat, lon)
        if m_st:
            state = normalize_state_name(m_st["name"])
    if not district and dist_idx and dist_idx.features:
        m_dist = dist_idx.find_match(lat, lon)
        if m_dist:
            district = m_dist["name"]
    if district:
        district = re.sub(r"\s+District$", "", str(district).strip(), flags=re.IGNORECASE)
    return state, district, city


def _fetch_nominatim(query: str, limit: int = 8) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    ua = current_app.config.get("NOMINATIM_USER_AGENT", "Access-Checker-Discovery/1.0")
    last_err: Optional[str] = None
    for attempt in range(1, 3):
        try:
            resp = requests.get(
                NOMINATIM_SEARCH_URL,
                params={
                    "q": query,
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "extratags": 1,
                    "countrycodes": "in",
                    "limit": limit,
                },
                headers={"User-Agent": ua},
                timeout=12,
            )
            if resp.status_code in {429, 502, 503, 504}:
                last_err = f"Nominatim HTTP {resp.status_code}"
                time.sleep(1.0 * attempt)
                continue
            resp.raise_for_status()
            data = resp.json()
            return (data if isinstance(data, list) else []), None
        except Exception as exc:
            last_err = f"Nominatim lookup failed ({type(exc).__name__})"
            if attempt < 2:
                time.sleep(0.8)
    return [], last_err


def _fetch_overpass_intent(query: str, state_filter: str = "", city_filter: str = "", category_filter: str = "") -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Query Overpass for '<category> in <city/state>' or explicit state+category filters."""
    matched_selector = CATEGORY_SLUG_TO_OVERPASS.get(category_filter) if category_filter else None
    area_name = city_filter or state_filter

    m = re.search(r"(.+?)\s+(?:in|near|at)\s+(?:rural\s+)?([a-zA-Z\s,]{2,60})$", query.strip(), re.IGNORECASE)
    if m:
        subject, parsed_area = m.group(1).lower(), m.group(2).strip()
        if not area_name:
            area_name = parsed_area
        if not matched_selector:
            for keywords, selector, _parent_cat in CATEGORY_INTENT_OVERPASS:
                if any(kw in subject for kw in keywords):
                    matched_selector = selector
                    break

    if not matched_selector:
        q_low = query.lower()
        for keywords, selector, _parent_cat in CATEGORY_INTENT_OVERPASS:
            if any(re.search(r"\b" + re.escape(kw) + r"\b", q_low) for kw in keywords):
                matched_selector = selector
                break

    if not matched_selector or not area_name:
        return [], None

    # Check if area_name is an Indian state/UT -> use Overpass area filter for true state-wide coverage!
    norm_state = normalize_state_name(area_name)
    if norm_state and norm_state in INDIA_STATES_AND_UTS:
        ql = f'[out:json][timeout:10];area["name"="{norm_state}"]["boundary"="administrative"]->.a;({matched_selector}(area.a););out center 18;'
    else:
        area_hits, err = _fetch_nominatim(f"{area_name}, India", limit=1)
        if not area_hits:
            return [], err
        top = area_hits[0]
        try:
            lat_c = float(top["lat"])
            lon_c = float(top["lon"])
        except (KeyError, ValueError, TypeError):
            return [], None
        bbox = f"{lat_c - 0.11:.4f},{lon_c - 0.11:.4f},{lat_c + 0.11:.4f},{lon_c + 0.11:.4f}"
        ql = f"[out:json][timeout:10];({matched_selector}({bbox}););out center 18;"

    try:
        resp = requests.post(
            OVERPASS_MIRROR_URL,
            data={"data": ql},
            headers={"User-Agent": current_app.config.get("NOMINATIM_USER_AGENT", "Access-Checker/1.0")},
            timeout=12,
        )
        if resp.status_code in {429, 502, 503, 504}:
            return [], f"Overpass HTTP {resp.status_code}"
        resp.raise_for_status()
        payload = resp.json()
        if "error" in payload:
            return [], f"Overpass error: {payload['error']}"
        return payload.get("elements", []), None
    except Exception as exc:
        return [], f"Overpass intent query failed ({type(exc).__name__})"


def _fetch_google_places(query: str, limit: int = 5) -> Tuple[List[Dict[str, Any]], str]:
    """Optional official Google Places API (New) text search. Never scrapes; requires API key in .env."""
    api_key = current_app.config.get("GOOGLE_PLACES_API_KEY", "").strip()
    if not api_key:
        return [], "not_configured"
    try:
        resp = requests.post(
            GOOGLE_TEXT_SEARCH_URL,
            json={"textQuery": query, "regionCode": "IN", "maxResultCount": limit},
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": (
                    "places.id,places.displayName,places.formattedAddress,places.location,"
                    "places.websiteUri,places.nationalPhoneNumber,places.rating,"
                    "places.userRatingCount,places.types"
                ),
            },
            timeout=12,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("places", []), "ok"
    except Exception:
        return [], "error_fallback"


def _persist_discovered_place(candidate: Dict[str, Any]) -> Optional[int]:
    """Deduplicate and safely persist a newly discovered Indian place without overwriting existing verified records."""
    ok_coords, lat, lon, _ = validate_india_coordinates(candidate.get("latitude"), candidate.get("longitude"))
    if not ok_coords or lat is None or lon is None:
        return None
    state = normalize_state_name(candidate.get("state"))
    if not state:
        return None

    with _PERSIST_LOCK:
        pid, should_research = _persist_discovered_place_locked(candidate, lat, lon, state)
    if pid and should_research:
        enqueue_place_research(pid, trigger_source="discovery")
    return pid


def _persist_discovered_place_locked(
    candidate: Dict[str, Any], lat: float, lon: float, state: str
) -> Tuple[Optional[int], bool]:

    cat_rows = query_all("SELECT id, slug FROM categories")
    cat_map = {r["slug"]: r["id"] for r in cat_rows}
    cat_id = cat_map.get(candidate.get("category_slug") or "other-public-places") or cat_map.get("other-public-places")
    subcat_id = cat_map.get(candidate.get("subcategory_slug") or "")

    ds_row = query_one("SELECT id FROM data_sources WHERE name = %s", (candidate["data_source_name"],))
    if not ds_row:
        ds_row = query_one("SELECT id FROM data_sources WHERE name = 'OpenStreetMap Overpass API'")
    ds_id = ds_row["id"] if ds_row else None

    ext_id = candidate.get("external_id")
    if ext_id and ds_id:
        existing_ref = query_one(
            "SELECT place_id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
            (ds_id, ext_id),
        )
        if existing_ref:
            pid = int(existing_ref["place_id"])
            with db_transaction() as cur:
                cur.execute(
                    """
                    UPDATE places
                    SET website = COALESCE(website, %s),
                        phone = COALESCE(phone, %s),
                        email = COALESCE(email, %s),
                        opening_hours = COALESCE(opening_hours, %s),
                        google_rating = COALESCE(google_rating, %s),
                        google_user_ratings_total = COALESCE(google_user_ratings_total, %s),
                        last_discovered_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (
                        candidate.get("website"),
                        candidate.get("phone"),
                        candidate.get("email"),
                        candidate.get("opening_hours"),
                        candidate.get("google_rating"),
                        candidate.get("google_user_ratings_total"),
                        pid,
                    ),
                )
            p_status = query_one("SELECT research_status FROM places WHERE id = %s", (pid,))
            return pid, bool(p_status and p_status.get("research_status") == "not_started")

    # Spatial + normalized name deduplication against existing 2,240+ places
    norm_name = re.sub(r"[^a-z0-9]+", " ", candidate["name"].lower()).strip()
    nearby = query_all(
        """
        SELECT id, name, latitude, longitude
        FROM places
        WHERE is_active = 1 AND latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s
        LIMIT 30
        """,
        (lat - 0.002, lat + 0.002, lon - 0.002, lon + 0.002),
    )
    for row in nearby:
        other_norm = re.sub(r"[^a-z0-9]+", " ", row["name"].lower()).strip()
        if (norm_name == other_norm or (norm_name and (norm_name in other_norm or other_norm in norm_name))) and haversine_km(
            lat, lon, float(row["latitude"]), float(row["longitude"])
        ) <= 0.15:
            pid = int(row["id"])
            with db_transaction() as cur:
                cur.execute(
                    """
                    UPDATE places
                    SET website = COALESCE(website, %s),
                        phone = COALESCE(phone, %s),
                        email = COALESCE(email, %s),
                        opening_hours = COALESCE(opening_hours, %s),
                        google_rating = COALESCE(google_rating, %s),
                        google_user_ratings_total = COALESCE(google_user_ratings_total, %s),
                        last_discovered_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (
                        candidate.get("website"),
                        candidate.get("phone"),
                        candidate.get("email"),
                        candidate.get("opening_hours"),
                        candidate.get("google_rating"),
                        candidate.get("google_user_ratings_total"),
                        pid,
                    ),
                )
                if ext_id and ds_id:
                    cur.execute(
                        "SELECT id FROM external_place_references WHERE data_source_id = %s AND external_id = %s",
                        (ds_id, ext_id),
                    )
                    if not cur.fetchone():
                        cur.execute(
                            """
                            INSERT INTO external_place_references (place_id, data_source_id, external_id, external_url, raw_tags_json)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (
                                pid,
                                ds_id,
                                ext_id,
                                candidate.get("external_url"),
                                json.dumps(candidate.get("raw_tags") or {}, ensure_ascii=False),
                            ),
                        )
            p_status = query_one("SELECT research_status FROM places WHERE id = %s", (pid,))
            return pid, bool(p_status and p_status.get("research_status") == "not_started")

    # Insert brand-new discovered place as unverified (all 14 facilities remain NOT VERIFIED)
    with db_transaction() as cur:
        cur.execute(
            """
            INSERT INTO places (
                name, category_id, subcategory_id, address, locality, city, district, state,
                pincode, website, phone, email, opening_hours, google_rating, google_user_ratings_total,
                latitude, longitude, record_origin, verification_status, data_source_id,
                last_discovered_at, is_active
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'external_dataset', 'unverified', %s, CURRENT_TIMESTAMP, 1)
            """,
            (
                candidate["name"][:255],
                cat_id,
                subcat_id,
                (candidate.get("address") or "")[:500] or None,
                (candidate.get("locality") or "")[:160] or None,
                (candidate.get("city") or "")[:120] or None,
                (candidate.get("district") or "")[:120] or None,
                state,
                (candidate.get("pincode") or "")[:12] or None,
                (candidate.get("website") or "")[:500] or None,
                (candidate.get("phone") or "")[:60] or None,
                (candidate.get("email") or "")[:190] or None,
                (candidate.get("opening_hours") or "")[:255] or None,
                candidate.get("google_rating"),
                candidate.get("google_user_ratings_total"),
                lat,
                lon,
                ds_id,
            ),
        )
        place_id = cur.lastrowid
        if ext_id and ds_id:
            cur.execute(
                """
                INSERT INTO external_place_references (place_id, data_source_id, external_id, external_url, raw_tags_json)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    place_id,
                    ds_id,
                    ext_id,
                    candidate.get("external_url"),
                    json.dumps(candidate.get("raw_tags") or {}, ensure_ascii=False),
                ),
            )
    return place_id, True


def enrich_place_website_evidence(place_id: int, force_refresh: bool = False) -> Dict[str, Any]:
    """Run universal 14-facility accessibility research for a place (OSM tags, website, PDFs, Google)."""
    res = run_place_research(place_id, trigger_source="manual_refresh", force_refresh=force_refresh)
    return {
        "extracted": res.get("evidence_inserted", 0),
        "total_scanned": res.get("total_evidence_scanned", 0),
        "sources_checked": res.get("sources_checked", []),
        "conflicts_flagged": res.get("conflicts_flagged", 0),
        "status": res.get("status"),
        "errors": res.get("errors", []),
    }


def discover_places(
    query: str = "",
    state_filter: str = "",
    district_filter: str = "",
    city_filter: str = "",
    category_filter: str = "",
    force_refresh: bool = False,
    page: int = 1,
    page_size: int = 12,
) -> Dict[str, Any]:
    """Search local DB plus live OSM Nominatim/Overpass and optional Google Places API with caching & pagination."""
    cleaned = " ".join((query or "").strip().split())
    norm_state_filter = normalize_state_name(state_filter) or state_filter.strip()

    if len(cleaned) < 2 and not (norm_state_filter and (category_filter or city_filter)):
        return {
            "items": [],
            "total": 0,
            "page": 1,
            "page_size": page_size,
            "total_pages": 1,
            "sources_used": [],
            "errors": ["Enter at least 2 characters or select State + Category/City to discover places."],
        }

    cache_key_raw = "|".join([
        cleaned.lower(),
        norm_state_filter.lower(),
        district_filter.strip().lower(),
        city_filter.strip().lower(),
        category_filter.strip().lower(),
    ])
    query_hash = hashlib.sha256(cache_key_raw.encode("utf-8")).hexdigest()

    if not force_refresh:
        cached = query_one(
            "SELECT results_json, sources_used, expires_at FROM discovery_cache WHERE query_hash = %s",
            (query_hash,),
        )
        if cached and cached.get("expires_at"):
            exp_raw = str(cached["expires_at"])
            try:
                exp_dt = datetime.strptime(exp_raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                exp_dt = datetime.min.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) < exp_dt:
                all_items = json.loads(cached["results_json"]) if isinstance(cached["results_json"], str) else cached["results_json"]
                total = len(all_items)
                start = max(0, (page - 1) * page_size)
                return {
                    "items": all_items[start : start + page_size],
                    "all_items_for_map": all_items[:100],
                    "total": total,
                    "page": page,
                    "page_size": page_size,
                    "total_pages": max(1, (total + page_size - 1) // page_size),
                    "cached": True,
                    "sources_used": str(cached["sources_used"]).split(","),
                    "errors": [],
                }

    sources_used: List[str] = ["local_database"]
    errors: List[str] = []
    discovered_ids: List[int] = []
    intent_category = _detect_query_category_intent(cleaned, category_filter)

    # 1. Local MySQL matches (with query normalization & acronym matching)
    local_res = search_places(
        {
            "q": cleaned,
            "state": norm_state_filter,
            "district": district_filter,
            "city": city_filter,
            "category": category_filter,
        },
        page=1,
        page_size=20,
    )
    for item in local_res.get("items", []):
        discovered_ids.append(int(item["id"]))

    # 2. OpenStreetMap Nominatim search across normalized query variants (e.g. 'S J C' -> 'SJC')
    variants = expand_query_variants(cleaned) if cleaned else [f"{category_filter.replace('-', ' ')} in {city_filter or norm_state_filter}"]
    nom_hits: List[Dict[str, Any]] = []
    seen_nom_keys: set[str] = set()
    for idx_v, var_q in enumerate(variants[:2]):
        loc_parts = [p for p in (city_filter, norm_state_filter, "India") if p]
        nom_query = f"{var_q}, {', '.join(loc_parts)}" if var_q else ", ".join(loc_parts)
        hits, nom_err = _fetch_nominatim(nom_query, limit=10)
        if nom_err:
            errors.append(nom_err)
        for h in hits:
            k = f"{h.get('osm_type')}/{h.get('osm_id')}"
            if k not in seen_nom_keys:
                seen_nom_keys.add(k)
                nom_hits.append(h)
        if nom_hits and idx_v == 0:
            break

    if nom_hits:
        sources_used.append("openstreetmap_nominatim")

    for hit in nom_hits:
        try:
            lat = float(hit["lat"])
            lon = float(hit["lon"])
        except (KeyError, ValueError, TypeError):
            continue
        addr = hit.get("address") or {}
        tags = hit.get("extratags") or {}
        if hit.get("category") and hit.get("type"):
            tags.setdefault(hit["category"], hit["type"])
        state, district, city = _resolve_india_location(lat, lon, addr)
        if not state:
            continue
        if norm_state_filter and state.lower() != norm_state_filter.lower():
            continue
        if district_filter and district and district_filter.lower() not in district.lower():
            continue
        if city_filter and city and city_filter.lower() not in city.lower():
            continue

        raw_name = hit.get("name") or (hit.get("display_name") or "").split(",")[0].strip()
        cat_slug, subcat_slug = _resolve_category_slugs(hit.get("type", ""), hit.get("category", ""), raw_name, tags)

        # Avoid classifying hotels/bus stops as temples/hospitals when category intent is explicit
        if intent_category and cat_slug != intent_category and cat_slug != "other-public-places":
            continue

        website = tags.get("website") or tags.get("contact:website") or tags.get("url")
        phone = tags.get("phone") or tags.get("contact:phone")
        email = tags.get("email") or tags.get("contact:email")
        opening_hours = tags.get("opening_hours")
        osm_type = hit.get("osm_type", "node")
        osm_id = hit.get("osm_id")
        ext_id = f"osm:{osm_type}/{osm_id}" if osm_id else None

        pid = _persist_discovered_place({
            "name": raw_name,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": hit.get("display_name"),
            "locality": addr.get("suburb") or addr.get("neighbourhood"),
            "city": city,
            "district": district,
            "state": state,
            "pincode": addr.get("postcode"),
            "website": website,
            "phone": phone,
            "email": email,
            "opening_hours": opening_hours,
            "latitude": lat,
            "longitude": lon,
            "data_source_name": "OpenStreetMap Nominatim",
            "external_id": ext_id,
            "external_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}" if osm_id else None,
            "raw_tags": tags,
        })
        if pid and pid not in discovered_ids:
            discovered_ids.append(pid)

    # 3. Overpass intent query for category+location across India
    ov_hits, ov_err = _fetch_overpass_intent(cleaned, norm_state_filter, city_filter, category_filter)
    if ov_err:
        errors.append(ov_err)
    elif ov_hits:
        sources_used.append("openstreetmap_overpass")

    for el in ov_hits:
        tags = el.get("tags") or {}
        name = (tags.get("name") or tags.get("name:en") or "").strip()
        if not name:
            continue
        lat = el.get("lat") if el.get("lat") is not None else (el.get("center") or {}).get("lat")
        lon = el.get("lon") if el.get("lon") is not None else (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        lat_f, lon_f = float(lat), float(lon)
        state, district, city = _resolve_india_location(
            lat_f,
            lon_f,
            {"state": tags.get("addr:state"), "city": tags.get("addr:city"), "county": tags.get("addr:district")},
        )
        if not state:
            continue
        if norm_state_filter and state.lower() != norm_state_filter.lower():
            continue
        osm_val = tags.get("amenity") or tags.get("railway") or tags.get("aeroway") or tags.get("shop") or tags.get("leisure") or tags.get("tourism") or ""
        cat_slug, subcat_slug = _resolve_category_slugs(str(osm_val), "", name, tags)
        if intent_category and cat_slug != intent_category:
            continue
        ext_id = f"osm:{el.get('type', 'node')}/{el.get('id')}"

        pid = _persist_discovered_place({
            "name": name,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": ", ".join(str(tags[k]) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city") if tags.get(k)),
            "locality": tags.get("addr:suburb"),
            "city": city or tags.get("addr:city"),
            "district": district,
            "state": state,
            "pincode": tags.get("addr:postcode"),
            "website": tags.get("website") or tags.get("contact:website"),
            "phone": tags.get("phone") or tags.get("contact:phone"),
            "email": tags.get("email"),
            "opening_hours": tags.get("opening_hours"),
            "latitude": lat_f,
            "longitude": lon_f,
            "data_source_name": "OpenStreetMap Overpass API",
            "external_id": ext_id,
            "external_url": f"https://www.openstreetmap.org/{el.get('type', 'node')}/{el.get('id')}",
            "raw_tags": tags,
        })
        if pid and pid not in discovered_ids:
            discovered_ids.append(pid)

    # 4. Optional Google Places API (New)
    g_query = f"{variants[0] if variants else category_filter}, {norm_state_filter or 'India'}"
    g_hits, g_status = _fetch_google_places(g_query)
    if g_status == "ok":
        sources_used.append("google_places_api")
    for gp in g_hits:
        loc = gp.get("location") or {}
        if loc.get("latitude") is None or loc.get("longitude") is None:
            continue
        lat_f, lon_f = float(loc["latitude"]), float(loc["longitude"])
        state, district, city = _resolve_india_location(lat_f, lon_f, {})
        if not state:
            continue
        if norm_state_filter and state.lower() != norm_state_filter.lower():
            continue
        disp = (gp.get("displayName") or {}).get("text") or ""
        if not disp:
            continue
        cat_slug, subcat_slug = _resolve_category_slugs("", " ".join(gp.get("types") or []), disp, {})
        pid = _persist_discovered_place({
            "name": disp,
            "category_slug": cat_slug,
            "subcategory_slug": subcat_slug,
            "address": gp.get("formattedAddress"),
            "city": city,
            "district": district,
            "state": state,
            "website": gp.get("websiteUri"),
            "phone": gp.get("nationalPhoneNumber"),
            "google_rating": gp.get("rating"),
            "google_user_ratings_total": gp.get("userRatingCount"),
            "latitude": lat_f,
            "longitude": lon_f,
            "data_source_name": "Google Places API (Official)",
            "external_id": f"google:{gp.get('id')}" if gp.get("id") else None,
            "raw_tags": {k: v for k, v in gp.items() if k != "photos"},
        })
        if pid and pid not in discovered_ids:
            discovered_ids.append(pid)

    # 5. Hydrate normalized list items from DB
    all_items: List[Dict[str, Any]] = []
    for pid in discovered_ids[:60]:
        row = query_one(
            """
            SELECT p.id, p.name, p.address, p.locality, p.city, p.district, p.state, p.pincode,
                   p.website, p.phone, p.opening_hours, p.google_rating, p.latitude, p.longitude,
                   p.record_origin, p.verification_status, p.last_discovered_at, p.updated_at,
                   c.slug AS category_slug, c.name AS category_name,
                   sc.name AS subcategory_name, ds.name AS data_source_name,
                   (SELECT COUNT(*) FROM facility_observations fo WHERE fo.place_id = p.id AND fo.status = 'AVAILABLE') AS available_count,
                   (SELECT COUNT(*) FROM facility_observations fo WHERE fo.place_id = p.id AND fo.status = 'UNAVAILABLE') AS unavailable_count
            FROM places p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories sc ON sc.id = p.subcategory_id
            LEFT JOIN data_sources ds ON ds.id = p.data_source_id
            WHERE p.id = %s AND p.is_active = 1
            """,
            (pid,),
        )
        if row:
            row["latitude"] = float(row["latitude"])
            row["longitude"] = float(row["longitude"])
            row["google_rating"] = float(row["google_rating"]) if row.get("google_rating") is not None else None
            row["updated_at"] = str(row["updated_at"]) if row.get("updated_at") else None
            row["last_discovered_at"] = str(row["last_discovered_at"]) if row.get("last_discovered_at") else None
            avail = int(row.get("available_count") or 0)
            unavail = int(row.get("unavailable_count") or 0)
            row["not_verified_count"] = max(0, 14 - avail - unavail)
            ext_ref = query_one("SELECT raw_tags_json FROM external_place_references WHERE place_id = %s LIMIT 1", (pid,))
            row["osm_hint_count"] = len(map_osm_tags_to_facility_hints(ext_ref["raw_tags_json"])) if ext_ref else 0
            all_items.append(row)

    # 6. Cache non-empty discovery response safely
    ttl_hours = int(current_app.config.get("DISCOVERY_CACHE_TTL_HOURS", 24))
    expires_str = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).strftime("%Y-%m-%d %H:%M:%S")
    if all_items:
        with db_transaction() as cur:
            cur.execute("SELECT id FROM discovery_cache WHERE query_hash = %s", (query_hash,))
            if cur.fetchone():
                cur.execute(
                    """
                    UPDATE discovery_cache
                    SET query_text = %s, results_json = %s, sources_used = %s, expires_at = %s
                    WHERE query_hash = %s
                    """,
                    ((cleaned or cache_key_raw)[:255], json.dumps(all_items, ensure_ascii=False), ",".join(sources_used), expires_str, query_hash),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO discovery_cache (query_hash, query_text, results_json, sources_used, expires_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (query_hash, (cleaned or cache_key_raw)[:255], json.dumps(all_items, ensure_ascii=False), ",".join(sources_used), expires_str),
                )

    total = len(all_items)
    start = max(0, (page - 1) * page_size)
    return {
        "items": all_items[start : start + page_size],
        "all_items_for_map": all_items[:100],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "cached": False,
        "sources_used": sources_used,
        "google_places_status": g_status,
        "errors": errors,
    }
