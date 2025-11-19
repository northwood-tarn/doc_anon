from __future__ import annotations

from typing import Dict, Set


# Simple keyword-based industry classifier.
# This module is intentionally kept focused: it does NOT handle DOCX I/O,
# anonymisation, or footnotes. Those concerns live in docx_processor.py.
# Here we only inspect already-anonymised plain text and guess an industry.


INDUSTRY_KEYWORDS: dict[str, set[str]] = {
    "Rail": {
        "rail",
        "rolling stock",
        "track",
        "signalling",
        "railway",
        "train",
        "metro",
        "light rail",
    },
    "Transport": {
        "transport",
        "logistics",
        "freight",
        "fleet",
        "passenger",
        "bus",
        "airport",
        "aviation",
        "port",
        "shipping",
    },
    "Energy": {
        "energy",
        "renewable",
        "solar",
        "wind farm",
        "battery",
        "grid",
        "transmission",
        "distribution",
        "substation",
        "electricity",
        "gas",
        "pipeline",
    },
    "Health": {
        "hospital",
        "clinic",
        "health",
        "patients",
        "aged care",
        "healthcare",
    },
    "Education": {
        "school",
        "university",
        "campus",
        "students",
        "teachers",
        "education",
        "training",
        "tafe",
    },
    "Government": {
        "council",
        "department",
        "ministry",
        "public sector",
        "government",
        "policy",
        "regulator",
    },
    "Defence": {
        "defence",
        "navy",
        "air force",
        "army",
        "military",
        "capability",
        "sovereign",
    },
    "Retail": {
        "retail",
        "store",
        "supermarket",
        "shopping centre",
        "mall",
        "customers",
    },
    "Tourism": {
        "tourism",
        "visitor",
        "destination",
        "hotel",
        "resort",
        "attraction",
    },
    "Property": {
        "property",
        "development",
        "precinct",
        "mixed-use",
        "residential",
        "commercial",
        "office",
    },
    "Mining": {
        "mine",
        "mining",
        "resources",
        "ore",
        "pit",
        "processing plant",
    },
    "Agriculture": {
        "farm",
        "farming",
        "agriculture",
        "agribusiness",
        "irrigation",
        "crops",
        "livestock",
    },
}


def classify_industry(text: str) -> str:
    """Classify the document's primary industry based on simple keyword scoring.

    Returns one of the keys in INDUSTRY_KEYWORDS, or "Generic" if nothing
    matches. Matching is case-insensitive and based on substring presence.
    """
    if not text:
        return "Generic"

    lower = text.lower()
    scores: dict[str, int] = {name: 0 for name in INDUSTRY_KEYWORDS.keys()}

    for name, keywords in INDUSTRY_KEYWORDS.items():
        for kw in keywords:
            if kw in lower:
                scores[name] += 1

    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "Generic"

    return best