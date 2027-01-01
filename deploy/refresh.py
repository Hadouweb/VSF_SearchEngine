"""Import du flux VSF de l’hôte. Le conteneur lit seulement la base privée Discovery."""
import os
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from matching import confiance
from matching.discoveries import discover
from matching.revue import build
from matching.revue_tarifs import with_decisions

CACHE = Path("/cache")


def publish_review(capture, review, cache):
    """Validate the PostgreSQL-dependent report before replacing any cached output."""
    from matching.communal_status import write_status
    with TemporaryDirectory(dir=cache) as folder:
        stage = Path(folder)
        write_status(review, stage)
        if "confiance" in review:
            old = cache / "review.json"
            try:
                previous = json.loads(old.read_bytes())
            except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
                previous = {}
            confiance.track_changes(review, previous.get("confiance", {}), previous.get("meta", {}).get("date"))
            del previous
        for name, data in (("production.json", capture), ("review.json", review)):
            (stage/name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        # Readers use the review's mtime as the cache invalidation signal.
        for name in ("production.json", "status.txt", "review.json"):
            (stage/name).replace(cache/name)


def refresh(stream):
    proofs = json.loads(Path("data/proofs.json").read_bytes())
    rows = map(json.loads, stream)
    meta = next(rows)
    points = []
    for row in rows:
        if "database" in row:
            zone = row
            break
        points.append(row)
    else:
        raise ValueError("Lecture de la zone absente")
    for record in (meta, zone):
        if (record.get("database") != os.environ["DISCOVERY_DATABASE"] or record.get("read_only") != "on"
                or record["date"] != meta["date"]):
            raise ValueError("Lecture de production invalide")
        record["source"] = "production"
    around = list(rows)
    if not points or {p["kind"] for p in around} != {"spot","service"}:
        raise ValueError("Lecture incomplète")
    capture = dict(meta=meta, points=points, **proofs)
    review = build(capture)
    candidates = discover(dict(meta=zone, points=around, bounds=proofs["bounds"]), review["groups"])
    enriched = with_decisions(review)
    if enriched["meta"].get("date_contours") and enriched["meta"]["date_contours"] != enriched["meta"].get("date_osm"):
        raise ValueError("Les contours et l’index OSM doivent provenir du même extrait")
    if "date_osm" not in enriched["meta"] or not enriched["meta"]["datatourisme"]["total"]:
        raise ValueError("Sources indisponibles")
    enriched["nouveautes_dt"] = candidates
    confiance.add_zone(enriched)
    publish_review(capture, enriched, CACHE)
    print(meta["date"], len(review["groups"]), "dossiers,", len(points), "références,",
          len(around), "voisins,", len(candidates["records"]), "lieux candidats")


if __name__ == "__main__":
    with gzip.GzipFile(fileobj=sys.stdin.buffer, mode="rb") as stream:
        refresh(stream)
