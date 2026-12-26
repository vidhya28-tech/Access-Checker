# Access-Checker
### Evidence-Based Public Place Accessibility Information System

<p align="center">
  <strong>Making public spaces easier to explore through transparent and evidence-based accessibility information.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Web%20Application-blue" />
  <img src="https://img.shields.io/badge/Backend-Python%20Flask-green" />
  <img src="https://img.shields.io/badge/Database-MySQL-orange" />
  <img src="https://img.shields.io/badge/Maps-Leaflet-brightgreen" />
  <img src="https://img.shields.io/badge/Status-Active-success" />
</p>

---

## Live Application

**Explore Access-Checker:**  
https://access-checker-production.up.railway.app/

---

## Overview

Access-Checker is a web-based platform designed to provide reliable and transparent accessibility information about public places.

Finding accessibility facilities before visiting a public place can be difficult. Information may be missing, outdated, or difficult to verify.

Access-Checker addresses this challenge by providing a centralized platform where users can explore public places, discover available accessibility facilities, contribute observations, and report accessibility-related issues.

The platform follows an evidence-based verification approach to distinguish confirmed information from unverified submissions.

## Problem Statement

People with disabilities and individuals with accessibility requirements often face difficulties identifying whether public places provide suitable accessibility facilities.

Existing information may not clearly indicate:

- Whether wheelchair access is available.
- Whether ramps or elevators are provided.
- Whether accessible toilets and parking facilities exist.
- Whether tactile pathways and Braille facilities are available.
- Whether the reported accessibility information has been verified.

Access-Checker aims to make this information easier to discover and understand.

## Objectives

- Provide a centralized platform for public-place accessibility information.
- Improve the discoverability of accessibility facilities.
- Enable community-based accessibility observations.
- Introduce evidence-based verification of accessibility information.
- Maintain transparent records of observations and verification.
- Identify outdated information that requires reassessment.
- Encourage inclusive and informed public-space planning.

## Key Features

### 1. Explore Public Places
Browse public places and access their available accessibility information.

### 2. Interactive Map
Discover places geographically using Leaflet and OpenStreetMap data.

### 3. Accessibility Information
View individual accessibility facilities and their verification statuses.

### 4. Evidence-Based Verification
Distinguish verified accessibility information from unverified submissions.

### 5. Community Contributions
Allow registered users to contribute observations about public-place accessibility.

### 6. Accessibility Issue Reporting
Submit reports about accessibility barriers and problems.

### 7. Place Submission
Enable users to suggest additional public places for inclusion.

### 8. User Authentication
Provide account-based access and role-based functionality.

### 9. Administrative Dashboard
Support moderation, report management, and platform administration.

### 10. Evidence Management
Maintain supporting evidence and observation records for accessibility information.

---

## Accessibility Facilities

Access-Checker covers 14 important accessibility facility categories.

| No. | Accessibility Facility |
|---|---|
| 1 | Wheelchair Entrance |
| 2 | Ramps |
| 3 | Elevators and Lifts |
| 4 | Accessible Toilets |
| 5 | Accessible Parking |
| 6 | Accessible Pathways |
| 7 | Tactile Pathways |
| 8 | Braille Facilities |
| 9 | Audio Assistance |
| 10 | Visual Alerts |
| 11 | Hearing Assistance |
| 12 | Accessibility Signage |
| 13 | Accessible Seating |
| 14 | Staff Assistance |

## Evidence-Based Verification Model

One of the core features of Access-Checker is its three-state verification model.

| Status | Description |
|---|---|
| AVAILABLE | Supporting evidence has been reviewed and approved. |
| UNAVAILABLE | Evidence confirms that the facility is unavailable. |
| NOT VERIFIED | Sufficient approved evidence is not available. |

### Verification Principles

- Community submissions are not automatically considered verified.
- Evidence is required to establish verified availability or unavailability.
- Moderators review submitted information before approval.
- Missing or insufficient information remains NOT VERIFIED.
- Verified observations maintain supporting evidence and provenance details.
- Older evidence is flagged for reassessment after 730 days.

The freshness threshold identifies information that may need reassessment; it does not automatically invalidate existing records.

## System Architecture

Access-Checker follows a web-based client-server architecture.

```text
              Users
                |
                v
        Frontend Interface
         HTML / CSS / JS
                |
                v
         Flask Backend
                |
       +--------+--------+
       |                 |
       v                 v
  MySQL Database    Map Integration
                         |
                         v
                   Leaflet /
                  OpenStreetMap
```

The frontend communicates with the Flask backend. The backend handles application logic, authentication, database operations, evidence management, and accessibility information processing.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML5 |
| Styling | CSS3 |
| Client-side Logic | JavaScript |
| Backend | Python |
| Web Framework | Flask |
| Database | MySQL 8 |
| Database Connectivity | PyMySQL |
| Mapping Library | Leaflet |
| Map Data | OpenStreetMap |
| Deployment | Railway |

## Project Modules

| Module | Purpose |
|---|---|
| Authentication | User registration and login |
| Place Exploration | Browse public places |
| Interactive Map | Geographical place discovery |
| Accessibility Information | View facility details |
| Place Submission | Submit new place information |
| Accessibility Reporting | Report accessibility issues |
| Community | Support user contributions |
| Evidence Management | Maintain supporting evidence |
| Moderation | Review and approve submissions |
| Administration | Manage platform activities |

## Installation and Setup

Follow these steps to run the project locally.

### Prerequisites

- Python 3.10 or later
- MySQL 8.0 or later
- Git
- Modern web browser

### 1. Clone the Repository

```bash
git clone https://github.com/vidhya28-tech/Access-Checker.git
```

```bash
cd Access-Checker
```

### 2. Create a Virtual Environment

```powershell
python -m venv venv
```

Activate the environment:

```powershell
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create the required `.env` configuration according to the application's backend settings.

Example MySQL configuration:

```env
DB_HOST=localhost
DB_PORT=3306
DB_NAME=access_checker
DB_USER=your_mysql_username
DB_PASSWORD=your_mysql_password
```

Use the exact environment variable names expected by the current application code.

**Security:** Never upload real passwords, API keys, or secret credentials to the public repository.

### 5. Configure MySQL

Create the database if it does not already exist:

```sql
CREATE DATABASE access_checker;
```

Initialize the database schema using the project's existing setup procedures.

Do not execute destructive database reset operations on an existing installation.

### 6. Run the Application

Start the application using its configured Flask entry point.

For example:

```bash
python app.py
```

Open the local development URL displayed in the terminal.

> The exact startup command depends on the project's current application configuration.

## Project Structure

The project is organized into frontend, backend, data, and supporting application resources.

```text
Access-Checker/
│
├── backend/
│   ├── app.py
│   └── db.py
│
├── frontend/
│   ├── pages/
│   ├── images/
│   └── assets/
│
├── data/
│   └── user_provided/
│
├── requirements.txt
├── README.md
└── .gitignore
```

*This is a simplified representation of the project structure.*

## Data Integrity and Reliability

Access-Checker emphasizes responsible accessibility information management.

- Verified information is separated from user-submitted information.
- Missing information is never treated as confirmed unavailability.
- Supporting evidence is maintained for verified observations.
- Observation dates and verification details support transparency.
- Older evidence is flagged for reassessment.
- Unverified external datasets are treated as information hints rather than verified accessibility claims.

## Limitations

- Information completeness depends on available observations and evidence.
- Some places may have limited accessibility information.
- Facility conditions may change over time.
- Community-submitted information requires moderation.
- The platform does not replace professional accessibility audits or on-site inspections.

## Future Enhancements

- Improved mobile responsiveness.
- Expanded public-place coverage.
- Enhanced accessibility-focused user interface.
- Improved evidence collection and moderation.
- Accessibility information freshness notifications.
- Advanced place search and filtering.
- Better analytics and reporting.
- Additional tools for community participation.

## License

No open-source license has currently been specified for this repository. Reuse and redistribution are subject to the repository owner's permission unless a license is added.

---

<p align="center">
  <strong>Access-Checker</strong>
  <br />
  Building a more inclusive world through transparent accessibility information.
</p>
