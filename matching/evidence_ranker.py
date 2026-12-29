from extraction.semantic.concept_matcher import normalize

from matching.name_matching import mention_strength


REGULATION = {
    "municipal_decree",
    "parking_prohibition",
    "overnight_prohibition",
    "camping_prohibition",
    "time_restriction",
    "seasonal_restriction",
    "temporary_closure",
    "permanent_closure",
    "repeal",
    "exception"
}

SERVICE_CONCEPTS = {
    "water_point",
    "drinking_water",
    "non_drinking_water",
    "dump",
    "grey_water_dump",
    "black_water_dump",
    "toilets",
    "showers",
    "electricity",
    "trash"
}

PRICING = {
    "price",
    "free",
    "paid",
    "tourist_tax",
    "payment_method"
}

AVAILABILITY = {
    "opening_hours",
    "open_24h",
    "year_round",
    "seasonal_opening",
    "seasonal_closure",
    "maximum_stay"
}

DESCRIPTION = {
    "capacity",
    "height_limit",
    "barrier",
    "parking",
    "motorhome_stopover",
    "service_area",
    "camping"
}

SERVICE_ALIASES = {
    "dump": {
        "dump", "vidange", "sanitary_dump_station",
        "grey_water_dump", "black_water_dump"
    },
    "water_point": {
        "water", "water_point", "drinking_water",
        "water_refill", "eau"
    },
    "toilets": {
        "toilets", "toilet", "wc"
    },
    "showers": {
        "shower", "showers", "douche"
    },
    "electricity": {
        "electricity", "power_supply", "electric"
    }
}


def expected_concepts(place):

    if place.get("kind") != "service":
        return set()

    values = {
        normalize(str(place.get(field) or ""))
        for field in ("service_type", "sub_type")
    }

    return {
        concept
        for concept, aliases in SERVICE_ALIASES.items()
        if values & aliases
    }


def rank_evidence(place, document, passage):

    text = passage["text"]

    concepts = set(passage.get("concepts", []))

    mention = mention_strength(
        place.get("name"),
        text
    )

    relevance = 0

    reasons = []

    if concepts & REGULATION:
        relevance += 35
        reasons.append("regulation")

    if concepts & SERVICE_CONCEPTS:
        relevance += 20
        reasons.append("service_information")

    if concepts & PRICING:
        relevance += 20
        reasons.append("pricing")

    if concepts & AVAILABILITY:
        relevance += 15
        reasons.append("availability")

    if concepts & DESCRIPTION:
        relevance += 15
        reasons.append("description")

    if passage.get("values"):
        relevance += 10

    expected = expected_concepts(place)

    if expected and concepts & expected:
        relevance += 30
        reasons.append("expected_service")

    if mention:
        relevance += mention * 0.2
        reasons.append("direct_mention")

    normalized = normalize(text)

    if normalized in {
        "tarifs", "capacite", "capacites",
        "telephone", "horaires", "preise",
        "kapazitat", "startseite"
    }:
        relevance = min(relevance, 5)
        reasons.append("label_only")

    if (
        "drinking_water" in concepts
        and any(word in normalized for word in [
            "tarif domestique",
            "reseau d'eau potable",
            "rapport annuel",
            "prix du metre cube"
        ])
    ):
        relevance *= 0.3
        reasons.append("utility_network_context")

    if (
        "height_limit" in concepts
        and any(word in normalized for word in [
            "haie", "cloture", "batiment",
            "construction", "grillage"
        ])
        and not any(word in normalized for word in [
            "vehicule", "camping-car", "portique",
            "barriere de hauteur"
        ])
    ):
        relevance *= 0.3
        reasons.append("building_height_context")

    relation = document["relation"]

    if mention:
        scope = "direct_mention"

    elif relation == "same_place_candidate":
        scope = "inherited_document_context"

    elif relation == "related_facility_candidate":
        scope = "related_facility_context"

    else:
        scope = "unresolved"

    if scope == "unresolved":
        relevance *= 0.2

    return {
        **passage,
        "relevance_score": round(
            min(100, relevance), 2
        ),
        "mention_strength": mention,
        "scope": scope,
        "evidence_reasons": reasons
    }


def select_evidence(place, document):

    evidence = [
        rank_evidence(place, document, passage)
        for passage in document["passages"]
    ]

    evidence = [
        item for item in evidence
        if item["relevance_score"] >= 15
    ]

    evidence.sort(
        key=lambda item: (
            -item["relevance_score"],
            -item["mention_strength"]
        )
    )

    return evidence
