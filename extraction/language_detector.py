import json
import time
import re
from functools import lru_cache
from pathlib import Path

import psutil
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


def run_tests():

    tests = [
        (
            "fr",
            "Cette aire de stationnement accueille les "
            "camping-cars toute l'annee. Des toilettes "
            "publiques et un point d'eau potable sont "
            "disponibles gratuitement."
        ),
        (
            "en",
            "This campervan parking area is open all "
            "year round. Drinking water and public "
            "toilets are available near the entrance."
        ),
        (
            "de",
            "Dieser Wohnmobilstellplatz ist das ganze "
            "Jahr geoffnet. Trinkwasser und offentliche "
            "Toiletten befinden sich in der Nahe."
        ),
        (
            "es",
            "Esta area de estacionamiento para "
            "autocaravanas esta abierta todo el ano. "
            "Hay agua potable y aseos publicos."
        ),
        (
            "it",
            "Questa area di sosta per camper e aperta "
            "tutto l'anno. Sono disponibili acqua "
            "potabile e servizi igienici pubblici."
        ),
        (
            "pt",
            "Esta area de estacionamento para "
            "autocaravanas esta aberta durante todo "
            "o ano. Existem agua potavel e casas "
            "de banho publicas."
        ),
        (
            "nl",
            "Deze camperplaats is het hele jaar "
            "geopend. Drinkwater en openbare "
            "toiletten zijn beschikbaar."
        ),
        (
            "pl",
            "Ten parking dla kamperow jest otwarty "
            "przez caly rok. Dostepna jest woda "
            "pitna oraz toalety publiczne."
        )
    ]

    process = psutil.Process()

    ram_before = (
        process.memory_info().rss / 1024**2
    )

    results = []
    passed = 0

    print("LANGUAGE DETECTION TEST")
    print("=" * 70)

    for expected, text in tests:

        result = detect_language(text)

        success = (
            result["language"] == expected
        )

        if success:
            passed += 1

        results.append({
            "expected": expected,
            "passed": success,
            "result": result
        })

        status = "OK" if success else "CHECK"

        print(
            f"{expected.upper():3} | "
            f"{str(result['language']):5} | "
            f"{status:5} | "
            f"confidence: {result['confidence']} | "
            f"{result['duration_ms']:.2f} ms"
        )

    print("\nSHORT TEXT TEST")

    short_result = detect_language(
        "Parking Lanleff",
        declared_language="fr-FR"
    )

    print(json.dumps(
        short_result,
        indent=2
    ))

    print("\nLANGUAGE CONFLICT TEST")

    conflict_result = detect_language(
        tests[1][1],
        declared_language="fr"
    )

    print(json.dumps(
        conflict_result,
        indent=2
    ))

    ram_after = (
        process.memory_info().rss / 1024**2
    )

    durations = [
        item["result"]["duration_ms"]
        for item in results
    ]

    summary = {
        "supported_languages": len(
            SUPPORTED_LANGUAGES
        ),
        "tests_total": len(tests),
        "tests_passed": passed,
        "first_detection_ms": durations[0],
        "average_detection_ms": round(
            sum(durations) / len(durations),
            2
        ),
        "average_after_first_ms": round(
            sum(durations[1:]) / len(durations[1:]),
            2
        ),
        "ram_before_mb": round(ram_before, 2),
        "ram_after_mb": round(ram_after, 2),
        "ram_increase_mb": round(
            ram_after - ram_before,
            2
        )
    }

    print("\nSUMMARY")
    print("=" * 70)

    print(json.dumps(
        summary,
        indent=2
    ))

    report = {
        "summary": summary,
        "results": results,
        "short_text_test": short_result,
        "language_conflict_test": conflict_result
    }

    report_path = (
        ROOT
        / "benchmarks/results/language_detection_test.json"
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

    print("\nReport:", report_path)
    print(f"TESTS PASSED: {passed}/{len(tests)}")


if __name__ == "__main__":

    run_tests()