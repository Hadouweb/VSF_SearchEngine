from extraction.semantic.value_detector import detect_values

from extraction.semantic.context_rules import contextualize

from extraction.semantic.entity_roles import classify_entities

from extraction.semantic.truncated_passages import (
    find_truncated_descriptions
)


import unittest
from extraction.semantic.passage_extractor import PassageExtractor
from extraction.semantic.markdown_cleaner import markdown_to_html
from extraction.semantic.segmenter import segment_html


class SemanticTests(unittest.TestCase):
    def test_multilingual_passages(self):
        engine = PassageExtractor()
        for text in ("12 Stellplätze", "Picknick-Platz Wassersäule Stromsäule",
                     "Stationnement gratuit, limite à 24 heures.", "Tarif : 4,80 euros par nuit.",
                     "Hauteur maximale : 2,10 mètres.", "Stationnement réglementé par arrêté municipal."):
            with self.subTest(text=text):
                self.assertTrue(engine.extract({"content": text})["passages"])
        html = markdown_to_html("[Facebook](https://example.com/camping-car)")
        self.assertEqual([p["text"] for p in segment_html(html)], ["Facebook"])

    def test_context_and_values(self):
        cases = [
            ("Parking area for 6", "capacity_candidate"),
            ("April 1st", "date"),
            ("15th June", "date"),
            ("1. April", "date"),
            ("1er juillet", "date"),
            ("Toussaint", "calendar_reference"),
            ("3,5 t", "weight"),
            ("100 L", "water_volume_candidate"),
            ("16 A", "electric_current_candidate")
        ]

        for text, expected in cases:

            values = detect_values(text)


            assert expected in {
                value["type"] for value in values
            }, text


        assert not detect_values(
            "https://example.com/share?url=https%3A"
        )


        flags = contextualize({
            "text": "Duree de stationnement",
            "concepts": ["maximum_stay"],
            "values": []
        })

        assert "stay_duration_unspecified" in flags


        flags = contextualize({
            "text": "Pas d'eau potable",
            "concepts": ["drinking_water"],
            "values": []
        })

        assert "negation_marker" in flags


        entities = classify_entities({
            "title": "Aire municipale de test",
            "structured_data": {
                "json-ld": [
                    {
                        "@type": "Campground",
                        "name": "Aire municipale de test",
                        "address": {
                            "streetAddress": "Rue du port"
                        }
                    },
                    {
                        "@type": "Organization",
                        "name": "Office de tourisme",
                        "address": {
                            "streetAddress": "Rue de la mairie"
                        }
                    }
                ]
            }
        })

        assert entities[0]["role"] == "main_place_candidate"

        assert entities[1]["role"] == "organization_candidate"


        prefix = (
            "Aire municipale situee au bord de la riviere "
            "avec plusieurs emplacements disponibles"
        )

        links = find_truncated_descriptions([
            {"text": prefix + "..."},
            {"text": prefix + " et une borne de services."}
        ])

        assert links == {0: 1}
