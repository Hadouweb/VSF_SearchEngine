import gzip
import json
import sqlite3

from pathlib import Path
from contextlib import closing

from extraction.document_preparer import prepare_document
from extraction.qwen_filter import filter_document

ROOT = Path(__file__).resolve().parents[1]

DATABASE = ROOT / "data/database/documents.db"
OUTPUT = ROOT / "benchmarks/results/qwen_filter"

DOCUMENT_IDS = [29, 37, 45, 163, 177, 184]


def main():

    OUTPUT.mkdir(parents=True, exist_ok=True)

    results = []

    with closing(sqlite3.connect(
        DATABASE.resolve().as_uri() + "?mode=ro",
        uri=True
    )) as connection:

        connection.row_factory = sqlite3.Row

        for document_id in DOCUMENT_IDS:

            print("\n" + "=" * 70, flush=True)
            print("Document:", document_id, flush=True)

            try:

                row = connection.execute("""
                    SELECT *
                    FROM documents
                    WHERE id=?
                """, (document_id,)).fetchone()

                if not row:
                    raise RuntimeError("Document not found")

                doc = json.loads(row["document_json"])

                raw_path = row["raw_file_path"]

                if not raw_path:
                    raise RuntimeError("Raw file unavailable")

                path = Path(raw_path)

                if not path.is_absolute():
                    path = ROOT / path

                if not path.exists():
                    path = ROOT / "data/raw" / raw_path

                if not path.exists():
                    raise RuntimeError(
                        f"Raw file not found: {path}"
                    )

                raw = path.read_bytes()

                if raw.startswith(b"\x1f\x8b"):
                    raw = gzip.decompress(raw)

                prepared = prepare_document(
                    raw,
                    doc.get("mime_type") or
                    doc.get("document_type"),
                    doc.get("full_content") or
                    doc.get("content")
                )

                prefix = OUTPUT / str(document_id)

                prefix.with_suffix(".before.html").write_text(
                    prepared, encoding="utf-8"
                )

                print(
                    "Prepared characters:",
                    len(prepared),
                    flush=True
                )

                print("Qwen filtering...", flush=True)

                result = filter_document(prepared)

                prefix.with_suffix(".numbered.html").write_text(
                    result.pop("numbered_html"),
                    encoding="utf-8"
                )

                prefix.with_suffix(".after.html").write_text(
                    result.pop("html"),
                    encoding="utf-8"
                )

                result["document_id"] = document_id
                result["title"] = doc.get("title")

                prefix.with_suffix(".json").write_text(
                    json.dumps(
                        result,
                        ensure_ascii=False,
                        indent=2
                    ),
                    encoding="utf-8"
                )

                results.append(result)

                print(
                    json.dumps(
                        result,
                        ensure_ascii=False,
                        indent=2
                    ),
                    flush=True
                )

            except Exception as error:

                failure = {
                    "document_id": document_id,
                    "success": False,
                    "error": str(error)
                }

                results.append(failure)
                print(failure, flush=True)

    (OUTPUT / "summary.json").write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )


if __name__ == "__main__":
    main()
