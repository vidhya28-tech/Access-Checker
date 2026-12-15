# Access-Checker Dataset Audit Summary

- **Extracted Folder Location:** `C:\Users\vidhy\Desktop\AccessChecker_Datasets`
- **Total Files Found & Inspected:** **`25 / 25`** (`0` failed, `0` skipped)
- **Total Records / Features Inspected:** **`260,031`** (`25,430` valid geolocated Karnataka rows across deduplicated formats; `26,123` counting 3 `osm-healthcare` format copies; plus `7,365` coordinate-less `2017-18` Bengaluru UDISE schools and `125` un-geocoded park accessibility surveys)
- **Database Inspected (Read-Only):** MySQL `access_checker` (`7,480` active Indian places; `5,442` active Karnataka places across `31 / 31` districts; `0` verified observations; `0` tables/rows modified)

## Karnataka District & Facility Highlights

- **Confirmed Karnataka District Coverage:** **`31 / 31` districts** via `INDIA_HEALTH_FACILITIES_NIC.geojson` (`10,096`), `hotosm_ind_education` (`4,051`), and `osm-healthcare-2026-11-27` (`693`).
- **Weakest Overall Districts in This ZIP:** `Ballari` (`216`), `Kodagu` (`225`), `Koppal` (`232`), `Gadag` (`236`), `Vijayanagara` (`260`), `Chikkaballapura` (`270`), `Bagalkote` (`271`), `Raichur` (`290`), `Yadgir` (`294`), `Chamarajanagara` (`295`), plus severe education gaps in `Vijayapura` (`7`), `Kodagu` (`8`), and `Haveri` (`9`). Non-health/non-education facilities in this ZIP are Bengaluru-only.
- **Accessibility Evidence Summary (`pacta-parks-curated-2026.csv` — `125` surveyed parks, missing coordinates):**
  - Explicit `YES`: `80` smooth accessible pathways (`106` paved footpaths), `62` step-free main entrances (`94` comfortable >=90cm gate widths), `47` entrance ramps, `26` large legible entrance signage, `20` accessible toilets, `4` Braille signage, `2` tactile maps, `1` visual safety comms, `1` guard visual comms.
  - Explicit `NO`: `78` without ramps, `63` non-step-free entrances, `15` inaccessible toilets, `10` impassable pathways (`35` `LIMITED` — *"with significant effort"*).
  - Completely Absent (`0` explicit answers -> `NOT VERIFIED`): **Elevators/lifts**, **Accessible parking**, **Audio assistance**, **Hearing assistance**, **Accessible seating**.
  - *(Note: `0276dbc3` `2017-18` Bengaluru school file has numeric `RAMPS_YN` `1=2,782 / 2=2,986 / 9=1,594 / 0=3` & `TOILETD` `1=1,407 / 2=2,796 / 0=3,159 / 9=3`, but lacks names, coords, current freshness, and verified codebook -> `NOT VERIFIED`.)*

## Read-Only MySQL Duplicate Comparison (`25,430` Unique-Format KA Geolocated Rows)

- **Exact Duplicates:** `127`
- **Probable Duplicates:** `333`
- **New Unique Karnataka Places:** **`23,280`** (`NIC Health`: `9,914`, `HOTOSM Education`: `2,543`, `OSM Healthcare`: `574`, `BMTC Stops`: `9,698`, `BBMP Toilets`: `430`, `BBMP RRR`: `45`, `BMTC Depots`: `37`, `BWSSB STPs`: `39`)
- **Name / Coordinate Conflicts:** `311`
- *(Remaining `1,377` HOTOSM Education Karnataka polygons had blank names.)*

## Recommendations

- **Best Datasets Recommended for Import (Karnataka-Filtered):**
  1. `INDIA_HEALTH_FACILITIES_NIC.geojson` (`9,914` new Karnataka health centres across all `31` districts)
  2. `hotosm_ind_education_facilities_polygons_geojson.geojson` (`2,543` named new Karnataka schools/colleges)
  3. `osm-healthcare-2026-11-27.geojson.zip` (`574` new Karnataka healthcare entities — **one copy only**)
- **Needs Pre-Import Geocoding / Review:** `pacta-parks-curated-2026.csv` (`HIGH PRIORITY` accessibility survey — blocked by `125/125` blank `google_maps_url`/`pincode`), `4e4a3896` (`479` BBMP toilets after PII cleanup), and BMTC bus stops/depots (`ac156`–`b17353f8`, `2f7aab1b`).
- **Datasets to Skip (`13` pure `SKIP` files, plus `0276dbc3` `REQUEST BETTER DATA / SKIP`):** `osm-healthcare-2026-11-27.csv.gz` & `.gpkg.zip` (`2` format duplicates), `242994a9` (sewage plants), `26794071` (dry waste depots), and all `9` non-geolocated summary/route/street CSVs (`40d621c8`, `49ce86f0`, `5466b729`, `579c6a42`, `746a2a67`, `8fe0e79b`, `94553daf`, `9e9b7485`, `a2620561`).
- **Additional Datasets Genuinely Needed:** **`3`** — (1) Authorized `yestoaccess.in` Karnataka export, (2) coordinate-populated `pacta-parks` export, and (3) current (`>= 2024-25`) named/geolocated Karnataka School Directory (`UDISE+`).
