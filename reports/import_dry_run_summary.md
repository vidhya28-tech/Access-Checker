# Karnataka 3-Dataset Import Dry-Run Summary

**Run Timestamp:** 2026-12-14 14:26:49 UTC  
**MySQL Access:** STRICTLY READ-ONLY (`access_checker` — `7,480` active places, `5,442` in Karnataka, `0` rows modified)  
**Validation Result:** **PASSED (`10,973 / 10,973` ready records valid; `0` schema/FK/policy errors)**

## Exact Counts Summary

| Metric | NIC Health | OSM Healthcare | HOTOSM Education | Total |
|---|---:|---:|---:|---:|
| **Source Records** | 147,957 | 6,855 | 70,325 | **225,137** |
| **Karnataka-Scope Records** | 10,096 | 693 | 4,051 | **14,840** |
| **Rejected Records** | 3 | 30 | 1,361 | **1,394** |
| **Exact Duplicates** | 662 | 60 | 129 | **851** |
| **Probable Duplicates** | 1,121 | 67 | 159 | **1,347** |
| **Conflicts** | 104 | 34 | 137 | **275** |
| **New Unique / Ready for Import** | **8,206** | **502** | **2,265** | **10,973** |

## Key Safety & Quality Checks Confirmed

1. **Single Copy Used for OSM Healthcare:** Only `osm-healthcare-2026-11-27.geojson.zip` was processed; `.csv.gz` and `.gpkg.zip` were excluded.
2. **Unnamed Polygons & Border Mismatches Excluded:** Excluded `1,345` unnamed HOTOSM education polygons, `30` unnamed OSM healthcare polygons, `16` non-education HOTOSM sub-facilities (libraries/canteens/hospitals), `2` border-line NIC points outside simplified KGIS boundaries, and `1` Maharashtra NIC point (`Tirpan`, Kolhapur).
3. **Provenance & Real-World Accessibility Accuracy Preserved:** Every cleaned record preserves its original external ID (`nic:*`, `osm_healthcare:*`, `hotosm:*`), licensing/attribution metadata, raw source JSON, `verification_status = unverified`, and leaves all `14` canonical accessibility facilities strictly `NOT VERIFIED`.
4. **All `31 / 31` Karnataka Districts Covered:** From `164` (`Ballari`) and `166` (`Kodagu`) up to `630` (`Mysuru`) and `1,530` (`Bengaluru Urban`).

## Ready Outputs Under `data/processed/karnataka_2026_prep/`

- Combined Ready CSV: `data/processed/karnataka_2026_prep/karnataka_3datasets_import_ready.csv` (`10,973` rows)
- Per-Dataset Ready CSVs: `nic_health_karnataka_ready.csv` (`8,206`), `osm_healthcare_karnataka_ready.csv` (`502`), `hotosm_education_karnataka_ready.csv` (`2,265`)
- Review & Audit CSVs: `karnataka_3datasets_exact_duplicates.csv` (`851`), `karnataka_3datasets_probable_duplicates.csv` (`1,347`), `karnataka_3datasets_conflicts.csv` (`275`), `karnataka_3datasets_rejected.csv` (`1,394`)

**Next Step:** Awaiting explicit user approval before running any live MySQL import of `karnataka_3datasets_import_ready.csv`.
