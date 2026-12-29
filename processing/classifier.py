import json
import re
import time
import unicodedata

from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

with open(ROOT / "config/keywords.json", encoding="utf-8-sig") as f:
    KEYWORDS = json.load(f)


MINIMUM_SCORE = CONFIG["processing"]["classification"].get(
    "minimum_score", 1
)

FIELD_WEIGHTS = {
    "title": 4,
    "url": 3,
    "description": 2,
    "content": 1
}

MAX_OCCURRENCES = 3

RELEVANCE_THRESHOLDS = {
    "low": 5,
    "medium": 20,
    "high": 50
}


def normalize_text(value):

    text = str(value or "").lower()

    text = unicodedata.normalize("NFKD", text)

    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )

    text = re.sub(r"[\W_]+", " ", text)

    return " ".join(text.split())


@lru_cache(maxsize=4096)
def compile_keyword(keyword):

    normalized = normalize_text(keyword)

    if not normalized:
        return None

    return re.compile(
        r"\b" + re.escape(normalized) + r"\b"
    )


def get_language_keywords(language):

    language = str(language or "").lower()
    language = language.split("-")[0]

    if language in KEYWORDS:
        return KEYWORDS[language], language

    # Until multilingual dictionaries are available,
    # use French as a fallback without rejecting documents.

    return KEYWORDS.get("fr", {}), "fr"


def prepare_fields(document):

    url = document.get("url") or ""

    try:
        url_path = unquote(urlsplit(url).path)
    except ValueError:
        url_path = url

    return {
        "title": normalize_text(
            document.get("title")
        ),
        "url": normalize_text(url_path),
        "description": normalize_text(
            document.get("description")
        ),
        "content": normalize_text(
            document.get("content")
        )
    }


def classify_document(document):

    started = time.perf_counter()

    keywords, dictionary_language = (
        get_language_keywords(
            document.get("language")
        )
    )

    fields = prepare_fields(document)

    category_scores = {}
    matched_keywords = []
    field_scores = {
        field: 0
        for field in FIELD_WEIGHTS
    }

    for category, category_keywords in keywords.items():

        category_score = 0

        # Prevent equivalent spellings from being
        # counted twice within the same category.

        normalized_keywords = {}

        for keyword, weight in category_keywords.items():

            normalized = normalize_text(keyword)

            if not normalized:
                continue

            previous = normalized_keywords.get(
                normalized
            )

            if previous is None or weight > previous[1]:

                normalized_keywords[normalized] = (
                    keyword,
                    weight
                )

        for normalized, item in normalized_keywords.items():

            keyword, weight = item

            pattern = compile_keyword(normalized)

            if pattern is None:
                continue

            for field, text in fields.items():

                if not text:
                    continue

                occurrences = sum(
                    1 for _ in pattern.finditer(text)
                )

                if occurrences == 0:
                    continue

                counted_occurrences = min(
                    occurrences,
                    MAX_OCCURRENCES
                )

                score = (
                    weight
                    * FIELD_WEIGHTS[field]
                    * counted_occurrences
                )

                category_score += score
                field_scores[field] += score

                matched_keywords.append({
                    "category": category,
                    "keyword": keyword,
                    "field": field,
                    "occurrences": occurrences,
                    "counted_occurrences": counted_occurrences,
                    "weight": weight,
                    "score": score
                })

        if category_score > 0:

            category_scores[category] = (
                category_score
            )

    category_scores = dict(
        sorted(
            category_scores.items(),
            key=lambda item: item[1],
            reverse=True
        )
    )

    total_score = sum(
        category_scores.values()
    )

    categories = [
        category
        for category, score in category_scores.items()
        if score >= MINIMUM_SCORE
    ]

    if total_score >= RELEVANCE_THRESHOLDS["high"]:
        relevance_level = "high"

    elif total_score >= RELEVANCE_THRESHOLDS["medium"]:
        relevance_level = "medium"

    elif total_score >= RELEVANCE_THRESHOLDS["low"]:
        relevance_level = "low"

    elif total_score > 0:
        relevance_level = "very_low"

    else:
        relevance_level = "none"

    primary_category = (
        categories[0]
        if categories
        else None
    )

    result = {
        "relevant": total_score >= MINIMUM_SCORE,
        "relevance_score": total_score,
        "relevance_level": relevance_level,
        "primary_category": primary_category,
        "categories": categories,
        "category_scores": category_scores,
        "field_scores": field_scores,
        "matched_keywords": matched_keywords,
        "matched_keywords_count": len(
            matched_keywords
        ),
        "document_language": document.get(
            "language"
        ),
        "dictionary_language": dictionary_language,
        "language_dictionary_fallback": (
            document.get("language")
            != dictionary_language
        ),
        "duration_ms": round(
            (time.perf_counter() - started) * 1000,
            3
        )
    }

    return result


def apply_classification(document):

    result = classify_document(document)

    document["categories"] = result["categories"]

    document["relevance_score"] = (
        result["relevance_score"]
    )

    document.setdefault("metadata", {})

    document["metadata"]["classification"] = result

    return document


def run_tests():

    tests = [
        {
            "name": "campervan_parking",
            "expected_relevant": True,
            "expected_categories": [
                "camping_car",
                "parking",
                "water",
                "sanitary"
            ],
            "document": {
                "url": "https://example.com/parking-camping-car",
                "title": "Parking camping-car de Lanleff",
                "description": "Aire de stationnement gratuite",
                "content": (
                    "Parking gratuit. "
                    "Eau potable et toilettes publiques."
                ),
                "language": "fr"
            }
        },
        {
            "name": "municipal_regulation",
            "expected_relevant": True,
            "expected_categories": [
                "regulation",
                "parking",
                "camping_car"
            ],
            "document": {
                "url": "https://example.com/arrete-municipal.pdf",
                "title": "Arrêté municipal",
                "content": (
                    "Interdiction de stationnement "
                    "des camping-cars sur le parking "
                    "du port."
                ),
                "language": "fr"
            }
        },
        {
            "name": "water_point",
            "expected_relevant": True,
            "expected_categories": ["water"],
            "document": {
                "url": "https://example.com/fontaine",
                "title": "Fontaine publique",
                "content": (
                    "Un robinet d'eau potable "
                    "est accessible gratuitement."
                ),
                "language": "fr"
            }
        },
        {
            "name": "waste_services",
            "expected_relevant": True,
            "expected_categories": ["waste"],
            "document": {
                "url": "https://example.com/services",
                "title": "Borne de vidange",
                "content": (
                    "Vidange des eaux grises "
                    "et des eaux noires."
                ),
                "language": "fr"
            }
        },
        {
            "name": "nature_document",
            "expected_relevant": True,
            "expected_categories": ["nature"],
            "document": {
                "url": "https://example.com/etang",
                "title": "Étang communal",
                "content": (
                    "Randonnée autour du lac "
                    "et aire de pique-nique."
                ),
                "language": "fr"
            }
        },
        {
            "name": "irrelevant_document",
            "expected_relevant": False,
            "expected_categories": [],
            "document": {
                "url": "https://example.com/boulangerie",
                "title": "Recette de pain maison",
                "content": (
                    "Mélanger la farine et la levure. "
                    "Laisser reposer la pâte."
                ),
                "language": "fr"
            }
        },
        {
            "name": "false_substring",
            "expected_relevant": False,
            "expected_categories": [],
            "document": {
                "url": "https://example.com/article",
                "title": "Le placenta et la biologie",
                "content": (
                    "Un document scientifique "
                    "sur le développement cellulaire."
                ),
                "language": "fr"
            }
        },
        {
            "name": "keyword_repetition",
            "expected_relevant": True,
            "expected_categories": ["parking"],
            "document": {
                "url": "https://example.com/article",
                "title": "Document de test",
                "content": "parking " * 1000,
                "language": "fr"
            }
        }
    ]

    results = []
    passed = 0

    print("DOCUMENT CLASSIFICATION TEST")
    print("=" * 70)

    for test in tests:

        result = classify_document(
            test["document"]
        )

        missing = [
            category
            for category in test["expected_categories"]
            if category not in result["categories"]
        ]

        success = (
            result["relevant"]
            == test["expected_relevant"]
            and not missing
        )

        if test["name"] == "keyword_repetition":

            success = (
                success
                and result["relevance_score"] == 12
            )

        if success:
            passed += 1

        results.append({
            "name": test["name"],
            "passed": success,
            "missing_categories": missing,
            "result": result
        })

        print()
        print(test["name"].upper())
        print("-" * 50)

        print("Success:", success)
        print("Relevant:", result["relevant"])
        print("Score:", result["relevance_score"])
        print("Level:", result["relevance_level"])
        print("Categories:", result["categories"])
        print("Scores:", result["category_scores"])
        print("Duration:", result["duration_ms"], "ms")

    average_duration = round(
        sum(
            item["result"]["duration_ms"]
            for item in results
        ) / len(results),
        3
    )

    report = {
        "tests_total": len(tests),
        "tests_passed": passed,
        "average_duration_ms": average_duration,
        "field_weights": FIELD_WEIGHTS,
        "max_occurrences": MAX_OCCURRENCES,
        "results": results
    }

    report_path = (
        ROOT
        / "benchmarks/results/classification_test.json"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    report_path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print()
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)

    print(f"TESTS PASSED: {passed}/{len(tests)}")
    print("Average duration:", average_duration, "ms")
    print("Report:", report_path)


if __name__ == "__main__":

    run_tests()