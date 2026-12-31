import time
import re
from pathlib import Path

import trafilatura
import yaml
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)


def normalize_text(text):

    text = str(text or "")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = "\n".join(
        line.rstrip()
        for line in text.splitlines()
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def extract_fallback(content):

    soup = BeautifulSoup(content, "lxml")

    for element in soup.find_all([
        "script",
        "style",
        "noscript",
        "nav",
        "footer",
        "header"
    ]):

        element.decompose()

    main = soup.find("main")

    if main is None:
        main = soup.find("article")

    if main is None:
        main = soup.body or soup

    return normalize_text(
        main.get_text("\n", strip=True)
    )


def clean_html(
    content: bytes,
    url=None,
    tika_text=None
) -> dict:

    started = time.perf_counter()

    result = {
        "success": False,
        "engine": None,
        "content": "",
        "content_format": None,
        "title": None,
        "author": None,
        "description": None,
        "published_at": None,
        "site_name": None,
        "categories": [],
        "tags": [],
        "original_text_length": len(tika_text or ""),
        "cleaned_text_length": 0,
        "reduction_percent": None,
        "duration_ms": 0,
        "warnings": [],
        "error": None
    }

    try:

        document = trafilatura.bare_extraction(
            content,
            url=url,
            include_comments=False,
            include_tables=True,
            include_images=False,
            include_links=False,
            include_formatting=False,
            favor_recall=True
        )

        if document is not None:

            text = normalize_text(
                getattr(document, "text", None)
            )

            if len(text) >= 80:

                result["content"] = text
                result["engine"] = "trafilatura"
                result["content_format"] = "text"

                result["title"] = getattr(
                    document, "title", None
                )

                result["author"] = getattr(
                    document, "author", None
                )

                result["description"] = getattr(
                    document, "description", None
                )

                result["published_at"] = getattr(
                    document, "date", None
                )

                result["site_name"] = getattr(
                    document, "sitename", None
                )

                result["categories"] = (
                    getattr(document, "categories", None)
                    or []
                )

                result["tags"] = (
                    getattr(document, "tags", None)
                    or []
                )

    except Exception as exc:

        result["warnings"].append({
            "engine": "trafilatura",
            "error": str(exc)
        })

    if not result["content"]:

        try:

            fallback = extract_fallback(content)

            if fallback:

                result["content"] = fallback
                result["engine"] = "beautifulsoup"
                result["content_format"] = "text"

        except Exception as exc:

            result["warnings"].append({
                "engine": "beautifulsoup",
                "error": str(exc)
            })

    if not result["content"] and tika_text:

        result["content"] = normalize_text(tika_text)
        result["engine"] = "apache_tika_fallback"
        result["content_format"] = "original"

    result["cleaned_text_length"] = len(
        result["content"]
    )

    original_length = result["original_text_length"]

    if original_length > 0:

        result["reduction_percent"] = round(
            (
                1
                - result["cleaned_text_length"]
                / original_length
            ) * 100,
            2
        )

    result["success"] = bool(result["content"])

    if not result["success"]:

        result["error"] = "No usable text extracted"

    result["duration_ms"] = round(
        (time.perf_counter() - started) * 1000,
        2
    )

    return result
