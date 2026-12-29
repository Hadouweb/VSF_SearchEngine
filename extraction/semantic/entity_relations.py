def local_name(value):

    return str(value).rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def extract_structured_entities(document):

    structured = document.get(
        "structured_data"
    ) or {}

    results = []

    def walk(node, path, parent_types=None):

        if isinstance(node, list):

            for index, item in enumerate(node):

                walk(
                    item,
                    path + [index],
                    parent_types
                )

            return

        if not isinstance(node, dict):
            return

        types = node.get("@type", [])

        if isinstance(types, str):
            types = [types]

        if not isinstance(types, list):
            types = []

        types = [
            local_name(value)
            for value in types
        ]

        properties = {}

        for field in [
            "name",
            "description",
            "address",
            "geo",
            "telephone",
            "email",
            "url",
            "openingHours",
            "openingHoursSpecification",
            "priceRange",
            "amenityFeature",
            "offers",
            "maximumAttendeeCapacity",
            "isAccessibleForFree",
            "identifier"
        ]:

            if field in node:

                properties[field] = node[field]

        if types and properties:

            results.append({
                "types": types,
                "parent_types": parent_types or [],
                "path": path,
                "entity_id": node.get("@id"),
                "properties": properties
            })

        next_parent = types or parent_types

        for key, value in node.items():

            if isinstance(value, (dict, list)):

                walk(
                    value,
                    path + [key],
                    next_parent
                )

    walk(structured, [])

    return results
