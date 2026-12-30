"""Import d'une lecture VSF cohérente, sans accès réseau depuis le conteneur."""
import os
import gzip
import json
from pathlib import Path
import sys

from matching.discoveries import discover
from matching.revue import build
from matching.revue_tarifs import with_decisions

CACHE = Path("/cache")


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
    if "date_osm" not in enriched["meta"] or not enriched["meta"]["datatourisme"]["total"]:
        raise ValueError("Sources indisponibles")
    enriched["nouveautes_dt"] = candidates
    for name, data in [("production", capture), ("review", enriched)]:
        path = CACHE / (name + ".tmp")
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",",":")), encoding="utf-8")
        path.replace(path.with_suffix(".json"))
    try:
        from matching.communal_status import write_status
        write_status(enriched,CACHE)
    except Exception as err:
        print("Bilan communal indisponible",type(err).__name__,file=sys.stderr)
    print(meta["date"], len(review["groups"]), "dossiers,", len(points), "références,",
          len(around), "voisins,", len(candidates["records"]), "lieux candidats")


if __name__ == "__main__":
    with gzip.GzipFile(fileobj=sys.stdin.buffer, mode="rb") as stream:
        refresh(stream)
