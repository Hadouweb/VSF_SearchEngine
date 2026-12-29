from extraction.semantic.concept_matcher import normalize

from extraction.semantic.entity_relations import (
    extract_structured_entities
)


PLACE_TYPES = {
    "campground",
    "parkingfacility",
    "touristattraction",
    "place",
    "civicstructure",
    "publictoilet",
    "touristdestination",
    "park",
    "beach",
    "localbusiness"
}

PUBLISHER_TYPES = {
    "organization",
    "governmentorganization",
    "touristinformationcenter",
    "newsmediaorganization",
    "person"
}

NAVIGATION_TYPES = {
    "webpage",
    "website",
    "breadcrumblist",
    "listitem",
    "sitenavigationelement",
    "imageobject"
}


def classify_entities(document):

    entities = extract_structured_entities(document)

    title = normalize(document.get("title") or "")

    for entity in entities:

        types = {
            normalize(t)
            for t in entity["types"]
        }

        properties = entity["properties"]

        name = properties.get("name")

        normalized_name = (
            normalize(name)
            if isinstance(name, str)
            else ""
        )

        path = {
            str(part).lower()
            for part in entity.get("path", [])
        }

        role = "unknown"

        if path.intersection(
            {"publisher", "author", "copyrightHolder".lower()}
        ):
            role = "publisher_candidate"

        elif types.intersection(NAVIGATION_TYPES):
            role = "document_metadata"

        elif types.intersection(PUBLISHER_TYPES):
            role = "organization_candidate"

        elif types.intersection(PLACE_TYPES):

            if (
                normalized_name
                and normalized_name in title
            ):
                role = "main_place_candidate"

            else:
                role = "other_place_candidate"

        entity["role"] = role

    return entities
