# Security Architecture

1. **Password Hashing:** Passwords are hashed using Werkzeug (`generate_password_hash` with salted strong hashing) and never stored or logged in plaintext.
2. **SQL Injection Prevention:** All database queries use parameterized `%s` placeholders via `PyMySQL`.
3. **CSRF Protection:** Session-bound CSRF tokens are validated via constant-time `hmac.compare_digest` on mutating requests.
4. **Session Cookie Hardening:** `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE=Lax`, and configurable `SESSION_COOKIE_SECURE` for HTTPS deployments.
5. **Backend RBAC:** Role checks (`public_visitor`, `contributor`, `institution`, `admin`) are enforced server-side on every protected endpoint using `@role_required(...)`. Self-registration cannot create `admin` accounts.
6. **File Upload Validation:** Evidence uploads enforce extension allowlists (`jpg`, `jpeg`, `png`, `webp`), byte-size caps (`MAX_UPLOAD_SIZE_MB`), Pillow image signature verification, and UUID filenames to block path traversal.
7. **Rate Limiting:** Sliding-window per-IP rate limiting protects authentication (`AUTH_RATE_LIMIT_MAX_REQUESTS`) and general API endpoints (`RATE_LIMIT_MAX_REQUESTS`), returning HTTP `429`.
8. **Safe Error Handling & Secrets:** Secrets live in `.env` (excluded via `.gitignore`). API error handlers return safe messages without leaking stack traces or database credentials.
9. **Privacy-Conscious Location Handling:** Browser geolocation coordinates are used transiently for nearby queries and not logged as user tracking history.
