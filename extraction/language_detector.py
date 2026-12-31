import time
import re
from functools import lru_cache
from pathlib import Path

from lingua import Language, LanguageDetectorBuilder


ROOT = Path(__file__).resolve().parents[1]

MAX_SAMPLE_LENGTH = 6000
MIN_TEXT_LENGTH = 30
MIN_CONFIDENCE = 0.60
MIN_MARGIN = 0.15

SUPPORTED_LANGUAGES = [
    Language.FRENCH,
    Language.ENGLISH,
    Language.GERMAN,
    Language.SPANISH,
    Language.ITALIAN,
    Language.PORTUGUESE,
    Language.DUTCH,
    Language.DANISH,
    Language.SWEDISH,
    Language.BOKMAL,
    Language.NYNORSK,
    Language.FINNISH,
    Language.POLISH,
    Language.CZECH,
    Language.SLOVAK,
    Language.HUNGARIAN,
    Language.ROMANIAN,
    Language.BULGARIAN,
    Language.GREEK,
    Language.CROATIAN,
    Language.SLOVENE,
    Language.SERBIAN,
    Language.TURKISH,
    Language.UKRAINIAN,
    Language.RUSSIAN,
    Language.ESTONIAN,
    Language.LATVIAN,
    Language.LITHUANIAN,
    Language.CATALAN,
    Language.BASQUE,
    Language.ICELANDIC,
    Language.IRISH,
    Language.WELSH,
    Language.ALBANIAN,
    Language.BELARUSIAN,
    Language.MACEDONIAN
]


@lru_cache(maxsize=1)
def get_detector():

    return (
        LanguageDetectorBuilder
        .from_languages(*SUPPORTED_LANGUAGES)
        .with_low_accuracy_mode()
        .build()
    )


def normalize_declared_language(value):

    if not isinstance(value, str):
        return None

    value = value.strip().lower()
    value = value.replace("_", "-")
    value = value.split("-")[0]

    if re.fullmatch(r"[a-z]{2}", value):
        return value

    return None


def prepare_text(text):

    text = str(text or "")

    text = re.sub(
        r"https?://\S+",
        " ",
        text
    )

    text = re.sub(
        r"\S+@\S+\.\S+",
        " ",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()

    if len(text) > MAX_SAMPLE_LENGTH:

        part_size = MAX_SAMPLE_LENGTH // 3
        middle = len(text) // 2

        text = " ".join([
            text[:part_size],
            text[
                middle - part_size // 2:
                middle + part_size // 2
            ],
            text[-part_size:]
        ])

    return text


def detect_language(
    text,
    declared_language=None
):

    started = time.perf_counter()

    declared = normalize_declared_language(
        declared_language
    )

    sample = prepare_text(text)

    result = {
        "language": None,
        "language_name": None,
        "confidence": None,
        "declared_language": declared,
        "detected_language": None,
        "language_conflict": False,
        "source": None,
        "sample_length": len(sample),
        "candidates": [],
        "duration_ms": 0,
        "error": None
    }

    try:

        if len(sample) < MIN_TEXT_LENGTH:

            result["language"] = declared

            result["source"] = (
                "declared"
                if declared
                else "insufficient_text"
            )

            return result

        detector = get_detector()

        values = (
            detector
            .compute_language_confidence_values(sample)
        )

        for value in values[:5]:

            result["candidates"].append({
                "language": (
                    value.language
                    .iso_code_639_1.name.lower()
                ),
                "name": value.language.name,
                "confidence": round(
                    value.value,
                    6
                )
            })

        if not values:

            result["language"] = declared

            result["source"] = (
                "declared"
                if declared
                else "unknown"
            )

            return result

        best = values[0]

        confidence = best.value

        second_confidence = (
            values[1].value
            if len(values) > 1
            else 0
        )

        margin = confidence - second_confidence

        detected = (
            best.language
            .iso_code_639_1.name.lower()
        )

        result["detected_language"] = detected

        result["confidence"] = round(
            confidence,
            6
        )

        reliable = (
            confidence >= MIN_CONFIDENCE
            and margin >= MIN_MARGIN
        )

        if reliable:

            result["language"] = detected
            result["language_name"] = best.language.name
            result["source"] = "detected"

            if declared and declared != detected:

                result["language_conflict"] = True

        elif declared:

            result["language"] = declared
            result["source"] = "declared"

        else:

            result["source"] = "uncertain"

    except Exception as exc:

        result["error"] = str(exc)
        result["language"] = declared

        result["source"] = (
            "declared"
            if declared
            else "error"
        )

    finally:

        result["duration_ms"] = round(
            (time.perf_counter() - started) * 1000,
            2
        )

    return result
