"""Décisions sur les preuves locales de Découvertes et des essais hors ligne."""
from collections import defaultdict
from datetime import date
import json

from fastapi import HTTPException
from matching import fiabilite, exploration, datatourisme
from matching.tarifs import analyse_group, source_for
from osm_bretagne.routes import connect, meta


def osm_index(groups):
    wanted = {(p["kind"], p["id"]) for g in groups for p in [g["spot"], *g["services"]] if p}
    objects = defaultdict(list)
    with connect() as db:
        stamp = meta(db)["date"]
        for row in db.execute("""SELECT DISTINCT l.kind,l.vsf_id,i.key,i.mode,i.version,i.ts,i.tags,
            i.category,i.lat,i.lon
            FROM links l JOIN items i ON l.item=i.id
            ORDER BY i.key"""):
            key = row["kind"], row["vsf_id"]
            if key in wanted:
                objects[key].append(dict(dict(row), tags=json.loads(row["tags"])))
    return stamp, objects


def with_decisions(review, as_of=None):
    # Ne pas modifier le relevé mis en cache ni considérer un index manquant comme une confirmation.
    groups = review["groups"]
    try:
        stamp, objects = osm_index(groups)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        return {**review, "meta": {**review["meta"], "moteur_indisponible": exc.detail}}
    as_of = as_of or date.today()
    index = exploration.read_index()
    data = datatourisme.latest()
    enriched = []
    for group in groups:
        dt = datatourisme.match(group,data,source_for)
        group = {**group, "datatourisme":dt}
        targets = analyse_group(group, objects, as_of, practical=True, identity=True)["cibles"]
        supported = [target for target in targets if any(
            decision["valeurs"] for decision in target["decisions"].values())]
        enriched.append({**group, "moteur": supported, "fiabilite": fiabilite.evaluate(group, objects, as_of, index)})
    counts = {k:sum((g["datatourisme"] or {}).get("etat")==k for g in enriched)
              for k in ("rapproche","piste","absent")}
    return {**review, "groups": enriched, "meta": {**review["meta"],
            "datatourisme":dict(date=data[0],total=len(data[2]),**counts),
            "date_moteur": as_of.isoformat(), "date_osm": stamp, "fiabilite": fiabilite.compare(enriched)}}
