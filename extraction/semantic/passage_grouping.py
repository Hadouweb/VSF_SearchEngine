import re

from extraction.semantic.concept_matcher import normalize


TRAILING_LABELS = [
    "lire la suite",
    "read more",
    "weiterlesen",
    "leer mas",
    "leggi di piu"
]


def presentation_key(text):

    value = normalize(text)

    value = re.sub(
        r"^\s*[-*#]+\s*",
        "",
        value
    )

    for label in TRAILING_LABELS:

        if value.endswith(" " + label):

            value = value[
                :-len(label)
            ].strip()

    words = value.split()

    if len(words) >= 2 and len(words) % 2 == 0:

        middle = len(words) // 2

        if words[:middle] == words[middle:]:

            value = " ".join(
                words[:middle]
            )

    return value


def group_similar_passages(passages):

    groups = {}

    for index, passage in enumerate(passages):

        key = presentation_key(
            passage["text"]
        )

        if not key:
            key = f"empty_{index}"

        if key not in groups:

            groups[key] = []

        groups[key].append(passage)

    results = []

    for key, variants in groups.items():

        representative = max(
            variants,
            key=lambda passage: (
                passage.get("score", 0),
                len(passage["text"])
            )
        )

        results.append({
            "key": key,
            "representative": representative,
            "variant_count": len(variants),
            "variants": variants,
            "sources": sorted({
                source
                for passage in variants
                for source in passage.get(
                    "sources", []
                )
            })
        })

    return results
