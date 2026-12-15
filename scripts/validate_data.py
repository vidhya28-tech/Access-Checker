"""Validate normalized place datasets against India geographic boundaries and schema rules."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Tuple

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.utils.geo import BoundaryIndex, validate_india_coordinates

RAW_BOUNDARIES_DIR = ROOT_DIR / "data" / "raw" / "boundaries"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
REPORTS_DIR = ROOT_DIR / "data" / "reports"
MANIFEST_PATH = REPORTS_DIR / "download_manifest.json"


def load_india_state_index() -> Optional[BoundaryIndex]:
    state_geo = RAW_BOUNDARIES_DIR / "india_states.geojson"
    if not state_geo.exists():
        return None
    return BoundaryIndex.from_geojson(state_geo, ("shapeName", "NAME_1", "ST_NM", "name"))


def validate_record_row(row: Dict[str, Any], state_index: Optional[BoundaryIndex] = None) -> Tuple[bool, str]:
    """Validate a single normalized place row."""
    name = str(row.get("name", "")).strip()
    if len(name) < 2:
        return False, "Missing or too-short place name"

    ok_coords, lat, lon, err = validate_india_coordinates(row.get("latitude"), row.get("longitude"))
    if not ok_coords or lat is None or lon is None:
        return False, err

    if state_index and state_index.features:
        matched = state_index.find_match(lat, lon)
        if not matched:
            return False, "Coordinates fall outside India state boundary polygons"

    return True, ""


def validate_all_normalized(chunk_size: int = 1000) -> Dict[str, Dict[str, int]]:
    norm_dir = PROCESSED_DIR / "normalized"
    valid_dir = PROCESSED_DIR / "validated"
    rejected_dir = REPORTS_DIR / "rejected"
    valid_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    state_index = load_india_state_index()
    if state_index and state_index.features:
        print(f"Loaded {len(state_index.features)} India state/UT boundary polygons for validation.")
    else:
        print("Warning: India state GeoJSON not present; validating with India bounding box only.")

    stats: Dict[str, Dict[str, int]] = {}
    for csv_path in sorted(norm_dir.glob("*.csv")):
        cat_slug = csv_path.stem
        out_valid = valid_dir / f"{cat_slug}.csv"
        out_rej = rejected_dir / f"{cat_slug}_rejected.csv"
        for p in (out_valid, out_rej):
            if p.exists():
                p.unlink()

        valid_cnt = 0
        rej_cnt = 0
        for chunk_df in pd.read_csv(csv_path, chunksize=chunk_size, dtype=str, keep_default_na=False):
            valid_rows = []
            rej_rows = []
            for row in chunk_df.to_dict(orient="records"):
                ok, reason = validate_record_row(row, state_index)
                if ok:
                    valid_rows.append(row)
                else:
                    row["rejection_reason"] = reason
                    rej_rows.append(row)
            if valid_rows:
                pd.DataFrame(valid_rows).to_csv(out_valid, mode="a", header=(valid_cnt == 0), index=False, encoding="utf-8")
                valid_cnt += len(valid_rows)
            if rej_rows:
                pd.DataFrame(rej_rows).to_csv(out_rej, mode="a", header=(rej_cnt == 0), index=False, encoding="utf-8")
                rej_cnt += len(rej_rows)

        stats[cat_slug] = {"valid": valid_cnt, "rejected": rej_cnt}
        print(f"Validated {cat_slug}: {valid_cnt} valid, {rej_cnt} rejected.")

    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        folder_map = {
            "healthcare": "osm_healthcare_india.json",
            "education": "osm_education_india.json",
            "transport": "osm_transport_india.json",
            "government": "osm_government_india.json",
            "parks-recreation": "osm_parks_india.json",
            "shopping": "osm_shopping_india.json",
            "public-services": "osm_public_services_india.json",
            "religious-places": "osm_religious_india.json",
            "hospitality": "osm_hospitality_india.json",
            "tourism": "osm_tourism_india.json",
        }
        for slug, counts in stats.items():
            mkey = folder_map.get(slug)
            if mkey and mkey in manifest.get("datasets", {}):
                manifest["datasets"][mkey]["valid_record_count"] = counts["valid"]
                manifest["datasets"][mkey]["rejected_record_count"] = counts["rejected"]
                manifest["datasets"][mkey]["validation_status"] = "validated"
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return stats


if __name__ == "__main__":
    validate_all_normalized()
