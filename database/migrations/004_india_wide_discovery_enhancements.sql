-- Non-destructive migration 004: opening_hours on places + complete subcategory coverage.
-- Preserves all existing 2,240+ places and external references.

USE access_checker;

ALTER TABLE places
    ADD COLUMN opening_hours VARCHAR(255) NULL AFTER email;

INSERT INTO categories (slug, name, parent_id, description, sort_order)
SELECT v.slug, v.name, p.id, v.description, v.sort_order
FROM (
    SELECT 'nursing-homes' AS slug, 'Nursing homes' AS name, 'healthcare' AS parent_slug, 'Nursing homes and maternity care centres' AS description, 5 AS sort_order UNION ALL
    SELECT 'educational-institutions', 'Educational institutions', 'education', 'Polytechnics, research institutes, and specialized academies', 5 UNION ALL
    SELECT 'public-administration-offices', 'Public administration offices', 'government', 'Tehsil, taluk, block, and public administration offices', 5 UNION ALL
    SELECT 'recreation-centres', 'Recreation centres', 'parks-recreation', 'Civic recreation centres and sports complexes', 5 UNION ALL
    SELECT 'public-shopping-areas', 'Public shopping areas', 'shopping', 'High-street shopping districts and commercial zones', 4 UNION ALL
    SELECT 'public-service-centres', 'Public service centres', 'public-services', 'Citizen service centres and e-governance kendras', 5 UNION ALL
    SELECT 'public-accommodation', 'Public accommodation facilities', 'hospitality', 'Dharamshalas, circuit houses, and public lodges', 4 UNION ALL
    SELECT 'visitor-centres', 'Visitor centres', 'tourism', 'Tourist information and visitor centres', 4
) AS v
JOIN categories p ON p.slug = v.parent_slug
ON DUPLICATE KEY UPDATE name = VALUES(name), parent_id = VALUES(parent_id), description = VALUES(description), sort_order = VALUES(sort_order);
