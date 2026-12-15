-- Non-destructive migration 005: Universal Accessibility Research Queue, Evidence Deduplication & Conflict Flags.
-- Preserves all existing 2,240+ imported records and user accounts.

USE access_checker;

ALTER TABLE places
    ADD COLUMN research_status ENUM('not_started', 'queued', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'not_started' AFTER last_discovered_at,
    ADD COLUMN last_researched_at DATETIME NULL AFTER research_status;

ALTER TABLE discovered_accessibility_evidence
    ADD COLUMN evidence_hash CHAR(64) NULL AFTER facility_id,
    ADD COLUMN reported_polarity ENUM('present', 'absent', 'limited', 'uncertain') NOT NULL DEFAULT 'uncertain' AFTER suggested_status,
    ADD COLUMN is_conflicting TINYINT(1) NOT NULL DEFAULT 0 AFTER review_status,
    ADD INDEX idx_dae_place_hash (place_id, evidence_hash);

CREATE TABLE IF NOT EXISTS accessibility_research_jobs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    trigger_source ENUM('discovery', 'community_submission', 'institution_submission', 'admin_entry', 'manual_refresh', 'backfill') NOT NULL,
    status ENUM('queued', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'queued',
    attempts INT UNSIGNED NOT NULL DEFAULT 0,
    sources_checked_json JSON NULL,
    evidence_found_count INT UNSIGNED NOT NULL DEFAULT 0,
    error_message VARCHAR(500) NULL,
    started_at DATETIME NULL,
    finished_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_arj_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    INDEX idx_arj_place (place_id, created_at),
    INDEX idx_arj_status (status, created_at)
) ENGINE=InnoDB;
