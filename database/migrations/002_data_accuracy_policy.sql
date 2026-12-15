-- Non-destructive migration: add data accuracy, verification method, confidence, and conflict tracking columns.
-- Safe for existing 2,240 imported places; never drops or truncates any table.

USE access_checker;

ALTER TABLE facility_observations
    ADD COLUMN verification_method VARCHAR(80) NULL AFTER observation_source,
    ADD COLUMN confidence_level ENUM('verified_evidence', 'conditional', 'unverified', 'conflicting', 'outdated') NOT NULL DEFAULT 'unverified' AFTER verification_method,
    ADD COLUMN limitations_note VARCHAR(500) NULL AFTER verification_notes,
    ADD COLUMN is_conflicting TINYINT(1) NOT NULL DEFAULT 0 AFTER is_verified,
    ADD COLUMN conflict_notes VARCHAR(500) NULL AFTER is_conflicting;

ALTER TABLE verification_history
    ADD COLUMN verification_method VARCHAR(80) NULL AFTER action_type,
    ADD COLUMN confidence_level VARCHAR(40) NULL AFTER verification_method,
    ADD COLUMN evidence_reference VARCHAR(500) NULL AFTER source_reference;
