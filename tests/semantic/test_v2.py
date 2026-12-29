from extraction.semantic.concept_matcher import ConceptMatcher

from extraction.semantic.value_detector import detect_values

from extraction.semantic.markdown_cleaner import visible_text


matcher = ConceptMatcher()

tests = [

    "12 Stellpl\u00e4tze",

    "Picknick-Platz Wassers\u00e4ule Stroms\u00e4ule",

    "Stationnement gratuit, limite a 24 heures.",

    "Tarif : 4,80 euros par nuit.",

    "Hauteur maximale : 2,10 m\u00e8tres.",

    "Stationnement est reglemente par arrete municipal.",

    "https://facebook.com/share?url=https%3A%2F%2Fcamping-car"
]


for text in tests:

    print("\nTEXT:", text)

    print(
        "CONCEPTS:",
        matcher.summarize(text)["concepts"]
    )

    print("VALUES:", detect_values(text))


print("\nMARKDOWN TEST")

print(
    visible_text(
        "[Facebook](https://example.com/camping-car)"
    )
)
