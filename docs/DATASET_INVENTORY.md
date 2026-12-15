# Access-Checker Dataset Inventory

All counts below are generated directly from downloaded and validated dataset artifacts—never estimated or fabricated.

## 1. Downloaded & Processed Datasets

| Dataset | Source | Licence | Download Date | Downloaded | Valid | Rejected | Processing Status | Validation Status |
|---|---|---|---|---:|---:|---:|---|---|
| India States and UTs Boundaries (ADM1) | geoBoundaries (William & Mary geoLab) / India Geodata | CC-BY 4.0 / ODC-By | 2026-12-13 14:58:07 UTC | 36 | 36 | 0 | downloaded | valid_geojson |
| India District Boundaries (ADM2) | geoBoundaries (William & Mary geoLab) | CC-BY 4.0 | 2026-12-13 14:58:11 UTC | 735 | 735 | 0 | downloaded | valid_geojson |
| OSM India Healthcare POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 616 | 616 | 0 | processed | validated |
| OSM India Education POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 179 | 179 | 0 | processed | validated |
| OSM India Transport POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 127 | 127 | 0 | processed | validated |
| OSM India Government POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 23 | 23 | 0 | processed | validated |
| OSM India Parks and Recreation POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 20 | 20 | 0 | processed | validated |
| OSM India Shopping POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 33 | 33 | 0 | processed | validated |
| OSM India Public Services POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 154 | 154 | 0 | processed | validated |
| OSM India Religious Places POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 261 | 261 | 0 | processed | validated |
| OSM India Hospitality POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 770 | 770 | 0 | processed | validated |
| OSM India Tourism POIs | OpenStreetMap Contributors (Overpass API) | ODbL 1.0 | 2026-12-13 16:13:56 UTC | 67 | 66 | 1 | processed | validated |

**Combined Deduplicated Public Places Count:** `2240` (`data/processed/all_public_places.csv`)

## 2. Accessibility & External Portal Audit

Public place discovery datasets are **not** proof of accessibility. External portals were checked honestly for direct downloadable datasets:

| Portal | URL | HTTP Status | Direct Bulk Feed | Notes |
|---|---|---:|---|---|
| APD / Yes to Access | https://yestoaccess.in/ | 200 | No | Reachable (HTTP 200, text/html; charset=UTF-8). Portal serves interactive web pages or requires manual/API-key dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed. |
| Data.gov.in Open Government Data | https://data.gov.in/ | 200 | No | Reachable (HTTP 200, text/html; charset=utf-8). Portal serves interactive web pages or requires manual/API-key dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed. |
| Geofabrik India | https://download.geofabrik.de/asia/india/index.html | 200 | No | Reachable (HTTP 200, text/html). Portal serves interactive web pages or requires manual/API-key dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed. |
| Bharatlas | https://bharatlas.com/layers | 200 | No | Reachable (HTTP 200, text/html; charset=utf-8). Portal serves interactive web pages or requires manual/API-key dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed. |
| OpenStreetMap Main Overpass (overpass-api.de) | https://overpass-api.de/api/interpreter | 502 | No | Returned HTTP 502; not used for automated bulk import. |
| India Geodata | https://yashveeeeeeer.github.io/india-geodata/ | 200 | No | Reachable (HTTP 200, text/html; charset=utf-8). Portal serves interactive web pages or requires manual/API-key dataset selection rather than a single direct unauthenticated bulk accessibility CSV/JSON feed. |

## 3. Accessibility Status Rule

- Every imported external public place starts with all 14 accessibility facilities set to `NOT VERIFIED`.
- Raw OpenStreetMap tags (including optional `wheelchair` tags) are preserved in `external_place_references.raw_tags_json` for moderator review and are never promoted to verified accessibility without reliable supporting evidence.

## 4. Karnataka 31-District Data Expansion (`karnataka_places_validated.csv`)

| Dataset | Source | Licence | Validated Records Added | Coverage | Status |
|---|---|---|---:|---|---|
| KGIS Official Karnataka District Boundaries | Government of Karnataka — KSRSAC (`Boundaries/Admin_Cached/MapServer/1`) | Karnataka Open GIS / Public Government Data | 31 district polygons | All 31 districts (incl. Vijayanagara, Chamarajanagara) | `valid_geojson` (`data/raw/boundaries/karnataka_districts_kgis.geojson`) |
| KGIS Statewide & Civic Point Layers (17 layers: `railways`, `metro`, `airports`, `ksdma_anganwadi`, `ksdma_phc`, `ksdma_schools`, `bgis_*`) | Government of Karnataka — KSRSAC (`kgis.ksrsac.in`) | Karnataka Open GIS / Public Government Data | 2,888 unique validated places (`1,039` raw records rejected: unnamed parks / test flags / invalid coords) | Across Karnataka (rural & urban) | `imported` (`batch #4`) |
| OpenStreetMap 31-District POIs | OpenStreetMap Contributors (Overpass `maps.mail.ru` + Nominatim) | ODbL 1.0 | 2,293 unique validated places (`109` rejected; `568` duplicates skipped) | All 31 Karnataka districts, 11 categories | `imported` (`batch #3`) |
| Karnataka & SmartCities Open Data Metadata Catalog | `karnataka.data.gov.in` / `data.gov.in` OGDP v2 API | GODL | Catalog metadata referenced in `data/external/karnataka_portal_catalog.json` | Catalog indexed (`7,805` resources); direct S3 CSV links returned `HTTP 403` | `catalog_referenced_csv_403` |
| OpenCity Urban Data Portal | `https://data.opencity.in/` | — | 0 | Automated CKAN queries returned `HTTP 403` (Cloudflare) | `inaccessible_403` |

- **Combined Karnataka Records in Live MySQL (`places`):** `5,442` active places (`5,181` newly imported + `261` existing standardized Karnataka places) spanning **31 / 31 official districts** and **11 / 11 categories**, with `7,480` total active places across India and all original `2,240` external references preserved untouched.
