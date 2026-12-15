-- Access-Checker Non-Destructive Idempotent Migration 008
-- Adds Google Custom Search JSON API data source, evidence search metadata, and resumable Karnataka progress tracking.

INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, is_active, notes)
VALUES (
  'Google Custom Search JSON API',
  'Google LLC',
  'https://developers.google.com/custom-search/v1/overview',
  'Google APIs Terms of Service',
  'Search snippets discovered via Google Custom Search JSON API; original third-party webpage URLs attributed directly.',
  'open_data',
  1,
  'Authorized Programmable Search Engine accessibility research. Snippets are unverified evidence requiring moderator review.'
)
ON DUPLICATE KEY UPDATE
  organization = VALUES(organization),
  source_url = VALUES(source_url),
  license_name = VALUES(license_name),
  is_active = 1;

CREATE TABLE IF NOT EXISTS google_search_research_progress (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    place_id BIGINT UNSIGNED NOT NULL,
    facility_id INT UNSIGNED NOT NULL,
    search_status ENUM('not_started', 'completed', 'partial', 'failed', 'blocked_missing_credentials') NOT NULL DEFAULT 'not_started',
    outcome_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
    needs_review TINYINT(1) NOT NULL DEFAULT 0,
    queries_executed INT UNSIGNED NOT NULL DEFAULT 0,
    findings_count INT UNSIGNED NOT NULL DEFAULT 0,
    last_error VARCHAR(500) NULL,
    searched_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_gsrp_place_fac (place_id, facility_id),
    KEY idx_gsrp_status (search_status, outcome_status),
    CONSTRAINT fk_gsrp_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_gsrp_fac FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
