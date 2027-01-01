"""Décisions sur les preuves locales de Découvertes et des essais hors ligne."""
from collections import Counter, defaultdict
from datetime import date
import json

from fastapi import HTTPException
from matching import confiance, fiabilite, exploration, datatourisme
from matching import tarifs, pratique
from matching.tarifs import CONFIG, analyse_group, source_for, indicative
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
            if action == "attendre":
                for option in decision["valeurs"]:
                    for proof in option["preuves"]:
                        idx = proof["source"].get("fact_index")
                        if idx is not None and facts[idx]["tag"] in ("review","enrich","correct","restrict","service"):
                            tags[facts[idx]["tag"]] -= 1
                            tags["pending"] += 1
                            facts[idx] = dict(facts[idx], tag="pending", reason=decision["motif"])
                continue
            for choice in [decision, *decision["valeurs"]]:
                for proof in choice.get("remplacees", ()):
                    idx = proof["source"].get("observation")
                    if idx is not None and facts[idx]["tag"] in ("review", "enrich", "correct", "restrict"):
                        tags[facts[idx]["tag"]] -= 1
                        tags["archive"] += 1
                        original = proof["source"].get("valeur_origine", proof["valeur"])
                        facts[idx] = dict(facts[idx], tag="archive", documentaire=original,
                                          reason="Une information plus récente est disponible pour ce champ.")
            if not decision["valeurs"] or action not in ("ajouter", "conserver", "maintenir", "modifier"):
                continue
            choice = decision["valeurs"][0]
            if action == "conserver" and not decision.get("implicite") and choice["score"] < CONFIG["thresholds"]["confirm"]:
                continue
            archived = choice.get("archives", ()) if action == "conserver" else ()
            for proof in [*choice["preuves"], *archived]:
                index = proof["source"].get("observation")
                if index is None and proof.get("champ") == "pricing" and action == "maintenir":
                    idx = proof["source"].get("fact_index")
                    if idx is not None and facts[idx]["champ"] in tarifs.WEB_FEES:
                        index = idx
                history = proof["source"].get("annee_passee")
                if index is None or (proof["reserve"] and not history):
                    continue
                fact = facts[index]
                if fact["tag"] not in ("enrich", "review", "correct", "restrict") or fact.get("indirect"):
                    continue
                tag = {"conserver":"confirm","maintenir":"maintained","modifier":"correct","ajouter":"enrich"}[action]
                tags[fact["tag"]] -= 1
                tags[tag] += 1
                if proof["source"].get("reconduction") and proof["valeur"] == pratique.IMPLICIT["seasonal"]:
                    facts[index] = dict(fact, tag=tag, documentaire=proof["valeur"]+" "+proof["source"]["validite"],
                                        reason=decision["motif"])
                elif history:
                    facts[index] = dict(fact, tag=tag, documentaire=proof["valeur"],
                                        reason="Calendrier antérieur concordant, sans effet sur la confiance actuelle.")
                else:
                    facts[index] = dict(fact, tag=tag, reason=decision["motif"])
    return dict(group, facts=facts, tags=+tags)


def document_scores(group, as_of):
    """Noter aussi les extraits exclus du rapprochement, sans les réintroduire."""
    alert = group["info"].get("gps_alert")
    location = 0 if alert else 20 if group["strong"] or not group["spot"] else 10
    facts = []
    for index, fact in enumerate(group["facts"]):
        pairs = tarifs.web_values(fact) + pratique.web_values(fact)
        # Un montant peut aussi impliquer « payant ». Noter le montant affiché.
        field, value = pairs[-1][:2] if pairs else ("context", fact["documentaire"])
        if fact["champ"].startswith("Capacité"):
            field = "capacity"
        ref = fact["metier"]["cible"]
        place = 0 if ref["statut"] in ("historique", "voisin", "indirect") else location
        rating = indicative(field, value, source_for(fact["url"])[0], place, as_of, fact.get("extrait"))
        facts.append(dict(fact, fact_index=index, indicative=rating))
    docs = [dict(d, gps_rating=indicative("gps", "", source_for(d["url"])[0], location, as_of))
            if d.get("lat") is not None and d.get("lon") is not None else d for d in group["docs"]]
    dt = group.get("datatourisme")
    if dt and dt.get("fields"):
        place = location if dt["etat"] == "rapproche" else 0
        ratings = {k:indicative(k, v, "organisme", place, as_of) for k,v in dt["fields"].items()}
        ratings["context"] = indicative("context", "", "organisme", place, as_of)
        dt = dict(dt, ratings=ratings)
    return dict(group, facts=facts, docs=docs, datatourisme=dt)


def with_decisions(review, as_of=None):
    # Ne pas modifier le relevé mis en cache ni considérer un index manquant comme une confirmation.
    groups = review["groups"]
    detailed = review["meta"].get("detail_version") == 1
    as_of = as_of or date.today()
    try:
        stamp, objects = osm_index(groups)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        return {**review, "groups": [document_scores(g, as_of) for g in groups],
                "confiance": confiance.index(groups, detailed=detailed),
                "meta": {**review["meta"], "moteur_indisponible": exc.detail}}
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
        group = confirmed_facts(document_scores(group, as_of), supported)
        enriched.append({**group, "moteur": supported, "fiabilite": fiabilite.evaluate(group, objects, as_of, index)})
    counts = {k:sum((g["datatourisme"] or {}).get("etat")==k for g in enriched)
              for k in ("rapproche","piste","absent")}
    return {**review, "groups": enriched, "confiance": confiance.index(enriched, detailed=detailed),
            "counts": Counter(k for g in enriched for k in g["tags"]),
            "meta": {**review["meta"],
            "osm_ratings": {k:indicative(k, "", "osm", 20, as_of) for k in ("gps", "context")},
            "dt_rating": indicative("context", "", "organisme", 0, as_of),
            "datatourisme":dict(date=data[0],total=len(data[2]),**counts),
            "date_moteur": as_of.isoformat(), "date_osm": stamp, "fiabilite": fiabilite.compare(enriched)}}
