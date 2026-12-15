-- Access-Checker Non-Destructive Idempotent Migration 007
-- Adds Yes to Access (YTA) attribution source, place survey fields, and 5-stage accessibility_journey_observations table.

INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, is_active, notes)
VALUES (
  'Yes to Access Open Data Portal (APD)',
  'Association of People with Disability (APD)',
  'https://yestoaccess.in/',
  'APD Open Data Licence',
  'Source: Yes to Access Open Data Portal, Association of People with Disability (APD), https://yestoaccess.in/, licensed under the APD Open Data Licence.',
  'community',
  1,
  'Crowdsourced public building accessibility journeys (Parking, Approach, Entrance, Internal Routes, Toilet). Survey answers remain unverified unless backed by moderator approval; bulk downloads require completing APD Dataset Download Form (Clause 4.2).'
)
ON DUPLICATE KEY UPDATE
  organization = VALUES(organization),
  source_url = VALUES(source_url),
  license_name = VALUES(license_name),
  attribution_text = VALUES(attribution_text),
  is_active = 1;

CREATE TABLE IF NOT EXISTS accessibility_journey_observations (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    place_id BIGINT UNSIGNED NOT NULL,
    data_source_id INT UNSIGNED NOT NULL,
    external_record_id VARCHAR(190) NULL,
    observation_hash CHAR(64) NOT NULL,
    journey_category ENUM('Parking', 'Approach', 'Entrance', 'Internal Routes', 'Toilet') NOT NULL,
    subcategory VARCHAR(120) NULL,
    raw_question_key VARCHAR(160) NULL,
    question_text VARCHAR(500) NOT NULL,
    answer_value VARCHAR(500) NULL,
    mapped_facility_id INT UNSIGNED NULL,
    survey_status ENUM('completed', 'partial', 'unavailable') NOT NULL DEFAULT 'partial',
    survey_date DATE NULL,
    is_verified TINYINT(1) NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_journey_place_hash (place_id, observation_hash),
    KEY idx_journey_place_cat (place_id, journey_category),
    KEY idx_journey_cat_date (journey_category, survey_date),
    CONSTRAINT fk_ajo_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_ajo_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ajo_facility FOREIGN KEY (mapped_facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
