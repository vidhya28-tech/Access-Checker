"""Public places, categories, locations, search, nearby, and map API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request
import requests
import time
from threading import Lock

from backend.middleware.auth_middleware import csrf_required, rate_limit
from backend.models.place_model import (
    count_matching_places,
    get_karnataka_coverage_stats,
    get_map_markers,
    get_place_detail,
    list_categories,
    list_distinct_districts,
    list_facilities,
    search_nearby_places,
    search_places,
)
from backend.services.discovery_service import discover_places, enrich_place_website_evidence
from backend.utils.constants import INDIA_STATES_AND_UTS
from backend.utils.geo import validate_india_coordinates

places_bp = Blueprint("places", __name__, url_prefix="/api")
_coverage_cache = {
    "expires_at": 0,
    "data": None
}
_coverage_cache_lock = Lock()


@places_bp.get("/categories")
def api_categories():
    return jsonify({"categories": list_categories()})


@places_bp.get("/facilities")
def api_facilities():
    return jsonify({"facilities": list_facilities()})


@places_bp.get("/locations/states")
def api_states():
    return jsonify({"states": INDIA_STATES_AND_UTS})


@places_bp.get("/locations/districts")
def api_districts():
    state = request.args.get("state")
    return jsonify({"districts": list_distinct_districts(state)})


@places_bp.get("/places")
def api_search_places():
    try:
        page = int(request.args.get("page", 1))
        page_size = int(request.args.get("page_size", 20))
    except ValueError:
        return jsonify({"error": "Invalid pagination parameters."}), 400

    filters = {
        "q": request.args.get("q", ""),
        "state": request.args.get("state", ""),
        "district": request.args.get("district", ""),
        "city": request.args.get("city", ""),
        "category": request.args.get("category", ""),
        "facility": request.args.get("facility", ""),
        "status": request.args.get("status", ""),
        "verified_only": request.args.get("verified_only", ""),
        "record_origin": request.args.get("record_origin", ""),
        "survey_status": request.args.get("survey_status", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
        "sort": request.args.get("sort", "updated_desc"),
    }
    result = search_places(filters, page=page, page_size=page_size)
    return jsonify(result)


@places_bp.get("/places/nearby")
def api_nearby_places():
    ok, lat, lon, err = validate_india_coordinates(request.args.get("lat"), request.args.get("lon"))
    if not ok or lat is None or lon is None:
        return jsonify({"error": err or "Valid Indian latitude and longitude are required."}), 400

    try:
        radius_km = float(request.args.get("radius_km", 10.0))
    except ValueError:
        return jsonify({"error": "radius_km must be numeric."}), 400

    filters = {
        "q": request.args.get("q", ""),
        "state": request.args.get("state", ""),
        "district": request.args.get("district", ""),
        "category": request.args.get("category", ""),
        "facility": request.args.get("facility", ""),
        "status": request.args.get("status", ""),
        "verified_only": request.args.get("verified_only", ""),
    }
    items = search_nearby_places(lat, lon, radius_km=radius_km, filters=filters)
    return jsonify({"items": items, "count": len(items), "center": {"latitude": lat, "longitude": lon}, "radius_km": radius_km})


@places_bp.get("/places/map")
def api_map_markers():
    filters = {
        "q": request.args.get("q", ""),
        "state": request.args.get("state", ""),
        "district": request.args.get("district", ""),
        "city": request.args.get("city", ""),
        "category": request.args.get("category", ""),
        "facility": request.args.get("facility", ""),
        "status": request.args.get("status", ""),
        "verified_only": request.args.get("verified_only", ""),
        "record_origin": request.args.get("record_origin", ""),
        "survey_status": request.args.get("survey_status", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
    }
    try:
        limit = int(request.args.get("limit", 400))
    except ValueError:
        limit = 400
    markers = get_map_markers(filters, limit=limit)
    total_matching = count_matching_places(filters)
    return jsonify({
        "markers": markers,
        "count": len(markers),
        "loaded_count": len(markers),
        "total_matching": total_matching,
        "marker_note": "Map markers show identified public places and do not imply accessibility verification unless status is 'verified'.",
    })


@places_bp.get("/places/discover")
@rate_limit("general")
def api_discover_places():
    q = request.args.get("q", "").strip()
    state = request.args.get("state", "").strip()
    district = request.args.get("district", "").strip()
    city = request.args.get("city", "").strip()
    category = request.args.get("category", "").strip()
    refresh = str(request.args.get("refresh", "")).lower() in {"1", "true", "yes"}
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(50, max(1, int(request.args.get("page_size", 12))))
    except ValueError:
        return jsonify({"error": "Invalid pagination parameters."}), 400

    result = discover_places(
        query=q,
        state_filter=state,
        district_filter=district,
        city_filter=city,
        category_filter=category,
        force_refresh=refresh,
        page=page,
        page_size=page_size,
    )
    return jsonify(result)


@places_bp.post("/places/<int:place_id>/refresh-discovery")
@rate_limit("general")
@csrf_required
def api_refresh_place_discovery(place_id: int):
    force = str(request.args.get("force", "1")).lower() in {"1", "true", "yes"}
    res = enrich_place_website_evidence(place_id, force_refresh=force)
    detail = get_place_detail(place_id)
    if not detail:
        return jsonify({"error": "Public place not found."}), 404
    return jsonify({"enrichment": res, "place": detail})


@places_bp.get("/places/karnataka-coverage")
def api_karnataka_coverage():
    return jsonify(get_karnataka_coverage_stats())
   


@places_bp.post("/places/<int:place_id>/refresh-discovery")
@rate_limit("general")
@csrf_required
def api_refresh_place_discovery(place_id: int):
    force = str(request.args.get("force", "1")).lower() in {"1", "true", "yes"}
    res = enrich_place_website_evidence(place_id, force_refresh=force)
    detail = get_place_detail(place_id)
    if not detail:
        return jsonify({"error": "Public place not found."}), 404
    return jsonify({"enrichment": res, "place": detail})


@places_bp.get("/places/karnataka-coverage")
def api_karnataka_coverage():
    current_time = time.time()

    with _coverage_cache_lock:
        if (
            _coverage_cache["data"] is not None
            and current_time < _coverage_cache["expires_at"]
        ):
            return jsonify(_coverage_cache["data"])

        data = get_karnataka_coverage_stats()
        _coverage_cache["data"] = data
        _coverage_cache["expires_at"] = current_time + 300

        return jsonify(data)


@places_bp.get("/places/<int:place_id>")
def api_place_detail(place_id: int):
    detail = get_place_detail(place_id)
    if not detail:
        return jsonify({"error": "Public place not found."}), 404
    return jsonify({"place": detail})


@places_bp.get("/places/<int:place_id>/route")
@rate_limit("general")
def api_place_route(place_id: int):
    """Return real route directions only when ROUTING_SERVICE_URL is configured and reachable.

    Never invents synthetic route geometry or estimated travel times.
    """
    detail = get_place_detail(place_id)
    if not detail:
        return jsonify({"error": "Public place not found."}), 404

    ok, orig_lat, orig_lon, err = validate_india_coordinates(
        request.args.get("origin_lat"), request.args.get("origin_lon")
    )
    if not ok or orig_lat is None or orig_lon is None:
        return jsonify({"error": err or "Valid Indian origin coordinates are required."}), 400

    dest_lat = float(detail["latitude"])
    dest_lon = float(detail["longitude"])
    osm_url = (
        f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"
        f"&route={orig_lat}%2C{orig_lon}%3B{dest_lat}%2C{dest_lon}"
    )

    routing_base = (current_app.config.get("ROUTING_SERVICE_URL") or "").strip().rstrip("/")
    if not routing_base:
        return jsonify({
            "available": False,
            "destination": {"id": place_id, "name": detail["name"], "latitude": dest_lat, "longitude": dest_lon},
            "origin": {"latitude": orig_lat, "longitude": orig_lon},
            "message": "Route directions service is currently unavailable (ROUTING_SERVICE_URL is not configured).",
            "external_osm_directions_url": osm_url,
            "accessibility_notice": "Navigation route distance/duration is separate from accessibility verification.",
        })

    try:
        endpoint = f"{routing_base}/route/v1/driving/{orig_lon},{orig_lat};{dest_lon},{dest_lat}"
        resp = requests.get(
            endpoint,
            params={"overview": "full", "geometries": "geojson", "steps": "true"},
            timeout=8,
        )
        resp.raise_for_status()
        payload = resp.json()
        routes = payload.get("routes") or []
        if not routes:
            return jsonify({
                "available": False,
                "message": "No driving route returned by configured routing service.",
                "external_osm_directions_url": osm_url,
                "accessibility_notice": "Navigation route is separate from accessibility verification.",
            })
        top = routes[0]
        return jsonify({
            "available": True,
            "provider": routing_base,
            "distance_meters": float(top.get("distance") or 0),
            "duration_seconds": float(top.get("duration") or 0),
            "geometry": top.get("geometry"),
            "external_osm_directions_url": osm_url,
            "accessibility_notice": "Navigation route is separate from accessibility verification.",
        })
    except Exception as exc:
        return jsonify({
            "available": False,
            "message": f"Routing service is currently unreachable: {exc}",
            "external_osm_directions_url": osm_url,
            "accessibility_notice": "Navigation route is separate from accessibility verification.",
        })
