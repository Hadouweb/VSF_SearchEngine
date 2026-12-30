"""Contrôle à exécuter dans engine. Ne journalise aucun identifiant de fiche."""
from collections import Counter
import json
from urllib.request import urlopen

from matching.communes import COMMUNES


def get(path):
    with urlopen("http://127.0.0.1:8017/api/" + path, timeout=60) as response:
        return json.load(response)


def check():
    data = get("vsf/revue?section=dossiers")
    if data["backend"] != "PostgreSQL / PostGIS":
        raise RuntimeError("Base Discovery non activée")
    records = data["records"]
    if not records or len(records) != len({r["id"] for r in records}):
        raise RuntimeError("Inventaire vide ou doublon")
    if get("search?family=dossier&limit=1")["estimatedTotalHits"] != len(records):
        raise RuntimeError("Inventaire SQL différent de la revue")
    point = next(r for r in records if r.get("lat") is not None and r.get("lon") is not None)
    if not get(f"search?family=dossier&lat={point['lat']}&lon={point['lon']}&radius=1")["hits"]:
        raise RuntimeError("Recherche géographique vide")
    print(data["backend"], data["date"], "zone complète" if data["zone"] else "zone partielle")
    for slug, (name, *_) in COMMUNES.items():
        counts = Counter(r["kind"] for r in records if r["slug"] == slug)
        print(name, counts["spot"], "spots,", counts["service"], "services, candidats inclus")


if __name__ == "__main__":
    check()
