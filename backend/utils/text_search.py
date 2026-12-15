"""Query normalization, spaced-initial collapsing, Indian city aliases, and acronym matching."""

from __future__ import annotations

import re
from typing import List

STOPWORDS = {
    "in", "at", "of", "the", "and", "for", "near", "around", "india", "rural", "urban", "area",
}

CITY_SYNONYMS = {
    "bangalore": "bengaluru",
    "bengaluru": "bangalore",
    "madras": "chennai",
    "chennai": "madras",
    "bombay": "mumbai",
    "mumbai": "bombay",
    "calcutta": "kolkata",
    "kolkata": "calcutta",
    "mysore": "mysuru",
    "mysuru": "mysore",
    "mangalore": "mangaluru",
    "mangaluru": "mangalore",
    "gurgaon": "gurugram",
    "gurugram": "gurgaon",
    "trivandrum": "thiruvananthapuram",
    "thiruvananthapuram": "trivandrum",
    "cochin": "kochi",
    "kochi": "cochin",
    "allahabad": "prayagraj",
    "prayagraj": "allahabad",
    "poona": "pune",
    "pune": "poona",
    "baroda": "vadodara",
    "vadodara": "baroda",
    "benares": "varanasi",
    "varanasi": "benares",
    "pondicherry": "puducherry",
    "puducherry": "pondicherry",
}

ABBREVIATIONS = (
    (r"\bst\.?\b", "saint"),
    (r"\bgovt\.?\b", "government"),
    (r"\brly\.?\b", "railway"),
    (r"\bhosp\.?\b", "hospital"),
    (r"\buniv\.?\b", "university"),
    (r"\bphc\b", "primary health centre"),
)


def collapse_spaced_initials(text: str) -> str:
    """Collapse spaced single letters such as 'S J C Institute' -> 'SJC Institute'."""
    normalized = " ".join((text or "").strip().split())
    return re.sub(
        r"\b(?:[A-Za-z]\s+){1,6}[A-Za-z]\b",
        lambda m: re.sub(r"\s+", "", m.group(0)),
        normalized,
    )


def expand_query_variants(query: str) -> List[str]:
    """Generate clean normalized variants of a place query for local & OSM lookup."""
    base = " ".join((query or "").strip().split())
    if not base:
        return []

    variants: List[str] = [base]
    collapsed = collapse_spaced_initials(base)
    if collapsed.lower() != base.lower():
        variants.append(collapsed)

    # Expand common abbreviations
    expanded = collapsed
    for pat, repl in ABBREVIATIONS:
        expanded = re.sub(pat, repl, expanded, flags=re.IGNORECASE)
    if expanded.lower() not in {v.lower() for v in variants}:
        variants.append(expanded)

    # Swap Indian city spelling variants
    words = collapsed.split()
    swapped_words = [CITY_SYNONYMS.get(w.lower(), w) for w in words]
    swapped = " ".join(swapped_words)
    if swapped.lower() not in {v.lower() for v in variants}:
        variants.append(swapped)

    return variants


def extract_significant_tokens(query: str) -> List[str]:
    """Return meaningful search tokens ignoring stopwords and single punctuation."""
    collapsed = collapse_spaced_initials(query)
    tokens = re.findall(r"[A-Za-z0-9\u0900-\u0DFF]+", collapsed)
    return [t for t in tokens if len(t) >= 2 and t.lower() not in STOPWORDS]


def matches_acronym_or_tokens(query: str, candidate_name: str, website: str | None = None) -> bool:
    """Check if collapsed initials + words match a long institutional name or official domain."""
    q_tokens = extract_significant_tokens(query)
    if not q_tokens:
        return False
    name_words = re.findall(r"[A-Za-z0-9]+", (candidate_name or "").lower())
    name_initials = "".join(w[0] for w in name_words if w)
    website_low = (website or "").lower()
    name_low = (candidate_name or "").lower()

    for tok in q_tokens:
        tl = tok.lower()
        if tl in name_low or tl in website_low:
            continue
        # Check if token is an initialism prefix/subsequence of name initials (e.g. 'sjc' in 'sjcsit')
        if len(tl) >= 2 and tl in name_initials:
            continue
        return False
    return True
