import json
import re
import time

from pathlib import Path
from collections import defaultdict

from matching.hybrid_matcher import (
    geographic_candidates,
    load_document,
    load_passages,
    haversine
)

from matching.name_matching import (
    normalize_name,
    distinctive_name,
    compare_names,
    mention_strength
)

from matching.evidence_ranker import (
    rank_evidence,
    REGULATION
)

from matching.place_context import get_parent_spots

from search.passage_search import search_passages


ROOT = Path(__file__).resolve().parents[1]

CONFIG = json.loads(
    (ROOT / "config/matching_priorities.json")
    .read_text(encoding="utf-8-sig")
)

SETTINGS = CONFIG["matching"]


SERVICE_ALIASES = {
    "water_point": "water",
    "drinking_water": "water",
    "showers": "shower",
    "toilet": "toilets",
    "power_supply": "electricity",
    "sanitary_dump_station": "dump"
}


SERVICE_CONCEPTS = {
    "dump": {
        "dump",
        "grey_water_dump",
        "black_water_dump"
    },
    "water": {
        "water_point",
        "drinking_water",
        "non_drinking_water"
    },
    "shower": {
        "shower",
        "showers"
    },
    "toilets": {
        "toilets"
    },
    "electricity": {
        "electricity"
    },
    "picnic_table": {
        "picnic_table"
    },
    "trash": {
        "trash"
    }
}


GENERIC_NAMES = {
    "",
    "parking",
    "aire de stationnement",
    "aire de camping cars",
    "camping",
    "poubelle",
    "poubelles",
    "table de pique nique",
    "tables de pique nique",
    "douche",
    "douches",
    "toilette",
    "toilettes",
    "wc",
    "eau",
    "eau potable",
    "eau non potable",
    "point d eau",
    "borne d eau",
    "vidange",
    "borne de vidange",
    "electricite",
    "borne electrique",
    "conteneur",
    "conteneurs",
    "waste",
    "trash",
    "drinking water",
    "water point",
    "picnic table",
    "shower",
    "toilet",
    "dump station"
}


def service_type(place):

    value = str(
        place.get("service_type") or ""
    ).lower()

    return SERVICE_ALIASES.get(value, value)


def priority(place):

    if place.get("kind") == "spot":
        return CONFIG["spot_priority"]

    return CONFIG["service_priorities"].get(
        service_type(place),
        CONFIG["default_service_priority"]
    )


def is_generic(name):

    normalized = normalize_name(name)

    return (
        normalized in GENERIC_NAMES
        or not distinctive_name(name)
    )


def expected_concepts(place):

    return SERVICE_CONCEPTS.get(
        service_type(place),
        set()
    )


def place_entities(document):

    return [
        e for e in document["entities"]
        if e["role"] in {
            "main_place_candidate",
            "other_place_candidate"
        }
    ]


def entity_distance(place, entity):

    coordinates = [
        place.get("latitude"),
        place.get("longitude"),
        entity.get("latitude"),
        entity.get("longitude")
    ]

    if any(v is None for v in coordinates):
        return None

    return haversine(
        *map(float, coordinates)
    )


def document_distance(place, entities):

    distances = [
        entity_distance(place, entity)
        for entity in entities
    ]

    distances = [
        value for value in distances
        if value is not None
    ]

    return min(distances, default=None)


def entity_localities(entities):

    values = set()

    for entity in entities:

        properties = json.loads(
            entity.get("properties_json") or "{}"
        )

        addresses = properties.get("address") or []

        if isinstance(addresses, dict):
            addresses = [addresses]

        if not isinstance(addresses, list):
            continue

        for address in addresses:

            if isinstance(address, dict):

                locality = address.get(
                    "addressLocality"
                )

                if isinstance(locality, str):

                    values.add(
                        normalize_name(locality)
                    )

    return values


def navigation_noise(text):

    normalized = normalize_name(text)

    if normalized in {
        "tarifs",
        "capacite",
        "capacites",
        "telephone",
        "horaires",
        "preise",
        "kapazitat",
        "startseite",
        "a proximite"
    }:
        return True

    if len(re.findall(r"\(\d+\)", text)) >= 8:
        return True

    if normalized.startswith(
        "liste carte filtres villes"
    ):
        return True

    return False


def presentation_key(text):

    value = normalize_name(text)

    for suffix in (
        " lire la suite",
        " read more",
        " weiterlesen",
        " en savoir plus"
    ):

        if value.endswith(suffix):

            value = value[:-len(suffix)].strip()

    words = value.split()

    middle = len(words) // 2

    if (
        len(words) % 2 == 0
        and words[:middle] == words[middle:]
    ):
        value = " ".join(words[:middle])

    return value


def group_evidence(evidence):

    groups = {}

    for item in evidence:

        key = presentation_key(item["text"])

        if not key:
            continue

        if key not in groups:

            groups[key] = {
                **item,
                "variant_ids": [item["id"]]
            }

        else:

            current = groups[key]

            ids = current["variant_ids"] + [item["id"]]

            if item["relevance_score"] > current["relevance_score"]:

                groups[key] = {
                    **item,
                    "variant_ids": ids
                }

            else:

                current["variant_ids"] = ids

    return sorted(
        groups.values(),
        key=lambda item: -item["relevance_score"]
    )


def match_place(place):

    start = time.perf_counter()

    level = priority(place)

    strategy = CONFIG["strategies"].get(
        str(level),
        "opportunistic"
    )

    name = place.get("name") or ""

    locality = place.get("locality") or ""

    service = place.get("kind") == "service"

    generic = is_generic(name)

    diagnostics = defaultdict(int)

    def finish(documents, status):

        return {
            "place": place,
            "priority": level,
            "strategy": strategy,
            "generic_name": generic,
            "status": status,
            "candidate_documents": len(documents),
            "diagnostics": dict(diagnostics),
            "duration_ms": round(
                (time.perf_counter() - start) * 1000,
                2
            ),
            "documents": documents
        }

    if strategy == "disabled":

        return finish([], "priority_disabled")

    parents = []

    if service and place.get("id") is not None:

        parents = get_parent_spots(
            place["id"],
            SETTINGS["parent_spot_max_distance_m"],
            SETTINGS["maximum_parent_spots"]
        )

    diagnostics["parent_spots"] = len(parents)

    radius = (
        SETTINGS["service_radius_m"]
        if service
        else SETTINGS["spot_radius_m"]
    )

    candidates = defaultdict(
        lambda: {
            "geo": [],
            "text_hits": []
        }
    )

    for entity in geographic_candidates(
        place.get("latitude"),
        place.get("longitude"),
        radius
    ):

        candidates[entity["document_id"]]["geo"].append(
            entity
        )

    queries = []

    if strategy == "active":

        if not generic:

            queries.extend([
                name,
                distinctive_name(name)
            ])

            if locality:

                queries.append(
                    f"{distinctive_name(name)} {locality}"
                )

        elif locality:

            queries.append(
                f"{locality} {name}"
            )

        for parent in parents:

            parent_name = parent.get("name") or ""

            if not is_generic(parent_name):

                queries.append(parent_name)

    for query in dict.fromkeys(queries):

        if not query.strip():
            continue

        diagnostics["search_queries"] += 1

        result = search_passages(
            query=query,
            limit=SETTINGS["maximum_search_hits"],
            strict=True
        )

        for hit in result["hits"]:

            candidates[hit["document_id"]][
                "text_hits"
            ].append(hit)

    diagnostics["initial_candidates"] = len(candidates)

    results = []

    expected = expected_concepts(place)

    for document_id, candidate in candidates.items():

        document = load_document(document_id)

        if not document:
            continue

        entities = place_entities(document)

        distance = document_distance(place, entities)

        nearby = (
            distance is not None
            and distance <= radius
        )

        localities = entity_localities(entities)

        locality_match = (
            bool(locality)
            and normalize_name(locality) in localities
        )

        similarity = max(
            (
                compare_names(name, entity.get("name"))
                for entity in entities
            ),
            default=0
        )

        passages = load_passages(document_id)

        passages = [
            p for p in passages
            if not navigation_noise(p["text"])
        ]

        strongest_mention = 0

        if not generic:

            strongest_mention = max(
                (
                    mention_strength(name, p["text"])
                    for p in passages
                ),
                default=0
            )

        parent_match = False

        for parent in parents:

            parent_name = parent.get("name") or ""

            if is_generic(parent_name):
                continue

            for entity in entities:

                parent_distance = entity_distance(
                    parent,
                    entity
                )

                if (
                    compare_names(
                        parent_name,
                        entity.get("name")
                    ) >= 75
                    and parent_distance is not None
                    and parent_distance <= 100
                ):

                    parent_match = True

                    break

        if service:

            if not nearby and not parent_match:

                diagnostics["rejected_no_service_anchor"] += 1

                continue

            if not expected:

                diagnostics["rejected_unknown_service_type"] += 1

                continue

            if not any(
                expected & set(p["concepts"])
                for p in passages
            ):

                diagnostics["rejected_missing_service"] += 1

                continue

            relation = "related_facility_candidate"

        elif nearby:

            relation = (
                "same_place_candidate"
                if similarity >= 75
                else "nearby_place_candidate"
            )

        elif (
            similarity >= 85
            and locality_match
            and distance is None
        ):

            relation = "same_place_candidate"

        elif strongest_mention >= 65:

            relation = "direct_mention"

        else:

            diagnostics["rejected_no_place_anchor"] += 1

            continue

        identity = 0

        reasons = []

        if nearby:

            if distance <= 25:
                identity += 40

            elif distance <= 100:
                identity += 30

            else:
                identity += 15

            reasons.append("geographic_proximity")

        if similarity >= 70 and not generic:

            identity += similarity * 0.4

            reasons.append("entity_name_similarity")

        if locality_match:

            identity += 15

            reasons.append("locality_match")

        if parent_match:

            identity += 20

            reasons.append("parent_spot_match")

        if strongest_mention:

            identity += strongest_mention * 0.15

        identity = round(min(100, identity), 2)

        document_result = {
            "document_id": document_id,
            "title": document["title"],
            "url": document["url"],
            "relation": relation,
            "identity_score": identity,
            "distance_m": (
                round(distance, 2)
                if distance is not None
                else None
            ),
            "reasons": reasons
        }

        evidence = []

        context = []

        for passage in passages:

            concepts = set(passage["concepts"])

            item = rank_evidence(
                place,
                document_result,
                passage
            )

            if service:

                if expected & concepts:

                    item["scope"] = "service_candidate"

                    item["relevance_score"] = max(
                        30,
                        item["relevance_score"]
                    )

                else:

                    if item["relevance_score"] >= 20:

                        item["scope"] = "facility_context"

                        context.append(item)

                    continue

            elif relation == "direct_mention":

                if item["mention_strength"] < 65:
                    continue

            elif relation == "nearby_place_candidate":

                if (
                    item["mention_strength"] < 65
                    and not concepts & REGULATION
                ):
                    continue

                item["scope"] = "nearby_unverified"

            if item["relevance_score"] >= SETTINGS[
                "minimum_evidence_score"
            ]:

                evidence.append(item)

        evidence = group_evidence(evidence)

        context = group_evidence(context)

        if not evidence:

            diagnostics["rejected_no_evidence"] += 1

            continue

        relevance = max(
            p["relevance_score"]
            for p in evidence
        )

        document_result.update({
            "relevance_score": relevance,
            "ranking_score": round(
                identity * 0.4 + relevance * 0.6,
                2
            ),
            "evidence_count": len(evidence),
            "evidence": evidence,
            "facility_context": context
        })

        results.append(document_result)

    results.sort(
        key=lambda item: -item["ranking_score"]
    )

    return finish(
        results,
        "matched" if results else "no_supported_match"
    )
