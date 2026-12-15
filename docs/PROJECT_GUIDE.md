# Access-Checker Project & Architecture Guide

## 1. Overview
Access-Checker helps persons with disabilities, wheelchair users, visually impaired and hearing-impaired citizens, senior citizens, caregivers, and families inspect verified accessibility facilities at public places across India.

## 2. Technology Stack
- **Frontend:** Semantic HTML5, accessible CSS3 (Ivory/Sage/Forest/Teal/Neutral Grey palette), Vanilla JavaScript, Leaflet 1.9.4 + OpenStreetMap tiles.
- **Backend:** Python 3, Flask, REST JSON APIs, Werkzeug password hashing, Pillow image verification.
- **Database:** MySQL 8.0 via PyMySQL with parameterized queries and normalized 16-table schema.
- **Data Pipeline:** Python, Pandas (chunked processing), GeoJSON boundary ray-casting, CSV exports.
- **Testing:** Pytest.

## 3. Architecture Summary
```
frontend/ (17 HTML5 pages + CSS + Vanilla JS + Leaflet)
   │  fetch() + X-CSRF-Token + Session Cookie
   ▼
backend/ (Flask Blueprints -> Middleware -> Services -> Models -> db.py)
   │  PyMySQL parameterized SQL
   ▼
MySQL 8 (access_checker / access_checker_test)
```

## 4. Folder Structure
- `app.py`, `config.py`: Application entry point and `.env`-driven configuration.
- `backend/`: Modular `routes/`, `models/`, `services/`, `middleware/`, `utils/`.
- `frontend/`: `index.html`, 16 subpages under `pages/`, `css/`, `js/`, `images/`.
- `database/`: `schema.sql`, `seed.sql`, `DATABASE_SETUP.md`.
- `data/`: `raw/` (original downloads), `processed/` (normalized/validated/deduplicated CSVs), `external/` (source audits), `sample/` (labelled synthetic test data), `reports/` (inventory & rejected rows).
- `scripts/`: Download, normalize, validate, geo-assign, deduplicate, inventory, DB init, and import scripts.
- `tests/`: Automated Pytest suite.
- `docs/`: Full technical and user documentation.
- `uploads/`: Validated user-uploaded evidence photos.

## 5. Editing & Running in VS Code (Windows 11)
1. Open VS Code -> **File > Open Folder...** -> select `Access-Checker`.
2. Select the Python interpreter (`Ctrl+Shift+P` -> `Python: Select Interpreter`).
3. Open the integrated PowerShell terminal (`Ctrl+`` `) and run `python .\app.py`.

## 6. Troubleshooting
- **HTTP 503 on API endpoints:** Verify MySQL 8 is running on `127.0.0.1:3306`, `.env` credentials match your MySQL user, and `database/schema.sql` + `database/seed.sql` have been applied.
- **Email reset/verification notice:** SMTP is optional; until `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD`, and `MAIL_DEFAULT_SENDER` are configured in `.env`, the backend explicitly reports that email delivery is unconfigured.
- **Map tiles offline:** Leaflet requires internet access for OpenStreetMap tile rendering; API search and list views continue working locally.
