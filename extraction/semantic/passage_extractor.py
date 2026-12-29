import re

from extraction.semantic.concept_matcher import (
    ConceptMatcher,
    normalize
)

from extraction.semantic.segmenter import (
    segment_html,
    segment_text
)

from extraction.semantic.markdown_cleaner import (
    markdown_to_html
)

from extraction.semantic.value_detector import (
    detect_values
)

from extraction.semantic.structured_passages import (
    structured_passages
)

from extraction.semantic.noise_detector import (
    detect_noise
)


CATEGORY_WEIGHTS = {
    "identity": 10,
    "location": 12,
    "regulation": 15,
    "pricing": 10,
    "availability": 10,
    "services": 10,
    "access": 10,
    "place_types": 6,
    "safety": 10,
    "description": 6,
    "environment": 4,
    "conditions": 8,
    "contact": 8,
    "media": 2
}


VALUE_WEIGHTS = {
    "price": 12,
    "duration": 8,
    "time": 8,
    "capacity": 12,
    "dimension": 8,
    "weight": 8,
    "date": 8,
    "postal_code_candidate": 6,
    "coordinates_candidate": 12,
    "telephone_candidate": 10,
    "electric_power": 8,
    "water_volume": 8
}


SOURCE_WEIGHTS = {
    "title": 8,
    "description": 8,
    "content": 5,
    "full_content": 0,
    "html": 5,
    "structured": 12
}


URL_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s<>]+",
    re.IGNORECASE
)


class PassageExtractor:

    def __init__(self):

        self.matcher = ConceptMatcher()

    def analyze_passage(self, passage, source):

        text = passage["text"]

        analysis_text = URL_PATTERN.sub(
            lambda match: " " * len(match.group()),
            text
        )

        matches = self.matcher.match(
            analysis_text
        )

        section_matches = self.matcher.match(
            passage.get("section", "")
        )

        values = detect_values(text)

        concepts = sorted({
            match["concept"]
            for match in matches
        })

        categories = sorted({
            match["category"]
            for match in matches
        })

        context_concepts = sorted({
            match["concept"]
            for match in section_matches
        })

        score = sum(
            CATEGORY_WEIGHTS.get(category, 1)
            for category in categories
        )

        score += min(len(concepts), 10)

        score += sum(
            VALUE_WEIGHTS.get(value_type, 1)
            for value_type in {
                value["type"]
                for value in values
            }
        )

        has_matches = bool(
            matches or values
        )

        if passage["type"].startswith("structured_"):

            score += 15

            has_matches = True

        if has_matches:

            score += SOURCE_WEIGHTS.get(
                source, 0
            )

        if passage["type"] == "heading":

            score = min(score, 4)

        noise = detect_noise(passage)

        if noise:

            score = 0

        return {
            **passage,
            "source": source,
            "concepts": concepts,
            "context_concepts": context_concepts,
            "categories": categories,
            "matches": matches,
            "values": values,
            "score": score,
            "noise": noise,
            "has_matches": (
                has_matches and not noise
            )
        }

    def extract(self, document, prepared_html=None):

        passages = []

        for field in ("title", "description"):

            text = document.get(field)

            if text:

                passages.append(
                    self.analyze_passage({
                        "position": 0,
                        "type": field,
                        "section": "",
                        "text": text,
                        "html": None
                    }, field)
                )

        for passage in segment_text(
            document.get("content")
        ):

            passages.append(
                self.analyze_passage(
                    passage,
                    "content"
                )
            )

        full_content = document.get(
            "full_content"
        ) or ""

        if full_content:

            full_html = markdown_to_html(
                full_content
            )

            for passage in segment_html(full_html):

                passages.append(
                    self.analyze_passage(
                        passage,
                        "full_content"
                    )
                )

        if prepared_html:

            for passage in segment_html(
                prepared_html
            ):

                passages.append(
                    self.analyze_passage(
                        passage,
                        "html"
                    )
                )

        for passage in structured_passages(
            document
        ):

            passages.append(
                self.analyze_passage(
                    passage,
                    "structured"
                )
            )

        unique = {}

        for passage in passages:

            # Exact text grouping for presentation.
            # Preserve every occurrence and its context.
            key = passage["text"]

            origin = {
                "source": passage["source"],
                "position": passage["position"],
                "type": passage["type"],
                "section": passage["section"],
                "html": passage.get("html"),
                "structured_value": passage.get(
                    "structured_value"
                )
            }

            if key not in unique:

                passage["sources"] = [
                    passage["source"]
                ]

                passage["origins"] = [origin]

                passage["sections"] = [
                    passage["section"]
                ] if passage["section"] else []

                unique[key] = passage

            else:

                existing = unique[key]

                existing["origins"].append(origin)

                if passage["source"] not in existing["sources"]:

                    existing["sources"].append(
                        passage["source"]
                    )

                if (
                    passage["section"]
                    and passage["section"]
                    not in existing["sections"]
                ):

                    existing["sections"].append(
                        passage["section"]
                    )

                existing["context_concepts"] = sorted(
                    set(existing["context_concepts"])
                    | set(passage["context_concepts"])
                )

                existing["score"] = max(
                    existing["score"],
                    passage["score"]
                )

                existing["has_matches"] = (
                    existing["has_matches"]
                    or passage["has_matches"]
                )

                if not existing["html"]:

                    existing["html"] = passage["html"]

        result = list(unique.values())

        return {
            "total_passages": len(result),
            "passages_with_matches": sum(
                1 for passage in result
                if passage["has_matches"]
            ),
            "concepts": sorted({
                concept
                for passage in result
                if passage["has_matches"]
                for concept in passage["concepts"]
            }),
            "passages": result
        }
