import gzip
import hashlib
import os
import tempfile
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

RAW_DIR = ROOT / CONFIG["storage"]["raw_directory"]
RAW_CONFIG = CONFIG["storage"]["raw_documents"]

MIME_EXTENSIONS = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/pdf": ".pdf",
    "application/json": ".json",
    "application/ld+json": ".json",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/rss+xml": ".xml",
    "application/atom+xml": ".xml",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp"
}


def calculate_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def get_extension(content_type: str) -> str:

    mime_type = (
        content_type or ""
    ).split(";")[0].strip().lower()

    return MIME_EXTENSIONS.get(mime_type, ".bin")


def find_existing_file(raw_hash: str):

    directory = RAW_DIR / raw_hash[:2]

    if not directory.exists():
        return None

    for path in directory.glob(f"{raw_hash}.*.gz"):
        if path.is_file():
            return path

    return None


def save_raw_document(
    content: bytes,
    content_type: str = "application/octet-stream"
) -> dict:

    raw_hash = calculate_hash(content)
    original_size = len(content)

    if not RAW_CONFIG.get("enabled", True):

        return {
            "raw_hash": raw_hash,
            "raw_file_path": None,
            "original_size": original_size,
            "compressed_size": 0,
            "already_exists": False,
            "stored": False
        }

    existing = find_existing_file(raw_hash)

    if existing is not None:

        return {
            "raw_hash": raw_hash,
            "raw_file_path": existing.relative_to(ROOT).as_posix(),
            "original_size": original_size,
            "compressed_size": existing.stat().st_size,
            "already_exists": True,
            "stored": True
        }

    extension = get_extension(content_type)

    directory = RAW_DIR / raw_hash[:2]
    directory.mkdir(parents=True, exist_ok=True)

    file_path = directory / f"{raw_hash}{extension}.gz"

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            dir=directory,
            delete=False
        ) as temporary:

            temporary_path = Path(temporary.name)

        with gzip.open(
            temporary_path,
            "wb",
            compresslevel=3
        ) as f:

            f.write(content)

        os.replace(temporary_path, file_path)

    finally:

        if temporary_path and temporary_path.exists():
            temporary_path.unlink()

    compressed_size = file_path.stat().st_size

    return {
        "raw_hash": raw_hash,
        "raw_file_path": file_path.relative_to(ROOT).as_posix(),
        "original_size": original_size,
        "compressed_size": compressed_size,
        "already_exists": False,
        "stored": True
    }


def load_raw_document(relative_path: str) -> bytes:

    file_path = (ROOT / relative_path).resolve()

    if not file_path.is_relative_to(RAW_DIR.resolve()):
        raise ValueError("Invalid raw document path")

    if not file_path.exists():
        raise FileNotFoundError(file_path)

    with gzip.open(file_path, "rb") as f:
        return f.read()
