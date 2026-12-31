import json
import time
import re
from pathlib import Path

import requests
import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

TIKA_CONFIG = CONFIG["extraction"]["tika"]
TIKA_URL = TIKA_CONFIG["url"].rstrip("/")
TIMEOUT = TIKA_CONFIG.get("timeout", 60)
ENDPOINT = "/rmeta"


def get_metadata_value(metadata, *keys):

    for key in keys:

        value = metadata.get(key)

        if isinstance(value, list):
            value = next(
                (item for item in value if item),
                None
            )

        if value is not None and value != "":
            return value

    return None


def normalize_text(text):

    if isinstance(text, list):
        text = "\n".join(map(str, text))

    text = str(text or "")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = "\n".join(
        line.rstrip()
        for line in text.splitlines()
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def extract_document(
    content: bytes,
    content_type=None
) -> dict:

    started = time.perf_counter()

    result = {
        "success": False,
        "extraction_engine": "apache_tika",
        "content_format": None,
        "title": None,
        "description": None,
        "content": "",
        "mime_type": None,
        "author": None,
        "publisher": None,
        "created_at": None,
        "modified_at": None,
        "language": None,
        "page_count": None,
        "metadata": {},
        "embedded_documents": [],
        "text_size_bytes": 0,
        "raw_size_bytes": len(content),
        "extraction_duration_ms": 0,
        "parser_duration_ms": None,
        "warnings": [],
        "error": None
    }

    headers = {
        "Accept": "application/json",
        "X-Tika-PDFOcrStrategy": "no_ocr"
    }

    if content_type:
        headers["Content-Type"] = content_type

    try:

        response = requests.put(
            f"{TIKA_URL}{ENDPOINT}",
            data=content,
            headers=headers,
            timeout=(5, TIMEOUT)
        )

        response.raise_for_status()

        documents = response.json()

        if not isinstance(documents, list):
            raise ValueError("Unexpected Tika response")

        if not documents:
            raise ValueError("Empty Tika response")

        if not isinstance(documents[0], dict):
            raise ValueError("Invalid metadata response")

        main_document = dict(documents[0])

        # Tika 4.x and older versions

        text = main_document.pop(
            "tk:content",
            None
        )

        legacy_text = main_document.pop(
            "X-TIKA:content",
            None
        )

        if text is None:
            text = legacy_text

        text = normalize_text(text)

        result["content"] = text

        result["content_format"] = get_metadata_value(
            main_document,
            "tk:content-handler-type",
            "X-TIKA:content-handler"
        )

        result["title"] = get_metadata_value(
            main_document,
            "dc:title",
            "title",
            "pdf:docinfo:title"
        )

        result["description"] = get_metadata_value(
            main_document,
            "dc:description",
            "description",
            "pdf:docinfo:subject"
        )

        result["mime_type"] = get_metadata_value(
            main_document,
            "Content-Type"
        )

        result["author"] = get_metadata_value(
            main_document,
            "dc:creator",
            "Author",
            "meta:author",
            "pdf:docinfo:creator"
        )

        result["publisher"] = get_metadata_value(
            main_document,
            "dc:publisher",
            "publisher"
        )

        result["created_at"] = get_metadata_value(
            main_document,
            "dcterms:created",
            "meta:creation-date",
            "Creation-Date"
        )

        result["modified_at"] = get_metadata_value(
            main_document,
            "dcterms:modified",
            "Last-Modified",
            "meta:save-date"
        )

        result["language"] = get_metadata_value(
            main_document,
            "Content-Language",
            "dc:language",
            "language"
        )

        page_count = get_metadata_value(
            main_document,
            "xmpTPg:NPages",
            "meta:page-count",
            "Page-Count"
        )

        if page_count is not None:

            try:
                result["page_count"] = int(page_count)
            except (TypeError, ValueError):
                pass

        parser_time = get_metadata_value(
            main_document,
            "tk:parse-time-millis",
            "X-TIKA:parse_time_millis"
        )

        if parser_time is not None:

            try:
                result["parser_duration_ms"] = float(
                    parser_time
                )
            except (TypeError, ValueError):
                pass

        result["metadata"] = main_document

        for embedded in documents[1:]:

            if isinstance(embedded, dict):
                result["embedded_documents"].append(
                    embedded
                )

        result["text_size_bytes"] = len(
            text.encode("utf-8")
        )

        parser_errors = {
            key: value
            for key, value in main_document.items()
            if key.lower().startswith(
                ("tk:exception", "x-tika:exception")
            )
        }

        if parser_errors:

            result["error"] = json.dumps(
                parser_errors,
                ensure_ascii=False
            )

        elif not text:

            result["error"] = "No text extracted"

        else:

            result["success"] = True

    except requests.RequestException as exc:

        result["error"] = str(exc)

    except Exception as exc:

        result["error"] = str(exc)

    finally:

        result["extraction_duration_ms"] = round(
            (time.perf_counter() - started) * 1000,
            2
        )

    return result
