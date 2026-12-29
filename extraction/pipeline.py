import json
import time
from pathlib import Path

import yaml

from storage.raw_storage import save_raw_document

from extraction.tika_extractor import extract_document
from extraction.structured_extractor import extract_structured_document
from extraction.language_detector import detect_language
from extraction.html_cleaner import clean_html
from extraction.normalizer import normalize_document

from processing.classifier import apply_classification


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)


def process_document(
    url: str,
    content: bytes,
    content_type: str = None,
    http_metadata: dict = None
) -> dict:

    started = time.perf_counter()

    timings = {}

    http = dict(http_metadata or {})

    if content_type:
        http["content_type"] = content_type

    result = {
        "success": False,
        "url": url,
        "document": None,
        "timings_ms": timings,
        "duration_ms": 0,
        "error": None
    }

    try:

        if not content:
            raise ValueError("Empty document")

        max_size = (
            CONFIG["crawler"]["max_document_size_mb"]
            * 1024**2
        )

        if len(content) > max_size:
            raise ValueError("Document exceeds maximum size")

        # 1. Raw storage

        step = time.perf_counter()

        raw = save_raw_document(
            content,
            content_type or "application/octet-stream"
        )

        timings["raw_storage"] = round(
            (time.perf_counter() - step) * 1000,
            2
        )

        # 2. Apache Tika

        step = time.perf_counter()

        tika = extract_document(
            content,
            content_type
        )

        timings["tika"] = round(
            (time.perf_counter() - step) * 1000,
            2
        )

        mime_type = (
            tika.get("mime_type")
            or content_type
            or ""
        )

        mime_type = mime_type.split(";")[0].lower().strip()

        is_html = mime_type in (
            "text/html",
            "application/xhtml+xml"
        )

        structured = {}
        cleaned = {}

        # 3. Structured HTML extraction

        if is_html:

            step = time.perf_counter()

            structured = extract_structured_document(
                content,
                url
            )

            timings["structured"] = round(
                (time.perf_counter() - step) * 1000,
                2
            )

            # 4. HTML cleaning

            step = time.perf_counter()

            cleaned = clean_html(
                content,
                url=url,
                tika_text=tika.get("content")
            )

            timings["html_cleaning"] = round(
                (time.perf_counter() - step) * 1000,
                2
            )

        # 5. Language detection

        step = time.perf_counter()

        text = (
            cleaned.get("content")
            or tika.get("content")
            or ""
        )

        declared_language = (
            structured.get("page_metadata", {}).get("language")
            or tika.get("language")
        )

        language = detect_language(
            text,
            declared_language=declared_language
        )

        timings["language_detection"] = round(
            (time.perf_counter() - step) * 1000,
            2
        )

        # 6. Document normalization

        step = time.perf_counter()

        document = normalize_document(
            url=url,
            tika_result=tika,
            structured_result=structured,
            language_result=language,
            cleaned_result=cleaned,
            raw_result=raw,
            http_metadata=http
        )

        timings["normalization"] = round(
            (time.perf_counter() - step) * 1000,
            2
        )

        # 7. Classification

        step = time.perf_counter()

        document = apply_classification(document)

        timings["classification"] = round(
            (time.perf_counter() - step) * 1000,
            2
        )

        result["document"] = document

        result["success"] = bool(
            document["content"]
        )

        if not result["success"]:
            result["error"] = "No usable text extracted"

    except Exception as exc:

        result["error"] = str(exc)

    finally:

        result["duration_ms"] = round(
            (time.perf_counter() - started) * 1000,
            2
        )

    return result