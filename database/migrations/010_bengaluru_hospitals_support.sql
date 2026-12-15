-- Access-Checker Non-Destructive Idempotent Migration 010
-- Registers supplementary 10 Bengaluru Hospitals data source and adds 'user_dataset' source_type
-- so user-supplied accessibility claims are queued in discovered_accessibility_evidence for Admin review.

INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, is_active, notes)
VALUES (
    'Bengaluru 10 Hospitals Supplementary Dataset (User Supplied)',
    'Access-Checker Project Owner / Directory & Accessibility Audits',
    NULL,
    'User-Supplied Supplementary Dataset',
    'Supplementary Bengaluru hospital dataset preserving original source labels (Practo, Justdial, NABH, Official, Wheelmap, Field & Directory Data). Pending independent Admin evidence review.',
    'open_data',
    1,
    'Imported from data/user_provided/bengaluru_hospitals_10.csv; observations remain pending Admin verification until evidence is approved.'
)
ON DUPLICATE KEY UPDATE
    organization = VALUES(organization),
    license_name = VALUES(license_name),
    attribution_text = VALUES(attribution_text),
    is_active = 1;
