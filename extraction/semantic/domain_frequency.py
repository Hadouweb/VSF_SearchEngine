import hashlib

from collections import Counter, defaultdict

from extraction.semantic.passage_grouping import (
    presentation_key
)


def fingerprint(text):

    normalized = presentation_key(text)

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


class DomainFrequency:

    def __init__(self):

        self.document_counts = Counter()

        self.block_counts = defaultdict(Counter)

    def register_document(self, domain, passages):

        self.document_counts[domain] += 1

        fingerprints = {
            fingerprint(passage["text"])
            for passage in passages
            if passage.get("text")
        }

        self.block_counts[domain].update(
            fingerprints
        )

    def get_frequency(self, domain, text):

        total = self.document_counts[domain]

        count = self.block_counts[domain][
            fingerprint(text)
        ]

        return {
            "document_count": count,
            "domain_documents": total,
            "frequency": (
                count / total
                if total else 0
            )
        }

    def classify(self, domain, text):

        result = self.get_frequency(
            domain,
            text
        )

        repeated = (
            result["domain_documents"] >= 10
            and result["document_count"] >= 5
            and result["frequency"] >= 0.30
        )

        return {
            **result,
            "repeated": repeated
        }
