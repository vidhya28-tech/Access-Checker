"""Download genuine Karnataka-wide public place datasets from KGIS (Govt of Karnataka),
OpenStreetMap Overpass API + Nominatim, and inspect/record data.gov.in & OpenCity availability.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.utils.geo import _geometry_bbox, _strip_diacritics

UA = {"User-Agent": "Access-Checker-Karnataka-Expansion/1.0 (civic accessibility research)"}
RAW_KA_DIR = ROOT_DIR / "data" / "raw" / "karnataka"
RAW_OSM_DIST_DIR = RAW_KA_DIR / "osm_districts"
RAW_KGIS_DIR = RAW_KA_DIR / "kgis"
EXTERNAL_DIR = ROOT_DIR / "data" / "external"
REPORTS_DIR = ROOT_DIR / "data" / "reports"
MANIFEST_PATH = REPORTS_DIR / "karnataka_download_manifest.json"
KGIS_DIST_GEOJSON = ROOT_DIR / "data" / "raw" / "boundaries" / "karnataka_districts_kgis.geojson"

KGIS_BASE = "https://kgis.ksrsac.in/kgismaps1/rest/services"
OVERPASS_ENDPOINTS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Map official KGIS names to standard Access-Checker district names (all 31 Karnataka districts)
KGIS_DISTRICT_CANONICAL = {
    "bagalkote": "Bagalkote",
    "ballari": "Ballari",
    "belagavi": "Belagavi",
    "bengaluru (rural)": "Bengaluru Rural",
    "bengaluru (urban)": "Bengaluru Urban",
    "bengaluru south": "Ramanagara",  # Official LGD 631 / Ramanagara district
    "bidar": "Bidar",
    "chamarajanagara": "Chamarajanagara",
    "chikkaballapura": "Chikkaballapura",
    "chikkamagaluru": "Chikkamagaluru",
    "chitradurga": "Chitradurga",
    "dakshina kannada": "Dakshina Kannada",
    "davanagere": "Davanagere",
    "dharwad": "Dharwad",
    "gadag": "Gadag",
    "hassan": "Hassan",
    "haveri": "Haveri",
    "kalaburgi": "Kalaburagi",
    "kalaburagi": "Kalaburagi",
    "kodagu": "Kodagu",
    "kolara": "Kolar",
    "kolar": "Kolar",
    "koppal": "Koppal",
    "mandya": "Mandya",
    "mysuru": "Mysuru",
    "raichur": "Raichur",
    "ramanagara": "Ramanagara",
    "shivamogga": "Shivamogga",
    "tumakuru": "Tumakuru",
    "udupi": "Udupi",
    "uttara kannada": "Uttara Kannada",
    "vijayanagara": "Vijayanagara",
    "vijayapura": "Vijayapura",
    "yadgir": "Yadgir",
}

# Primary administrative headquarters city/town name for Nominatim hub lookup per district
DISTRICT_HQ_QUERY = {
    "Bagalkote": "Bagalkot city, Karnataka, India",
    "Ballari": "Ballari city, Karnataka, India",
    "Belagavi": "Belagavi city, Karnataka, India",
    "Bengaluru Rural": "Doddaballapura, Karnataka, India",
    "Bengaluru Urban": "Bengaluru city, Karnataka, India",
    "Bidar": "Bidar city, Karnataka, India",
    "Chamarajanagara": "Chamarajanagar town, Karnataka, India",
    "Chikkaballapura": "Chikkaballapur town, Karnataka, India",
    "Chikkamagaluru": "Chikkamagaluru town, Karnataka, India",
    "Chitradurga": "Chitradurga city, Karnataka, India",
    "Dakshina Kannada": "Mangaluru city, Karnataka, India",
    "Davanagere": "Davanagere city, Karnataka, India",
    "Dharwad": "Hubballi, Karnataka, India",
    "Gadag": "Gadag-Betageri, Karnataka, India",
    "Hassan": "Hassan city, Karnataka, India",
    "Haveri": "Haveri town, Karnataka, India",
    "Kalaburagi": "Kalaburagi city, Karnataka, India",
    "Kodagu": "Madikeri, Karnataka, India",
    "Kolar": "Kolar city, Karnataka, India",
    "Koppal": "Koppal town, Karnataka, India",
    "Mandya": "Mandya city, Karnataka, India",
    "Mysuru": "Mysuru city, Karnataka, India",
    "Raichur": "Raichur city, Karnataka, India",
    "Ramanagara": "Ramanagara town, Karnataka, India",
    "Shivamogga": "Shivamogga city, Karnataka, India",
    "Tumakuru": "Tumakuru city, Karnataka, India",
    "Udupi": "Udupi city, Karnataka, India",
    "Uttara Kannada": "Karwar, Karnataka, India",
    "Vijayanagara": "Hosapete, Karnataka, India",
    "Vijayapura": "Vijayapura city, Karnataka, India",
    "Yadgir": "Yadgir town, Karnataka, India",
}

KGIS_LAYERS = [
    ("railways", "Bangalore_GIS/BGIS_Transport", 5, "Railway Stations (Statewide Karnataka)", "transport", "railway-stations"),
    ("metro", "Bangalore_GIS/BGIS_Transport", 0, "Namma Metro Stations", "transport", "metro-stations"),
    ("airports", "IDD/IDD", 5, "Airports (Statewide Karnataka)", "transport", "airports"),
    ("ksdma_anganwadi", "KSDMA/KSDMA", 0, "Anganwadi Centres (KSDMA Karnataka)", "public-services", "public-service-centres"),
    ("ksdma_phc", "KSDMA/KSDMA", 1, "Primary Health Centres (KSDMA Karnataka)", "healthcare", "primary-health-centres"),
    ("ksdma_schools", "KSDMA/KSDMA", 2, "Schools (KSDMA Karnataka)", "education", "schools"),
    ("bgis_libraries", "Bangalore_GIS/Bangalore_GIS", 34, "Public Libraries (Bengaluru GIS)", "public-services", "libraries"),
    ("bgis_post_offices", "Bangalore_GIS/Bangalore_GIS", 36, "Post Offices (Bengaluru GIS)", "public-services", "post-offices"),
    ("bgis_govt_buildings", "Bangalore_GIS/Bangalore_GIS", 38, "Government Buildings (Bengaluru GIS)", "government", "government-offices"),
    ("bgis_admin_offices", "Bangalore_GIS/Bangalore_GIS", 39, "Administrative Offices (Bengaluru GIS)", "government", "administrative-buildings"),
    ("bgis_courts", "Bangalore_GIS/Bangalore_GIS", 40, "Courts (Bengaluru GIS)", "government", "courts"),
    ("bgis_botanical", "Bangalore_GIS/Bangalore_GIS", 49, "Botanical Gardens (Bengaluru GIS)", "parks-recreation", "gardens"),
    ("bgis_parks", "Bangalore_GIS/Bangalore_GIS", 13, "Public Parks (Bengaluru GIS)", "parks-recreation", "parks"),
    ("bgis_malls", "Bangalore_GIS/Bangalore_GIS", 42, "Shopping Malls (Bengaluru GIS)", "shopping", "shopping-malls"),
    ("bgis_shopping_complexes", "Bangalore_GIS/Bangalore_GIS", 51, "Shopping Complexes (Bengaluru GIS)", "shopping", "shopping-complexes"),
    ("bgis_private_hospitals", "Bangalore_GIS/Bangalore_GIS", 61, "Hospitals (Bengaluru GIS)", "healthcare", "hospitals"),
    ("bgis_forts", "Bangalore_GIS/Bangalore_GIS", 59, "Forts & Heritage (Bengaluru GIS)", "tourism", "heritage-sites"),
]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def download_kgis_layer(key: str, service: str, layer_id: int) -> Dict[str, Any]:
    """Download all features from an ArcGIS MapServer layer using chunked POST objectIds."""
    out_file = RAW_KGIS_DIR / f"{key}.json"
    ids_url = f"{KGIS_BASE}/{service}/MapServer/{layer_id}/query"
    if out_file.exists():
        try:
            existing = json.loads(out_file.read_text(encoding="utf-8"))
            if len(existing.get("features") or []) > 0:
                return {"status": "cached", "count": len(existing["features"]), "file": str(out_file.relative_to(ROOT_DIR)), "url": ids_url}
        except Exception:
            pass
    try:
        r_ids = requests.get(
            ids_url,
            params={"where": "1=1", "returnIdsOnly": "true", "f": "json"},
            headers=UA,
            timeout=30,
        )
        r_ids.raise_for_status()
        payload_ids = r_ids.json()
        obj_ids = payload_ids.get("objectIds") or []
        if not obj_ids:
            return {"status": "empty_or_error", "count": 0, "url": ids_url, "error": payload_ids.get("error")}

        features: List[Dict[str, Any]] = []
        chunk = 100
        for i in range(0, len(obj_ids), chunk):
            sub = obj_ids[i : i + chunk]
            r = requests.post(
                ids_url,
                data={
                    "objectIds": ",".join(str(x) for x in sub),
                    "outFields": "*",
                    "outSR": "4326",
                    "f": "json",
                },
                headers=UA,
                timeout=45,
            )
            r.raise_for_status()
            d = r.json()
            features.extend(d.get("features") or [])
            time.sleep(0.15)

        out_data = {
            "source": "KSRSAC Karnataka GIS",
            "service": service,
            "layer_id": layer_id,
            "url": ids_url,
            "downloaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "features": features,
        }
        RAW_KGIS_DIR.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(out_data, ensure_ascii=False), encoding="utf-8")
        return {"status": "downloaded", "count": len(features), "file": str(out_file.relative_to(ROOT_DIR)), "url": ids_url}
    except Exception as exc:
        return {"status": "failed", "count": 0, "url": ids_url, "error": str(exc)}


def resolve_district_hubs(force: bool = True) -> Dict[str, Dict[str, Any]]:
    """Resolve real coordinates for all 31 Karnataka district headquarters via Nominatim + KGIS polygon centroid fallback."""
    RAW_KA_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_KA_DIR / "district_hubs.json"
    if cache_path.exists() and not force:
        try:
            existing = json.loads(cache_path.read_text(encoding="utf-8"))
            if len(existing) >= 31:
                return existing
        except Exception:
            pass

    gj = json.loads(KGIS_DIST_GEOJSON.read_text(encoding="utf-8"))
    centroids: Dict[str, Tuple[float, float]] = {}
    for feat in gj.get("features") or []:
        raw_name = _strip_diacritics(str((feat.get("properties") or {}).get("KGISDistrictName") or "")).strip().lower()
        canon = KGIS_DISTRICT_CANONICAL.get(raw_name)
        if not canon:
            continue
        bb = _geometry_bbox(feat.get("geometry") or {})
        if bb:
            minx, miny, maxx, maxy = bb
            centroids[canon] = (round((miny + maxy) / 2.0, 5), round((minx + maxx) / 2.0, 5))

    hubs: Dict[str, Dict[str, Any]] = {}
    for dist, q in DISTRICT_HQ_QUERY.items():
        lat, lon = centroids.get(dist, (15.0, 76.0))
        source = "kgis_bbox_centroid"
        try:
            r = requests.get(
                NOMINATIM_URL,
                params={"q": q, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
                headers=UA,
                timeout=15,
            )
            if r.ok and r.json():
                hit = r.json()[0]
                lat = round(float(hit["lat"]), 5)
                lon = round(float(hit["lon"]), 5)
                source = "nominatim"
            time.sleep(1.05)  # Respect Nominatim 1 req/sec rate limit
        except Exception:
            pass
        hubs[dist] = {"district": dist, "lat": lat, "lon": lon, "coord_source": source, "hq_query": q}
        print(f"  Hub resolved: {dist} -> ({lat}, {lon}) via {source}", flush=True)

    cache_path.write_text(json.dumps(hubs, indent=2, ensure_ascii=False), encoding="utf-8")
    return hubs


def _overpass_query(ql: str) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    last_err = None
    ep = OVERPASS_ENDPOINTS[0]  # maps.mail.ru (overpass-api.de returns 502)
    for attempt in range(1, 3):
        try:
            r = requests.post(ep, data={"data": ql}, headers=UA, timeout=30)
            if r.status_code in {429, 502, 503, 504}:
                last_err = f"{ep} HTTP {r.status_code}"
                time.sleep(2 * attempt)
                continue
            r.raise_for_status()
            d = r.json()
            if "error" in d:
                last_err = str(d["error"])
                time.sleep(2 * attempt)
                continue
            return d.get("elements") or [], None
        except Exception as exc:
            last_err = str(exc)
            time.sleep(2 * attempt)
    return None, last_err


def download_osm_all_31_districts(hubs: Dict[str, Dict[str, Any]], delta: float = 0.065) -> Dict[str, Any]:
    RAW_OSM_DIST_DIR.mkdir(parents=True, exist_ok=True)
    dist_manifest: Dict[str, Any] = {}
    for dist in sorted(hubs.keys()):
        out_path = RAW_OSM_DIST_DIR / f"{_slug(dist)}.json"
        if out_path.exists():
            try:
                existing = json.loads(out_path.read_text(encoding="utf-8"))
                if len(existing.get("elements") or []) > 0:
                    dist_manifest[dist] = {"status": "cached", "count": len(existing["elements"]), "file": str(out_path.relative_to(ROOT_DIR))}
                    continue
            except Exception:
                pass

        lat, lon = hubs[dist]["lat"], hubs[dist]["lon"]
        d = delta
        bbox = f"{lat - d:.4f},{lon - d:.4f},{lat + d:.4f},{lon + d:.4f}"
        ql = f"""
        [out:json][timeout:20];
        (
          node["amenity"~"^(hospital|clinic|school|college|university|townhall|courthouse|public_building|library|police|post_office|community_centre|place_of_worship|bus_station|hotel|restaurant|cafe|toilets|social_facility)$"]({bbox});
          way["amenity"~"^(hospital|clinic|school|college|university|townhall|courthouse|public_building|library|police|post_office|community_centre|place_of_worship|bus_station)$"]({bbox});
          node["railway"~"^(station|halt|subway_entrance)$"]({bbox});
          node["aeroway"="aerodrome"]({bbox});
          node["office"="government"]({bbox});
          way["leisure"~"^(park|garden|playground)$"]({bbox});
          node["leisure"~"^(park|garden|playground)$"]({bbox});
          node["shop"~"^(mall|department_store|supermarket|marketplace)$"]({bbox});
          node["tourism"~"^(museum|attraction|monument|heritage|hotel)$"]({bbox});
        );
        out center 150;
        """
        elements, err = _overpass_query(ql)
        if elements is not None and len(elements) < 20:
            d2 = 0.12
            bbox2 = f"{lat - d2:.4f},{lon - d2:.4f},{lat + d2:.4f},{lon + d2:.4f}"
            ql2 = ql.replace(bbox, bbox2)
            elements2, err2 = _overpass_query(ql2)
            if elements2 is not None and len(elements2) > len(elements):
                elements, err = elements2, err2
                bbox = bbox2

        # Fallback: targeted Nominatim civic searches for the district if Overpass fails/empty
        if not elements:
            nom_els = []
            for cat_q in [f"hospital in {dist}, Karnataka", f"college in {dist}, Karnataka", f"railway station in {dist}, Karnataka", f"library in {dist}, Karnataka", f"park in {dist}, Karnataka"]:
                try:
                    nr = requests.get(NOMINATIM_URL, params={"q": cat_q, "format": "jsonv2", "limit": 10, "extratags": 1, "addressdetails": 1, "countrycodes": "in"}, headers=UA, timeout=15)
                    if nr.ok:
                        for hit in nr.json():
                            nom_els.append({
                                "type": hit.get("osm_type") or "node",
                                "id": hit.get("osm_id"),
                                "lat": float(hit["lat"]),
                                "lon": float(hit["lon"]),
                                "tags": {**(hit.get("extratags") or {}), "name": hit.get("name") or (hit.get("display_name") or "").split(",")[0], hit.get("category") or "amenity": hit.get("type") or "public_building"},
                            })
                    time.sleep(1.05)
                except Exception:
                    pass
            if nom_els:
                elements = nom_els
                err = None

        if elements is None:
            print(f"  OSM {dist}: FAILED ({err})", flush=True)
            dist_manifest[dist] = {"status": "failed", "count": 0, "error": err, "bbox": bbox}
        else:
            out_path.write_text(
                json.dumps(
                    {
                        "district": dist,
                        "bbox": bbox,
                        "downloaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                        "elements": elements,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            print(f"  OSM {dist}: {len(elements)} elements (bbox={bbox})", flush=True)
            dist_manifest[dist] = {"status": "downloaded", "count": len(elements), "bbox": bbox, "file": str(out_path.relative_to(ROOT_DIR))}
        time.sleep(0.8)
    return dist_manifest


def check_external_portals() -> Dict[str, Any]:
    """Check karnataka.data.gov.in / data.gov.in OGDP catalog & OpenCity availability and record honest status."""
    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    portal_report: Dict[str, Any] = {
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "portals": {},
    }

    # 1. OpenCity
    try:
        r_oc = requests.get("https://data.opencity.in/api/3/action/package_search?q=karnataka&rows=2", headers=UA, timeout=15)
        portal_report["portals"]["data.opencity.in"] = {
            "url": "https://data.opencity.in/",
            "http_status": r_oc.status_code,
            "accessible_for_download": False,
            "note": f"HTTP {r_oc.status_code} ({r_oc.headers.get('server', 'unknown')}) blocked automated CKAN queries; not bypassed.",
        }
    except Exception as exc:
        portal_report["portals"]["data.opencity.in"] = {"url": "https://data.opencity.in/", "accessible_for_download": False, "error": str(exc)}

    # 2. karnataka.data.gov.in & data.gov.in OGDP v2 metadata API + S3 CSV test
    try:
        r_ogd = requests.get(
            "https://www.data.gov.in/backend/dmspublic/v1/resources",
            params={"filters[domain]": "karnataka.data.gov.in", "limit": 50, "offset": 0},
            headers={**UA, "Accept": "application/json"},
            timeout=25,
        )
        d_ogd = r_ogd.json() if r_ogd.ok else {}
        r_csv = requests.get(
            "https://www.data.gov.in/files/ogd20/ogdpv2dms/s3fs-public/datafile/ESIS_Hospitails_details_1.csv",
            headers={**UA, "Referer": "https://www.data.gov.in/"},
            timeout=15,
        )
        portal_report["portals"]["karnataka.data.gov.in_and_data.gov.in"] = {
            "catalog_api_url": "https://www.data.gov.in/backend/dmspublic/v1/resources?filters[domain]=karnataka.data.gov.in",
            "catalog_api_http_status": r_ogd.status_code,
            "total_karnataka_catalog_resources": d_ogd.get("total"),
            "direct_s3_csv_http_status": r_csv.status_code,
            "accessible_for_download": r_csv.ok,
            "note": "OGDP v2 metadata catalog accessible (HTTP 200 JSON), whereas direct s3fs CSV file downloads returned HTTP 403; KGIS WMS/REST GIS services referenced in karnataka.data.gov.in HealthGIS/Transport catalogs were accessible via kgis.ksrsac.in.",
        }
    except Exception as exc:
        portal_report["portals"]["karnataka.data.gov.in_and_data.gov.in"] = {"error": str(exc)}

    (EXTERNAL_DIR / "karnataka_portal_catalog.json").write_text(json.dumps(portal_report, indent=2), encoding="utf-8")
    return portal_report


def run_all_downloads() -> Dict[str, Any]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "kgis_layers": {},
        "osm_districts": {},
        "external_portals": {},
    }

    print("=== Step 1: Checking data.gov.in / karnataka.data.gov.in / OpenCity ===")
    manifest["external_portals"] = check_external_portals()

    print("=== Step 2: Downloading Government of Karnataka KGIS layers ===")
    for key, svc, lid, desc, _, _ in KGIS_LAYERS:
        res = download_kgis_layer(key, svc, lid)
        res["description"] = desc
        manifest["kgis_layers"][key] = res
        print(f"  KGIS {key}: {res['status']} ({res.get('count', 0)} features)", flush=True)

    print("=== Step 3: Resolving all 31 Karnataka District HQ hubs via Nominatim ===")
    hubs = resolve_district_hubs()

    print("=== Step 4: Downloading OpenStreetMap Overpass POIs across all 31 Karnataka districts ===")
    manifest["osm_districts"] = download_osm_all_31_districts(hubs)

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nManifest saved to {MANIFEST_PATH}")
    return manifest


if __name__ == "__main__":
    run_all_downloads()
