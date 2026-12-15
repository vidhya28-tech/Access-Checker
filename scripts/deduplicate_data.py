"""Deduplicate geo-assigned place datasets and generate category-wise & combined CSVs."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.utils.geo import haversine_km

PROCESSED_DIR = ROOT_DIR / "data" / "processed"
REPORTS_DIR = ROOT_DIR / "data" / "reports"
MANIFEST_PATH = REPORTS_DIR / "download_manifest.json"


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def is_duplicate_record(
    row: Dict[str, Any],
    seen_ext_ids: set[str],
    buckets: Dict[Tuple[int, int], List[Tuple[str, float, float]]],
) -> Tuple[bool, str]:
    ext_id = str(row.get("external_id", "")).strip()
    if ext_id and ext_id in seen_ext_ids:
        return True, "duplicate_external_id"

    lat = float(row["latitude"])
    lon = float(row["longitude"])
    nname = _norm_name(row.get("name", ""))
    cell = (int(round(lat * 200)), int(round(lon * 200)))  # ~550m spatial grid cell

    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for prev_name, prev_lat, prev_lon in buckets.get((cell[0] + dx, cell[1] + dy), []):
                if prev_name == nname and haversine_km(lat, lon, prev_lat, prev_lon) <= 0.08:
                    return True, "duplicate_spatial_name"

    if ext_id:
        seen_ext_ids.add(ext_id)
    buckets.setdefault(cell, []).append((nname, lat, lon))
    return False, ""


def deduplicate_all(chunk_size: int = 1000) -> Dict[str, Any]:
    geo_dir = PROCESSED_DIR / "geo_assigned"
    combined_path = PROCESSED_DIR / "all_public_places.csv"
    if combined_path.exists():
        combined_path.unlink()

    seen_ext_ids: set[str] = set()
    spatial_buckets: Dict[Tuple[int, int], List[Tuple[str, float, float]]] = {}
    summary: Dict[str, Dict[str, int]] = {}
    combined_written = 0

    for csv_path in sorted(geo_dir.glob("*.csv")):
        cat_slug = csv_path.stem
        out_cat = PROCESSED_DIR / f"{cat_slug}.csv"
        if out_cat.exists():
            out_cat.unlink()

        kept_cat = 0
        dup_cat = 0
        for chunk_df in pd.read_csv(csv_path, chunksize=chunk_size, dtype=str, keep_default_na=False):
            unique_rows = []
            for row in chunk_df.to_dict(orient="records"):
                dup, _reason = is_duplicate_record(row, seen_ext_ids, spatial_buckets)
                if dup:
                    dup_cat += 1
                else:
                    unique_rows.append(row)
            if unique_rows:
                df_out = pd.DataFrame(unique_rows)
                df_out.to_csv(out_cat, mode="a", header=(kept_cat == 0), index=False, encoding="utf-8")
                df_out.to_csv(combined_path, mode="a", header=(combined_written == 0), index=False, encoding="utf-8")
                kept_cat += len(unique_rows)
                combined_written += len(unique_rows)

        summary[cat_slug] = {"kept": kept_cat, "duplicates_removed": dup_cat}
        print(f"Deduplicated {cat_slug}: {kept_cat} unique, {dup_cat} duplicates removed.")

    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["combined_processed_count"] = combined_written
        manifest["deduplication_summary"] = summary
        for key, rec in manifest.get("datasets", {}).items():
            if key.startswith("osm_") and rec.get("processing_status") == "downloaded":
                rec["processing_status"] = "processed"
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"combined_count": combined_written, "categories": summary}


if __name__ == "__main__":
    deduplicate_all()
