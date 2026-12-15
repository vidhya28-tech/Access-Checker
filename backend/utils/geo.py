"""Geographic utilities for India coordinates, boundary validation, and distance search."""

from __future__ import annotations

import json
import math
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.utils.constants import INDIA_STATES_AND_UTS, KARNATAKA_DISTRICT_ALIASES, STATE_ALIASES

# Broad bounding box for India including Andaman & Nicobar and Lakshadweep
INDIA_LAT_MIN = 6.4
INDIA_LAT_MAX = 37.6
INDIA_LON_MIN = 68.1
INDIA_LON_MAX = 97.45


def _strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_state_name(raw_state: str | None) -> Optional[str]:
    """Normalize a state/UT name (including IAST diacritics) to canonical official spelling."""
    if not raw_state:
        return None
    cleaned = _strip_diacritics(" ".join(str(raw_state).strip().split()))
    lower = cleaned.lower()
    if lower in STATE_ALIASES:
        return STATE_ALIASES[lower]
    for canonical in INDIA_STATES_AND_UTS:
        if canonical.lower() == lower:
            return canonical
    return None


def normalize_karnataka_district(raw_district: str | None) -> Optional[str]:
    """Normalize a Karnataka district spelling or alias to its canonical 31-district name."""
    if not raw_district:
        return None
    cleaned = _strip_diacritics(" ".join(str(raw_district).strip().split()))
    cleaned = cleaned.replace(" district", "").replace(" District", "").strip()
    lower = cleaned.lower()
    if lower in KARNATAKA_DISTRICT_ALIASES:
        return KARNATAKA_DISTRICT_ALIASES[lower]
    return cleaned or None


def validate_india_coordinates(lat: Any, lon: Any) -> Tuple[bool, Optional[float], Optional[float], str]:
    """Validate numeric latitude/longitude and check against India geographic bounds."""
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False, None, None, "Latitude and longitude must be valid numbers."

    if math.isnan(lat_f) or math.isnan(lon_f) or math.isinf(lat_f) or math.isinf(lon_f):
        return False, None, None, "Latitude and longitude must be finite numbers."

    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        return False, None, None, "Coordinates are outside valid Earth bounds."

    if not (INDIA_LAT_MIN <= lat_f <= INDIA_LAT_MAX and INDIA_LON_MIN <= lon_f <= INDIA_LON_MAX):
        return (
            False,
            lat_f,
            lon_f,
            f"Coordinates ({lat_f:.5f}, {lon_f:.5f}) lie outside India's geographic bounding box.",
        )

    return True, round(lat_f, 7), round(lon_f, 7), ""


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _point_in_ring(lon: float, lat: float, ring: List[List[float]]) -> bool:
    """Ray-casting point-in-polygon check for a single linear ring."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def point_in_geojson_geometry(lon: float, lat: float, geometry: Dict[str, Any]) -> bool:
    """Check if (lon, lat) lies inside a GeoJSON Polygon or MultiPolygon."""
    if not geometry:
        return False
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        if not coords or not _point_in_ring(lon, lat, coords[0]):
            return False
        # Exclude holes
        for hole in coords[1:]:
            if _point_in_ring(lon, lat, hole):
                return False
        return True
    if gtype == "MultiPolygon":
        for poly in coords:
            if poly and _point_in_ring(lon, lat, poly[0]):
                in_hole = any(_point_in_ring(lon, lat, hole) for hole in poly[1:])
                if not in_hole:
                    return True
        return False
    return False


def _geometry_bbox(geometry: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    """Compute (min_lon, min_lat, max_lon, max_lat) for fast pre-filtering."""
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if not coords:
        return None
    lons: List[float] = []
    lats: List[float] = []
    if gtype == "Polygon":
        for pt in coords[0]:
            lons.append(pt[0])
            lats.append(pt[1])
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly:
                for pt in poly[0]:
                    lons.append(pt[0])
                    lats.append(pt[1])
    if not lons:
        return None
    return (min(lons), min(lats), max(lons), max(lats))


class BoundaryIndex:
    """Lightweight in-memory GeoJSON boundary index for India state/district lookup."""

    def __init__(self) -> None:
        self.features: List[Dict[str, Any]] = []

    @classmethod
    def from_geojson(cls, path: Path, name_keys: Tuple[str, ...]) -> "BoundaryIndex":
        idx = cls()
        if not path.exists():
            return idx
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        for feat in data.get("features", []):
            props = feat.get("properties") or {}
            geom = feat.get("geometry") or {}
            bbox = _geometry_bbox(geom)
            if not bbox:
                continue
            label = None
            for k in name_keys:
                if props.get(k):
                    label = str(props[k]).strip()
                    break
            if label:
                idx.features.append({
                    "name": label,
                    "properties": props,
                    "geometry": geom,
                    "bbox": bbox,
                })
        return idx

    def find_match(self, lat: float, lon: float) -> Optional[Dict[str, Any]]:
        for feat in self.features:
            min_lon, min_lat, max_lon, max_lat = feat["bbox"]
            if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat):
                continue
            if point_in_geojson_geometry(lon, lat, feat["geometry"]):
                return feat
        return None
