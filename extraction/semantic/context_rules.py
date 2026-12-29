import re

from extraction.semantic.concept_matcher import normalize


NEGATION = re.compile(
    r"\b(?:pas de|pas d'|aucun|aucune|sans|"
    r"non|not|no|without|kein|keine|nicht|"
    r"sin|senza|nessun|nessuna)\b"
)

EXCEPTION = re.compile(
    r"\b(?:sauf|except|unless|ausgenommen|"
    r"excepto|salvo|eccetto|derogation)\b"
)


def contextualize(passage):

    text = normalize(passage["text"])

    concepts = set(passage.get("concepts", []))

    value_types = {
        value["type"]
        for value in passage.get("values", [])
    }

    flags = []

    if NEGATION.search(text):
        flags.append("negation_marker")

    if EXCEPTION.search(text):
        flags.append("exception_marker")

    if (
        "maximum_stay" in concepts
        and "duration" not in value_types
    ):
        flags.append("stay_duration_unspecified")

    if (
        "time_restriction" in concepts
        and not value_types.intersection(
            {"time", "date", "duration"}
        )
    ):
        flags.append("restriction_scope_unspecified")

    if (
        "overnight_parking" in concepts
        and "overnight stay tax" in text
    ):
        flags.append("overnight_tax_ambiguity")

    if (
        "picnic_table" in concepts
        and not any(
            term in text
            for term in [
                "table de pique-nique",
                "picnic table",
                "picknicktisch",
                "mesa de picnic",
                "tavolo da picnic"
            ]
        )
    ):
        flags.append("picnic_area_not_table_confirmed")

    if (
        "camping" in concepts
        and re.search(r"\bcamping[- ]cars?\b", text)
    ):
        flags.append("camping_vehicle_ambiguity")

    if (
        "drinking_water" in concepts
        and "non_drinking_water" in concepts
    ):
        flags.append("water_potability_ambiguity")

    return flags
