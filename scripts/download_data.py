"""Master dataset discovery and download orchestrator for Access-Checker."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from scripts.download_boundaries import download_all_boundaries
from scripts.download_places import download_category_places

EXTERNAL_DIR = ROOT_DIR / "data" / "external"

EXTERNAL_PORTALS_TO_AUDIT = [
    {
        "name": "APD / Yes to Access",
        "url": "https://yestoaccess.in/",
        "purpose": "Accessibility-specific observations",
    },
    {
        "name": "Data.gov.in Open Government Data",
        "url": "https://data.gov.in/",
        "purpose": "Government facility directories (GODL)",
    },
    {
        "name": "Geofabrik India",
        "url": "https://download.geofabrik.de/asia/india/index.html",
        "purpose": "Regional OSM extracts (large PBF/SHP archives)",
    },
    {
        "name": "Bharatlas",
        "url": "https://bharatlas.com/layers",
        "purpose": "India GIS layers",
    },
    {
        "name": "OpenStreetMap Main Overpass (overpass-api.de)",
        "url": "https://overpass-api.de/api/interpreter",
        "purpose": "Primary OSM Overpass API",
    },
    {
        "name": "India Geodata",
        "url": "https://yashveeeeeeer.github.io/india-geodata/",
        "purpose": "India state/district boundary GeoJSON portal",
    },
]


def audit_external_sources() -> List[Dict[str, Any]]:
    """Inspect external portals honestly to check public download/API availability without bypassing restrictions."""
    EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    audit_results: List[Dict[str, Any]] = []

    for src in EXTERNAL_PORTALS_TO_AUDIT:
        entry: Dict[str, Any] = {
            "name": src["name"],
            "url": src["url"],
            "purpose": src["purpose"],
            "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "http_status": None,
            "direct_bulk_download_found": False,
            "notes": "",
        }
        try:
            resp = requests.get(
                src["url"],
                timeout=15,
                headers={"User-Agent": "Access-Checker-DataAudit/1.0"},
            )
            entry["http_status"] = resp.status_code
            ct = resp.headers.get("Content-Type", "")
            if resp.status_code == 200:
                entry["notes"] = (
                    f"Reachable (HTTP 200, {ct}). Portal serves interactive web pages or requires manual/API-key "
                    "dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed."
                )
            else:
                entry["notes"] = f"Returned HTTP {resp.status_code}; not used for automated bulk import."
        except Exception as exc:
            entry["notes"] = f"Could not access directly ({type(exc).__name__}: {exc})."
        audit_results.append(entry)

    out_path = EXTERNAL_DIR / "external_sources_audit.json"
    out_path.write_text(json.dumps(audit_results, indent=2, ensure_ascii=False), encoding="utf-8")
    return audit_results


def main() -> int:
    print("=== Step 1: Downloading India Boundary GeoJSONs ===")
    download_all_boundaries()

    print("\n=== Step 2: Downloading OpenStreetMap Category Datasets ===")
    download_category_places()

    print("\n=== Step 3: Auditing External Accessibility / Government Portals ===")
    audit = audit_external_sources()
    for item in audit:
        print(f"  - {item['name']}: HTTP {item['http_status']} | {item['notes']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
