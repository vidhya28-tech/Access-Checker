-- Non-destructive migration for Automatic Place Discovery & Accessibility Intelligence.
-- Preserves all existing 2,240 places and references.

USE access_checker;

ALTER TABLE places
    ADD COLUMN website VARCHAR(500) NULL AFTER pincode,
    ADD COLUMN phone VARCHAR(60) NULL AFTER website,
    ADD COLUMN email VARCHAR(190) NULL AFTER phone,
    ADD COLUMN google_rating DECIMAL(3, 2) NULL AFTER email,
    ADD COLUMN google_user_ratings_total INT UNSIGNED NULL AFTER google_rating,
    ADD COLUMN last_discovered_at DATETIME NULL AFTER data_source_id;

CREATE TABLE IF NOT EXISTS discovery_cache (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    query_hash CHAR(64) NOT NULL UNIQUE,
    query_text VARCHAR(255) NOT NULL,
    results_json JSON NOT NULL,
    sources_used VARCHAR(255) NOT NULL,
    expires_at DATETIME NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_dc_expires (expires_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS discovered_accessibility_evidence (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    facility_id INT UNSIGNED NULL,
    source_type ENUM('osm_tag', 'google_places', 'official_website', 'official_document') NOT NULL,
    source_url VARCHAR(500) NULL,
    document_title VARCHAR(300) NULL,
    retrieval_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    document_date_hint VARCHAR(40) NULL,
    evidence_snippet TEXT NOT NULL,
    suggested_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
    confidence_note VARCHAR(300) NOT NULL,
    review_status ENUM('pending_review', 'approved', 'rejected', 'conflicting') NOT NULL DEFAULT 'pending_review',
    reviewed_by BIGINT UNSIGNED NULL,
    review_comments VARCHAR(500) NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_dae_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_dae_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL,
    CONSTRAINT fk_dae_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_dae_place_status (place_id, review_status)
) ENGINE=InnoDB;

INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, notes) VALUES
    ('OpenStreetMap Nominatim', 'OpenStreetMap Contributors', 'https://nominatim.openstreetmap.org/', 'ODbL 1.0', '© OpenStreetMap contributors (ODbL)', 'open_data', 'Live geocoding and POI discovery; accessibility tags remain unverified hints.'),
    ('Google Places API (Official)', 'Google LLC', 'https://developers.google.com/maps/documentation/places/web-service', 'Google Maps Platform Terms', 'Powered by Google Places API (when configured)', 'open_data', 'Optional official API integration; never scraped and never required.'),
    ('Official Institutional Website', 'Respective Public Institutions', NULL, 'Public Institutional Information', 'Extracted from official institutional web pages and public documents', 'institution', 'Extracted snippets remain NOT VERIFIED until reviewed by a moderator.')
ON DUPLICATE KEY UPDATE source_url = VALUES(source_url), license_name = VALUES(license_name), attribution_text = VALUES(attribution_text);
