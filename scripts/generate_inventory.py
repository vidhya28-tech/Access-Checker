"""Generate dataset_inventory.csv and DATASET_INVENTORY.md from real recorded metadata."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

REPORTS_DIR = ROOT_DIR / "data" / "reports"
DOCS_DIR = ROOT_DIR / "docs"
EXTERNAL_AUDIT_PATH = ROOT_DIR / "data" / "external" / "external_sources_audit.json"
MANIFEST_PATH = REPORTS_DIR / "download_manifest.json"

INVENTORY_COLUMNS = [
    "dataset_name",
    "source_organization",
    "original_source_url",
    "licence",
    "attribution",
    "download_date",
    "reference_date",
    "downloaded_record_count",
    "valid_record_count",
    "rejected_record_count",
    "geographic_coverage",
    "important_fields",
    "processing_status",
    "validation_status",
    "file_path",
    "notes",
]


def generate_inventory() -> List[Dict[str, Any]]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {"datasets": {}}
    rows: List[Dict[str, Any]] = []
    for _key, rec in manifest.get("datasets", {}).items():
        rows.append({col: rec.get(col, "") for col in INVENTORY_COLUMNS})

    csv_path = REPORTS_DIR / "dataset_inventory.csv"
    pd.DataFrame(rows, columns=INVENTORY_COLUMNS).to_csv(csv_path, index=False, encoding="utf-8")

    external_audit = (
        json.loads(EXTERNAL_AUDIT_PATH.read_text(encoding="utf-8")) if EXTERNAL_AUDIT_PATH.exists() else []
    )

    lines = [
        "# Access-Checker Dataset Inventory",
        "",
        "All counts below are generated directly from downloaded and validated dataset artifacts—never estimated or fabricated.",
        "",
        "## 1. Downloaded & Processed Datasets",
        "",
        "| Dataset | Source | Licence | Download Date | Downloaded | Valid | Rejected | Processing Status | Validation Status |",
        "|---|---|---|---|---:|---:|---:|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['dataset_name']} | {r['source_organization']} | {r['licence']} | {r['download_date']} | "
            f"{r['downloaded_record_count']} | {r['valid_record_count']} | {r['rejected_record_count']} | "
            f"{r['processing_status']} | {r['validation_status']} |"
        )

    combined_cnt = manifest.get("combined_processed_count")
    if combined_cnt is not None:
        lines.extend(["", f"**Combined Deduplicated Public Places Count:** `{combined_cnt}` (`data/processed/all_public_places.csv`)"])

    lines.extend([
        "",
        "## 2. Accessibility & External Portal Audit",
        "",
        "Public place discovery datasets are **not** proof of accessibility. External portals were checked honestly for direct downloadable datasets:",
        "",
        "| Portal | URL | HTTP Status | Direct Bulk Feed | Notes |",
        "|---|---|---:|---|---|",
    ])
    for ext in external_audit:
        lines.append(
            f"| {ext['name']} | {ext['url']} | {ext.get('http_status', 'N/A')} | "
            f"{'Yes' if ext.get('direct_bulk_download_found') else 'No'} | {ext.get('notes', '')} |"
        )

    lines.extend([
        "",
        "## 3. Accessibility Status Rule",
        "",
        "- Every imported external public place starts with all 14 accessibility facilities set to `NOT VERIFIED`.",
        "- Raw OpenStreetMap tags (including optional `wheelchair` tags) are preserved in `external_place_references.raw_tags_json` for moderator review and are never promoted to verified accessibility without reliable supporting evidence.",
    ])

    md_text = "\n".join(lines) + "\n"
    (REPORTS_DIR / "DATASET_INVENTORY.md").write_text(md_text, encoding="utf-8")
    (DOCS_DIR / "DATASET_INVENTORY.md").write_text(md_text, encoding="utf-8")
    print(f"Generated inventory CSV and Markdown ({len(rows)} dataset entries).")
    return rows


if __name__ == "__main__":
    generate_inventory()
