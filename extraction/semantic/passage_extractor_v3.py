from extraction.semantic.passage_extractor import (
    PassageExtractor
)

from extraction.semantic.technical_blocks import (
    analyze_technical_block
)

from extraction.semantic.passage_grouping import (
    group_similar_passages
)

from extraction.semantic.entity_relations import (
    extract_structured_entities
)


PROTECTED_CATEGORIES = {
    "regulation",
    "safety",
    "identity",
    "location"
}


class PassageExtractorV3:

    def __init__(self):

        self.extractor = PassageExtractor()

    def extract(self, document, prepared_html=None):

        result = self.extractor.extract(
            document,
            prepared_html
        )

        passages = result["passages"]

        for passage in passages:

            passage["original_score"] = (
                passage["score"]
            )

            technical = analyze_technical_block(
                passage["text"]
            )

            passage["technical"] = technical

            if technical["technical"]:

                passage["score"] = min(
                    passage["score"],
                    3
                )

            passage["protected"] = bool(
                set(passage["categories"])
                & PROTECTED_CATEGORIES
            )

        groups = group_similar_passages(
            passages
        )

        return {
            **result,
            "version": 3,
            "groups": groups,
            "group_count": len(groups),
            "technical_passages": sum(
                passage["technical"]["technical"]
                for passage in passages
            ),
            "structured_entities": (
                extract_structured_entities(
                    document
                )
            )
        }

    def apply_domain_frequency(
        self,
        result,
        domain,
        frequency_model
    ):

        for passage in result["passages"]:

            frequency = frequency_model.classify(
                domain,
                passage["text"]
            )

            passage["domain_frequency"] = (
                frequency
            )

            if not frequency["repeated"]:
                continue

            if passage["protected"]:
                continue

            if passage["type"].startswith(
                "structured_"
            ):
                continue

            if passage.get("values"):
                continue

            passage["score"] = round(
                passage["score"] * 0.35,
                2
            )

        result["groups"] = (
            group_similar_passages(
                result["passages"]
            )
        )

        result["group_count"] = len(
            result["groups"]
        )

        return result
