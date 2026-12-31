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
