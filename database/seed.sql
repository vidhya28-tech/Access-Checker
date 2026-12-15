-- Access-Checker Seed Data (Reference Taxonomy Only)
-- Contains roles, public place categories & subcategories, accessibility facilities,
-- and legitimate data source definitions.
-- No fabricated verification claims or hardcoded credentials are included.

USE access_checker;

-- Roles
INSERT INTO roles (name, description) VALUES
    ('public_visitor', 'Browse and search public places and accessibility details'),
    ('contributor', 'Community contributor who can suggest places, report observations, and upload evidence'),
    ('institution', 'Registered institution managing its places and verification requests'),
    ('admin', 'Platform administrator with moderation, verification, and dataset governance access')
ON DUPLICATE KEY UPDATE description = VALUES(description);

-- Top-level Categories (11 categories)
INSERT INTO categories (slug, name, parent_id, description, sort_order) VALUES
    ('healthcare', 'Healthcare', NULL, 'Hospitals, clinics, primary health centres, and medical centres', 1),
    ('education', 'Education', NULL, 'Schools, colleges, universities, and training centres', 2),
    ('transport', 'Transport', NULL, 'Railway stations, metro stations, bus stops, bus terminals, and airports', 3),
    ('government', 'Government', NULL, 'Government offices, municipal offices, courts, and administrative buildings', 4),
    ('parks-recreation', 'Parks and Recreation', NULL, 'Parks, gardens, playgrounds, and recreational spaces', 5),
    ('shopping', 'Shopping', NULL, 'Shopping malls, markets, and shopping complexes', 6),
    ('public-services', 'Public Services', NULL, 'Libraries, police stations, post offices, and community centres', 7),
    ('religious-places', 'Religious Places', NULL, 'Temples, churches, mosques, and other religious places', 8),
    ('hospitality', 'Hospitality', NULL, 'Hotels, restaurants, and cafes', 9),
    ('tourism', 'Tourism', NULL, 'Museums, heritage sites, and tourist attractions', 10),
    ('other-public-places', 'Other Public Places', NULL, 'Other publicly accessible civic or community spaces', 11)
ON DUPLICATE KEY UPDATE name = VALUES(name), description = VALUES(description), sort_order = VALUES(sort_order);

-- Subcategories
INSERT INTO categories (slug, name, parent_id, description, sort_order)
SELECT v.slug, v.name, p.id, v.description, v.sort_order
FROM (
    -- Healthcare
    SELECT 'hospitals' AS slug, 'Hospitals' AS name, 'healthcare' AS parent_slug, 'Multi-specialty and general hospitals' AS description, 1 AS sort_order UNION ALL
    SELECT 'clinics', 'Clinics', 'healthcare', 'Outpatient clinics and dispensaries', 2 UNION ALL
    SELECT 'primary-health-centres', 'Primary Health Centres', 'healthcare', 'Primary Health Centres (PHC) and Community Health Centres', 3 UNION ALL
    SELECT 'medical-centres', 'Medical centres', 'healthcare', 'Diagnostic and medical centres', 4 UNION ALL
    -- Education
    SELECT 'schools', 'Schools', 'education', 'Primary, secondary, and senior secondary schools', 1 UNION ALL
    SELECT 'colleges', 'Colleges', 'education', 'Undergraduate and degree colleges', 2 UNION ALL
    SELECT 'universities', 'Universities', 'education', 'Universities and higher education campuses', 3 UNION ALL
    SELECT 'training-centres', 'Training centres', 'education', 'Vocational and skill training centres', 4 UNION ALL
    -- Transport
    SELECT 'railway-stations', 'Railway stations', 'transport', 'Indian Railways stations and halts', 1 UNION ALL
    SELECT 'metro-stations', 'Metro stations', 'transport', 'Urban metro rail stations', 2 UNION ALL
    SELECT 'bus-stops', 'Bus stops', 'transport', 'Local and city bus stops', 3 UNION ALL
    SELECT 'bus-terminals', 'Bus terminals', 'transport', 'Intercity bus stands and terminals', 4 UNION ALL
    SELECT 'airports', 'Airports', 'transport', 'Domestic and international airports', 5 UNION ALL
    -- Government
    SELECT 'government-offices', 'Government offices', 'government', 'Central and state government offices', 1 UNION ALL
    SELECT 'municipal-offices', 'Municipal offices', 'government', 'Municipal corporations and panchayat offices', 2 UNION ALL
    SELECT 'courts', 'Courts', 'government', 'District, high, and civic courts', 3 UNION ALL
    SELECT 'administrative-buildings', 'Administrative buildings', 'government', 'Secretariats, collectorates, and civic buildings', 4 UNION ALL
    -- Parks and Recreation
    SELECT 'parks', 'Parks', 'parks-recreation', 'Public parks and neighbourhood parks', 1 UNION ALL
    SELECT 'gardens', 'Gardens', 'parks-recreation', 'Botanical and public gardens', 2 UNION ALL
    SELECT 'playgrounds', 'Playgrounds', 'parks-recreation', 'Public playgrounds and sports grounds', 3 UNION ALL
    SELECT 'recreational-spaces', 'Recreational spaces', 'parks-recreation', 'Public plazas, promenades, and recreation centres', 4 UNION ALL
    -- Shopping
    SELECT 'shopping-malls', 'Shopping malls', 'shopping', 'Shopping malls and enclosed centres', 1 UNION ALL
    SELECT 'markets', 'Markets', 'shopping', 'Public markets and bazaars', 2 UNION ALL
    SELECT 'shopping-complexes', 'Shopping complexes', 'shopping', 'Commercial shopping complexes', 3 UNION ALL
    -- Public Services
    SELECT 'libraries', 'Libraries', 'public-services', 'Public and community libraries', 1 UNION ALL
    SELECT 'police-stations', 'Police stations', 'public-services', 'Police stations and outposts', 2 UNION ALL
    SELECT 'post-offices', 'Post offices', 'public-services', 'India Post offices', 3 UNION ALL
    SELECT 'community-centres', 'Community centres', 'public-services', 'Community halls and civic centres', 4 UNION ALL
    -- Religious Places
    SELECT 'temples', 'Temples', 'religious-places', 'Hindu, Jain, Sikh, and Buddhist temples', 1 UNION ALL
    SELECT 'churches', 'Churches', 'religious-places', 'Churches and chapels', 2 UNION ALL
    SELECT 'mosques', 'Mosques', 'religious-places', 'Mosques and prayer halls', 3 UNION ALL
    SELECT 'other-religious-places', 'Other religious places', 'religious-places', 'Other places of worship', 4 UNION ALL
    -- Hospitality
    SELECT 'hotels', 'Hotels', 'hospitality', 'Hotels and guest accommodations', 1 UNION ALL
    SELECT 'restaurants', 'Restaurants', 'hospitality', 'Restaurants and dining establishments', 2 UNION ALL
    SELECT 'cafes', 'Cafes', 'hospitality', 'Cafes and tea/coffee houses', 3 UNION ALL
    -- Tourism
    SELECT 'museums', 'Museums', 'tourism', 'Public museums and galleries', 1 UNION ALL
    SELECT 'heritage-sites', 'Heritage sites', 'tourism', 'Monuments and heritage sites', 2 UNION ALL
    SELECT 'tourist-attractions', 'Tourist attractions', 'tourism', 'Public tourist attractions and viewpoints', 3
) AS v
JOIN categories p ON p.slug = v.parent_slug
ON DUPLICATE KEY UPDATE name = VALUES(name), parent_id = VALUES(parent_id), description = VALUES(description), sort_order = VALUES(sort_order);

-- 14 Required Accessibility Facilities
INSERT INTO accessibility_facilities (slug, name, description, sort_order) VALUES
    ('wheelchair-entrance', 'Wheelchair-accessible entrance', 'Step-free or ramped main/dedicated entrance wide enough for wheelchairs', 1),
    ('ramps', 'Ramps', 'Safe-gradient ramps with landings and handrails where level changes occur', 2),
    ('elevators-lifts', 'Elevators and lifts', 'Accessible elevators or lifts serving multi-level public areas', 3),
    ('accessible-toilets', 'Accessible toilets', 'Wheelchair-accessible restrooms with grab bars and turning space', 4),
    ('accessible-parking', 'Accessible parking', 'Designated accessible parking bays close to the entrance', 5),
    ('accessible-pathways', 'Accessible pathways', 'Obstacle-free, even, and adequately wide internal/external pathways', 6),
    ('tactile-indicators', 'Tactile indicators', 'Tactile ground surface indicators for navigation and hazard warning', 7),
    ('braille-signage', 'Braille signage', 'Braille labels on room signs, elevator controls, or directories', 8),
    ('audio-assistance', 'Audio assistance', 'Audio announcements, voice guidance, or descriptive audio support', 9),
    ('visual-alerts', 'Visual alerts', 'Visual emergency alarms, display boards, or visual cues', 10),
    ('hearing-assistance', 'Hearing assistance', 'Hearing loops, assistive listening devices, or sign-language support', 11),
    ('accessible-signage', 'Accessible signage', 'High-contrast, clear, well-positioned directional and facility signage', 12),
    ('accessible-seating', 'Accessible seating', 'Designated wheelchair spaces and accessible seating areas', 13),
    ('staff-assistance', 'Staff assistance', 'Trained staff available to provide accessibility assistance on request', 14)
ON DUPLICATE KEY UPDATE name = VALUES(name), description = VALUES(description), sort_order = VALUES(sort_order);

-- Legitimate Data Sources
INSERT INTO data_sources (name, organization, source_url, license_name, attribution_text, source_type, notes) VALUES
    ('OpenStreetMap Overpass API', 'OpenStreetMap Contributors', 'https://overpass-api.de/', 'ODbL 1.0', '© OpenStreetMap contributors (ODbL)', 'open_data', 'Public POI locations and optional wheelchair tags; missing tags remain NOT VERIFIED.'),
    ('India Geodata Boundaries', 'India Geodata Community Project', 'https://yashveeeeeeer.github.io/india-geodata/', 'Open Data / Public GitHub Release', 'India state and district boundary GeoJSON references', 'open_data', 'Used for state/district boundary validation and geographic assignment.'),
    ('Data.gov.in Open Government Data', 'National Informatics Centre (NIC), Government of India', 'https://data.gov.in/', 'Government Open Data License - India (GODL)', 'Open Government Data Platform India (data.gov.in)', 'government', 'Public facility directories where directly downloadable under GODL.'),
    ('Community Contribution', 'Access-Checker Community Contributors', NULL, 'Platform Verified Contribution', 'Submitted by registered Access-Checker community contributors', 'community', 'Requires admin moderation before updating approved observations.'),
    ('Institution Submission', 'Participating Indian Institutions', NULL, 'Institution Attested Submission', 'Submitted by registered institutions and reviewed by moderators', 'institution', 'Reviewed by administrators prior to verification.'),
    ('OpenStreetMap Nominatim', 'OpenStreetMap Contributors', 'https://nominatim.openstreetmap.org/', 'ODbL 1.0', '© OpenStreetMap contributors (ODbL)', 'open_data', 'Live geocoding and POI discovery; accessibility tags remain unverified hints.'),
    ('Google Places API (Official)', 'Google LLC', 'https://developers.google.com/maps/documentation/places/web-service', 'Google Maps Platform Terms', 'Powered by Google Places API (when configured)', 'open_data', 'Optional official API integration; never scraped and never required.'),
    ('Official Institutional Website', 'Respective Public Institutions', NULL, 'Public Institutional Information', 'Extracted from official institutional web pages and public documents', 'institution', 'Extracted snippets remain NOT VERIFIED until reviewed by a moderator.')
ON DUPLICATE KEY UPDATE source_url = VALUES(source_url), license_name = VALUES(license_name), attribution_text = VALUES(attribution_text);
