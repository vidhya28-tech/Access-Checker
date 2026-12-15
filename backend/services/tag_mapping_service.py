"""Strict OpenStreetMap tag-to-facility hint mapping (never auto-verifies facilities)."""

from __future__ import annotations

import json
from typing import Any, Dict, List


# Each OSM tag maps ONLY to the exact facility it genuinely describes.
# Never infer ramps, toilets, elevators, or parking from general `wheelchair=*`.
OSM_TAG_FACILITY_RULES = [
    {
        "osm_keys": ("wheelchair",),
        "description_keys": ("wheelchair:description",),
        "facility_slug": "wheelchair-entrance",
        "facility_name": "Wheelchair-accessible entrance",
        "note": "OSM `wheelchair` tag relates only to general wheelchair entrance/access and does not imply ramps, toilets, lifts, or parking.",
    },
    {
        "osm_keys": ("ramp", "ramp:wheelchair"),
        "description_keys": ("ramp:description",),
        "facility_slug": "ramps",
        "facility_name": "Ramps",
        "note": "OSM `ramp` / `ramp:wheelchair` tag specifically references ramps.",
    },
    {
        "osm_keys": ("elevator",),
        "description_keys": (),
        "facility_slug": "elevators-lifts",
        "facility_name": "Elevators and lifts",
        "note": "OSM `elevator` tag specifically references lifts/elevators.",
    },
    {
        "osm_keys": ("toilets:wheelchair",),
        "description_keys": ("toilets:wheelchair:description",),
        "facility_slug": "accessible-toilets",
        "facility_name": "Accessible toilets",
        "note": "OSM `toilets:wheelchair` tag specifically references accessible toilets.",
    },
    {
        "osm_keys": ("parking:disabled", "capacity:disabled"),
        "description_keys": (),
        "facility_slug": "accessible-parking",
        "facility_name": "Accessible parking",
        "note": "OSM disabled parking tags specifically reference accessible parking bays.",
    },
    {
        "osm_keys": ("tactile_paving",),
        "description_keys": (),
        "facility_slug": "tactile-indicators",
        "facility_name": "Tactile indicators",
        "note": "OSM `tactile_paving` tag specifically references tactile ground indicators.",
    },
    {
        "osm_keys": ("braille", "information:braille"),
        "description_keys": (),
        "facility_slug": "braille-signage",
        "facility_name": "Braille signage",
        "note": "OSM Braille tags specifically reference Braille signage.",
    },
    {
        "osm_keys": ("audio_loop", "speech_output"),
        "description_keys": (),
        "facility_slug": "audio-assistance",
        "facility_name": "Audio assistance",
        "note": "OSM audio assistance tags specifically reference voice/audio support.",
    },
    {
        "osm_keys": ("visual_alert", "flashing_lights"),
        "description_keys": (),
        "facility_slug": "visual-alerts",
        "facility_name": "Visual alerts",
        "note": "OSM visual alert tags specifically reference visual alarms/cues.",
    },
    {
        "osm_keys": ("hearing_loop",),
        "description_keys": (),
        "facility_slug": "hearing-assistance",
        "facility_name": "Hearing assistance",
        "note": "OSM `hearing_loop` tag specifically references hearing assistance.",
    },
]


def _interpret_osm_value(val: str) -> str:
    low = val.strip().lower()
    if low in {"yes", "designated"}:
        return "OSM tag reports present (UNVERIFIED — requires moderator evidence)"
    if low == "no":
        return "OSM tag reports absent (UNVERIFIED — requires moderator evidence)"
    if low in {"limited", "partial"}:
        return "OSM tag reports limited/partial access (UNVERIFIED — ambiguous, requires moderator evidence)"
    if low.isdigit() and int(low) > 0:
        return f"OSM tag reports count={low} (UNVERIFIED — requires moderator evidence)"
    return f"OSM tag value '{val}' (UNVERIFIED — requires moderator evidence)"


def map_osm_tags_to_facility_hints(raw_tags: Any) -> Dict[str, Dict[str, Any]]:
    """Extract per-facility unverified OSM tag reports from raw_tags_json.

    CRITICAL POLICY:
    - Never promotes any OSM tag to AVAILABLE or UNAVAILABLE.
    - Effective facility status remains NOT VERIFIED until approved evidence exists.
    - Maps each tag strictly to its specific facility without cross-facility assumptions.
    """
    if isinstance(raw_tags, str):
        try:
            tags = json.loads(raw_tags)
        except json.JSONDecodeError:
            tags = {}
    elif isinstance(raw_tags, dict):
        tags = raw_tags
    else:
        tags = {}

    if not tags:
        return {}

    hints: Dict[str, Dict[str, Any]] = {}
    for rule in OSM_TAG_FACILITY_RULES:
        matched_tags = {}
        for key in rule["osm_keys"]:
            if key in tags and str(tags[key]).strip() != "":
                matched_tags[key] = str(tags[key]).strip()
        if not matched_tags:
            continue

        desc_parts = [
            f"{dk}={tags[dk]}"
            for dk in rule["description_keys"]
            if dk in tags and str(tags[dk]).strip() != ""
        ]
        primary_val = next(iter(matched_tags.values()))
        hints[rule["facility_slug"]] = {
            "facility_slug": rule["facility_slug"],
            "facility_name": rule["facility_name"],
            "provenance": "osm_reported",
            "effective_status": "NOT VERIFIED",
            "raw_tags": matched_tags,
            "description_note": "; ".join(desc_parts) if desc_parts else None,
            "interpretation": _interpret_osm_value(primary_val),
            "limitation": rule["note"],
        }
    return hints
