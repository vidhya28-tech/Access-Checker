"""Yes to Access (YTA) 5-Stage Accessibility Journey normalization & canonical 14-facility mapping."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

JOURNEY_CATEGORIES = ("Parking", "Approach", "Entrance", "Internal Routes", "Toilet")

JOURNEY_CATEGORY_ALIASES = {
    "parking": "Parking",
    "approach": "Approach",
    "entrance": "Entrance",
    "enance": "Entrance",
    "entance": "Entrance",
    "inside": "Internal Routes",
    "internal": "Internal Routes",
    "internal route": "Internal Routes",
    "internal routes": "Internal Routes",
    "internal routing": "Internal Routes",
    "toilet": "Toilet",
    "toilets": "Toilet",
    "washroom": "Toilet",
    "restroom": "Toilet",
}

JOURNEY_DESCRIPTIONS = {
    "Parking": "Accessible parking bays, alighting zones, and route from parking",
    "Approach": "External pathway surface, kerbs, and tactile path to the premises",
    "Entrance": "Step-free access, ramps, handrails, and doorway clearance at entry",
    "Internal Routes": "Corridors, elevators/lifts, signage, seating, audio/visual aids",
    "Toilet": "Accessible washrooms, turning radius, grab bars, and sink clearance",
}

# Map YTA portal location_type labels strictly to existing Access-Checker (category_slug, subcategory_slug)
YTA_LOCATION_TYPE_TO_CATEGORY: Dict[str, Tuple[str, Optional[str]]] = {
    "healthcare": ("healthcare", "hospitals"),
    "educational and research institutes": ("education", "colleges"),
    "school": ("education", "schools"),
    "transportation services": ("transport", "bus-terminals"),
    "judicial and legal buildings": ("government", "courts"),
    "office building": ("government", "government-offices"),
    "recreational building": ("parks-recreation", "recreation-centres"),
    "retail and commercial": ("shopping", "shopping-complexes"),
    "public space": ("public-services", "community-centres"),
    "religious building": ("religious-places", "other-religious-places"),
    "hotel and hospitality": ("hospitality", "hotels"),
    "cafeteria and restaurant": ("hospitality", "restaurants"),
    "residential": ("other-public-places", None),
    "others": ("other-public-places", None),
}

# Strict question-to-canonical-facility mapping (returns None unless unambiguous)
_QUESTION_FACILITY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("accessible-parking", ("parking", "disabled parking", "wheelchair parking", "alighting")),
    ("ramps", ("ramp", "sloped access", "handrail on ramp", "gradient")),
    ("elevators-lifts", ("elevator", "lift", "lifts")),
    ("accessible-toilets", ("toilet", "washroom", "restroom", "grab bar", "sink height", "commode", "lavatory")),
    ("tactile-indicators", ("tactile", "tactile paving", "warning tile", "guiding block")),
    ("braille-signage", ("braille",)),
    ("audio-assistance", ("audio announcement", "audio assistance", "voice guidance", "talking lift")),
    ("visual-alerts", ("visual alert", "flashing alarm", "visual alarm", "visual display")),
    ("hearing-assistance", ("hearing loop", "induction loop", "hearing assistance", "sign language")),
    ("accessible-signage", ("signage", "sign board", "wayfinding", "directional sign")),
    ("accessible-seating", ("seating", "waiting chair", "wheelchair space", "bench")),
    ("staff-assistance", ("staff assistance", "trained staff", "attendant", "helpdesk")),
    ("wheelchair-entrance", ("entrance", "door width", "doorway", "threshold", "step-free", "step free", "main entry", "gate")),
    ("accessible-pathways", ("pathway", "path", "approach", "corridor", "passage", "aisle", "walkway", "flooring", "kerb", "curb")),
]


def normalize_journey_category(raw_cat: str | None) -> Optional[str]:
    if not raw_cat:
        return None
    cleaned = re.sub(r"[^a-z0-9]+", " ", str(raw_cat).lower()).strip()
    return JOURNEY_CATEGORY_ALIASES.get(cleaned)


def map_yta_question_to_facility(journey_category: str, question_text: str, subcategory: Optional[str] = None) -> Optional[str]:
    """Map an individual YTA survey question cleanly to one of the 14 canonical Access-Checker facilities."""
    combined = f"{journey_category} {subcategory or ''} {question_text}".lower()
    for slug, keywords in _QUESTION_FACILITY_RULES:
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", combined):
                return slug
    # Fallback strictly limited to the 3 direct 1-to-1 section anchors when category unambiguously identifies facility
    if journey_category == "Parking" and ("park" in combined or "vehicle" in combined or "bay" in combined):
        return "accessible-parking"
    if journey_category == "Toilet" and ("toilet" in combined or "wc" in combined or "restroom" in combined):
        return "accessible-toilets"
    return None


def compute_journey_obs_hash(
    place_id: int,
    data_source_id: int,
    journey_category: str,
    question_text: str,
    answer_value: Optional[str],
    survey_date: Optional[str],
) -> str:
    base = "|".join([
        str(place_id),
        str(data_source_id),
        journey_category.strip(),
        " ".join(question_text.strip().lower().split()),
        " ".join((answer_value or "").strip().lower().split()),
        (survey_date or "").strip(),
    ])
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def build_place_accessibility_journey(
    observations: List[Dict[str, Any]],
    place_survey_status: str = "none",
) -> Tuple[List[Dict[str, Any]], str]:
    """Build all 5 Accessibility Journey sections cleanly without inferring missing answers."""
    grouped: Dict[str, List[Dict[str, Any]]] = {cat: [] for cat in JOURNEY_CATEGORIES}
    for obs in observations:
        cat = normalize_journey_category(obs.get("journey_category")) or obs.get("journey_category")
        if cat not in grouped:
            continue
        ans_raw = obs.get("answer_value")
        ans_clean = str(ans_raw).strip() if ans_raw is not None and str(ans_raw).strip() else "Information unavailable"
        grouped[cat].append(
            {
                "id": obs.get("id"),
                "subcategory": obs.get("subcategory"),
                "question_text": obs.get("question_text"),
                "answer_value": ans_clean,
                "has_recorded_answer": ans_clean != "Information unavailable",
                "mapped_facility_id": obs.get("mapped_facility_id"),
                "mapped_facility_slug": obs.get("mapped_facility_slug"),
                "mapped_facility_name": obs.get("mapped_facility_name"),
                "survey_date": str(obs["survey_date"]) if obs.get("survey_date") else None,
                "source_name": obs.get("source_name") or "Survey Record",
                "external_record_id": obs.get("external_record_id"),
                "is_verified": bool(obs.get("is_verified")),
            }
        )

    sections: List[Dict[str, Any]] = []
    any_recorded = False
    completed_sections = 0
    for idx, cat in enumerate(JOURNEY_CATEGORIES, start=1):
        items = grouped[cat]
        recorded_cnt = sum(1 for item in items if item["has_recorded_answer"])
        if items and recorded_cnt > 0:
            any_recorded = True
            # If the record itself is marked completed and every question in section has an answer -> Completed
            if place_survey_status == "completed" and recorded_cnt == len(items):
                sec_status = "Completed"
                completed_sections += 1
            else:
                sec_status = "Partial"
        else:
            sec_status = "Information unavailable"

        sections.append(
            {
                "step": idx,
                "journey_category": cat,
                "description": JOURNEY_DESCRIPTIONS[cat],
                "status": sec_status,
                "question_count": len(items),
                "answered_count": recorded_cnt,
                "questions": items,
            }
        )

    if not any_recorded:
        overall_label = "Information unavailable"
    elif place_survey_status == "completed" and completed_sections == len(JOURNEY_CATEGORIES):
        overall_label = "Completed"
    else:
        overall_label = "Partial"

    return sections, overall_label
