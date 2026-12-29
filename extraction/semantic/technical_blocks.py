import re

from extraction.semantic.concept_matcher import normalize


COUNTRY_CODE = re.compile(r"\(\+\d{1,4}\)")

FORM_MARKERS = [
    "champs obligatoires",
    "votre civilite",
    "envoyer mon message",
    "required fields",
    "send my message",
    "pflichtfelder",
    "ihre anrede",
    "meine nachricht abschicken",
    "campos obligatorios",
    "campi obbligatori"
]

PRIVACY_MARKERS = [
    "reglement general sur la protection",
    "donnees personnelles recueillies",
    "general data protection regulation",
    "personal data collected",
    "datenschutz-grundverordnung",
    "personenbezogenen daten",
    "reglamento general de proteccion",
    "regolamento generale sulla protezione"
]

PHONE = re.compile(
    r"(?<!\d)(?:\+33\s?|0)[1-9]"
    r"(?:[\s.-]?\d{2}){4}(?!\d)"
)


def analyze_technical_block(text):

    normalized = normalize(text)

    country_codes = len(
        COUNTRY_CODE.findall(text)
    )

    form_hits = [
        marker for marker in FORM_MARKERS
        if marker in normalized
    ]

    privacy_hits = [
        marker for marker in PRIVACY_MARKERS
        if marker in normalized
    ]

    reasons = []

    if country_codes >= 10:
        reasons.append("country_selector")

    if form_hits:
        reasons.append("contact_form")

    if privacy_hits:
        reasons.append("privacy_notice")

    technical = bool(reasons)

    candidates = []

    if technical:

        for match in PHONE.finditer(text):

            candidates.append({
                "type": "telephone_candidate",
                "text": match.group(),
                "start": match.start(),
                "end": match.end()
            })

    return {
        "technical": technical,
        "reasons": reasons,
        "country_code_count": country_codes,
        "form_markers": form_hits,
        "privacy_markers": privacy_hits,
        "candidate_values": candidates
    }
