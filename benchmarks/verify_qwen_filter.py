import json
import re
import unicodedata

from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "benchmarks/results/qwen_filter"

CHECKS = {
    29: [
        "stationnement gratuit",
        "5 places",
        "toute l'annee",
        "arretes municipaux",
        "corniche de berjul",
        "minard",
        "bilfot",
        "plage de brehec",
        "22470"
    ],
    37: [
        "brehec",
        "22470",
        "5 pitch"
    ],
    45: [
        "brehec",
        "22470",
        "5 stellplatze"
    ],
    163: [
        "12 places",
        "jardins du guer",
        "borne eau",
        "borne electricite",
        "vidange des eaux usees",
        "wc",
        "stationnement gratuit",
        "24/24",
        "taxe de sejour",
        "60 cts",
        "poubelle",
        "pique-nique"
    ],
    177: [
        "jardins du guer",
        "4.80 euros",
        "april 1st",
        "toussaints",
        "june 15th",
        "september 15th",
        "20 centimes",
        "rv dump stations",
        "water connecting points",
        "electricity connecting points"
    ],
    184: [
        "belle-isle-en-terre",
        "jardins du guer",
        "22810"
    ]
}


def normalize(text):

    text = unicodedata.normalize("NFKD", text)

    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )

    text = text.lower()

    text = text.replace("\u2019", "'")

    return re.sub(r"\s+", " ", text).strip()


def load_text(path):

    soup = BeautifulSoup(
        path.read_text(encoding="utf-8"),
        "lxml"
    )

    return normalize(
        soup.get_text(" ", strip=True)
    )


def main():

    report = []

    total_present = 0
    total_preserved = 0
    total_lost = 0

    for document_id, terms in CHECKS.items():

        before_path = FOLDER / (
            f"{document_id}.before.html"
        )

        after_path = FOLDER / (
            f"{document_id}.after.html"
        )

        if not before_path.exists():
            continue

        if not after_path.exists():
            continue

        before = load_text(before_path)
        after = load_text(after_path)

        preserved = []
        lost = []
        absent_before = []

        for term in terms:

            value = normalize(term)

            if value not in before:

                absent_before.append(term)

            elif value in after:

                preserved.append(term)

            else:

                lost.append(term)

        total_present += len(preserved) + len(lost)
        total_preserved += len(preserved)
        total_lost += len(lost)

        result = {
            "document_id": document_id,
            "preserved": preserved,
            "lost": lost,
            "absent_before": absent_before
        }

        report.append(result)

        print(
            f"Document {document_id}: "
            f"{len(preserved)} preserved | "
            f"{len(lost)} lost | "
            f"{len(absent_before)} absent before"
        )

        for term in lost:
            print("  LOST:", term)

    summary = {
        "checked_information": total_present,
        "preserved_information": total_preserved,
        "lost_information": total_lost,
        "preservation_percent": round(
            100 * total_preserved / total_present, 2
        ) if total_present else None,
        "documents": report
    }

    (FOLDER / "quality_report.json").write_text(
        json.dumps(
            summary,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("\nQUALITY SUMMARY")

    print(json.dumps(
        summary,
        ensure_ascii=False,
        indent=2
    ))


if __name__ == "__main__":
    main()
