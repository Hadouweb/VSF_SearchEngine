import re

from extraction.semantic.concept_matcher import (
    normalize_with_offsets
)

from extraction.semantic.value_detector import (
    detect_values as detect_values_v3
)


MONTHS = (
    "janvier|fevrier|mars|avril|mai|juin|"
    "juillet|aout|septembre|octobre|novembre|decembre|"
    "january|february|march|april|may|june|july|"
    "august|september|october|november|december|"
    "januar|februar|marz|mai|juni|juli|august|"
    "september|oktober|november|dezember|"
    "enero|febrero|marzo|abril|mayo|junio|julio|"
    "agosto|septiembre|octubre|noviembre|diciembre|"
    "gennaio|febbraio|marzo|aprile|maggio|giugno|"
    "luglio|agosto|settembre|ottobre|novembre|dicembre"
)

EXTRA_PATTERNS = {

    "capacity_candidate": [
        r"\bparking area for\s+\d+\b",
        r"\bcapacity\s*[:=]?\s*\d+\b",
        r"\bcapacite\s*[:=]?\s*\d+\b",
        r"\bkapazitat\s*[:=]?\s*\d+\b"
    ],

    "date": [
        rf"\b(?:{MONTHS})\s+(?:[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\b",
        rf"\b(?:[1-9]|[12]\d|3[01])(?:er|st|nd|rd|th|\.)?\s+(?:de\s+)?(?:{MONTHS})\b"
    ],

    "calendar_reference": [
        r"\btoussaint\b",
        r"\ball saints(?:' day)?\b",
        r"\ballerheiligen\b",
        r"\btodos los santos\b",
        r"\bognissanti\b",
        r"\bpaques\b",
        r"\beaster\b"
    ],

    "weight": [
        r"\b\d+(?:[.,]\d+)?\s*t\b"
    ],

    "water_volume_candidate": [
        r"\b\d+(?:[.,]\d+)?\s*l\b"
    ],

    "electric_current_candidate": [
        r"\b\d+(?:[.,]\d+)?\s*a\b"
    ],

    "duration": [
        r"\b\d+\s*(?:minutes?|minuten|minutos|minuti|min)\b",
        r"\b\d+\s*(?:semaines?|weeks?|wochen|semanas?|settimane)\b"
    ]
}


COMPILED = {
    kind: [re.compile(p) for p in patterns]
    for kind, patterns in EXTRA_PATTERNS.items()
}


URL_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s<>]+",
    re.IGNORECASE
)


def detect_values(text):

    results = detect_values_v3(text)

    masked = URL_PATTERN.sub(
        lambda m: " " * len(m.group()),
        text
    )

    normalized, offsets = normalize_with_offsets(masked)

    for kind, patterns in COMPILED.items():

        for pattern in patterns:

            for match in pattern.finditer(normalized):

                start = offsets[match.start()]
                end = offsets[match.end() - 1] + 1

                value = text[start:end]

                if kind == "electric_current_candidate":
                    if not value.rstrip().endswith("A"):
                        continue

                if kind == "water_volume_candidate":
                    if not value.rstrip().endswith("L"):
                        continue

                results.append({
                    "type": kind,
                    "value": value,
                    "start": start,
                    "end": end
                })

    unique = {}

    for value in results:

        key = (
            value["type"],
            value["start"],
            value["end"]
        )

        unique[key] = value

    return sorted(
        unique.values(),
        key=lambda v: (
            v["start"],
            v["end"],
            v["type"]
        )
    )
