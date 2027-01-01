"""Référence VSF et valeurs retenues par Discovery, sans écriture dans VSF."""
from matching import identite, pratique


USER_SCORE = 70
OSM_SCORE = 55
OSM_GPS_SCORE = 70
SOURCE_SCORES = {"osm": OSM_SCORE, "user": USER_SCORE}
SOURCE_COLUMNS = {
    "gps": "geom", "hours": "opening_hours", "pricing": "pricing_type",
    "height": "height_limit_m", "access": "access_type", "owner": "owner_spot_id",
    "subtype": "sub_type",
}
COMMON = ("description", "pricing", "charge", "capacity", "water", "electricity")
SERVICE = ("owner", "subtype")
EXTRA = {
    "wheelchair": "wheelchair", "conditional": "charge:conditional",
    "motorhomes": "capacity:caravans", "reservation": "reservation", "surface": "surface",
    "barrier": "barrier", "length": "maxlength", "width": "maxwidth", "weight": "maxweight",
    "shade": "shade", "potable": "drinking_water", "hot": "hot_water",
    "surcharge": "power_supply:fee", "output": "power_supply:output",
    "grey": "sanitary_dump_station:grey_water", "chemical": "sanitary_dump_station:chemical_toilet",
    "tables": "table_count", "covered": "covered", "waste": "waste",
}


def unknown(value):
    return isinstance(value, str) and value.strip().casefold() in ("unknown", "inconnu")


def blank(value):
    return value is None or unknown(value) or (isinstance(value, str) and not value.strip())


def present(value):
    return not blank(value) and (not isinstance(value, str) or
        value.strip().casefold() not in ("masked", "[masqué]"))


def default_origin(point):
    """Origine de création seulement. Le dernier éditeur ne décrit pas tous les champs."""
    creation = (point.get("fieldSources") or {}).get("existence")
    if creation:
        return "user" if "user" in creation else "osm" if "osm" in creation else None
    origin = point.get("origin")
    if origin == "osm" or (origin or "").startswith("osm_"):
        return "osm"
    if origin == "user" or point.get("creator") is True:
        return "user"
    return None


def field_origins(point, field):
    sources = point.get("fieldSources")
    if not sources or not point.get("kind"):
        return []
    column = point["kind"] + "_type" if field == "category" else SOURCE_COLUMNS.get(field, field)
    return sources.get(column, [])


def osm_field(point, field):
    sources = field_origins(point, field)
    return "osm" in sources if sources else default_origin(point) == "osm"


def reference(point, *, detailed=True):
    """Un champ lu vide ou inconnu vaut zéro. Une donnée non lue reste sans note."""
    fallback = default_origin(point)
    fields = {k: identite.current(point, k) for k in identite.FIELDS}
    if point.get("partial"):
        fields.pop("website")
    else:
        specific = pratique.SERVICE + SERVICE if point["kind"] == "service" else pratique.SPOT
        fields.update((k, point.get(k)) for k in COMMON + specific)
        tags = point.get("extra") or {}
        fields.update((field, tags.get(tag)) for field, tag in EXTRA.items())
        fields["address"] = next((tags.get(k) for k in ("addr:street", "addr:postcode", "addr:city", "city")
                                  if present(tags.get(k))), None)
    # L'export retire les NULL. Seules les colonnes exportées peuvent être
    # déclarées vides, jamais une clé OSM absente ou une capacité non lue.
    read = set()
    if detailed and not point.get("partial"):
        read.update(("name", "website", "description", "pricing", "charge"))
        read.update(pratique.SPOT if point["kind"] == "spot" else pratique.SERVICE + SERVICE)
    scores, origins = {}, {}
    for field, value in fields.items():
        if unknown(value) or (field in read and blank(value)):
            scores[field] = 0
            continue
        if not present(value):
            continue
        sources = field_origins(point, field)
        if sources:
            origins[field] = sorted(set(sources))
        # La géométrie OSM a sa propre note, y compris si l'origine est déduite.
        # Un même champ peut avoir plusieurs références. Aucun bonus de copie.
        scores[field] = max((OSM_GPS_SCORE if field == "gps" and s == "osm" else SOURCE_SCORES[s]
                             for s in sources or [fallback] if s in SOURCE_SCORES), default=None)
    # L'échelle native de score_confiance peut dépasser 100.
    scores["existence"] = point.get("score")
    if sources := field_origins(point, "existence"):
        origins["existence"] = sorted(set(sources))
    return dict(vsf=scores, origine=point.get("origin"), defaut=fallback, origines=origins, retenus={})


def retain(record, decisions):
    """Conserver les preuves du meilleur résultat sans les transformer en nouveau vote."""
    for field, d in decisions.items():
        if d["action"] not in ("ajouter", "modifier", "conserver") or d.get("implicite"):
            continue
        # Le résumé OSM au mois près est consultable mais n'est pas la
        # preuve du calendrier précis retenu par le moteur.
        used = d["valeurs"][:1] if field == "seasonal" else d["valeurs"]
        if not used or any(p["reserve"] for v in used for p in v["preuves"]):
            continue
        best = d["valeurs"][0]
        original = record["vsf"].get(field)
        if unknown(d.get("actuel")):
            original = 0
        if best.get("miroir") or (original is not None and best["score"] <= original):
            continue
        if d["action"] == "conserver" and all(
                p["source"]["type"] == "osm" for p in best["preuves"]
        ) and "osm" in record["origines"].get(field, [record["defaut"]]):
            continue
        refs = sorted({p["source"]["ref"] for p in best["preuves"] if p["source"].get("ref")})
        previous = record["retenus"].get(field)
        if previous and previous["valeur"] != d["proposition"]:
            # Deux groupes ne peuvent pas décider différemment pour la même fiche.
            record["retenus"].pop(field)
            record.setdefault("conflits", []).append(field)
        elif field not in record.get("conflits", ()) and (not previous or best["score"] > previous["score"]):
            record["retenus"][field] = dict(valeur=d["proposition"], score=best["score"],
                                             action=d["action"], refs=refs)
    # Un autre dossier peut avoir validé le montant sur cette même fiche.
    selected = record["retenus"]
    if "charge" in selected and ("pricing" in record.get("conflits", ())
                                 or selected.get("pricing", {}).get("valeur") in ("free", "included")):
        selected.pop("charge")
        record.setdefault("conflits", []).append("charge")


def index(groups, *, detailed=True):
    records = {}
    for group in groups:
        for p in [group["spot"], *group["neighbors"], *group["services"]]:
            if p:
                key = f'{p["kind"]}-{p["id"]}'
                if key not in records:
                    records[key] = reference(p, detailed=detailed)
        for target in group.get("moteur", ()):
            if target["id"]:
                retain(records[f'{target["nature"]}-{target["id"]}'], target["decisions"])
    return records


def add_zone(review):
    """Les points détaillés priment sur les lignes de voisinage, parfois incomplètes."""
    records = review["confiance"]
    for p in (review.get("nouveautes_dt") or {}).get("territoire", []):
        key = f'{p["kind"]}-{p["id"]}'
        if key not in records:
            records[key] = reference(dict(p, partial=True))


def track_changes(review, previous, previous_date=None):
    """Historique des notes dans le même instantané privé, jamais une source de votes."""
    for key, record in review["confiance"].items():
        old = previous.get(key, {})
        if old.get("origine") != record["origine"]:
            old = {}
        history = {}
        for field in sorted(record["vsf"].keys() | record["retenus"].keys()):
            score = record["vsf"].get(field)
            selected = record["retenus"].get(field, {})
            event = dict(initial=score, score=selected.get("score", score), refs=selected.get("refs", []))
            if field != "existence":
                event["sources"] = record["origines"].get(field, [])
            if event["score"] is None:
                continue
            events = old.get("historique", {}).get(field, [])
            if not events:
                # La référence initiale fait déjà partie du relevé. Ne dupliquer
                # son score qu'à partir du premier changement.
                prior = old.get("vsf", {}).get(field)
                if not selected and (prior is None or prior == score):
                    continue
                if prior is not None and previous_date:
                    events = [dict(initial=prior, score=prior, refs=[], date=previous_date)]
            if not events or any(events[-1].get(k) != v for k,v in event.items()):
                events = [*events[-9:], dict(event, date=review["meta"]["date"])]
            history[field] = events
        if history:
            record["historique"] = history
