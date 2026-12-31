import json
import unicodedata

from pathlib import Path
from collections import defaultdict

import ahocorasick


ROOT = Path(__file__).resolve().parents[2]

DICTIONARY_PATH = (
    ROOT / "config/concepts/dictionary.json"
)

CATALOG_PATH = (
    ROOT / "config/concepts/catalog.json"
)


def normalize_with_offsets(text):

    chars = []
    offsets = []

    for index, original in enumerate(text):

        expanded = unicodedata.normalize(
            "NFKD", original
        ).casefold()

        for char in expanded:

            if unicodedata.combining(char):
                continue

            if char in ("\u2019", "\u2018", "\u02bc"):
                char = "'"

            if char.isspace():

                if not chars or chars[-1] == " ":
                    continue

                char = " "

            chars.append(char)
            offsets.append(index)

    return "".join(chars), offsets


def normalize(text):

    value, _ = normalize_with_offsets(text)

    return value.strip()


def is_word_character(char):

    return char.isalnum() or char == "_"


class ConceptMatcher:

    def __init__(
        self,
        dictionary_path=DICTIONARY_PATH,
        catalog_path=CATALOG_PATH
    ):

        dictionary = json.loads(
            Path(dictionary_path).read_text(
                encoding="utf-8-sig"
            )
        )

        catalog = json.loads(
            Path(catalog_path).read_text(
                encoding="utf-8-sig"
            )
        )

        self.concept_categories = {}

        for category, concepts in (
            catalog["categories"].items()
        ):

            for concept in concepts:

                self.concept_categories[
                    concept
                ] = category

        expressions = defaultdict(set)

        for concept, languages in (
            dictionary.items()
        ):

            for language, terms in languages.items():

                for term in terms:

                    value = normalize(term)

                    if not value:
                        continue

                    expressions[value].add(
                        (concept, language)
                    )

        self.automaton = ahocorasick.Automaton()

        for expression, definitions in (
            expressions.items()
        ):

            self.automaton.add_word(
                expression,
                (
                    expression,
                    tuple(sorted(definitions))
                )
            )

        self.automaton.make_automaton()

    def match(self, text):

        normalized, offsets = (
            normalize_with_offsets(text)
        )

        matches = []

        for end, payload in self.automaton.iter(
            normalized
        ):

            expression, definitions = payload

            start = end - len(expression) + 1

            if (
                start > 0
                and is_word_character(
                    normalized[start - 1]
                )
                and is_word_character(expression[0])
            ):
                continue

            if (
                end + 1 < len(normalized)
                and is_word_character(
                    normalized[end + 1]
                )
                and is_word_character(expression[-1])
            ):
                continue

            original_start = offsets[start]
            original_end = offsets[end] + 1

            grouped = defaultdict(set)

            for concept, language in definitions:

                grouped[concept].add(language)

            for concept, languages in grouped.items():

                matches.append({
                    "concept": concept,
                    "category": self.concept_categories.get(
                        concept, "unknown"
                    ),
                    "expression": expression,
                    "matched_text": text[
                        original_start:original_end
                    ],
                    "languages": sorted(languages),
                    "start": original_start,
                    "end": original_end
                })

        matches.sort(
            key=lambda item: (
                item["start"],
                -item["end"],
                item["concept"]
            )
        )

        return matches
