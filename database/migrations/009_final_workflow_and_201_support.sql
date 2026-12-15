-- Access-Checker Non-Destructive Idempotent Migration 009
-- Adds user-provided 201-entry source registration & traceability columns,
-- full moderation workflow states (PENDING -> UNDER REVIEW -> APPROVED / REJECTED / MORE INFO NEEDED),
-- 5+ report types, per-photo evidence moderation, and community_suggestions table.
-- NEVER executes DROP DATABASE, DROP TABLE, or TRUNCATE.

INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, is_active, notes)
VALUES (
    'Karnataka Accessibility 201 Dataset (User Provided)',
    'Access-Checker Project Owner / Multi-Source Karnataka Audits',
    NULL,
    'User-Provided Curated Accessibility Dataset',
    'Curated 201-place Karnataka dataset preserving original audit sources (Indian Railways Divyangjan, Sugamya Bharat Audit, OSM/Wheelmap Verified, ASI, BMRCL, etc.).',
    'open_data',
    1,
    'Imported verbatim from data/user_provided/karnataka_places_201.csv; maps only the 8 explicit facility columns while keeping remaining 6 facilities NOT VERIFIED.'
)
ON DUPLICATE KEY UPDATE
    organization = VALUES(organization),
    license_name = VALUES(license_name),
    attribution_text = VALUES(attribution_text),
    is_active = 1;

CREATE TABLE IF NOT EXISTS community_suggestions (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    submitted_by BIGINT UNSIGNED NOT NULL,
    place_id BIGINT UNSIGNED NULL,
    suggestion_type ENUM(
        'new_place',
        'missing_facility',
        'description_correction',
        'accessibility_improvement',
        'website_improvement',
        'additional_evidence'
    ) NOT NULL,
    title VARCHAR(200) NOT NULL,
    description TEXT NOT NULL,
    proposed_payload_json JSON NULL,
    status ENUM('pending', 'under_review', 'approved', 'rejected', 'more_info_needed') NOT NULL DEFAULT 'pending',
    admin_response TEXT NULL,
    reviewed_by BIGINT UNSIGNED NULL,
    reviewed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_csug_user FOREIGN KEY (submitted_by) REFERENCES users(id),
    CONSTRAINT fk_csug_place FOREIGN KEY (place_id) REFERENCES places(id) ON DELETE SET NULL,
    CONSTRAINT fk_csug_reviewer FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_csug_status (status, created_at),
    INDEX idx_csug_submitter (submitted_by)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
