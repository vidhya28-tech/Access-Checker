# Access-Checker Karnataka Import Preparation Report

**Prepared At:** 2026-12-14 14:26:49 UTC  
**Script:** `scripts/prepare_karnataka_datasets.py`  
**Database Mode:** Strict **READ-ONLY** against MySQL `access_checker` (`7,480` active Indian places; `5,442` active Karnataka places; `7,492` `external_place_references` — **zero** `INSERT`, `UPDATE`, `DELETE`, `DROP`, `TRUNCATE`, or `ALTER` executed)  
**Accessibility Policy:** Zero accessibility inference from ordinary place inventories; `verification_status = unverified` and all 14 canonical facilities remain strictly `NOT VERIFIED`.

---

## 1. Source Datasets Verified

All three recommended datasets were verified directly in `C:\Users\vidhy\Desktop\AccessChecker_Datasets` without modifying original files:

1. **`INDIA_HEALTH_FACILITIES_NIC.geojson`** (`49,502,037` bytes, `Point` GeoJSON, `147,957` India-wide features)
   - **Organization / Data Source Mapping:** National Informatics Centre (`NIC`), Government of India -> mapped to existing MySQL `data_sources` entry `Data.gov.in Open Government Data` (`id = 3`), preserving original tags (`nic_type`, `nic_layer`, `nic_source`, `nic_village_id`, `nic_source_id`, `nic_district`, `nic_state`).
   - **External ID Format:** `nic:<layer>:<source_id>` (verified `10,094 / 10,094` unique keys in Karnataka).
   - **Reference Date / License:** Undated archive (`undated_archive`); Government Open Data / Public NIC GIS Release (portal license notice unbundled in source ZIP).

2. **`osm-healthcare-2026-11-27.geojson.zip`** (`986,167` bytes, **single format copy used**; `.csv.gz` and `.gpkg.zip` excluded; `MultiPolygon` GeoJSON converted via shoelace centroid, `6,855` India-wide features)
   - **Organization / Data Source Mapping:** OpenStreetMap contributors; Geofabrik India extracts (`central/eastern/north-eastern/northern/southern/western-zone`) -> mapped to `OpenStreetMap Overpass API` (`id = 1`).
   - **External ID Format:** `osm_healthcare:<boundary_id>` with raw `osm_id`, `snapshot_date` (`2026-11-27`), `source_layer` (`pois`), `source_zone`, and `geometry_sha256` preserved inside `raw_tags_json` (matching embedded `README.md` rule that OSM element type is not inferred).
   - **License / Attribution:** `Open Database License 1.0 (https://opendatacommons.org/licenses/odbl/1-0/)` — `OpenStreetMap contributors; extracts by Geofabrik`.

3. **`hotosm_ind_education_facilities_polygons_geojson.geojson`** (`43,172,936` bytes, `Polygon` / `MultiPolygon` GeoJSON converted via shoelace centroid, `70,325` India-wide features)
   - **Organization / Data Source Mapping:** Humanitarian OpenStreetMap Team (`HOTOSM`) / OpenStreetMap Contributors -> mapped to `OpenStreetMap Overpass API` (`id = 1`).
   - **External ID Format:** `hotosm:<osm_type>/<osm_id>` with raw `osm_id`, `osm_type`, `amenity`, `building`, `operator:type`, `capacity:persons`, `addr:full`, `addr:city`, `source` preserved inside `raw_tags_json`.
   - **License / Attribution:** `ODbL 1.0` — `© OpenStreetMap contributors; exported via Humanitarian OpenStreetMap Team (HOTOSM)`.

---

## 2. Preparation & Filtering Pipeline

1. **Geographic Filtering (`karnataka_districts_kgis.geojson`):**
   - Coordinates validated against India bounding box (`validate_india_coordinates`), pre-filtered against loose Karnataka bounds (`11.4..18.6`, `73.9..78.7`), and matched via exact point-in-polygon containment across all `31` official Karnataka KGIS districts.
   - `210,297` features outside Karnataka (`NIC`: `137,861`, `OSM Healthcare`: `6,162`, `HOTOSM Education`: `66,274`) were excluded before deduplication.
2. **Quality & Scope Rejection Rules (`1,394` Karnataka-scope rejections):**
   - **NIC Health (`3` rejected):** `2` rows tagged `state=KARNATAKA` falling just outside the simplified KGIS district border (`Hotgi` in `Bijapur`, `FWC Tirumeni` in `Kodagu`), and `1` Maharashtra border row (`Tirpan`, `Kolhapur`, `state=MAHARASHTRA`) falling slightly inside the generalized Belagavi polygon.
   - **OSM Healthcare (`30` rejected):** `30` unnamed Karnataka healthcare polygons (`missing_or_short_name`).
   - **HOTOSM Education (`1,361` rejected):** `1,345` unnamed Karnataka education polygons (`unnamed_polygon` — missing both `name` and `name:en`), plus `16` explicitly non-education sub-facilities inside campus extracts (`library`: `5`, `food_court`: `2`, `hospital`: `2`, `fast_food`: `2`, `clinic`: `1`, `canteen`: `1`, `restaurant`: `1`, `events_venue`: `1`, `theatre`: `1`).
3. **Deduplication & Conflict Separation (Deterministic Order: `1. NIC Health` -> `2. OSM Healthcare` -> `3. HOTOSM Education`):**
   - Checked against **live MySQL active places & `external_place_references`** AND **already-accepted records** within the same compatible parent category (`healthcare` vs `healthcare`, `education` vs `education`) so rural village PHCs are not falsely merged with adjacent schools, Anganwadis, or railway stations:
     - **Exact Duplicate (`851`):** Exact external source ID / OSM ID match, OR `<= 50m` with exact normalized name/stem match.
     - **Probable Duplicate (`1,347`):** Same category within `<= 150m` matching by cleaned-stem substring, meaningful-token Jaccard (`>= 0.50`), or fuzzy stem similarity (`>= 0.72`).
     - **Conflict (`275`):** Same category within `<= 50m` with distinct names (e.g., generic `"PHC"` / `"Primary Health Centre"` vs village PHC name, or mismatched/alternate names), OR identical substantive name in same district & category offset by `150m–2,500m`.

---

## 3. Dataset-Wise Record Accounting

| Dataset | Source Records | Outside KA | KA Scope | Rejected | Valid KA Candidates | Exact Dups *(DB / Intra+Cross)* | Probable Dups *(DB / Intra+Cross)* | Conflicts *(DB / Intra+Cross)* | Ready for Import |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `INDIA_HEALTH_FACILITIES_NIC.geojson` | 147,957 | 137,861 | 10,096 | 3 | 10,093 | 662 *(20 / 642)* | 1,121 *(42 / 1,079)* | 104 *(15 / 89)* | **8,206** |
| `osm-healthcare-2026-11-27.geojson.zip` | 6,855 | 6,162 | 693 | 30 | 663 | 60 *(41 / 19)* | 67 *(32 / 35)* | 34 *(21 / 13)* | **502** |
| `hotosm_ind_education_facilities_polygons_geojson.geojson` | 70,325 | 66,274 | 4,051 | 1,361 | 2,690 | 129 *(86 / 43)* | 159 *(20 / 139)* | 137 *(17 / 120)* | **2,265** |
| **TOTAL** | **225,137** | **210,297** | **14,840** | **1,394** | **13,446** | **851** | **1,347** | **275** | **10,973** |

*(Accounting check: `210,297 + 14,840 = 225,137`; `1,394 + 13,446 = 14,840`; `851 + 1,347 + 275 + 10,973 = 13,446`.)*

---

## 4. Category & District Distribution of the `10,973` Ready Records

### A. Canonical Category / Subcategory Mapping (Verified Against Live MySQL `categories`)

| Category / Subcategory | Ready Count |
|---|---:|
| `healthcare/medical-centres` (`NIC` sub-centres `SCE`) | 6,106 |
| `healthcare/primary-health-centres` (`NIC` `PHC` & `CHC`) | 2,092 |
| `healthcare/hospitals` (`OSM Healthcare` hospitals + `NIC` `DHO`/`THO`) | 426 |
| `healthcare/clinics` (`OSM Healthcare` clinics) | 84 |
| `education/schools` (`HOTOSM` school/kindergarten) | 1,300 |
| `education/colleges` (`HOTOSM` college) | 727 |
| `education/universities` (`HOTOSM` university) | 236 |
| `education/training-centres` (`HOTOSM` research_institute) | 2 |
| **Total Ready for Import** | **10,973** |

### B. All `31 / 31` Karnataka Districts Coverage (Ready Batch)

| District | Ready Count | District | Ready Count | District | Ready Count |
|---|---:|---|---:|---|---:|
| Bagalkote | 227 | Dakshina Kannada | 520 | Mandya | 421 |
| Ballari | 164 | Davanagere | 289 | Mysuru | 630 |
| Belagavi | 605 | Dharwad | 323 | Raichur | 216 |
| Bengaluru Rural | 202 | Gadag | 177 | Ramanagara | 218 |
| Bengaluru Urban | 1,530 | Hassan | 520 | Shivamogga | 365 |
| Bidar | 252 | Haveri | 287 | Tumakuru | 549 |
| Chamarajanagara | 229 | Kalaburagi | 347 | Udupi | 360 |
| Chikkaballapura | 220 | Kodagu | 166 | Uttara Kannada | 310 |
| Chikkamagaluru | 358 | Kolar | 279 | Vijayanagara | 217 |
| Chitradurga | 319 | Koppal | 182 | Vijayapura | 294 |
| | | | | Yadgir | 197 |

---

## 5. Schema Dry-Run Validation & Generated Artifacts

Zero-write validation ran across all `10,973` exported rows in `data/processed/karnataka_2026_prep/karnataka_3datasets_import_ready.csv`:
- **Coordinate bounds (`validate_india_coordinates`)**: `10,973 / 10,973` passed (`0` errors)
- **State & KGIS District (`state == 'Karnataka'`)**: `10,973 / 10,973` passed (`0` errors)
- **Live MySQL `categories` FK lookup**: `10,973 / 10,973` passed (`0` errors)
- **Live MySQL `data_sources` lookup**: `10,973 / 10,973` passed (`0` errors)
- **Batch `external_id` uniqueness**: `10,973 / 10,973` unique (`0` duplicates)
- **Valid JSON in `raw_tags_json`**: `10,973 / 10,973` passed (`0` errors)
- **Accessibility accuracy (`unverified` / `NOT VERIFIED`)**: `10,973 / 10,973` passed (`0` violations)

### Generated Output Files Under `data/processed/karnataka_2026_prep/`

- `nic_health_karnataka_ready.csv` (`8,206` rows)
- `osm_healthcare_karnataka_ready.csv` (`502` rows)
- `hotosm_education_karnataka_ready.csv` (`2,265` rows)
- `karnataka_3datasets_import_ready.csv` (`10,973` combined rows)
- `karnataka_3datasets_exact_duplicates.csv` (`851` rows for audit traceability)
- `karnataka_3datasets_probable_duplicates.csv` (`1,347` rows for audit traceability)
- `karnataka_3datasets_conflicts.csv` (`275` rows queued for human review before any future resolution)
- `karnataka_3datasets_rejected.csv` (`1,394` rejected rows with reasons)
- `preparation_dry_run_metrics.json` (machine-readable summary metrics)
