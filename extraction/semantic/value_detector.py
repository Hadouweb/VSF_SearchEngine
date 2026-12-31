import re

from extraction.semantic.concept_matcher import (
    normalize_with_offsets
)


PATTERNS = {

    "price": [
        r"(?<!\w)\d+(?:[.,]\d{1,2})?\s*(?:\u20ac|eur\b|euros?\b)",
        r"\u20ac\s*\d+(?:[.,]\d{1,2})?",
        r"\b\d+(?:[.,]\d+)?\s*(?:cts|centimes|cents)\b"
    ],

    "duration": [
        r"\b\d+(?:[.,]\d+)?\s*(?:heures?|hours?|stunden|horas?|ore|jours?|days?|tage|dias?|giorni|nuits?|nights?|nachte|noches?|notti)\b",
        r"\b\d+\s*h\b"
    ],

    "time": [
        r"\b(?:[01]?\d|2[0-3])[:h][0-5]\d\b",
        r"\b24\s*h?\s*/\s*24\b",
        r"\b24\s*/\s*7\b"
    ],

    "capacity": [
        r"\b\d+\s*(?:places?|emplacements?(?:\(s\))?|pitches|pitch|stellplatze|stellplatz|plazas?|piazzole|posti)\b"
    ],

    "dimension": [
        r"\b\d+(?:[.,]\d+)?\s*(?:metres?|meters?|metri|metros?|cm|m)\b"
    ],

    "weight": [
        r"\b\d+(?:[.,]\d+)?\s*(?:kg|tonnes?|tons?|toneladas?|tonnellate)\b"
    ],

    "date": [
        r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
        r"\b\d{4}-\d{2}-\d{2}\b",
        r"\b\d{1,2}(?:er|st|nd|rd|th)?\s+(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|january|february|march|april|may|june|july|august|september|october|november|december|januar|februar|marz|juni|juli|oktober|dezember)\b"
    ],

    "postal_code_candidate": [
        r"(?<!\w)\d{5}(?!\w)"
    ],

    "coordinates_candidate": [
        r"(?<![\d.])-?\d{1,3}\.\d{4,}\s*[,;]\s*-?\d{1,3}\.\d{4,}(?![\d.])"
    ],

    "telephone_candidate": [
        r"(?<!\d)(?:\+33\s?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\d)"
    ],

    "electric_power": [
        r"\b\d+(?:[.,]\d+)?\s*(?:kwh|kw|watts?|volts?|amperes?)\b",
        r"\b\d+(?:[.,]\d+)?\s+(?:a|v|w)\b"
    ],

    "water_volume": [
        r"\b\d+(?:[.,]\d+)?\s*(?:litres?|liters?|litri|litros?)\b"
    ]
}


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


for category, patterns in EXTRA_PATTERNS.items():
    PATTERNS.setdefault(category, []).extend(patterns)


COMPILED = {
    category: [
        re.compile(pattern, re.IGNORECASE)
        for pattern in patterns
    ]
    for category, patterns in PATTERNS.items()
}


URL_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s<>]+",
    re.IGNORECASE
)


def detect_values(text):

    # Mask URLs without changing character positions.
    masked = URL_PATTERN.sub(
        lambda match: " " * len(match.group()),
        text
    )

    normalized, offsets = normalize_with_offsets(
        masked
    )

    results = []
    seen = set()

    for category, patterns in COMPILED.items():

        for pattern in patterns:

            for match in pattern.finditer(normalized):

                start = offsets[match.start()]
                end = offsets[match.end() - 1] + 1

                value = text[start:end]

                if category == "coordinates_candidate":

                    parts = re.split(r"[,;]", value)

                    try:
                        lat, lon = map(float, parts)

                        if not (
                            -90 <= lat <= 90
                            and -180 <= lon <= 180
                        ):
                            continue

                    except ValueError:
                        continue

                suffix = {"electric_current_candidate": "A", "water_volume_candidate": "L"}.get(category)
                if suffix and not value.rstrip().endswith(suffix):
                    continue

                key = (category, start, end)

                if key in seen:
                    continue

                seen.add(key)

                results.append({
                    "type": category,
                    "value": value,
                    "start": start,
                    "end": end
                })

    return sorted(
        results,
        key=lambda item: (
            item["start"],
            item["end"],
            item["type"]
        )
    )
