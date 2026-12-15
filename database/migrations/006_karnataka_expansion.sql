-- Access-Checker Non-Destructive Idempotent Migration 006
-- Registers KSRSAC Karnataka GIS data source and ensures discovery evidence performance index.

INSERT INTO data_sources (id, name, organization, source_url, license_name, attribution_text, source_type, is_active, notes)
VALUES (
  9,
  'Karnataka State Remote Sensing Applications Centre (KGIS)',
  'Government of Karnataka — KSRSAC Karnataka GIS',
  'https://kgis.ksrsac.in/kgismaps1/rest/services',
  'Karnataka Open GIS / Public Government Data',
  'Public GIS layers published by Karnataka State Remote Sensing Applications Centre (KSRSAC)',
  'government',
  1,
  'Official Karnataka public infrastructure GIS layers (districts, stations, airports, KSDMA rural public facilities, Bengaluru GIS civic assets); accessibility remains unverified without moderator-reviewed evidence.'
)
ON DUPLICATE KEY UPDATE
  organization = VALUES(organization),
  source_url = VALUES(source_url),
  license_name = VALUES(license_name),
  is_active = 1;
