# Access-Checker

India-Wide Public Place Accessibility Information Platform built with HTML5, CSS3, Vanilla JavaScript, Python Flask, MySQL 8, Leaflet + OpenStreetMap, Pandas, and Pytest.

## Core Principles
- **Strict Verification Integrity:** Track 14 accessibility facilities per public place using `AVAILABLE`, `UNAVAILABLE`, and `NOT VERIFIED`. Missing data always remains `NOT VERIFIED` and is never assumed available or unavailable.
- **Provenance Separation:** External open-data discovery, pending community reports, institution submissions, and admin-verified observations remain separated and auditable.
- **India-Wide Geographic Coverage:** Supports all 28 Indian states and 8 Union Territories with coordinate validation against India boundary polygons.
- **Lightweight & Local-First:** Designed to run smoothly on Windows 11 with an Intel i3 processor and 8GB RAM, with no mandatory paid APIs or paid AI services.

## Quick Start (Windows PowerShell)

1. **Open the folder in VS Code**: `code C:\Users\vidhy\.gemini\antigravity\scratch\Access-Checker`
2. **Create and activate a virtual environment (optional if using global Python)**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` with your MySQL 8 credentials and a strong `SECRET_KEY`.
4. **Initialize MySQL 8 database & seed taxonomy**:
   See [database/DATABASE_SETUP.md](database/DATABASE_SETUP.md) or run:
   ```powershell
   python .\scripts\init_db.py
   python .\scripts\create_admin.py --email admin@example.org --name "Platform Admin"
   ```
5. **Apply idempotent migrations & import datasets:**
   ```powershell
   python .\scripts\init_db.py
   python .\scripts\apply_accuracy_migration.py
   python .\scripts\apply_discovery_migration.py
   python .\scripts\apply_india_discovery_migration.py
   python .\scripts\apply_universal_research_migration.py
   python .\scripts\apply_karnataka_expansion_migration.py
   python .\scripts\apply_yta_journey_migration.py
   python .\scripts\create_admin.py --email admin@example.org --name "Platform Admin"
   python .\scripts\import_data.py
   python .\scripts\import_data.py --commit
   python .\scripts\download_karnataka_data.py
   python .\scripts\process_and_import_karnataka.py
   python .\scripts\process_and_import_karnataka.py --commit
   # Optional: once authorized via https://yestoaccess.in/ Dataset Download Form, import your CSV/JSON export:
   python .\scripts\import_yta_export.py --file <path_to_authorized_yta_export.csv> --commit
   python .\scripts\backfill_accessibility_research.py --dry-run
   python .\scripts\backfill_accessibility_research.py --limit 2500
   ```
6. **Optional External Provider Keys in `.env`:**
   - `GOOGLE_PLACES_API_KEY`: Optional server-side Google Places API (New) key (never placed in frontend files; app works fully via OpenStreetMap Nominatim & Overpass without it).
   - `DISCOVERY_CACHE_TTL_HOURS`: Discovery cache expiry window (default `24`).
   - `NOMINATIM_USER_AGENT`: Custom User-Agent header for OpenStreetMap Nominatim usage policy.
7. **Start the application:**
   ```powershell
   python .\app.py
   ```
   Open `http://127.0.0.1:5000` (or the `PORT` configured in `.env`).
8. **Run automated tests:**
   ```powershell
   python -m pytest -v
   ```

## Discovery API & Accuracy Policy
- `GET /api/places/karnataka-coverage` — Live MySQL statistics across Karnataka's 31 districts, 11 categories, 14 accessibility facilities, discovered/pending evidence queues, and registered Karnataka data sources.
- `GET /api/places/discover?q=...&state=...&district=...&city=...&category=...&page=1&page_size=12&refresh=0|1` — Searches local MySQL, OpenStreetMap Nominatim, Overpass API, and optional Google Places API, deduplicates & caches results, and keeps all discovered places at `NOT VERIFIED`.
- `POST /api/places/<id>/refresh-discovery` — Inspects the place's official public website/documents safely (SSRF-guarded) and queues unverified extracts into `discovered_accessibility_evidence` for moderator approval.
- **Verification Policy:** OSM tags, search snippets, and older infrastructure documents never auto-verify facilities (`AVAILABLE` / `UNAVAILABLE` require traceable evidence, verification method, observation date within the 730-day policy or flagged outdated, and moderator approval).

## Known Limitations
- External OpenStreetMap Overpass/Nominatim availability depends on public upstream rate limits; if Overpass times out on large state-wide queries, local database + Nominatim results still display cleanly.
- Without `GOOGLE_PLACES_API_KEY` in `.env`, Google Places enrichment is skipped cleanly.
- Without SMTP credentials in `.env`, registration/password-reset emails are not sent and endpoints explicitly report that email delivery is unconfigured.

## Documentation
- [Project & Architecture Guide](docs/PROJECT_GUIDE.md)
- [Database Setup](docs/DATABASE_SETUP.md)
- [API Reference](docs/API_REFERENCE.md)
- [Dataset Inventory](docs/DATASET_INVENTORY.md)
- [Security Architecture](docs/SECURITY.md)
- [User Guide](docs/USER_GUIDE.md)
- [Test Report](docs/TEST_REPORT.md)
