import json
import time
import math
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urldefrag

import extruct
from bs4 import BeautifulSoup
from w3lib.html import get_base_url


ROOT = Path(__file__).resolve().parents[1]

SYNTAXES = [
    "json-ld",
    "microdata",
    "rdfa",
    "opengraph",
    "microformat"
]


def normalize_url(value, base_url):

    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value:
        return None

    try:

        url = urljoin(base_url, value)
        url = urldefrag(url)[0]

        parsed = urlsplit(url)

        if parsed.scheme not in ("http", "https"):
            return None

        if not parsed.hostname:
            return None

        if parsed.username or parsed.password:
            return None

        return url

    except ValueError:
        return None


def clean_text(value):

    if value is None:
        return None

    text = " ".join(str(value).split())

    return text or None


def get_hostname(url):

    try:

        hostname = urlsplit(url).hostname or ""

        return hostname.lower().removeprefix("www.")

    except ValueError:

        return ""


def walk_objects(value):

    if isinstance(value, dict):

        yield value

        for child in value.values():
            yield from walk_objects(child)

    elif isinstance(value, list):

        for child in value:
            yield from walk_objects(child)


def get_types(obj):

    types = obj.get("@type", obj.get("type", []))

    if isinstance(types, str):
        types = [types]

    if not isinstance(types, list):
        return []

    return [
        str(value).rstrip("/").split("/")[-1]
        for value in types
    ]


def as_coordinate(value):

    try:

        number = float(
            str(value).strip().replace(",", ".")
        )

        if math.isfinite(number):
            return number

    except (TypeError, ValueError):
        pass

    return None


def extract_coordinates(structured_data):

    coordinates = []
    seen = set()

    for obj in walk_objects(structured_data):

        latitude = as_coordinate(
            obj.get("latitude")
        )

        longitude = as_coordinate(
            obj.get("longitude")
        )

        if latitude is None or longitude is None:
            continue

        if not -90 <= latitude <= 90:
            continue

        if not -180 <= longitude <= 180:
            continue

        key = (latitude, longitude)

        if key in seen:
            continue

        seen.add(key)

        coordinates.append({
            "latitude": latitude,
            "longitude": longitude,
            "source": "structured_data",
            "types": get_types(obj)
        })

    return coordinates


def extract_addresses(structured_data):

    addresses = []
    seen = set()

    for obj in walk_objects(structured_data):

        address = {
            "street_address": obj.get("streetAddress"),
            "locality": obj.get("addressLocality"),
            "postal_code": obj.get("postalCode"),
            "region": obj.get("addressRegion"),
            "country": obj.get("addressCountry")
        }

        if not any(address.values()):
            continue

        key = json.dumps(
            address,
            sort_keys=True,
            ensure_ascii=False
        )

        if key in seen:
            continue

        seen.add(key)
        addresses.append(address)

    return addresses


def extract_entities(structured_data):

    entities = []

    for obj in walk_objects(structured_data):

        types = get_types(obj)

        if not types:
            continue

        entity = {
            "types": types,
            "name": obj.get("name"),
            "description": obj.get("description"),
            "url": obj.get("url"),
            "telephone": obj.get("telephone"),
            "email": obj.get("email"),
            "opening_hours": obj.get("openingHours"),
            "opening_hours_specification": obj.get(
                "openingHoursSpecification"
            ),
            "price_range": obj.get("priceRange"),
            "offers": obj.get("offers"),
            "amenities": obj.get("amenityFeature"),
            "is_accessible_for_free": obj.get(
                "isAccessibleForFree"
            ),
            "identifier": obj.get("@id")
        }

        entities.append(entity)

    return entities


def extract_images(soup, structured_data, base_url):

    images = {}

    def add_image(value, **metadata):

        url = normalize_url(value, base_url)

        if not url:
            return

        if url not in images:

            images[url] = {
                "image_url": url,
                "alt_text": None,
                "caption": None,
                "credit": None,
                "license": None,
                "width": None,
                "height": None,
                "sources": []
            }

        image = images[url]

        source = metadata.pop("source", None)

        if source and source not in image["sources"]:
            image["sources"].append(source)

        for key, value in metadata.items():

            if value is not None and value != "":

                if image.get(key) is None:
                    image[key] = value

    for img in soup.find_all("img"):

        figure = img.find_parent("figure")
        caption = None

        if figure:

            figcaption = figure.find("figcaption")

            if figcaption:
                caption = clean_text(
                    figcaption.get_text(" ", strip=True)
                )

        candidates = [
            img.get("src"),
            img.get("data-src"),
            img.get("data-lazy-src"),
            img.get("data-original")
        ]

        for attribute in ("srcset", "data-srcset"):

            srcset = img.get(attribute, "")

            for candidate in srcset.split(","):

                parts = candidate.strip().split()

                if parts:
                    candidates.append(parts[0])

        for candidate in candidates:

            add_image(
                candidate,
                alt_text=clean_text(img.get("alt")),
                caption=caption,
                width=img.get("width"),
                height=img.get("height"),
                source="html_img"
            )

    for meta in soup.find_all("meta"):

        property_name = (
            meta.get("property")
            or meta.get("name")
            or ""
        ).lower()

        if property_name in (
            "og:image",
            "og:image:url",
            "og:image:secure_url",
            "twitter:image"
        ):

            add_image(
                meta.get("content"),
                source=property_name
            )

    for obj in walk_objects(structured_data):

        types = get_types(obj)

        if "ImageObject" in types:

            add_image(
                obj.get("contentUrl") or obj.get("url"),
                caption=obj.get("caption"),
                credit=(
                    obj.get("creditText")
                    or obj.get("copyrightNotice")
                ),
                license=obj.get("license"),
                width=obj.get("width"),
                height=obj.get("height"),
                source="schema_image_object"
            )

        for field in ("image", "thumbnailUrl"):

            values = obj.get(field, [])

            if isinstance(values, str):
                values = [values]

            if isinstance(values, list):

                for value in values:

                    if isinstance(value, str):

                        add_image(
                            value,
                            source="structured_data"
                        )

    return list(images.values())


def extract_links(soup, base_url, page_url):

    links = {}

    current_hostname = get_hostname(page_url)

    for anchor in soup.find_all("a", href=True):

        url = normalize_url(
            anchor.get("href"),
            base_url
        )

        if not url:
            continue

        if url not in links:

            links[url] = {
                "target_url": url,
                "anchor_text": clean_text(
                    anchor.get_text(" ", strip=True)
                ),
                "is_external": (
                    get_hostname(url) != current_hostname
                ),
                "rel": anchor.get("rel", [])
            }

    return list(links.values())


def extract_page_metadata(soup, base_url):

    metadata = {}

    for meta in soup.find_all("meta"):

        key = (
            meta.get("property")
            or meta.get("name")
            or meta.get("http-equiv")
        )

        value = meta.get("content")

        if key and value:

            metadata.setdefault(key, [])

            if value not in metadata[key]:
                metadata[key].append(value)

    canonical = None
    alternate_languages = []

    for link in soup.find_all("link", href=True):

        rel = link.get("rel", [])

        if isinstance(rel, str):
            rel = rel.split()

        rel = [value.lower() for value in rel]

        if "canonical" in rel:

            canonical = normalize_url(
                link.get("href"),
                base_url
            )

        if "alternate" in rel and link.get("hreflang"):

            alternate_languages.append({
                "language": link.get("hreflang"),
                "url": normalize_url(
                    link.get("href"),
                    base_url
                )
            })

    title = None

    if soup.title:
        title = clean_text(
            soup.title.get_text(" ", strip=True)
        )

    html = soup.find("html")

    return {
        "title": title,
        "language": html.get("lang") if html else None,
        "canonical_url": canonical,
        "alternate_languages": alternate_languages,
        "meta_tags": metadata
    }


def extract_structured_document(
    content: bytes,
    url: str
) -> dict:

    started = time.perf_counter()

    result = {
        "success": False,
        "url": url,
        "base_url": url,
        "structured_data": {},
        "page_metadata": {},
        "entities": [],
        "coordinates": [],
        "addresses": [],
        "images": [],
        "links": [],
        "warnings": [],
        "error": None,
        "extraction_duration_ms": 0
    }

    try:

        soup = BeautifulSoup(content, "lxml")

        html = str(soup)

        base_url = get_base_url(html, url)

        result["base_url"] = base_url

        structured_data = {}

        for syntax in SYNTAXES:

            try:

                extracted = extruct.extract(
                    html,
                    base_url=base_url,
                    syntaxes=[syntax],
                    uniform=True
                )

                structured_data[syntax] = extracted.get(
                    syntax,
                    []
                )

            except Exception as exc:

                structured_data[syntax] = []

                result["warnings"].append({
                    "syntax": syntax,
                    "error": str(exc)
                })

        result["structured_data"] = structured_data

        result["page_metadata"] = extract_page_metadata(
            soup,
            base_url
        )

        result["entities"] = extract_entities(
            structured_data
        )

        result["coordinates"] = extract_coordinates(
            structured_data
        )

        result["addresses"] = extract_addresses(
            structured_data
        )

        result["images"] = extract_images(
            soup,
            structured_data,
            base_url
        )

        result["links"] = extract_links(
            soup,
            base_url,
            url
        )

        result["success"] = True

    except Exception as exc:

        result["error"] = str(exc)

    finally:

        result["extraction_duration_ms"] = round(
            (time.perf_counter() - started) * 1000,
            2
        )

    return result


def test_extraction():

    html = """
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="utf-8">
        <title>Parking de test</title>

        <meta name="description"
              content="Aire de stationnement de test">

        <meta property="og:image"
              content="/images/parking.jpg">

        <link rel="canonical"
              href="https://example.com/parking">

        <link rel="alternate"
              hreflang="en"
              href="/en/parking">

        <script type="application/ld+json">
        {
            "@context": "https://schema.org",
            "@type": "Campground",
            "name": "Parking de test",
            "description": "Aire pour camping-cars",
            "isAccessibleForFree": true,
            "geo": {
                "@type": "GeoCoordinates",
                "latitude": 48.1234,
                "longitude": -3.1234
            },
            "address": {
                "@type": "PostalAddress",
                "streetAddress": "Rue de test",
                "addressLocality": "Commune de test",
                "postalCode": "22290",
                "addressCountry": "FR"
            },
            "image": {
                "@type": "ImageObject",
                "contentUrl": "/images/parking.jpg",
                "caption": "Vue du parking",
                "creditText": "Photographe de test",
                "license": "https://example.com/license"
            },
            "openingHours": "Mo-Su 00:00-23:59",
            "amenityFeature": [
                {
                    "@type": "LocationFeatureSpecification",
                    "name": "Drinking water",
                    "value": true
                }
            ]
        }
        </script>
    </head>

    <body>

        <h1>Parking de test</h1>

        <figure>
            <img src="/images/parking.jpg"
                 alt="Parking pour camping-cars"
                 width="1200"
                 height="800">
            <figcaption>Vue du parking</figcaption>
        </figure>

        <img src="/images/water.jpg"
             alt="Point eau potable">

        <a href="/services">Services disponibles</a>

        <a href="/documents/reglement.pdf">
            Reglement municipal
        </a>

        <a href="https://example.org/tourisme">
            Office de tourisme
        </a>

    </body>
    </html>
    """

    result = extract_structured_document(
        html.encode("utf-8"),
        "https://example.com/parking"
    )

    print("STRUCTURED EXTRACTION TEST")
    print("=" * 60)

    print("Success:", result["success"])
    print("Error:", result["error"])

    print("\nSTRUCTURED DATA")

    for syntax, values in result["structured_data"].items():
        print(f"{syntax}: {len(values)}")

    print("\nPAGE METADATA")
    print(json.dumps(
        result["page_metadata"],
        indent=2,
        ensure_ascii=False
    ))

    print("\nCOORDINATES")
    print(json.dumps(
        result["coordinates"],
        indent=2,
        ensure_ascii=False
    ))

    print("\nADDRESSES")
    print(json.dumps(
        result["addresses"],
        indent=2,
        ensure_ascii=False
    ))

    print("\nIMAGES")
    print(json.dumps(
        result["images"],
        indent=2,
        ensure_ascii=False
    ))

    print("\nLINKS")
    print(json.dumps(
        result["links"],
        indent=2,
        ensure_ascii=False
    ))

    print("\nSUMMARY")

    print("Entities:", len(result["entities"]))
    print("Coordinates:", len(result["coordinates"]))
    print("Addresses:", len(result["addresses"]))
    print("Images:", len(result["images"]))
    print("Links:", len(result["links"]))
    print("Warnings:", len(result["warnings"]))

    print(
        "Duration:",
        result["extraction_duration_ms"],
        "ms"
    )

    report = (
        ROOT
        / "benchmarks/results/structured_extraction_test.json"
    )

    report.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    report.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("\nReport:", report)

    assert result["success"], result["error"]
    assert result["structured_data"]["json-ld"]
    assert len(result["coordinates"]) == 1
    assert len(result["addresses"]) == 1
    assert len(result["images"]) == 2
    assert len(result["links"]) == 3

    assert (
        result["page_metadata"]["canonical_url"]
        == "https://example.com/parking"
    )

    print("\nALL TESTS PASSED")


if __name__ == "__main__":

    test_extraction()