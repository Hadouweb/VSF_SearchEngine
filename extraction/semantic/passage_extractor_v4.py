from extraction.semantic.passage_extractor_v3 import (
    PassageExtractorV3
)

from extraction.semantic.value_detector_v4 import (
    detect_values
)

from extraction.semantic.context_rules import (
    contextualize
)

from extraction.semantic.entity_roles import (
    classify_entities
)

from extraction.semantic.truncated_passages import (
    find_truncated_descriptions
)

from extraction.semantic.concept_matcher import normalize


def compact_values(values):

    result = []

    current_spans = {
        (v["start"], v["end"])
        for v in values
        if v["type"] == "electric_current_candidate"
    }

    for value in values:

        span = (value["start"], value["end"])

        if (
            value["type"] == "electric_power"
            and span in current_spans
        ):
            continue

        result.append(value)

    return result


class PassageExtractorV4:

    def __init__(self):

        self.extractor = PassageExtractorV3()

    def extract(self, document, prepared_html=None):

        result = self.extractor.extract(
            document,
            prepared_html
        )

        return self.enrich(result, document)

    def enrich(self, result, document):

        passages = result["passages"]

        entities = classify_entities(document)

        truncated = find_truncated_descriptions(
            passages
        )

        for index, passage in enumerate(passages):

            passage["passage_id"] = index

            passage["v3_score"] = passage["score"]

            passage["values"] = compact_values(
                detect_values(passage["text"])
            )

            passage["context_flags"] = contextualize(
                passage
            )

            passage["visibility"] = "normal"

            passage["visibility_reasons"] = []

            if passage["values"] and not passage.get("noise"):
                passage["has_matches"] = True

            if index in truncated:

                passage["visibility"] = "secondary"

                passage["visibility_reasons"].append(
                    "truncated_description"
                )

                passage["complete_passage_id"] = (
                    truncated[index]
                )

            if passage.get("noise"):

                passage["visibility"] = "secondary"

                passage["visibility_reasons"].append(
                    "interface_noise"
                )

            if passage.get("technical", {}).get(
                "technical"
            ):

                passage["visibility"] = "secondary"

                passage["visibility_reasons"].append(
                    "technical_block"
                )

            if passage.get("context_flags"):

                passage["requires_review"] = True

            else:

                passage["requires_review"] = False

        for short_id, complete_id in truncated.items():

            short = passages[short_id]

            complete = passages[complete_id]

            complete["score"] = max(
                complete["score"],
                short["score"] + 1
            )

            complete["has_matches"] = (
                complete["has_matches"]
                or short["has_matches"]
            )

        result["version"] = 4

        result["structured_entities"] = entities

        result["truncated_count"] = len(truncated)

        result["contextualized_passages"] = sum(
            bool(p["context_flags"])
            for p in passages
        )

        result["secondary_passages"] = sum(
            p["visibility"] == "secondary"
            for p in passages
        )

        result["passages_with_matches"] = sum(
            p["has_matches"]
            for p in passages
        )

        result["concepts"] = sorted({
            concept
            for passage in passages
            if passage["has_matches"]
            for concept in passage["concepts"]
        })

        # V3 groups may contain stale ranking information.
        # The compact view uses passages directly.
        result.pop("groups", None)

        return result

    def compact(self, result):

        passages = []

        for passage in result["passages"]:

            if not passage["has_matches"]:
                continue

            if passage["visibility"] != "normal":
                continue

            passages.append({
                "id": passage["passage_id"],
                "text": passage["text"],
                "score": passage["score"],
                "sections": passage.get("sections", []),
                "concepts": passage["concepts"],
                "values": passage["values"],
                "flags": passage["context_flags"],
                "sources": passage.get("sources", [])
            })

        passages.sort(
            key=lambda p: -p["score"]
        )

        return {
            "version": 4,
            "document_id": result.get("document_id"),
            "title": result.get("title"),
            "url": result.get("url"),
            "domain": result.get("domain"),
            "entities": result["structured_entities"],
            "passages": passages,
            "statistics": {
                "total_passages": result["total_passages"],
                "candidate_passages": result["passages_with_matches"],
                "visible_passages": len(passages),
                "secondary_passages": result["secondary_passages"],
                "truncated_descriptions": result["truncated_count"],
                "contextualized_passages": result["contextualized_passages"]
            }
        }
