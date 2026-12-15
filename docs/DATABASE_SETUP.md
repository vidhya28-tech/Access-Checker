# Database Setup Guide

Access-Checker uses MySQL 8.0 (`access_checker` for application runtime, `access_checker_test` for isolated Pytest integration runs).

See the complete SQL commands and setup steps in [../database/DATABASE_SETUP.md](../database/DATABASE_SETUP.md).

## Key Safeguards
- Neither `schema.sql` nor `scripts/init_db.py` drops or truncates existing databases.
- Real credentials are read strictly from `.env` (`.env.example` provides the template).
- `scripts/import_data.py` runs in `--dry-run` mode by default and requires `--commit` to insert records into MySQL.
