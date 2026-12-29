import gzip
import hashlib
import os
import tempfile
import time
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "config/settings.yaml", encoding="utf-8-sig") as f:
    CONFIG = yaml.safe_load(f)

RAW_DIR = ROOT / CONFIG["storage"]["raw_directory"]
RAW_CONFIG = CONFIG["storage"]["raw_documents"]

RAW_DIR.mkdir(parents=True, exist_ok=True)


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


def get_storage_statistics() -> dict:

    total_files = 0
    total_bytes = 0

    for path in RAW_DIR.rglob("*.gz"):

        if path.is_file():

            total_files += 1
            total_bytes += path.stat().st_size

    return {
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / 1024**2, 3)
    }


def cleanup_expired_documents(
    retention_days=None,
    dry_run=True,
    protected_paths=None
) -> dict:

    if retention_days is None:
        retention_days = RAW_CONFIG.get("retention_days", 7)

    if retention_days <= 0:
        raise ValueError("Retention must be positive")

    if not dry_run and protected_paths is None:
        raise ValueError("Protected paths are required")

    protected = {
        (ROOT / path).resolve()
        for path in (protected_paths or [])
        if path
    }

    cutoff = time.time() - retention_days * 86400

    expired_files = 0
    expired_bytes = 0
    deleted_files = 0

    for path in RAW_DIR.rglob("*.gz"):

        if not path.is_file():
            continue

        if path.resolve() in protected:
            continue

        stat = path.stat()

        if stat.st_mtime >= cutoff:
            continue

        expired_files += 1
        expired_bytes += stat.st_size

        if not dry_run:

            path.unlink()
            deleted_files += 1

    return {
        "dry_run": dry_run,
        "retention_days": retention_days,
        "expired_files": expired_files,
        "expired_mb": round(expired_bytes / 1024**2, 3),
        "deleted_files": deleted_files
    }


if __name__ == "__main__":

    import json

    print("RAW STORAGE TEST")
    print("-" * 50)

    content = (
        b"<html><body>"
        b"<h1>Test parking camping-car</h1>"
        b"<p>Point eau potable et toilettes.</p>"
        b"</body></html>"
    ) * 100

    print("\n1. First save")

    first = save_raw_document(
        content,
        "text/html"
    )

    print(json.dumps(first, indent=2))

    print("\n2. Duplicate save")

    second = save_raw_document(
        content,
        "text/html"
    )

    print(json.dumps(second, indent=2))

    assert second["already_exists"]
    assert first["raw_file_path"] == second["raw_file_path"]

    print("\n3. Integrity verification")

    restored = load_raw_document(
        first["raw_file_path"]
    )

    assert restored == content

    print("Integrity: OK")

    ratio = (
        1 - first["compressed_size"] / len(content)
    ) * 100

    print(f"Original size: {len(content)} bytes")
    print(f"Compressed size: {first['compressed_size']} bytes")
    print(f"Compression saving: {ratio:.2f}%")

    print("\n4. Storage statistics")

    print(json.dumps(
        get_storage_statistics(),
        indent=2
    ))

    print("\n5. Retention simulation")

    print(json.dumps(
        cleanup_expired_documents(dry_run=True),
        indent=2
    ))

    print("\nALL TESTS PASSED")