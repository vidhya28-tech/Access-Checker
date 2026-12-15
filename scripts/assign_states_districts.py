"""Assign State/UT and District using actual GeoJSON boundary polygon containment."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.utils.geo import BoundaryIndex, _strip_diacritics, normalize_state_name

RAW_BOUNDARIES_DIR = ROOT_DIR / "data" / "raw" / "boundaries"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"


def assign_geography(chunk_size: int = 1000) -> Dict[str, int]:
    state_geo = RAW_BOUNDARIES_DIR / "india_states.geojson"
    district_geo = RAW_BOUNDARIES_DIR / "india_districts.geojson"

    state_idx = BoundaryIndex.from_geojson(state_geo, ("shapeName", "NAME_1", "ST_NM", "name"))
    dist_idx = BoundaryIndex.from_geojson(district_geo, ("shapeName", "NAME_2", "DISTRICT", "district"))

    print(f"Loaded {len(state_idx.features)} state polygons and {len(dist_idx.features)} district polygons.")

    valid_dir = PROCESSED_DIR / "validated"
    geo_dir = PROCESSED_DIR / "geo_assigned"
    geo_dir.mkdir(parents=True, exist_ok=True)

    summary: Dict[str, int] = {}
    for csv_path in sorted(valid_dir.glob("*.csv")):
        out_path = geo_dir / csv_path.name
        if out_path.exists():
            out_path.unlink()

        kept = 0
        for chunk_df in pd.read_csv(csv_path, chunksize=chunk_size, dtype=str, keep_default_na=False):
            out_rows = []
            for row in chunk_df.to_dict(orient="records"):
                lat = float(row["latitude"])
                lon = float(row["longitude"])

                # 1. Assign state from actual polygon containment first; fallback only to explicit normalized state tag
                poly_state = state_idx.find_match(lat, lon) if state_idx.features else None
                if poly_state:
                    norm_st = normalize_state_name(poly_state["name"])
                    if norm_st:
                        row["state"] = norm_st

                # Never keep records without verified Indian state
                if not row.get("state"):
                    continue

                # 2. Assign district ONLY when supported by actual district polygon containment
                if not row.get("district") and dist_idx.features:
                    poly_dist = dist_idx.find_match(lat, lon)
                    if poly_dist:
                        row["district"] = _strip_diacritics(poly_dist["name"])

                out_rows.append(row)

            if out_rows:
                pd.DataFrame(out_rows).to_csv(out_path, mode="a", header=(kept == 0), index=False, encoding="utf-8")
                kept += len(out_rows)

        summary[csv_path.stem] = kept
        print(f"Geo-assigned {csv_path.stem}: {kept} records with verified state/district.")

    return summary


if __name__ == "__main__":
    assign_geography()
