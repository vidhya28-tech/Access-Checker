"""Safe, idempotent batch backfill for universal accessibility research across existing places."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Dict

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend import create_app
from backend.db import query_all
from backend.services.research_service import run_place_research


def backfill_places(
    limit: int = 500,
    include_websites: bool = False,
    dry_run: bool = False,
    delay_seconds: float = 0.4,
) -> Dict[str, int]:
    """Safely research existing unresearched places without duplicating or altering original data."""
    app = create_app()
    stats = {"scanned": 0, "researched": 0, "evidence_inserted": 0, "conflicts": 0, "errors": 0}

    with app.app_context():
        if include_websites:
            rows = query_all(
                """
                SELECT id, name, website, research_status
                FROM places
                WHERE is_active = 1 AND (research_status = 'not_started' OR website IS NOT NULL)
                ORDER BY id ASC
                LIMIT %s
                """,
                (limit,),
            )
        else:
            rows = query_all(
                """
                SELECT id, name, website, research_status
                FROM places
                WHERE is_active = 1 AND research_status = 'not_started'
                ORDER BY id ASC
                LIMIT %s
                """,
                (limit,),
            )

        stats["scanned"] = len(rows)
        if dry_run:
            print(f"[DRY-RUN] Found {len(rows)} place(s) eligible for accessibility research backfill.")
            return stats

        orig_timeout = app.config.get("WEBSITE_FETCH_TIMEOUT_SECONDS", 10)
        if not include_websites:
            # Skip external website HTTP calls during fast offline OSM-tag backfill
            app.config["SKIP_WEBSITE_FETCH_BACKFILL"] = True

        for row in rows:
            pid = int(row["id"])
            if not include_websites:
                # Temporarily blank website in local research call if only doing OSM tag backfill
                res = _run_osm_only_or_full(pid, include_websites=False)
            else:
                res = run_place_research(pid, trigger_source="backfill")
                if row.get("website") and delay_seconds > 0:
                    time.sleep(delay_seconds)

            stats["researched"] += 1
            stats["evidence_inserted"] += int(res.get("evidence_inserted", 0))
            stats["conflicts"] += int(res.get("conflicts_flagged", 0))
            if res.get("errors"):
                stats["errors"] += 1

        app.config["WEBSITE_FETCH_TIMEOUT_SECONDS"] = orig_timeout

    print(
        f"[BACKFILL COMPLETE] scanned={stats['scanned']}, researched={stats['researched']}, "
        f"evidence_inserted={stats['evidence_inserted']}, conflicts={stats['conflicts']}, errors={stats['errors']}"
    )
    return stats


def _run_osm_only_or_full(place_id: int, include_websites: bool) -> Dict[str, int]:
    if include_websites:
        return run_place_research(place_id, trigger_source="backfill")
    # Temporarily patch website extractor during offline OSM backfill without touching existing DB website field
    from backend.services import research_service

    orig_fn = research_service.extract_website_accessibility_evidence
    research_service.extract_website_accessibility_evidence = lambda *a, **kw: {"success": True, "evidence": []}
    try:
        return run_place_research(place_id, trigger_source="backfill")
    finally:
        research_service.extract_website_accessibility_evidence = orig_fn


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill universal 14-facility accessibility research.")
    parser.add_argument("--limit", type=int, default=2500, help="Maximum places to process")
    parser.add_argument("--include-websites", action="store_true", help="Also fetch public websites/PDFs")
    parser.add_argument("--dry-run", action="store_true", help="Preview eligible place count without modifying DB")
    args = parser.parse_args()
    backfill_places(limit=args.limit, include_websites=args.include_websites, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
