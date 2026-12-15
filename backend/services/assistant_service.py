"""Lightweight FAQ and database-backed rule-based Help Assistant (no paid AI APIs)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from backend.db import DatabaseUnavailableError
from backend.models.place_model import search_places
from backend.utils.constants import FACILITIES_CATALOG, INDIA_STATES_AND_UTS


FAQ_RULES = [
    (
        ("status", "available", "unavailable", "not verified", "mean", "badge"),
        (
            "Access-Checker uses three strict facility statuses:\n"
            "- AVAILABLE: Reliable evidence confirms the facility is present and usable.\n"
            "- UNAVAILABLE: Reliable evidence confirms the facility is absent or unusable.\n"
            "- NOT VERIFIED: Insufficient evidence exists to confirm availability or unavailability. "
            "Missing data always stays NOT VERIFIED and is never assumed AVAILABLE or UNAVAILABLE."
        ),
    ),
    (
        ("submit", "report", "contribute", "add place", "upload", "photo", "evidence"),
        (
            "To contribute accessibility details:\n"
            "1. Create a Community Contributor account (or Institution account) and sign in.\n"
            "2. Use 'Submit a Place' to suggest a missing Indian public place with valid coordinates.\n"
            "3. Use 'Submit Accessibility Report' to report observations, upload photo evidence, or flag incorrect details.\n"
            "4. All pending reports are reviewed by administrators before updating verified records."
        ),
    ),
    (
        ("institution", "hospital", "school", "college", "verify", "verification"),
        (
            "Institutions can register an Institution account, complete their organization profile, "
            "submit place and facility records with supporting evidence, and request verification from "
            "their Institution Dashboard. Administrators review evidence before granting verified status."
        ),
    ),
    (
        ("map", "marker", "nearby", "location", "gps", "leaflet"),
        (
            "On Explore Places, switch between List and Map views powered by OpenStreetMap and Leaflet. "
            "A map marker indicates an identified public place—it does not automatically mean its accessibility "
            "facilities are verified. Use 'Find Nearby' (browser location permission) or filter by state, district, "
            "city, category, and facility status."
        ),
    ),
    (
        ("facilities", "facility", "ramp", "toilet", "braille", "tactile", "elevator", "lift", "wheelchair"),
        (
            "Access-Checker tracks 14 facilities independently for each place: "
            + ", ".join(name for _, name, _ in FACILITIES_CATALOG)
            + "."
        ),
    ),
]


def _extract_place_query(question: str) -> Dict[str, Any]:
    """Extract optional state, facility slug, or search term from user's question."""
    q_lower = question.lower()
    matched_state = None
    for st in INDIA_STATES_AND_UTS:
        if st.lower() in q_lower:
            matched_state = st
            break

    matched_facility = None
    for slug, name, _ in FACILITIES_CATALOG:
        if slug.replace("-", " ") in q_lower or name.lower() in q_lower:
            matched_facility = slug
            break

    # Check patterns like "places in <city>", "hospitals in <city>", "search <term>", "find <term>"
    search_term = None
    m = re.search(r"\b(?:in|at|near)\s+([a-zA-Z\s]{2,40})", question, re.IGNORECASE)
    if m:
        candidate = m.group(1).strip(" ?.,!")
        if not matched_state or candidate.lower() != matched_state.lower():
            search_term = candidate

    if not search_term:
        m2 = re.search(r"\b(?:find|search|check|show)\s+([a-zA-Z0-9\s\-]{3,50})", question, re.IGNORECASE)
        if m2:
            cand = m2.group(1).strip(" ?.,!")
            if cand.lower() not in {"places", "facilities", "statuses", "status", "how to use"}:
                search_term = cand

    return {
        "state": matched_state,
        "facility": matched_facility,
        "q": search_term,
    }


def answer_help_question(question: str) -> Dict[str, Any]:
    """Answer platform questions using deterministic FAQ rules and live DB queries."""
    cleaned = (question or "").strip()
    if not cleaned:
        return {
            "answer": "Ask me about Access-Checker statuses, how to submit reports, tracked facilities, or search for real places in our database.",
            "matched_places": [],
            "source": "faq",
        }

    q_lower = cleaned.lower()
    faq_answers: List[str] = []
    for keywords, response_text in FAQ_RULES:
        if any(kw in q_lower for kw in keywords):
            faq_answers.append(response_text)

    # Query real database only when the user appears to ask about places/locations
    place_intent_re = re.compile(
        r"\b(?:find|search|places|place|hospital|hospitals|station|stations|school|schools|temple|temples|mall|malls|park|parks|in|near|at)\b",
        re.IGNORECASE,
    )
    matched_places: List[Dict[str, Any]] = []
    db_note = ""

    if place_intent_re.search(cleaned) or any(st.lower() in q_lower for st in INDIA_STATES_AND_UTS):
        extracted = _extract_place_query(cleaned)
        if extracted["state"] or extracted["q"] or extracted["facility"]:
            try:
                res = search_places(
                    {
                        "state": extracted["state"] or "",
                        "q": extracted["q"] or "",
                        "facility": extracted["facility"] or "",
                    },
                    page=1,
                    page_size=5,
                )
                matched_places = res.get("items", [])
                if matched_places:
                    lines = [f"Found {res['total']} matching place(s) in the database (showing up to 5):"]
                    for p in matched_places:
                        loc = ", ".join(x for x in [p.get("city"), p.get("district"), p.get("state")] if x)
                        lines.append(
                            f"- {p['name']} ({p['category_name']}, {loc}) — "
                            f"Available: {p['available_count']}, Unavailable: {p['unavailable_count']}, "
                            f"Not Verified: {p['not_verified_count']}"
                        )
                    db_note = "\n".join(lines)
                else:
                    db_note = (
                        "No matching places were found in the current database for that query. "
                        "You can explore all loaded places on the Explore Places page or submit a new place."
                    )
            except DatabaseUnavailableError:
                db_note = "Database search is currently unavailable because MySQL is not configured or reachable."

    if faq_answers or db_note:
        parts = faq_answers[:2]
        if db_note:
            parts.append(db_note)
        return {
            "answer": "\n\n".join(parts),
            "matched_places": matched_places,
            "source": "database+faq" if db_note else "faq",
        }

    return {
        "answer": (
            "I am the Access-Checker Help Assistant. I can explain accessibility statuses "
            "(AVAILABLE, UNAVAILABLE, NOT VERIFIED), the 14 tracked facilities, how to submit reports "
            "or register an institution, and search real places in our database (for example: "
            "'Find places in Karnataka' or 'What does NOT VERIFIED mean?')."
        ),
        "matched_places": [],
        "source": "faq",
    }
