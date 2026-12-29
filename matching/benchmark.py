import sqlite3
import json
import math
import re
import time
import unicodedata
import requests

from pathlib import Path
from difflib import SequenceMatcher
from urllib.parse import urlsplit
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "database"

if not __package__:
    import sys
    sys.path.insert(0, str(ROOT))
from matching import vsf_reader
DOC_DB = DATA / "documents.db"

MEILI = "http://127.0.0.1:7700"

BOUNDS = (48.0, 49.0, -3.8, -1.9)

GENERIC = set("""
parking aire repos camping car cc nature
eau potable water toilettes toilet toilets
table pique nique picnic trash poubelle
douche shower vidange dump electricite
antenne mobile stationnement du de des
la le les un une au aux en
""".split())


def readonly(path):
    c = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True
    )
    c.row_factory = sqlite3.Row
    return c


def normalize(value):
    value = unicodedata.normalize(
        "NFKD", str(value or "").lower()
    )
    value = "".join(
        c for c in value
        if not unicodedata.combining(c)
    )
    return " ".join(
        re.findall(r"[a-z0-9]+", value)
    )


def significant(value):
    return [
        w for w in normalize(value).split()
        if w not in GENERIC and len(w) > 2
    ]


def parse_json(value, default):
    try:
        return json.loads(value or "")
    except (ValueError, TypeError):
        return default


def hostname(url):
    try:
        return (urlsplit(url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def canonical_url(url):
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https"):
            return ""
        host = hostname(url)
        return host + p.path.rstrip("/")
    except ValueError:
        return ""


def distance_m(lat1, lon1, lat2, lon2):
    a = math.radians(lat2 - lat1)
    b = math.radians(lon2 - lon1)

    h = (
        math.sin(a / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(b / 2) ** 2
    )

    return 6371000 * 2 * math.asin(
        math.sqrt(min(1, h))
    )


def initialize(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS matches (
            target_type TEXT NOT NULL,
            target_id INTEGER NOT NULL,
            target_name TEXT,
            document_id INTEGER NOT NULL,
            document_title TEXT,
            source_url TEXT,
            score REAL,
            confidence TEXT,
            distance_m REAL,
            reasons_json TEXT,
            excerpt TEXT,
            PRIMARY KEY (
                target_type, target_id, document_id
            )
        );

        CREATE INDEX IF NOT EXISTS idx_matches_score
        ON matches(score DESC);

        CREATE INDEX IF NOT EXISTS idx_matches_document
        ON matches(document_id);
    """)


def load_places(c):
    places = []

    for table, kind in [
        ("spots", "spot"),
        ("services", "service")
    ]:
        rows = c.execute(
            f"""
            SELECT *
            FROM {table}
            WHERE lat BETWEEN ? AND ?
            AND lon BETWEEN ? AND ?
            """,
            BOUNDS
        )

        for row in rows:
            p = vsf_reader.normalize_terms(dict(row), kind)
            p["target_type"] = kind
            raw = parse_json(p.get("raw"), {})

            p["city"] = (
                raw.get("city")
                or raw.get("addr:city")
                or raw.get("nearest_place_name")
                or ""
            )

            p["name_normalized"] = normalize(p["name"])
            p["tokens"] = significant(p["name"])
            places.append(p)

    return places


def load_documents(c):
    documents = {}

    for row in c.execute("""
        SELECT id, document_json
        FROM documents
    """):
        doc = parse_json(row["document_json"], {})

        if not doc:
            continue

        doc["id"] = row["id"]
        doc["normalized_title"] = normalize(doc.get("title"))
        doc["normalized_content"] = normalize(
            doc.get("content") or doc.get("full_content")
        )
        documents[row["id"]] = doc

    return documents


def excerpt(doc, place):
    content = doc.get("content") or doc.get("full_content") or ""

    if not content:
        return ""

    sentences = re.split(r"(?<=[.!?])\s+|\n+", content)
    tokens = place["tokens"]

    ranked = sorted(
        sentences,
        key=lambda s: sum(
            t in normalize(s).split()
            for t in tokens
        ),
        reverse=True
    )

    if not ranked:
        return ""

    return " ".join(ranked[:3])[:1000]


def score_match(place, doc):
    score = 0
    reasons = []
    distance = None

    title = doc["normalized_title"]
    content = doc["normalized_content"]
    name = place["name_normalized"]
    tokens = place["tokens"]
    city = normalize(place["city"])

    name_evidence = False
    exact_url = False

    if tokens and name:
        similarity = SequenceMatcher(
            None, name, title
        ).ratio()

        if re.search(r"\b" + re.escape(name) + r"\b", title):
            score += 40
            reasons.append("exact_name_in_title")
            name_evidence = True

        elif similarity >= 0.75:
            score += 30
            reasons.append("similar_title")
            name_evidence = True

        elif re.search(r"\b" + re.escape(name) + r"\b", content):
            score += 25
            reasons.append("exact_name_in_content")
            name_evidence = True

        else:
            title_tokens = set(title.split())
            overlap = len(
                set(tokens) & title_tokens
            ) / len(set(tokens))

            if overlap == 1:
                score += 20
                reasons.append("name_tokens_in_title")
                name_evidence = True

    if city and re.search(
        r"\b" + re.escape(city) + r"\b",
        title + " " + content
    ):
        score += 15
        reasons.append("locality_present")

    source_url = canonical_url(doc.get("url"))
    place_url = canonical_url(place.get("website"))

    if source_url and place_url and source_url == place_url:
        score += 35
        exact_url = True
        reasons.append("exact_website_url")

    elif (
        hostname(place.get("website"))
        and hostname(place.get("website"))
        == hostname(doc.get("url"))
    ):
        score += 5
        reasons.append("same_website_domain")

    distances = []

    for coord in doc.get("coordinates") or []:
        try:
            lat = float(coord.get("latitude", coord.get("lat")))
            lon = float(coord.get("longitude", coord.get("lon")))

            if -90 <= lat <= 90 and -180 <= lon <= 180:
                distances.append(distance_m(
                    place["lat"], place["lon"], lat, lon
                ))
        except (ValueError, TypeError, AttributeError):
            continue

    if distances:
        distance = min(distances)

        if distance <= 30:
            score += 40
            reasons.append("coordinates_within_30m")
        elif distance <= 100:
            score += 30
            reasons.append("coordinates_within_100m")
        elif distance <= 300:
            score += 15
            reasons.append("coordinates_within_300m")

    score = min(100, score)

    if score < 25:
        return None

    corroborated = (
        distance is not None and distance <= 100
    ) or "locality_present" in reasons or exact_url

    if score >= 70 and name_evidence and corroborated:
        confidence = "high"
    elif score >= 45:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "score": score,
        "confidence": confidence,
        "distance_m": distance,
        "reasons": reasons
    }


def search_candidates(session, place):
    queries = set()

    if place["tokens"]:
        queries.add(place["name"])

        if place["city"]:
            queries.add(
                place["name"] + " " + str(place["city"])
            )

    if place.get("website"):
        host = hostname(place["website"])
        if host:
            queries.add(host)

    ids = set()

    for query in sorted(queries):
        response = session.post(
            MEILI + "/indexes/documents/search",
            json={
                "q": query,
                "limit": 25,
                "attributesToRetrieve": ["id"]
            },
            timeout=30
        )
        response.raise_for_status()

        for hit in response.json().get("hits", []):
            ids.add(int(hit["id"]))

    return ids


def main():
    start = time.monotonic()

    vsf = vsf_reader.connect()
    source = readonly(DOC_DB)
    run = vsf_reader.new_run_directory("matching_v1")
    print("Output:", run)
    output = sqlite3.connect(run / "matching.db")

    initialize(output)

    places = load_places(vsf)
    documents = load_documents(source)

    print("Places:", len(places), flush=True)
    print("Documents:", len(documents), flush=True)

    geographic_docs = [
        doc for doc in documents.values()
        if doc.get("coordinates")
    ]

    print(
        "Documents with coordinates:",
        len(geographic_docs),
        flush=True
    )

    counters = Counter()
    matched_places = set()
    matched_documents = set()

    session = requests.Session()


    for i, place in enumerate(places, 1):

        candidate_ids = search_candidates(session, place)

        # Include geographically close documents even
        # when the place has no distinctive name.
        for doc in geographic_docs:
            for coord in doc.get("coordinates") or []:
                try:
                    lat = float(coord.get("latitude", coord.get("lat")))
                    lon = float(coord.get("longitude", coord.get("lon")))

                    if (
                        abs(lat - place["lat"]) < 0.004
                        and abs(lon - place["lon"]) < 0.006
                    ):
                        candidate_ids.add(doc["id"])
                        break
                except (ValueError, TypeError, AttributeError):
                    continue

        for doc_id in candidate_ids:
            doc = documents.get(doc_id)

            if not doc:
                continue

            match = score_match(place, doc)

            if not match:
                continue

            output.execute("""
                INSERT OR REPLACE INTO matches
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                place["target_type"],
                place["id"],
                place["name"],
                doc_id,
                doc.get("title"),
                doc.get("url"),
                match["score"],
                match["confidence"],
                match["distance_m"],
                json.dumps(match["reasons"]),
                excerpt(doc, place)
            ))

            counters[match["confidence"]] += 1

            matched_places.add((
                place["target_type"], place["id"]
            ))

            matched_documents.add(doc_id)

        if i % 100 == 0:
            output.commit()

            elapsed = time.monotonic() - start
            rate = i / max(elapsed, 0.001)
            remaining = (len(places) - i) / rate

            print(
                f"{i}/{len(places)} | "
                f"matches={sum(counters.values())} | "
                f"rate={rate:.1f}/s | "
                f"ETA={remaining / 60:.1f} min",
                flush=True
            )

    output.commit()

    report = {
        "places_analyzed": len(places),
        "documents_available": len(documents),
        "documents_with_coordinates": len(geographic_docs),
        "places_with_candidates": len(matched_places),
        "spots_with_candidates": sum(
            k == "spot" for k, _ in matched_places
        ),
        "services_with_candidates": sum(
            k == "service" for k, _ in matched_places
        ),
        "documents_matched": len(matched_documents),
        "candidate_matches": dict(counters),
        "duration_seconds": round(time.monotonic() - start, 2)
    }

    report_path = run / "matching_v1.json"

    report_path.parent.mkdir(parents=True, exist_ok=True)

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8"
    )

    print(json.dumps(report, indent=2))

    output.close()
    vsf.close()
    source.close()


if __name__ == "__main__":
    main()
