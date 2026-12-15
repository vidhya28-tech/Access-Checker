# Access-Checker Complete One-Time Dataset Audit Report

**Audit Date:** 2026-12-14  
**Database Inspected (Read-Only):** `access_checker` (MySQL 8, `7,480` active Indian places; `5,442` Karnataka places across `31 / 31` districts; `0` verified `facility_observations`; `165` pending `discovered_accessibility_evidence` records)  
**Compliance Mode:** Strict read-only audit — **zero** `INSERT`, `UPDATE`, `DELETE`, `DROP`, `TRUNCATE`, `ALTER`, migrations, imports, or source file edits performed.

---

## 1. Executive Summary

- **Extracted Folder Located & Verified:** `C:\Users\vidhy\Desktop\AccessChecker_Datasets` containing **`25` files** (`25` of `25` ZIP entries confirmed and inspected).
- **Total Records / Features Inspected Across All 25 Files:** **`260,031`** (note: `osm-healthcare-2026-11-27` appears in three formats — `.csv.gz`, `.geojson.zip`, `.gpkg.zip` — each holding the same `6,855` features).
- **Geolocated Karnataka Records Identified:**
  - **`25,430`** valid polygon-verified Karnataka rows (deduplicated across the 3 `osm-healthcare` format copies; `26,123` if counting all 3 format copies).
  - Plus **`7,365`** non-geolocated Bengaluru-division school infrastructure rows (`0276dbc3-17a1-45c6-8571-67f39e82c95c.csv`, 2017–18 UDISE) and **`125`** Bengaluru/Karnataka park accessibility audit surveys (`pacta-parks-curated-2026.csv`, missing `google_maps_url` / coordinates / `pincode`).
- **Accessibility Evidence Reality Check:**
  - **`22` of `25` files contain ZERO explicit accessibility columns/tags** (pure place inventories, transit stops, or aggregate tables).
  - **Only `2` datasets contain genuine accessibility attributes:**
    1. **`pacta-parks-curated-2026.csv` (`125` rows):** Rich physical park accessibility survey covering ramps, step-free entrances, gate widths, entry barriers, smooth/obstruction-free footpaths, signage, Braille (`4`), tactile maps (`2`), accessible toilets (`20 YES`, `15 NO`, `90 BLANK`), and visual/staff hazard alerts — **blocked from direct coordinate import because `google_maps_url` (`125/125`) and `pincode` (`125/125`) are blank**.
    2. **`0276dbc3-17a1-45c6-8571-67f39e82c95c.csv` (`7,365` rows):** UDISE `2017-18` Bengaluru school infrastructure table containing numeric coded `RAMPS_YN` (`2,782` coded `1`, `2,986` coded `2`, `1,594` coded `9`, `3` coded `0`) and `TOILETD` (`1,407` coded `1`, `2,796` coded `2`, `3,159` coded `0`, `3` coded `9`) — outdated (`>8` years old), lacking school names and coordinates (`SCHCD` codes only).
- **Best High-Value Place Expansion Candidates (Karnataka-Wide):**
  1. **`INDIA_HEALTH_FACILITIES_NIC.geojson`** adds **`9,914` brand-new Karnataka health centres** across **all `31 / 31` districts** (especially filling rural PHCs/CHCs/Sub-Centres).
  2. **`hotosm_ind_education_facilities_polygons_geojson.geojson`** adds **`2,543` named new Karnataka educational institutions** across **all `31 / 31` districts**.
  3. **`osm-healthcare-2026-11-27.geojson.zip` (or `.gpkg.zip`, import one only)** adds **`574` new Karnataka hospitals/clinics** across **all `31 / 31` districts**.
  4. **`4e4a3896-2880-40dc-874d-01276dfb4f61.csv`** adds **`430` new geolocated BBMP public toilets** in Bengaluru Urban (though lacking accessible-toilet attributes).

---

## 2. Exact Extracted Folder Path

`C:\Users\vidhy\Desktop\AccessChecker_Datasets`  
*(Verified against `C:\Users\vidhy\Desktop\AccessChecker_Datasets.zip` — exact match of 25 files; `0` missing, `0` skipped.)*

---

## 3. Complete File Inventory (All 25 Files)

| # | File Name | Size (Bytes) | Original / Resolved Dataset Name | Format / Encoding / Delimiter | Row / Feature Count | Inspected |
|---:|---|---:|---|---|---:|---|
| 1 | `0276dbc3-17a1-45c6-8571-67f39e82c95c.csv` | 633,209 | Karnataka UDISE School Infrastructure Facilities (Bengaluru North, South & Rural, `2017-18`) | CSV / `utf-8-sig` / `,` | 7,365 | Yes |
| 2 | `242994a9-af09-4a01-bbb7-aa6dfedd5541.csv` | 3,489 | BWSSB Sewage Treatment Plants (`STP`) in Bengaluru | CSV / `utf-8-sig` / `,` | 39 | Yes |
| 3 | `26794071-ec52-436a-95ae-be21cd6d2100.csv` | 6,603 | BBMP RRR / Dry Waste Collection Centres (`DWCC`) Bengaluru | CSV / `utf-8-sig` / `,` | 48 | Yes |
| 4 | `2f7aab1b-28a7-42fc-af51-6a23b5acb723.csv` | 2,782 | BMTC Bus Depots Directory with Coordinates (`mybmtc.com`) | CSV / `latin-1` / `,` | 42 | Yes |
| 5 | `40d621c8-d40c-4c3f-b081-8c4356899b0f.csv` | 587 | Karnataka Fire Calls & Rescue Annual Statistics (`2012-13`+) | CSV / `utf-8-sig` / `,` | 10 | Yes |
| 6 | `49ce86f0-f9d0-4054-94c3-9124fa1f96c8.csv` | 6,568 | BBMP Ward-wise Bus Stops & Routes Count (`199` wards) | CSV / `utf-8-sig` / `,` | 199 | Yes |
| 7 | `4e4a3896-2880-40dc-874d-01276dfb4f61.csv` | 100,627 | BBMP Public Toilets Directory (`2013`, with Zone/Ward/Lat/Lon) | CSV / `utf-8-sig` / `,` | 479 | Yes |
| 8 | `5466b729-6267-4981-af43-48a78450ba2a.csv` | 2,352 | BMTC BIAS Airport Bus Routes & Via Stops (`11` routes) | CSV / `utf-8-sig` / `,` | 11 | Yes |
| 9 | `579c6a42-8fd2-4386-abb3-0a46f23b1e88.csv` | 39,242 | Kempegowda Bus Stand Platform & Route Table (`427` routes) | CSV / `utf-8-sig` / `,` | 427 | Yes |
| 10 | `746a2a67-9f54-4676-b493-027c1afaaae3.csv` | 2,987 | BMTC Bus Depot Divisions & Contact Directory | CSV / `utf-8-sig` / `,` | 44 | Yes |
| 11 | `8fe0e79b-6be5-4988-9e42-2b523e5af898.csv` | 173,661 | Mysuru City Corporation Ward/Block/Street Register (`2,104` streets) | CSV / `utf-8-sig` / `,` | 2,104 | Yes |
| 12 | `94553daf-6a09-4ae8-8247-e3bbcc51acf3.csv` | 1,851 | Karnataka Dept. of Public Libraries District-wise Summary Counts | CSV / `latin-1` / `,` | 38 | Yes |
| 13 | `9e9b7485-4c59-4bc0-89fc-71e5cdb5cef7.csv` | 1,916 | Municipal Ward-wise Population Demographics (`66` wards) | CSV / `utf-8-sig` / `,` | 66 | Yes |
| 14 | `a2620561-e70a-4208-8540-bd16ef6adf90.csv` | 5,294 | BBMP Ward-wise Government School Count Summary (`199` wards) | CSV / `utf-8-sig` / `,` | 199 | Yes |
| 15 | `ac156-stops.csv` | 826,232 | BMTC GTFS / OpenCity Bus Stops Feed (`ac156`) | CSV / `utf-8-sig` / `,` | 1,474 | Yes |
| 16 | `ac166-stops.csv` | 1,465,825 | BMTC GTFS / OpenCity Bus Stops Feed (`ac166`) | CSV / `utf-8-sig` / `,` | 1,408 | Yes |
| 17 | `ac171-stops.csv` | 1,557,811 | BMTC GTFS / OpenCity Bus Stops Feed (`ac171`) | CSV / `utf-8-sig` / `,` | 1,722 | Yes |
| 18 | `ac176-stops.csv` | 1,377,063 | BMTC GTFS / OpenCity Bus Stops Feed (`ac176`) | CSV / `utf-8-sig` / `,` | 2,410 | Yes |
| 19 | `b17353f8-2637-4d1d-910d-a2b73677c3a7.csv` | 2,039,319 | BMTC Bus Stops with Boothcodes & Trip Frequencies | CSV / `utf-8-sig` / `,` | 2,974 | Yes |
| 20 | `hotosm_ind_education_facilities_polygons_geojson.geojson` | 43,172,936 | Humanitarian OpenStreetMap Team (`HOTOSM`) India Education Facilities Polygons | GeoJSON / `utf-8` / JSON | 70,325 | Yes |
| 21 | `INDIA_HEALTH_FACILITIES_NIC.geojson` | 49,502,037 | National Informatics Centre (`NIC`) India Health Facilities GIS Layer | GeoJSON / `utf-8` / JSON | 147,957 | Yes |
| 22 | `osm-healthcare-2026-11-27.csv.gz` | 931,851 | OSM India Healthcare Polygons Snapshot (`2026-11-27`, CSV.GZ WKT) | CSV.GZ / `utf-8-sig` / `,` | 6,855 | Yes |
| 23 | `osm-healthcare-2026-11-27.geojson.zip` | 986,167 | OSM India Healthcare Polygons Snapshot (`2026-11-27`, zipped GeoJSON) | GeoJSON (ZIP) / `utf-8` / JSON | 6,855 | Yes |
| 24 | `osm-healthcare-2026-11-27.gpkg.zip` | 1,527,733 | OSM India Healthcare Polygons Snapshot (`2026-11-27`, zipped GeoPackage layer) | GPKG (ZIP) / SQLite UTF-8 | 6,855 | Yes |
| 25 | `pacta-parks-curated-2026.csv` | 54,331 | PACTA Curated Public Park Accessibility Survey Dataset (`2026`) | CSV / `utf-8-sig` / `,` | 125 | Yes |

*(Note: UUID resource lookups against `www.data.gov.in` OGDP v2 returned `0` hits because the UUID-named municipal datasets `4e4a3896...`, `26794071...`, `ac*-stops`, etc. originate from civic portals such as OpenCity Bengaluru / BBMP / BMTC rather than central OGDP; titles above are identified directly from headers, domains such as `@mybmtc.com`, and record contents. Original external download URLs/licences were not bundled as sidecar metadata files in the ZIP and remain `NOT VERIFIED` where absent.)*

---

## 4. Dataset-Wise Record Counts & Schema Highlights

- **Schema / Column Summary by Group:**
  - **`INDIA_HEALTH_FACILITIES_NIC.geojson` (`147,957` Points):** `name`, `type` (`CHC`, `PHC`, `SC`, `DH`, etc.), `place`, `district`, `state`, `source` (`nic`), `layer`, `village_id`, `source_id`. Freshness: Undated archive (`NIC` health registry).
  - **`hotosm_ind_education_facilities_polygons_geojson.geojson` (`70,325` Polygon/MultiPolygon):** `name`, `name:en`, `amenity`, `building`, `operator:type`, `capacity:persons`, `addr:full`, `addr:city`, `source`, `osm_id`, `osm_type`. Note: **`~34%` of Karnataka polygons have blank `name` (`1,377` of `4,051`)**.
  - **`osm-healthcare-2026-11-27` (`6,855` features in 3 formats):** `boundary_id`, `osm_id`, `name`, `fclass` (`hospital`, etc.), `source_layer` (`pois`), `source_zone`, `geometry_sha256`, `snapshot_date` (`2026-11-27`), plus `geometry_wkt` in `.csv.gz`. Covers western/southern zones cleanly inside GeoPackage `features` layer.
  - **BMTC Bus Stops (`ac156`, `ac166`, `ac171`, `ac176`, `b17353f8` — `9,988` rows):** `Stop Name`, `Latitude`, `Longitude`, `Num trips in stop`, `Boothcode`, `Routes with num trips`. (`b17353f8` has `2` rows lacking valid coordinates.)
  - **`4e4a3896...csv` (`479` BBMP Public Toilets):** `Ward No`, `Ward Name`, `Sub_Division`, `Division`, `Zone`, `Location of the Toilet`, `Name of the Road/ street`, `Year of construction`, `Gents`, `Ladies`, `Electricity`, `Water`, `UGD`, `Water Tank`, `BWSSB`, `Bore Well`, `Contractor Name`, `AEE`, `AE`, `latitude`, `longitude`. **Quality issue:** Person names (`AEE`, `AE`, `Contractor Name`) present; zero wheelchair/disabled toilet fields.
  - **`2f7aab1b...csv` (`42` BMTC Depots):** `Depots`, `Name`, `Mobile_Number`, `E_mail`, `Coordinates` (`"lat, lon"` string; `39` valid Karnataka coordinates, `3` unparseable/missing). **Quality issue:** Contains personal/official mobile numbers and Excel scientific-notation corruption (`7.76E+09`).
  - **`26794071...csv` (`48` BBMP RRR Centres):** `Zone`, `Division`, `Ward`, `Address`, `Landmark`, `RRR Latitude`, `RRR Longitude`, `RRR Pin` (`47` valid Bengaluru Urban coordinates, `1` missing/invalid).
  - **`pacta-parks-curated-2026.csv` (`125` rows, 35 columns):** `park_id`, `park_name`, `local_name`, `survey_date`, `is_a_ramp_available_at_the_entrance`, `is_the_main_entrance_step_free_no_steps_to_enter`, `gate_entrance_width_...`, `are_there_barriers_...`, `is_there_a_paved_footpath_...`, `is_the_pathway_smooth_...`, `are_pathways_free_from_obstructions_...`, `is_signage_present_at_the_entrance`, `is_a_park_map_available`, `google_maps_url`, `pincode`, plus play equipment, hazards, drinking water, `are_toilets_present`, `is_toilet_accessibile` (typo in column header), `is_parking_present`, etc.

---

## 5. Dataset Source & License Information

| Source Group | Files | Observed Source / Attribution | License Status |
|---|---|---|---|
| NIC Health GIS | `INDIA_HEALTH_FACILITIES_NIC.geojson` | `source="nic"` (`National Informatics Centre`, India) | Public Government GIS release; exact GODL notice not embedded in file (`NOT VERIFIED` without source portal URL) |
| HOTOSM India Education | `hotosm_ind_education_facilities_polygons_geojson.geojson` | OpenStreetMap / Humanitarian OpenStreetMap Team | ODbL 1.0 (OSM derived) |
| OSM Healthcare `2026-11-27` | `.csv.gz`, `.geojson.zip`, `.gpkg.zip` | OpenStreetMap (`osm_id`, `source_layer=pois`) | ODbL 1.0 (OSM derived) |
| Bengaluru Civic CSVs | `4e4a3896`, `26794071`, `2f7aab1b`, `ac*-stops`, `b17353f8`, `242994a9`, `0276dbc3`, `94553daf`, `8fe0e79b`, etc. | BBMP, BMTC, BWSSB, Dept. of Public Libraries, Karnataka Education (`UDISE`), Mysuru City Corp (likely via OpenCity / Karnataka Open Data) | Exact individual resource URLs and licenses not attached inside ZIP (`NOT VERIFIED`) |
| PACTA Curated Parks `2026` | `pacta-parks-curated-2026.csv` | Civic park accessibility survey (`Kannada` signage options present) | Source organization URL & explicit reuse license not included in CSV (`NOT VERIFIED`) |

---

## 6. Karnataka Coverage Breakdown

| Scope | Files | Notes |
|---|---|---|
| **Karnataka-Wide (All 31 Districts)** | `INDIA_HEALTH_FACILITIES_NIC.geojson` (`10,096` / `147,957`), `hotosm_ind_education_facilities_polygons_geojson.geojson` (`4,051` / `70,325`), `osm-healthcare-2026-11-27` (`693` / `6,855`), `94553daf...csv` (`38` aggregate district rows — no point coords) | Genuine statewide rural & urban footprint across every Karnataka district via KGIS polygon boundary verification |
| **Bengaluru-Only / BMRDA** | `ac156-stops` (`1,474`), `ac166-stops` (`1,408`), `ac171-stops` (`1,722`), `ac176-stops` (`2,410`), `b17353f8` (`2,972` KA), `4e4a3896` (`479` toilets), `26794071` (`47` RRR), `2f7aab1b` (`39` depots across Bengaluru Urban/Rural & Ramanagara), `242994a9` (`39` STPs), `0276dbc3` (`7,365` Bengaluru U North/South/Rural schools), `pacta-parks-curated-2026.csv` (`125` parks, no coords; Kannada signage mentions), `49ce86f0`, `5466b729`, `579c6a42`, `746a2a67`, `a2620561` | Heavily skewed toward Bengaluru Urban (`13,174` geolocated rows vs `14`–`849` in other districts) |
| **Mysuru-Only (Non-geolocated)** | `8fe0e79b-6be5-4988-9e42-2b523e5af898.csv` (`2,104` street names) | Street directory only — not public places |
| **India-Wide (Filtered to Karnataka)** | `NIC Health` (`137,861` non-KA/unknown), `HOTOSM Education` (`66,274` non-KA), `OSM Healthcare` (`6,162` non-KA across Kerala `447`, Telangana `208`, Maharashtra `52`, AP `25`, Tamil Nadu `15`, Goa `12`, rest of India) | All non-Karnataka records must remain excluded from Karnataka imports |

---

## 7. All 31 Karnataka Districts Coverage Table (Geolocated Records)

*(Counts use polygon containment against `karnataka_districts_kgis.geojson`; `osm-healthcare` deduplicated to one copy `.geojson.zip`.)*

| District | NIC Health | HOTOSM Edu | OSM Health | BMTC Stops | BBMP Toilets | BMTC Depots / RRR / STP | Total KA Geolocated | Coverage Assessment |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Bagalkote | 249 | 17 | 5 | 0 | 0 | 0 | **271** | Moderate health, weak edu/other |
| Ballari | 148 | 55 | 13 | 0 | 0 | 0 | **216** | Weakest total KA geo coverage |
| Belagavi | 660 | 95 | 9 | 0 | 0 | 0 | **764** | Strong health, moderate edu |
| Bengaluru Rural | 225 | 43 | 16 | 26 | 0 | 2 | **312** | Good health + fringe transit |
| Bengaluru Urban | 157 | 2,181 | 301 | 9,934 | 479 | 122 | **13,174** | Dense (over-represented) |
| Bidar | 302 | 19 | 15 | 0 | 0 | 0 | **336** | Good health, weak edu/other |
| Chamarajanagara | 264 | 30 | 1 | 0 | 0 | 0 | **295** | Good health, weak edu/OSM |
| Chikkaballapura | 227 | 33 | 10 | 0 | 0 | 0 | **270** | Moderate health, weak edu |
| Chikkamagaluru | 414 | 31 | 43 | 0 | 0 | 0 | **488** | Strong health, weak edu |
| Chitradurga | 389 | 19 | 5 | 0 | 0 | 0 | **413** | Strong health, weak edu |
| Dakshina Kannada | 406 | 217 | 40 | 0 | 0 | 0 | **663** | Strong multi-sector |
| Davanagere | 319 | 58 | 9 | 0 | 0 | 0 | **386** | Good health, moderate edu |
| Dharwad | 196 | 156 | 34 | 0 | 0 | 0 | **386** | Good health & edu |
| Gadag | 188 | 38 | 10 | 0 | 0 | 0 | **236** | Moderate health, weak edu |
| Hassan | 560 | 173 | 22 | 0 | 0 | 0 | **755** | Strong health & edu |
| Haveri | 347 | 9 | 2 | 0 | 0 | 0 | **358** | Strong health, very weak edu/OSM |
| Kalaburagi | 372 | 37 | 12 | 0 | 0 | 0 | **421** | Strong health, weak edu |
| Kodagu | 204 | 8 | 13 | 0 | 0 | 0 | **225** | Very weak edu (`8`), moderate health |
| Kolar | 297 | 35 | 9 | 0 | 0 | 0 | **341** | Good health, weak edu |
| Koppal | 209 | 20 | 3 | 0 | 0 | 0 | **232** | Moderate health, weak edu/OSM |
| Mandya | 492 | 49 | 2 | 0 | 0 | 0 | **543** | Strong health, weak OSM |
| Mysuru | 554 | 257 | 38 | 0 | 0 | 0 | **849** | Strong health & edu |
| Raichur | 235 | 45 | 10 | 0 | 0 | 0 | **290** | Moderate health & edu |
| Ramanagara | 236 | 39 | 3 | 26 | 0 | 1 | **305** | Moderate health + fringe transit |
| Shivamogga | 377 | 64 | 15 | 0 | 0 | 0 | **456** | Strong health, moderate edu |
| Tumakuru | 619 | 63 | 11 | 0 | 0 | 0 | **693** | Strong health, moderate edu |
| Udupi | 339 | 96 | 10 | 0 | 0 | 0 | **445** | Good health & edu |
| Uttara Kannada | 360 | 40 | 7 | 0 | 0 | 0 | **407** | Strong health, weak edu |
| Vijayanagara | 233 | 19 | 8 | 0 | 0 | 0 | **260** | Moderate health, weak edu (`19`) |
| Vijayapura | 338 | 7 | 1 | 0 | 0 | 0 | **346** | Strong health, critical low edu (`7`) |
| Yadgir | 180 | 98 | 16 | 0 | 0 | 0 | **294** | Balanced rural health & edu |
| **TOTAL (Karnataka Geo)** | **10,096** | **4,051** | **693** | **9,986** | **479** | **125** | **25,430** | **31 / 31 districts covered** (for health/edu; transit/toilets Bengaluru-only) |

---

## 8. Accessibility Evidence Matrix (All 14 Canonical Facilities)

All `22` pure place/summary files contribute **`0` explicit accessibility answers** (`100% NOT VERIFIED` / missing columns). Below are the exact observed counts from the only `2` datasets containing accessibility attributes (**survey/administrative evidence — NOT moderator-verified physical audits**):

### A. `pacta-parks-curated-2026.csv` (`125` Park Accessibility Surveys)

| # | Canonical Facility | Mapped Source Column(s) | Explicit YES | Explicit NO | LIMITED | UNKNOWN | BLANK / Unassessed | Platform Rule Status |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 1 | Wheelchair-accessible entrance | `is_the_main_entrance_step_free_no_steps_to_enter` (also gate width: `94` >=90cm, `10` tight, `16` narrow, `5` unclear; `44` barrier-free vs `81` barriers) | 62 | 63 | 0 | 0 | 0 | Survey evidence (needs geocoding + moderator review) |
| 2 | Ramps | `is_a_ramp_available_at_the_entrance` | 47 | 78 | 0 | 0 | 0 | Survey evidence (needs geocoding + review) |
| 3 | Elevators/lifts | *(No column)* | 0 | 0 | 0 | 0 | 125 | `NOT VERIFIED` (unassessed; N/A open parks) |
| 4 | Accessible toilets | `is_toilet_accessibile` *(note: `are_toilets_present` = `33` Yes, `82` No, `10` Blank)* | 20 | 15 | 0 | 0 | 90 | Survey evidence (`90` blank stay `NOT VERIFIED`) |
| 5 | Accessible parking | *(No designated disabled-parking column; `is_parking_present` = `75` Yes / `50` No general parking)* | 0 | 0 | 0 | 0 | 125 | `NOT VERIFIED` (general parking ≠ accessible parking) |
| 6 | Accessible pathways | `is_the_pathway_smooth_enough_for_a_wheelchair_user_to_move_independently` *(paved footpath: `106` Yes / `19` No)* | 80 | 10 | 35 | 0 | 0 | Survey evidence (`35` *"with significant effort"* = `LIMITED`) |
| 7 | Tactile indicators | `is_signage_present_at_the_entrance` (*"Tactile map of the park..."* substring) | 2 | 0 | 0 | 0 | 123 | Partial positive tag (`123` not explicitly negative -> `NOT VERIFIED`) |
| 8 | Braille signage | `is_signage_present_at_the_entrance` (*"Braille available..."* substring) | 4 | 0 | 0 | 0 | 121 | Partial positive tag (`121` unconfirmed -> `NOT VERIFIED`) |
| 9 | Audio assistance | *(No column)* | 0 | 0 | 0 | 0 | 125 | `NOT VERIFIED` |
| 10 | Visual alerts | `are_there_visible_hazards` (*"Safety information is communicated visually"*) | 1 | 0 | 0 | 0 | 124 | Partial positive note (`124` unassessed -> `NOT VERIFIED`) |
| 11 | Hearing assistance | *(No column)* | 0 | 0 | 0 | 0 | 125 | `NOT VERIFIED` |
| 12 | Accessible signage | `is_signage_present_at_the_entrance` (`"Font on signage large and legible"` = `26` / multi-choice signage present = `125`) | 26 | 0 | 99 | 0 | 0 | Survey evidence (`26` legible large font, `99` signage without legible-font check) |
| 13 | Accessible seating | *(No seating column; playground swing/equipment items exist but not general accessible seating)* | 0 | 0 | 0 | 0 | 125 | `NOT VERIFIED` |
| 14 | Staff assistance | `are_there_visible_hazards` (*"Staff or guard observed using visual communication..."*; `is_security_guard_or_booth_present`: `36` Yes / `89` No) | 1 | 0 | 0 | 0 | 124 | `NOT VERIFIED` without dedicated staff-assistance assessment |

### B. `0276dbc3-17a1-45c6-8571-67f39e82c95c.csv` (`7,365` Bengaluru Schools UDISE `2017-18`)

- **`Ramps` (`RAMPS_YN`):** `2,782` coded `1` (UDISE Yes), `2,986` coded `2` (UDISE No), `1,594` coded `9` (Not Applicable / Unknown), `3` coded `0` (Blank/Missing).
- **`Accessible toilets` (`TOILETD`):** `1,407` coded `1`, `2,796` coded `2` (`2+` or code `2` depending on UDISE schema — exact UDISE codebook `1` vs `2` **requires schema verification**!), `3,159` coded `0`, `3` coded `9`.
- **Policy Assessment:** Outdated (`2017–18` > `730` days), lacks school names and coordinates, and numeric codes are unverified -> **remains `NOT VERIFIED` (`REQUEST BETTER DATA`)**.

---

## 9. Duplicate Analysis & 10. Existing MySQL `access_checker` Database Comparison

Live read-only comparison against `access_checker` (`7,480` active places; `5,442` in Karnataka):

| Dataset | Geolocated KA Records | Exact Duplicates (<=50m, Exact Name) | Probable Duplicates (<=150m, Token/Name Match) | New Unique Places | Name / Coord Conflicts | Existing Places That Can Receive New Acc. Evidence |
|---|---:|---:|---:|---:|---:|---:|
| `INDIA_HEALTH_FACILITIES_NIC.geojson` | 10,096 | 3 | 72 | **9,914** | 107 | 0 |
| `hotosm_ind_education_facilities_polygons_geojson.geojson` | 4,051 *(2,674 named)* | 83 | 14 | **2,543** | 64 | 0 |
| `osm-healthcare-2026-11-27.geojson.zip` | 693 | 33 | 26 | **574** | 30 | 0 |
| `osm-healthcare-2026-11-27.gpkg.zip` *(same 693)* | *(693)* | *(33)* | *(26)* | *(574)* | *(30)* | 0 |
| `osm-healthcare-2026-11-27.csv.gz` *(same 693 WKT)* | *(693)* | *(0 parsed — WKT)* | — | — | — | 0 |
| `4e4a3896-2880-40dc-874d-01276dfb4f61.csv` (BBMP Toilets) | 479 | 0 | 12 | **430** | 37 | 0 |
| `26794071-ec52-436a-95ae-be21cd6d2100.csv` (BBMP RRR) | 47 | 0 | 1 | 45 | 1 | 0 |
| `2f7aab1b-28a7-42fc-af51-6a23b5acb723.csv` (BMTC Depots) | 39 | 0 | 1 | 37 | 1 | 0 |
| `242994a9-af09-4a01-bbb7-aa6dfedd5541.csv` (BWSSB STPs) | 39 | 0 | 0 | 39 | 0 | 0 |
| `ac156-stops.csv` (BMTC Stops) | 1,474 | 0 | 77 | 1,397 | 0 | 0 |
| `ac166-stops.csv` (BMTC Stops) | 1,408 | 0 | 0 | 1,408 | 0 | 0 |
| `ac171-stops.csv` (BMTC Stops) | 1,722 | 0 | 37 | 1,685 | 0 | 0 |
| `ac176-stops.csv` (BMTC Stops) | 2,410 | 1 | 47 | 2,331 | 31 | 0 |
| `b17353f8-2637-4d1d-910d-a2b73677c3a7.csv` (BMTC Stops) | 2,972 *(2,970 named)* | 7 | 46 | 2,877 | 40 | 0 |
| **`pacta-parks-curated-2026.csv`** | **0** *(125 un-geocoded)* | *N/A* | *N/A* | *N/A* | *N/A* | Potentially up to `125` parks **only after geocoding** |
| **TOTAL (Deduplicated Across Format Copies)** | **25,430** *(24,051 named)* | **127** | **333** | **23,280** | **311** | **0** *(until PACTA geocoded)* |

*(Note: `1,377` KA rows in `hotosm_ind_education` had blank names and `2` rows in `b17353f8` lacked valid coordinates, accounting for `25,430 - 24,051`.)*

---

## 11. Data Quality Findings

1. **Missing Coordinates / URLs in Highest-Value Accessibility File (`pacta-parks-curated-2026.csv`):** `google_maps_url` (`125/125`) and `pincode` (`125/125`) are completely blank; `survey_date` contains an anomalous `2005-03-04` entry alongside `2026-09`/`2026-10`; typo in header `is_toilet_accessibile`.
2. **Triplicated Format Copies:** `osm-healthcare-2026-11-27` ships identically (`6,855` rows) across `.csv.gz`, `.geojson.zip`, and `.gpkg.zip`.
3. **High Rate of Unnamed Polygons in HOTOSM Education:** `1,377` of `4,051` (`34.0%`) Karnataka education features lack `name` / `name:en`.
4. **PII / Phone Numbers in Civic CSVs:** `2f7aab1b` and `746a2a67` include `Mobile_Number` / `Contact number` (some corrupted by Excel float formatting `7.76E+09`); `4e4a3896` contains `Contractor Name`, `AEE`, `AE`. Strip before any future import.
5. **Aggregate / Stale Tables Without Place Entities:** `0276dbc3` (`2017-18`, typo `School Disrtict`, numeric codes without names), `94553daf` (district typo `Chola`, old spellings `Gulbarga`/`Bijapur`/`Bellary`), and 9 summary/route/street CSVs (`40d621c8`, `49ce86f0`, `5466b729`, `579c6a42`, `746a2a67`, `8fe0e79b`, `9e9b7485`, `a2620561`) lack individual georeferenced place records.
6. **Non-Public Utility Facilities:** `242994a9` (`STP` sewage treatment plants) and `26794071` (`RRR` dry-waste depots) are utility facilities, not general public buildings.
7. **Unverified Duplicate Risk Across `ac*-stops.csv`:** The 5 Bengaluru bus-stop files likely overlap internally across booth codes (`ac156`–`ac176` vs `b17353f8`) and need internal deduplication before any transport micro-stop import.

---

## 12. Dataset Import Priority & Recommendations

| Priority | Dataset(s) | Classification | Recommended Action |
|---:|---|---|---|
| **A** | `pacta-parks-curated-2026.csv` (`125` parks) | **HIGH PRIORITY — Actual Accessibility Evidence** | **REVIEW / REQUEST BETTER DATA** *(Recover/obtain missing `google_maps_url` / coordinates or resolve Bengaluru park names safely against DB parks before queueing evidence for moderator review)* |
| **B** | `INDIA_HEALTH_FACILITIES_NIC.geojson` (`10,096` KA rows; `9,914` new) | **HIGH PRIORITY — New Karnataka Place Records** | **IMPORT** *(Filter `state=Karnataka`, validate against KGIS 31-district polygons, all 14 facilities `NOT VERIFIED`)* |
| **B** | `hotosm_ind_education_facilities_polygons_geojson.geojson` (`2,674` named KA; `2,543` new) | **HIGH PRIORITY — New Karnataka Place Records** | **IMPORT** *(Filter `state=Karnataka` AND non-empty `name`; skip `1,377` unnamed geometries)* |
| **B** | `osm-healthcare-2026-11-27.geojson.zip` (`693` KA; `574` new) | **HIGH PRIORITY — New Karnataka Place Records** | **IMPORT** *(Filter `state=Karnataka`, deduplicate against `NIC Health` + DB; use GeoJSON copy only)* |
| **C** | `4e4a3896-2880-40dc-874d-01276dfb4f61.csv` (`479` BBMP Public Toilets) | **MEDIUM PRIORITY — Supplementary Location Info** | **REVIEW** *(Useful Bengaluru public toilet locations, strip `AEE/AE` PII; zero wheelchair accessibility evidence)* |
| **C** | `2f7aab1b` (`39` BMTC Depots), `ac156/166/171/176/b17353f8` (`9,986` KA stops) | **MEDIUM PRIORITY — Supplementary Location Info** | **REVIEW / DEFER** *(Depots clean after stripping phone numbers; `9,986` BMTC bus stops risk swamping Bengaluru Urban vs rural districts without adding accessibility info)* |
| **D** | `0276dbc3` (`7,365` UDISE `2017-18` Schools), `26794071` (`48` BBMP RRR) | **LOW PRIORITY — Outdated / Limited Usefulness** | **REQUEST BETTER DATA / SKIP** *(UDISE `2017-18` lacks coordinates/names & exceeds 730-day freshness policy; RRR waste depots low relevance)* |
| **E** | `osm-healthcare-2026-11-27.csv.gz` & `.gpkg.zip`; `242994a9` (STPs); `40d621c8`, `49ce86f0`, `5466b729`, `579c6a42`, `746a2a67`, `8fe0e79b`, `94553daf`, `9e9b7485`, `a2620561` | **SKIP — Duplicate Format / Irrelevant / Aggregate Only** | **SKIP** |

---

## 13. Missing Accessibility Evidence & 14. Missing Geographic Coverage

- **Facilities Lacking Explicit Evidence Across All 25 Files:**
  - `100%` missing (`0` explicit `YES`/`NO`/`LIMITED`): **Elevators/lifts**, **Accessible parking**, **Audio assistance**, **Hearing assistance**, **Accessible seating** (`5` facilities completely absent).
  - Nearly missing (`<= 4` mentions inside `pacta-parks-curated-2026.csv` only): **Tactile indicators** (`2`), **Braille signage** (`4`), **Visual alerts** (`1`), **Staff assistance** (`1`).
- **Districts Weak Even After Proposed Imports:**
  - Outside **Bengaluru Urban**, **non-healthcare/non-education** categories (parks, public toilets, government offices, transport stations, tourism, shopping, religious) have `0` coverage in this Desktop ZIP (`pacta-parks` has no coordinates; toilets & bus stops are Bengaluru-only).
  - Notice **NIC Health + HOTOSM Education** fill rural health (`148`–`660` per district) across all `31` districts, whereas **Vijayapura (`7` edu)**, **Kodagu (`8` edu)**, **Haveri (`9` edu)**, **Bagalkote (`17` edu)**, **Bidar (`19` edu)**, **Chitradurga (`19` edu)**, and **Vijayanagara (`19` edu)** remain relatively thin on education polygons in HOTOSM.

---

## 15. Remaining Data Requirements & 16. Exact Additional Downloads Needed

- **Already Complete (Do NOT Re-Download):** Statewide NIC Health (`10,096` KA), HOTOSM India Education (`4,051` KA), OSM Healthcare (`693` KA), and KGIS 31-district boundaries/stations/schools already inside Access-Checker.
- **Exact Additional Datasets Needed (`3` targeted additions):**
  1. **Authorized Yes to Access (`yestoaccess.in`) Karnataka Export** (via user completing APD Dataset Download Form & importing with `scripts/import_yta_export.py`) — unlocks real **5-stage accessibility survey answers** (`Parking`, `Approach`, `Entrance`, `Internal Routes`, `Toilet`) across Karnataka instead of bare inventories.
  2. **Geocoded Update for `pacta-parks-curated-2026.csv`** (original export retaining `google_maps_url` / lat-lon / `pincode` columns from the PACTA source) so its `125` genuine park accessibility surveys can be entity-matched safely to Bengaluru parks.
  3. **Current UDISE+ Karnataka School Directory (`>= 2024-25`, with school names, district, & coordinates + official `RAMPS_YN` / `CWSN_TOILET` codebook)** to replace the stale, coordinate-less `2017-18` `0276dbc3` CSV — or **Google Custom Search JSON API credentials (`GOOGLE_SEARCH_API_KEY` + `GOOGLE_CSE_ID`)** for official institutional accessibility discovery across non-Bengaluru districts.

---

## 17. Recommended Next Implementation Steps (Upon Approval)

1. Import **`INDIA_HEALTH_FACILITIES_NIC.geojson`** (`Karnataka` filtered via KGIS polygons -> `~9,914` new places), **`hotosm_ind_education` named Karnataka subset** (`~2,543` new places), and **`osm-healthcare-2026-11-27.geojson.zip` Karnataka subset** (`~574` deduplicated places) using a dedicated idempotent import script keeping all 14 facilities `NOT VERIFIED`.
2. Obtain either the coordinate-enriched `pacta-parks` export or fuzzy/OSM-verified coordinates for those `125` surveyed parks, then queue PACTA's ramp/entrance/pathway/toilet/Braille/tactile observations into `discovered_accessibility_evidence` (`pending_review`).
3. Leave all `14` `SKIP` / low-priority aggregate / duplicate-format files unimported.

---

## 18. Limitations & Inspection Notes

- All `25 / 25` files in `C:\Users\vidhy\Desktop\AccessChecker_Datasets` inspected with **`0` failed reads**.
- Non-Karnataka states inside the India-wide GeoJSONs (`NIC Health`: `137,861`, `HOTOSM Education`: `66,274`, `OSM Healthcare`: `6,162`) were filtered out rather than counted as Karnataka records.
- In `osm-healthcare-2026-11-27.csv.gz`, coordinates are stored inside `geometry_wkt` polygons (which match identically the `693` Karnataka polygons parsed via `.geojson.zip` and `.gpkg.zip`).
- External resource titles/URLs/licences not present inside the 14 UUID CSVs could not be verified externally via `data.gov.in` (`0` hits) and are honestly recorded as `NOT VERIFIED`.
