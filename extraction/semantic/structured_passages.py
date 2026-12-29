def structured_passages(document):

    passages = []

    def add(text, kind, section, data):

        if not text:
            return

        passages.append({
            "position": len(passages) + 1,
            "type": kind,
            "section": section,
            "text": text,
            "html": None,
            "structured_value": data
        })

    for address in document.get("addresses") or []:

        if not isinstance(address, dict):
            continue

        parts = [
            address.get("street_address"),
            address.get("postal_code"),
            address.get("locality"),
            address.get("region"),
            address.get("country")
        ]

        text = ", ".join(
            str(part) for part in parts if part
        )

        add(
            text,
            "structured_address",
            "Structured data > Address",
            address
        )

    for coordinates in document.get("coordinates") or []:

        if not isinstance(coordinates, dict):
            continue

        lat = coordinates.get(
            "latitude",
            coordinates.get("lat")
        )

        lon = coordinates.get(
            "longitude",
            coordinates.get("lon")
        )

        if lat is None or lon is None:
            continue

        add(
            f"{lat}, {lon}",
            "structured_coordinates",
            "Structured data > Coordinates",
            coordinates
        )

    for entity in document.get("entities") or []:

        if not isinstance(entity, dict):
            continue

        name = entity.get("name")

        if isinstance(name, str):

            add(
                name,
                "structured_entity",
                "Structured data > Entity",
                entity
            )

    return passages
