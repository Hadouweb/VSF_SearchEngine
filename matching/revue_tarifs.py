"""Décisions sur les preuves locales de Découvertes et des essais hors ligne."""
from collections import Counter, defaultdict
from datetime import date
import json

from fastapi import HTTPException
from matching import confiance, fiabilite, exploration, datatourisme
from matching.tarifs import CONFIG, analyse_group, source_for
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


def confirmed_facts(group, targets):
    """Reclasser seulement les observations qui ont servi à la décision finale."""
    facts = list(group["facts"])
    tags = Counter(group["tags"])
    for target in targets:
        for decision in target["decisions"].values():
            action = decision["action"]
            if len(decision["valeurs"]) != 1 or action not in ("ajouter", "conserver", "maintenir", "modifier"):
                continue
            choice = decision["valeurs"][0]
            if action == "conserver" and not decision.get("implicite") and choice["score"] < CONFIG["thresholds"]["confirm"]:
                continue
            archived = choice.get("archives", ()) if action == "conserver" else ()
            for proof in [*choice["preuves"], *archived]:
                index = proof["source"].get("observation")
                history = proof["source"].get("annee_passee")
                if index is None or (proof["reserve"] and not history):
                    continue
                fact = facts[index]
                if fact["tag"] not in ("enrich", "review", "correct", "restrict") or fact.get("indirect"):
                    continue
                tag = {"conserver":"confirm","maintenir":"maintained","modifier":"correct","ajouter":"enrich"}[action]
                tags[fact["tag"]] -= 1
                tags[tag] += 1
                if history:
                    facts[index] = dict(fact, tag=tag, documentaire=proof["valeur"],
                                        reason="Calendrier antérieur concordant, sans effet sur la confiance actuelle.")
                else:
                    facts[index] = dict(fact, tag=tag, reason=decision["motif"])
    return dict(group, facts=facts, tags=+tags)


def with_decisions(review, as_of=None):
    # Ne pas modifier le relevé mis en cache ni considérer un index manquant comme une confirmation.
    groups = review["groups"]
    detailed = review["meta"].get("detail_version") == 1
    try:
        stamp, objects = osm_index(groups)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        return {**review, "confiance": confiance.index(groups, detailed=detailed),
                "meta": {**review["meta"], "moteur_indisponible": exc.detail}}
    as_of = as_of or date.today()
    index = exploration.read_index()
    data = datatourisme.latest()
    enriched = []
    for group in groups:
        dt = datatourisme.match(group,data,source_for)
        group = {**group, "datatourisme":dt}
        targets = analyse_group(group, objects, as_of, practical=True, identity=True,
                                detailed=detailed)["cibles"]
        supported = [target for target in targets if any(
            decision["valeurs"] for decision in target["decisions"].values())]
        group = confirmed_facts(group, supported)
        enriched.append({**group, "moteur": supported, "fiabilite": fiabilite.evaluate(group, objects, as_of, index)})
    counts = {k:sum((g["datatourisme"] or {}).get("etat")==k for g in enriched)
              for k in ("rapproche","piste","absent")}
    return {**review, "groups": enriched, "confiance": confiance.index(enriched, detailed=detailed),
            "counts": Counter(k for g in enriched for k in g["tags"]),
            "meta": {**review["meta"],
            "datatourisme":dict(date=data[0],total=len(data[2]),**counts),
            "date_moteur": as_of.isoformat(), "date_osm": stamp, "fiabilite": fiabilite.compare(enriched)}}
