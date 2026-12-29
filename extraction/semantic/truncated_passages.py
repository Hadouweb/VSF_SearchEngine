from extraction.semantic.concept_matcher import normalize


def find_truncated_descriptions(passages):

    links = {}

    candidates = [
        (index, normalize(p["text"]))
        for index, p in enumerate(passages)
        if len(p["text"]) >= 60
    ]

    for index, text in candidates:

        if not text.endswith(("...", "\u2026")):
            continue

        prefix = text.rstrip(".\u2026").strip()

        if len(prefix) < 60:
            continue

        longer = [
            (other_index, other_text)
            for other_index, other_text in candidates
            if other_index != index
            and len(other_text) > len(text)
            and other_text.startswith(prefix)
        ]

        if longer:

            best_index, _ = max(
                longer,
                key=lambda item: len(item[1])
            )

            links[index] = best_index

    return links
