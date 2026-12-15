-- Access-Checker MySQL 8.0 Normalized Schema
-- Rules:
-- 1. Never drop or truncate existing databases.
-- 2. Missing accessibility facility observations default to 'NOT VERIFIED'.
-- 3. All user-generated or external records are tracked with provenance and audit logs.

CREATE DATABASE IF NOT EXISTS access_checker
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE access_checker;

-- 1. Roles
CREATE TABLE IF NOT EXISTS roles (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(40) NOT NULL UNIQUE,
    description VARCHAR(255) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Users
CREATE TABLE IF NOT EXISTS users (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    role_id INT UNSIGNED NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(190) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_email_verified TINYINT(1) NOT NULL DEFAULT 0,
    email_verification_token VARCHAR(128) NULL,
    reset_token VARCHAR(128) NULL,
    reset_token_expires_at DATETIME NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles(id),
    INDEX idx_users_role (role_id),
    INDEX idx_users_active (is_active)
) ENGINE=InnoDB;

-- 3. Categories & Subcategories (self-referencing hierarchy)
CREATE TABLE IF NOT EXISTS categories (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    slug VARCHAR(80) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    parent_id INT UNSIGNED NULL,
    description VARCHAR(255) NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_categories_parent FOREIGN KEY (parent_id) REFERENCES categories(id) ON DELETE SET NULL,
    INDEX idx_categories_parent (parent_id)
) ENGINE=InnoDB;

-- 4. Data Sources
CREATE TABLE IF NOT EXISTS data_sources (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(150) NOT NULL UNIQUE,
    organization VARCHAR(150) NOT NULL,
    source_url VARCHAR(500) NULL,
    license_name VARCHAR(150) NOT NULL,
    attribution_text VARCHAR(500) NOT NULL,
    source_type ENUM('open_data', 'government', 'community', 'institution', 'internal') NOT NULL DEFAULT 'open_data',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    notes TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 5. Dataset Import Batches
CREATE TABLE IF NOT EXISTS dataset_import_batches (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    data_source_id INT UNSIGNED NOT NULL,
    dataset_name VARCHAR(180) NOT NULL,
    file_path VARCHAR(500) NOT NULL,
    download_date DATETIME NULL,
    reference_date VARCHAR(64) NULL,
    downloaded_count INT UNSIGNED NOT NULL DEFAULT 0,
    valid_count INT UNSIGNED NOT NULL DEFAULT 0,
    rejected_count INT UNSIGNED NOT NULL DEFAULT 0,
    imported_count INT UNSIGNED NOT NULL DEFAULT 0,
    status ENUM('dry_run', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'dry_run',
    notes TEXT NULL,
    imported_by BIGINT UNSIGNED NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_batches_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id),
    CONSTRAINT fk_batches_user FOREIGN KEY (imported_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_batches_source (data_source_id),
    INDEX idx_batches_status (status)
) ENGINE=InnoDB;

-- 6. Places
CREATE TABLE IF NOT EXISTS places (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    local_name VARCHAR(255) NULL,
    category_id INT UNSIGNED NOT NULL,
    subcategory_id INT UNSIGNED NULL,
    address VARCHAR(500) NULL,
    locality VARCHAR(160) NULL,
    city VARCHAR(120) NULL,
    district VARCHAR(120) NULL,
    state VARCHAR(120) NOT NULL,
    pincode VARCHAR(12) NULL,
    website VARCHAR(500) NULL,
    phone VARCHAR(60) NULL,
    email VARCHAR(190) NULL,
    opening_hours VARCHAR(255) NULL,
    google_rating DECIMAL(3, 2) NULL,
    google_user_ratings_total INT UNSIGNED NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    record_origin ENUM('external_dataset', 'community_submission', 'institution_submission', 'admin_entry') NOT NULL DEFAULT 'external_dataset',
    verification_status ENUM('unverified', 'pending_review', 'verified', 'rejected') NOT NULL DEFAULT 'unverified',
    survey_status ENUM('none', 'partial', 'completed') NOT NULL DEFAULT 'none',
    last_survey_date DATE NULL,
    data_source_id INT UNSIGNED NULL,
    last_discovered_at DATETIME NULL,
    research_status ENUM('not_started', 'queued', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'not_started',
    last_researched_at DATETIME NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_by BIGINT UNSIGNED NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_places_lat CHECK (latitude BETWEEN -90.0 AND 90.0),
    CONSTRAINT chk_places_lon CHECK (longitude BETWEEN -180.0 AND 180.0),
    CONSTRAINT fk_places_category FOREIGN KEY (category_id) REFERENCES categories(id),
    CONSTRAINT fk_places_subcategory FOREIGN KEY (subcategory_id) REFERENCES categories(id) ON DELETE SET NULL,
    CONSTRAINT fk_places_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id) ON DELETE SET NULL,
    CONSTRAINT fk_places_creator FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_places_geo (state, district, city),
    INDEX idx_places_category (category_id, subcategory_id),
    INDEX idx_places_coords (latitude, longitude),
    INDEX idx_places_origin_status (record_origin, verification_status),
    INDEX idx_places_name (name(100)),
    INDEX idx_places_active (is_active)
) ENGINE=InnoDB;

-- 7. External Place References (preserves upstream source IDs and prevents duplicates)
CREATE TABLE IF NOT EXISTS external_place_references (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    data_source_id INT UNSIGNED NOT NULL,
    import_batch_id BIGINT UNSIGNED NULL,
    external_id VARCHAR(180) NOT NULL,
    external_url VARCHAR(500) NULL,
    raw_tags_json JSON NULL,
    last_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_source_external_id (data_source_id, external_id),
    CONSTRAINT fk_ext_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_ext_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id),
    CONSTRAINT fk_ext_batch FOREIGN KEY (import_batch_id) REFERENCES dataset_import_batches(id) ON DELETE SET NULL,
    INDEX idx_ext_place (place_id)
) ENGINE=InnoDB;

-- 8. Accessibility Facilities Catalog
CREATE TABLE IF NOT EXISTS accessibility_facilities (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    slug VARCHAR(80) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    description VARCHAR(300) NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    is_active TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB;

-- 9. Facility Observations (current authoritative status per place & facility)
CREATE TABLE IF NOT EXISTS facility_observations (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    facility_id INT UNSIGNED NOT NULL,
    status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
    observation_source ENUM('external_dataset', 'community_approved', 'institution_approved', 'admin_verified') NOT NULL DEFAULT 'external_dataset',
    verification_method VARCHAR(80) NULL,
    confidence_level ENUM('verified_evidence', 'conditional', 'unverified', 'conflicting', 'outdated') NOT NULL DEFAULT 'unverified',
    evidence_summary VARCHAR(500) NULL,
    evidence_url VARCHAR(500) NULL,
    observation_date DATE NULL,
    contributor_id BIGINT UNSIGNED NULL,
    reviewer_id BIGINT UNSIGNED NULL,
    reviewed_at DATETIME NULL,
    verification_notes VARCHAR(500) NULL,
    limitations_note VARCHAR(500) NULL,
    is_verified TINYINT(1) NOT NULL DEFAULT 0,
    is_conflicting TINYINT(1) NOT NULL DEFAULT 0,
    conflict_notes VARCHAR(500) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_place_facility (place_id, facility_id),
    CONSTRAINT fk_obs_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_obs_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id),
    CONSTRAINT fk_obs_contributor FOREIGN KEY (contributor_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_obs_reviewer FOREIGN KEY (reviewer_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_obs_status (status, is_verified),
    INDEX idx_obs_facility_status (facility_id, status)
) ENGINE=InnoDB;

-- 10. Institutions
CREATE TABLE IF NOT EXISTS institutions (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL UNIQUE,
    organization_name VARCHAR(200) NOT NULL,
    institution_type VARCHAR(100) NOT NULL,
    registration_number VARCHAR(100) NULL,
    official_email VARCHAR(190) NOT NULL,
    phone VARCHAR(40) NULL,
    website VARCHAR(300) NULL,
    address VARCHAR(500) NULL,
    city VARCHAR(120) NULL,
    district VARCHAR(120) NULL,
    state VARCHAR(120) NULL,
    verification_status ENUM('pending', 'verified', 'rejected') NOT NULL DEFAULT 'pending',
    verified_by BIGINT UNSIGNED NULL,
    verified_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_inst_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_inst_verifier FOREIGN KEY (verified_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_inst_status (verification_status)
) ENGINE=InnoDB;

-- 11. Community Reports (pending items never overwrite approved observations directly)
CREATE TABLE IF NOT EXISTS community_reports (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NULL,
    submitted_by BIGINT UNSIGNED NOT NULL,
    report_type ENUM('new_place', 'accessibility_observation', 'incorrect_info') NOT NULL,
    proposed_place_json JSON NULL,
    facility_id INT UNSIGNED NULL,
    proposed_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NULL,
    observation_date DATE NULL,
    notes TEXT NOT NULL,
    status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    reviewed_by BIGINT UNSIGNED NULL,
    review_comments TEXT NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_rep_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE SET NULL,
    CONSTRAINT fk_rep_user FOREIGN KEY (submitted_by) REFERENCES users(id),
    CONSTRAINT fk_rep_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL,
    CONSTRAINT fk_rep_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_rep_status (status, created_at),
    INDEX idx_rep_submitter (submitted_by)
) ENGINE=InnoDB;

-- 12. Institution Submissions
CREATE TABLE IF NOT EXISTS institution_submissions (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    institution_id BIGINT UNSIGNED NOT NULL,
    place_id BIGINT UNSIGNED NULL,
    submitted_by BIGINT UNSIGNED NOT NULL,
    submission_type ENUM('new_place', 'facility_update', 'verification_request') NOT NULL,
    payload_json JSON NOT NULL,
    notes TEXT NULL,
    status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    reviewed_by BIGINT UNSIGNED NULL,
    review_comments TEXT NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_isub_inst FOREIGN KEY (institution_id) REFERENCES institutions(id) ON DELETE CASCADE,
    CONSTRAINT fk_isub_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE SET NULL,
    CONSTRAINT fk_isub_user FOREIGN KEY (submitted_by) REFERENCES users(id),
    CONSTRAINT fk_isub_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_isub_status (status, created_at),
    INDEX idx_isub_inst (institution_id)
) ENGINE=InnoDB;

-- 13. Report & Submission Evidence Files
CREATE TABLE IF NOT EXISTS report_evidence (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    community_report_id BIGINT UNSIGNED NULL,
    institution_submission_id BIGINT UNSIGNED NULL,
    place_id BIGINT UNSIGNED NULL,
    uploaded_by BIGINT UNSIGNED NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    stored_path VARCHAR(500) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    file_size_bytes INT UNSIGNED NOT NULL,
    caption VARCHAR(300) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_ev_report FOREIGN KEY (community_report_id) REFERENCES community_reports(id) ON DELETE CASCADE,
    CONSTRAINT fk_ev_inst_sub FOREIGN KEY (institution_submission_id) REFERENCES institution_submissions(id) ON DELETE CASCADE,
    CONSTRAINT fk_ev_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE SET NULL,
    CONSTRAINT fk_ev_user FOREIGN KEY (uploaded_by) REFERENCES users(id),
    INDEX idx_ev_place (place_id)
) ENGINE=InnoDB;

-- 14. Verification History (immutable change trail)
CREATE TABLE IF NOT EXISTS verification_history (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    facility_id INT UNSIGNED NULL,
    previous_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NULL,
    new_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL,
    action_type VARCHAR(64) NOT NULL,
    verification_method VARCHAR(80) NULL,
    confidence_level VARCHAR(40) NULL,
    source_reference VARCHAR(255) NULL,
    evidence_reference VARCHAR(500) NULL,
    changed_by BIGINT UNSIGNED NULL,
    reviewer_id BIGINT UNSIGNED NULL,
    notes TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_vh_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_vh_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL,
    CONSTRAINT fk_vh_changed_by FOREIGN KEY (changed_by) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_vh_reviewer FOREIGN KEY (reviewer_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_vh_place (place_id, created_at)
) ENGINE=InnoDB;

-- 15. Audit Logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    actor_user_id BIGINT UNSIGNED NULL,
    actor_role VARCHAR(40) NULL,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(80) NOT NULL,
    entity_id VARCHAR(80) NULL,
    details_json JSON NULL,
    ip_address VARCHAR(64) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_user FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_audit_action (action, created_at),
    INDEX idx_audit_actor (actor_user_id)
) ENGINE=InnoDB;

-- 16. Support Tickets
CREATE TABLE IF NOT EXISTS support_tickets (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT UNSIGNED NULL,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(190) NOT NULL,
    subject VARCHAR(200) NOT NULL,
    category VARCHAR(80) NOT NULL DEFAULT 'general',
    message TEXT NOT NULL,
    status ENUM('open', 'in_progress', 'resolved', 'closed') NOT NULL DEFAULT 'open',
    admin_response TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_ticket_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_ticket_status (status, created_at)
) ENGINE=InnoDB;

-- 17. Discovery Response Cache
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

-- 18. Discovered Accessibility Evidence (queued for moderator review; never auto-verifies)
CREATE TABLE IF NOT EXISTS discovered_accessibility_evidence (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    place_id BIGINT UNSIGNED NOT NULL,
    facility_id INT UNSIGNED NULL,
    evidence_hash CHAR(64) NULL,
    source_type ENUM('osm_tag', 'google_places', 'official_website', 'official_document', 'yta_survey', 'google_search') NOT NULL,
    source_url VARCHAR(500) NULL,
    source_domain VARCHAR(190) NULL,
    document_title VARCHAR(300) NULL,
    search_query VARCHAR(320) NULL,
    retrieval_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    document_date_hint VARCHAR(40) NULL,
    evidence_snippet TEXT NOT NULL,
    extracted_statement TEXT NULL,
    suggested_status ENUM('AVAILABLE', 'UNAVAILABLE', 'NOT VERIFIED') NOT NULL DEFAULT 'NOT VERIFIED',
    reported_polarity ENUM('present', 'absent', 'limited', 'uncertain') NOT NULL DEFAULT 'uncertain',
    confidence_note VARCHAR(300) NOT NULL,
    review_status ENUM('pending_review', 'approved', 'rejected', 'conflicting') NOT NULL DEFAULT 'pending_review',
    is_conflicting TINYINT(1) NOT NULL DEFAULT 0,
    reviewed_by BIGINT UNSIGNED NULL,
    review_comments VARCHAR(500) NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_dae_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_dae_facility FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL,
    CONSTRAINT fk_dae_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_dae_place_status (place_id, review_status),
    INDEX idx_dae_place_hash (place_id, evidence_hash)
) ENGINE=InnoDB;

-- 19. Universal Accessibility Research Jobs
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

-- 20. 5-Stage Accessibility Journey Observations (YTA / Structured Accessibility Surveys)
CREATE TABLE IF NOT EXISTS accessibility_journey_observations (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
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
    UNIQUE KEY uq_journey_place_hash (place_id, observation_hash),
    KEY idx_journey_place_cat (place_id, journey_category),
    KEY idx_journey_cat_date (journey_category, survey_date),
    CONSTRAINT fk_ajo_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_ajo_source FOREIGN KEY (data_source_id) REFERENCES data_sources(id) ON DELETE RESTRICT,
    CONSTRAINT fk_ajo_facility FOREIGN KEY (mapped_facility_id) REFERENCES accessibility_facilities(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 21. Resumable Google Custom Search Accessibility Research Progress
CREATE TABLE IF NOT EXISTS google_search_research_progress (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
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
    UNIQUE KEY uq_gsrp_place_fac (place_id, facility_id),
    KEY idx_gsrp_status (search_status, outcome_status),
    CONSTRAINT fk_gsrp_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE CASCADE,
    CONSTRAINT fk_gsrp_fac FOREIGN KEY (facility_id) REFERENCES accessibility_facilities(id) ON DELETE CASCADE
) ENGINE=InnoDB;
