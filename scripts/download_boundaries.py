"""Download and validate real India State/UT and District boundary GeoJSON datasets."""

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

RAW_BOUNDARIES_DIR = ROOT_DIR / "data" / "raw" / "boundaries"
REPORTS_DIR = ROOT_DIR / "data" / "reports"
MANIFEST_PATH = REPORTS_DIR / "download_manifest.json"

BOUNDARY_SOURCES = [
    {
        "dataset_name": "India States and UTs Boundaries (ADM1)",
        "target_file": "india_states.geojson",
        "organization": "geoBoundaries (William & Mary geoLab) / India Geodata",
        "licence": "CC-BY 4.0 / ODC-By",
        "attribution": "geoBoundaries ADM1 Simplified India (wmgeolab/geoBoundaries)",
        "geographic_coverage": "All India (States & Union Territories)",
        "urls": [
            "https://github.com/wmgeolab/geoBoundaries/raw/main/releaseData/gbOpen/IND/ADM1/geoBoundaries-IND-ADM1_simplified.geojson",
            "https://raw.githubusercontent.com/Subhash9325/GeoJson-Data-of-Indian-States/master/Indian_States",
        ],
    },
    {
        "dataset_name": "India District Boundaries (ADM2)",
        "target_file": "india_districts.geojson",
        "organization": "geoBoundaries (William & Mary geoLab)",
        "licence": "CC-BY 4.0",
        "attribution": "geoBoundaries ADM2 Simplified India Districts (wmgeolab/geoBoundaries)",
        "geographic_coverage": "India Districts",
        "urls": [
            "https://github.com/wmgeolab/geoBoundaries/raw/main/releaseData/gbOpen/IND/ADM2/geoBoundaries-IND-ADM2_simplified.geojson",
        ],
    },
]


def _download_with_retry(url: str, timeout: int = 60, max_attempts: int = 3) -> requests.Response:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": "Access-Checker-DataPipeline/1.0 (civic accessibility research)"},
            )
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_err = exc
            if attempt < max_attempts:
                time.sleep(2 * attempt)
    raise RuntimeError(f"Failed after {max_attempts} attempts: {last_err}")


def _load_manifest() -> Dict[str, Any]:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"datasets": {}}


def _save_manifest(manifest: Dict[str, Any]) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def download_all_boundaries() -> List[Dict[str, Any]]:
    RAW_BOUNDARIES_DIR.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest()
    results: List[Dict[str, Any]] = []

    for src in BOUNDARY_SOURCES:
        out_path = RAW_BOUNDARIES_DIR / src["target_file"]
        record: Dict[str, Any] = {
            "dataset_name": src["dataset_name"],
            "source_organization": src["organization"],
            "original_source_url": src["urls"][0],
            "licence": src["licence"],
            "attribution": src["attribution"],
            "download_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "reference_date": "2023-2024 release",
            "geographic_coverage": src["geographic_coverage"],
            "important_fields": "shapeName / NAME_1 / NAME_2, geometry",
            "downloaded_record_count": 0,
            "valid_record_count": 0,
            "rejected_record_count": 0,
            "processing_status": "failed",
            "validation_status": "failed",
            "file_path": str(out_path.relative_to(ROOT_DIR)).replace("\\", "/"),
            "notes": "",
        }

        success = False
        errors: List[str] = []
        for url in src["urls"]:
            try:
                print(f"Downloading {src['dataset_name']} from {url} ...")
                resp = _download_with_retry(url)
                data = resp.json()
                features = data.get("features") if isinstance(data, dict) else None
                if not isinstance(features, list) or len(features) == 0:
                    raise ValueError("GeoJSON contains no features.")
                out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                record["original_source_url"] = url
                record["downloaded_record_count"] = len(features)
                record["valid_record_count"] = len(features)
                record["rejected_record_count"] = 0
                record["processing_status"] = "downloaded"
                record["validation_status"] = "valid_geojson"
                record["notes"] = f"Downloaded {len(features)} boundary features ({out_path.stat().st_size // 1024} KB)."
                success = True
                print(f"  -> Saved {len(features)} features to {out_path}")
                break
            except Exception as exc:
                errors.append(f"{url}: {exc}")

        if not success:
            record["notes"] = "Download failed: " + " | ".join(errors)
            print(f"  -> FAILED: {record['notes']}")

        manifest["datasets"][src["target_file"]] = record
        results.append(record)

    _save_manifest(manifest)
    return results


if __name__ == "__main__":
    download_all_boundaries()
