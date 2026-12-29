import json
import math
import time
import re

from collections import defaultdict

from rapidfuzz import fuzz

from storage.passage_repository import get_connection
from search.passage_search import search_passages
from extraction.semantic.concept_matcher import normalize


GENERIC_WORDS = {
    "parking", "aire", "stationnement", "service",
    "services", "municipale", "municipal",
    "camping", "car", "cars", "public",
    "publique", "point", "borne", "eau",
    "toilettes", "wc", "vidange", "de",
    "du", "des", "la", "le", "les"
}


def normalized_name(value):

    return re.sub(
        r"[^\w]+",
        " ",
        normalize(str(value or ""))
    ).strip()


def significant_words(value):

    return {
        word for word in normalized_name(value).split()
        if word not in GENERIC_WORDS
        and len(word) >= 3
    }


def name_similarity(first, second):

    first = normalized_name(first)
    second = normalized_name(second)

    if not first or not second:
        return 0

    if not significant_words(first):
        return 0

    return round(
        fuzz.token_set_ratio(first, second),
        2
    )


def haversine(lat1, lon1, lat2, lon2):

    a = (
        math.sin(math.radians(lat2 - lat1) / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )

    return 12742000 * math.asin(
        math.sqrt(min(1, max(0, a)))
    )


def geographic_candidates(latitude, longitude, radius=300):

    if latitude is None or longitude is None:
        return []

    latitude = float(latitude)
    longitude = float(longitude)

    delta_lat = radius / 110000

    delta_lon = radius / (
        110000 * max(
            0.01,
            math.cos(math.radians(latitude))
        )
    )

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT e.*, d.title, d.url
            FROM entity_geo g
            JOIN entities e ON e.id = g.entity_id
            JOIN documents d ON d.id = e.document_id
            WHERE g.min_lat <= ?
              AND g.max_lat >= ?
              AND g.min_lon <= ?
              AND g.max_lon >= ?
              AND e.role IN (
                  'main_place_candidate',
                  'other_place_candidate'
              )
            """,
            (
                latitude + delta_lat,
                latitude - delta_lat,
                longitude + delta_lon,
                longitude - delta_lon
            )
        ).fetchall()

    results = []

    for row in rows:

        item = dict(row)

        distance = haversine(
            latitude,
            longitude,
            item["latitude"],
            item["longitude"]
        )

        if distance <= radius:

            item["distance_m"] = round(distance, 2)

            results.append(item)

    return sorted(
        results,
        key=lambda item: item["distance_m"]
    )


def load_document(document_id):

    with get_connection() as connection:

        row = connection.execute(
            "SELECT * FROM documents WHERE id = ?",
            (document_id,)
        ).fetchone()

        if row is None:
            return None

        document = dict(row)

        document["entities"] = [
            dict(entity)
            for entity in connection.execute(
                """
                SELECT *
                FROM entities
                WHERE document_id = ?
                """,
                (document_id,)
            )
        ]

    return document


def load_passages(document_id):

    with get_connection() as connection:

        rows = connection.execute(
            """
            SELECT *
            FROM passages
            WHERE document_id = ?
            ORDER BY score DESC
            """,
            (document_id,)
        ).fetchall()

        concepts = defaultdict(list)

        for row in connection.execute(
            """
            SELECT pc.passage_id, pc.concept
            FROM passage_concepts pc
            JOIN passages p ON p.id = pc.passage_id
            WHERE p.document_id = ?
            """,
            (document_id,)
        ):

            concepts[row["passage_id"]].append(
                row["concept"]
            )

    results = []

    for row in rows:

        passage = dict(row)

        passage["concepts"] = concepts[row["id"]]

        for field in [
            "sections", "values", "flags", "sources"
        ]:

            passage[field] = json.loads(
                passage.pop(field + "_json") or "[]"
            )

        results.append(passage)

    return results


def match_place(place):

    start = time.perf_counter()

    name = place.get("name") or ""
    locality = place.get("locality") or ""

    latitude = place.get("latitude")
    longitude = place.get("longitude")

    candidates = defaultdict(
        lambda: {
            "geo": [],
            "text_hits": []
        }
    )

    for entity in geographic_candidates(
        latitude, longitude
    ):

        candidates[entity["document_id"]]["geo"].append(
            entity
        )

    queries = []

    if significant_words(name):
        queries.append(name)

    if locality and name:
        queries.append(f"{name} {locality}")

    if locality:
        queries.append(locality)

    for query in dict.fromkeys(queries):

        result = search_passages(
            query=query,
            limit=100,
            strict=True
        )

        for hit in result["hits"]:

            candidates[hit["document_id"]][
                "text_hits"
            ].append(hit)

    results = []

    for document_id, candidate in candidates.items():

        document = load_document(document_id)

        if not document:
            continue

        score = 0
        reasons = []

        entities = [
            entity
            for entity in document["entities"]
            if entity["role"] in {
                "main_place_candidate",
                "other_place_candidate"
            }
        ]

        names = [
            entity["name"]
            for entity in entities
            if entity["name"]
        ]

        if not names:
            names = [document.get("title") or ""]

        similarity = max(
            (
                name_similarity(name, other)
                for other in names
            ),
            default=0
        )

        exact = (
            bool(significant_words(name))
            and any(
                normalized_name(name)
                == normalized_name(other)
                for other in names
            )
        )

        if exact:

            score += 40
            reasons.append("exact_name")

        elif similarity >= 80:

            points = round(similarity * 0.30, 2)

            score += points

            reasons.append(
                f"name_similarity:{similarity}"
            )

        distance = None

        if candidate["geo"]:

            distance = min(
                entity["distance_m"]
                for entity in candidate["geo"]
            )

            if distance <= 25:
                score += 40

            elif distance <= 100:
                score += 30

            elif distance <= 300:
                score += 15

            reasons.append(
                f"distance_m:{distance}"
            )

        localities = set()

        for entity in entities:

            properties = json.loads(
                entity["properties_json"] or "{}"
            )

            addresses = properties.get("address") or []

            if isinstance(addresses, dict):
                addresses = [addresses]

            for address in addresses:

                if isinstance(address, dict):

                    value = address.get("addressLocality")

                    if isinstance(value, str):
                        localities.add(
                            normalized_name(value)
                        )

        if (
            locality
            and normalized_name(locality) in localities
        ):

            score += 15
            reasons.append("locality_match")

        passages = load_passages(document_id)

        direct_mentions = []

        target_words = significant_words(name)

        if target_words:

            for passage in passages:

                words = set(
                    normalized_name(
                        passage["text"]
                    ).split()
                )

                if target_words.issubset(words):

                    direct_mentions.append(
                        passage["id"]
                    )

        if direct_mentions:

            score += 20
            reasons.append("direct_passage_mention")

        if score < 15:
            continue

        # A nearby location is not necessarily the same
        # physical equipment.
        if (
            score >= 70
            and (exact or similarity >= 80)
            and (
                distance is not None
                or "locality_match" in reasons
            )
        ):

            confidence = "high_candidate"

        elif score >= 40:

            confidence = "medium_candidate"

        else:

            confidence = "low_candidate"

        results.append({
            "document_id": document_id,
            "title": document["title"],
            "url": document["url"],
            "identity_score": round(score, 2),
            "confidence": confidence,
            "distance_m": distance,
            "name_similarity": similarity,
            "reasons": reasons,
            "direct_mentions": direct_mentions,
            "passages": passages
        })

    results.sort(
        key=lambda item: -item["identity_score"]
    )

    return {
        "place": place,
        "duration_ms": round(
            (time.perf_counter() - start) * 1000,
            2
        ),
        "candidate_documents": len(results),
        "documents": results
    }
