# Access-Checker REST API Reference

All state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) on authenticated/session routes require a valid `X-CSRF-Token` header retrieved from `GET /api/auth/csrf` or `GET /api/auth/me`.

## Health & Assistant
- `GET /api/health` — Returns application, MySQL connection, and SMTP configuration status.
- `POST /api/assistant/ask` — `{ "question": "..." }` -> FAQ/rule-based + live DB place search response.
- `POST /api/contact` — Creates a `support_tickets` entry.

## Authentication
- `GET /api/auth/csrf` — Issues/returns session CSRF token.
- `GET /api/auth/me` — Returns current user, institution profile (if applicable), and CSRF token.
- `POST /api/auth/register` — Registers `contributor` or `institution` accounts (duplicate email returns `409`).
- `POST /api/auth/login` — Authenticates credentials and creates HTTP-only session cookie.
- `POST /api/auth/logout` — Clears active session.
- `POST /api/auth/forgot-password` — Generates reset token & sends via SMTP only if configured.
- `POST /api/auth/reset-password` — `{ "token", "new_password" }`.
- `GET /api/auth/verify-email?token=...` — Marks email verified.

## Places, Categories, Locations, & Map
- `GET /api/categories` — Hierarchical 11 categories & 37 subcategories.
- `GET /api/facilities` — List of 14 tracked accessibility facilities.
- `GET /api/locations/states` — Official list of 28 Indian states + 8 UTs.
- `GET /api/locations/districts?state=...` — Distinct districts present in DB for a state.
- `GET /api/places` — Paginated search (`q`, `state`, `district`, `city`, `category`, `facility`, `status`, `record_origin`, `verified_only`, `sort`, `page`, `page_size`).
- `GET /api/places/nearby?lat=...&lon=...&radius_km=10` — Nearby search using India coordinate validation + Haversine distance.
- `GET /api/places/map` — Filtered map markers (`latitude`, `longitude`, `verification_status`, `record_origin`).
- `GET /api/places/<id>` — Full place detail including all 14 facilities (missing ones returned as `NOT VERIFIED`), evidence, external references, approved community reports, and verification history.

## Community (`contributor`, `institution`, `admin`)
- `GET /api/community/feed` — Public list of approved community reports.
- `GET /api/community/reports/mine` — Current user's submitted reports and review statuses.
- `POST /api/community/reports` — Submit `new_place`, `accessibility_observation`, or `incorrect_info` (supports `multipart/form-data` with up to 3 `evidence` image files).

## Institution (`institution`, `admin`)
- `GET /api/institution/profile` / `PUT /api/institution/profile`
- `GET /api/institution/places`
- `GET /api/institution/submissions` / `POST /api/institution/submissions`

## Admin (`admin` only)
- `GET /api/admin/stats` — Real DB-computed counts.
- `GET /api/admin/users` / `PATCH /api/admin/users/<id>`
- `POST /api/admin/places` / `PATCH /api/admin/places/<id>`
- `GET /api/admin/reports` / `POST /api/admin/reports/<id>/moderate` (`{"decision": "approve"|"reject"}`)
- `GET /api/admin/institution-submissions` / `POST /api/admin/institution-submissions/<id>/moderate`
- `GET /api/admin/institutions` / `PATCH /api/admin/institutions/<id>`
- `POST /api/admin/observations/verify`
- `GET /api/admin/datasets`
- `GET /api/admin/audit-logs`
- `GET /api/admin/tickets` / `PATCH /api/admin/tickets/<id>`
