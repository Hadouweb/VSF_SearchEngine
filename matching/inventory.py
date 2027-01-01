"""Un dossier par (nature, id) VSF. Lecture de la base privée et des preuves locales."""
from collections import defaultdict
from datetime import date
import json
from storage.document_repository import iter_documents
from crawler.versions import translated_documents

from matching import communal_status, pilot_urls, apports, confiance, proximite
from matching import datatourisme as dt, exploration, fiabilite, identite, tarifs
from matching.service_evidence import distance_m
from matching.territoire import COMMUNES, locate
from osm_bretagne.routes import connect


def key(p):
    return p["kind"], p["id"]


def points(review):
    # Le relevé détaillé prévaut sur la ligne de voisinage. Une même fiche
    # peut appartenir à plusieurs dossiers et n'apparaît qu'une fois.
    zone = (review.get("nouveautes_dt") or {}).get("territoire", [])
    items = {key(p): dict(p, originId=p.get("osm"), partial=True) for p in zone}
    for g in review["groups"]:
        for p in [g["spot"], *g["neighbors"], *g["services"]]:
            if p and locate(p):
                items[key(p)] = dict(p, partial=False)
    return {k:dict(p, slug=slug) for k,p in items.items() if (slug:=locate(p))}


def osm_sources(items):
    result = defaultdict(list)
    with connect() as db:
        for k, point in items.items():
            origin = str(point.get("originId") or "")
            rows = db.execute("""SELECT DISTINCT i.key,i.mode,i.version,i.ts,i.tags,i.category,i.lat,i.lon
                FROM items i WHERE i.id IN (SELECT item FROM links WHERE kind=%s AND vsf_id=%s)
                OR (i.key=%s AND i.kind=%s AND (i.kind='spot' OR i.category=%s)) ORDER BY i.key, i.category, i.mode""",
                (*k, origin, point["kind"], point["type"]))
            for row in rows:
                if point["kind"] == "service" and row["category"] != point["type"]:
                    continue
                if origin.startswith(("way:", "node:", "relation:")) and origin != row["key"]:
                    continue
                result[k].append(dict(dict(row), tags=json.loads(row["tags"])))
    return result


def web_index():
    """Lire les documents en flux, y compris les pages sans dossier associé."""
    result = defaultdict(list)
    for doc in iter_documents():
        doc_id = doc['id']
        title = doc.get("title") or ""
        if not title:
            continue
        positions = doc.get("coordinates") or []
        towns = {identite.name_key(a.get("locality") or "") for a in doc.get("addresses") or []}
        coords = [dict(lat=v.get("latitude"), lon=v.get("longitude")) for v in positions
                  if isinstance(v.get("latitude"), (int,float)) and isinstance(v.get("longitude"), (int,float))]
        located = [(locate(v),v) for v in coords]
        for slug, (city, _, _) in COMMUNES.items():
            in_town = identite.name_key(city) in towns
            here = [v for slug_id,v in located if slug_id==slug]
            if not here and not in_town:
                continue
            result[slug].append((identite.name_key(title), here, len(coords),
                dict(id=doc_id, url=doc["url"], lang=doc.get("language"), date=(doc.get("extracted_at") or "")[:10],
                     hash=doc.get("raw_hash"), extrait=title[:180])))
    # Les pistes issues du corpus brut ne doivent pas réintroduire les traductions.
    for slug, entries in result.items():
        excluded = translated_documents(row[3] for row in entries)
        result[slug] = [row for row in entries if row[3]["url"] not in excluded]
    return result


def web_matches(p, index, spots=()):
    name = identite.name_key(p.get("name") or "")
    specific = len(name)>=6 and name not in dt.GENERIC | {"toilettes","toilettespubliques","eaupotable"}
    for title, positions, total, doc in index.get(p["slug"], []):
        distance = min((distance_m(p["lat"],p["lon"],pos) for pos in positions), default=None)
        if not (specific and name in title) and (distance is None or distance>proximite.LIMIT_M):
            continue
        if distance is not None and distance>300:
            continue
        # Le corpus brut contient aussi des pages de loisirs et de commerces.
        spot_doc = any(term in title for term in ("camping", "parking", "stationnement", "airede", "airedaccueil"))
        confirmed = (spot_doc and p["kind"]=="spot" and total==1 and distance is not None
                     and not proximite.check(positions[0],p,spots) and tarifs.source_for(doc["url"])[0]!="inconnu")
        # Ne pas réattribuer au parking une fiche de camping via le corpus brut.
        if (confirmed and p.get("type") == "Parking" and spots
                and identite.camping_from_docs(positions, spots, COMMUNES[p["slug"]][0], [doc])):
            continue
        yield doc, confirmed, distance


def references(groups):
    refs = defaultdict(list)
    for group in groups:
        if group.get("info", {}).get("gps_alert"):
            continue
        if group["strong"] and group["spot"]:
            refs[key(group["spot"])].append(group)
        for p in group["services"]:
            if p["linked"] or any(f["metier"]["cible"]["type"]=="service"
                                  and f["metier"]["cible"]["id"]==p["id"]
                                  and f["tag"] not in ("near","history","delete") and p["id"] not in f["indirect"]
                                  for f in group["facts"]):
                refs[key(p)].append(group)
    return refs


def dossier(p, parent, groups, osm, catalog, web, today, explorations, assigned=(), *, detailed=True, spots=()):
    k = key(p)
    city = COMMUNES[p["slug"]][0]
    spot = p if p["kind"]=="spot" else parent
    info = dict(groupe=0, categorie="Correspondance forte", commune=city, source="",
                nom=(spot or p).get("name") or "", latitude=(spot or p)["lat"], longitude=(spot or p)["lon"])
    group = dict(info=info, strong=True, docs=[], facts=[], spot=spot, services=[], neighbors=spots)
    if p["kind"]=="service":
        # Même un service isolé doit pouvoir lire son objet OSM. Le catalogue
        # du lieu ne lui est attribué que via owner et un équipement explicite.
        group["services"] = [dict(p, linked=True)]
    evidence, hints = {}, []
    for g in groups:
        target = p if p["kind"]=="spot" else next(s for s in g["services"] if s["id"]==p["id"])
        for src in fiabilite.web_proofs(g,target):
            evidence[src["ref"]] = dict(src,channel="web")
        _, supplement = exploration.supplement(g,target,explorations)
        if supplement:
            evidence[supplement["ref"]] = dict(supplement,channel="web")
        # L'extension de rayon appartient au rapprochement de chaque document.
        group["docs"].extend(dict(doc, gps_extended=bool(g["info"].get("gps_extended"))) for doc in g["docs"])
        for f in g["facts"]:
            ref = f["metier"]["cible"]
            if ref["type"]==p["kind"] and ref["id"]==p["id"] and f["tag"] not in ("near","history","delete"):
                if p["kind"]=="spot" or (target["linked"] and p["id"] not in f["indirect"]):
                    group["facts"].append(f)
    for doc, confirmed, distance in web_matches(p, web, spots):
        if "D"+str(doc["id"]) in evidence:
            continue
        proof = next(fiabilite.web_proofs(dict(group, docs=[doc]),p),None) if confirmed else None
        if proof:
            evidence[proof["ref"]] = dict(proof,channel="web")
        else:
            reason = f"Document à {round(distance)} m" if distance is not None else "Nom et commune proches"
            hints.append(dict(url=doc["url"], ref="D"+str(doc["id"]), extrait=doc["extrait"],
                              date=doc["date"], motif=reason+", identité à confirmer"))
    if spot and info["nom"] and spot["slug"]==p["slug"]:
        info["source"] = next((v["url"] for v in evidence.values() if v["fiable"]), "")
        record = dt.match(group, catalog, tarifs.source_for)
        proof = dt.proof(record,group,dict(p,linked=True))
        if proof and proof["fiable"]:
            group["datatourisme"] = record
            evidence[proof["ref"]] = dict(proof,channel="dt")
        elif proof:
            hints.append(proof)
    for obj in osm:
        proof = fiabilite.osm_proof(p,obj,spot)
        evidence[proof["ref"]] = dict(proof,channel="osm")
    result = fiabilite.score(p,list(evidence.values()),today)
    analysis = tarifs.analyse_group(group,{k:osm},today,practical=True,identity=True,detailed=detailed,
                                     pilot=(k,list(apports.evidence(assigned,today))))
    target = next(t for t in analysis["cibles"] if (t["nature"],t["id"])==k)
    choices = {}
    for field,d in target["decisions"].items():
        if not d["valeurs"]:
            continue
        if p["partial"] and field not in ("name","gps","category") and d["action"] != "attendre":
            d.update(action="arbitrer", motif="Champ VSF non lu dans le relevé de zone", proposition=None)
        choices[field] = dict(action=d["action"], motif=d["motif"], actuel=d["actuel"],
                              proposition=d["proposition"], score_vsf=d["score_vsf"],
                              valeurs=[dict(valeur=v["valeur"],score=v["score"],
                                            refs=sorted({x["source"]["ref"] for x in v["preuves"]}))
                                       for v in d["valeurs"]])
        if d.get("implicite") and not p["partial"]:
            choices[field]["implicite"] = True
    confidence = confiance.reference(p, detailed=detailed)
    confiance.retain(confidence, target["decisions"])
    contributions=list(apports.results(target["decisions"],p["partial"]))
    # Comparer la même fiche et les mêmes sources sans les pages du pilote.
    if any(item["status"]=="new" for item in contributions):
        before=tarifs.analyse_group(group,{k:osm},today,practical=True,identity=True,detailed=detailed)
        baseline=next(t["decisions"] for t in before["cibles"] if (t["nature"],t["id"])==k)
        for item in contributions:
            if item["status"]!="new":
                continue
            field=item["field"]
            old=baseline.get(field,{"action":"sans_preuve"})
            if old["action"]=="ajouter" and tarifs.value_key(field,old["proposition"])==tarifs.value_key(field,item["value"]):
                item.update(previous=True,label="Ajout déjà proposé hors Exploration")
    # Isoler les ajouts dus aux mairies des propositions déjà portées par le reste du pilote.
    if any(f["municipal"] and f["status"]=="new" for f in contributions):
        others=[pair for pair in assigned if not pair[0].get("municipal")]
        before=tarifs.analyse_group(group,{k:osm},today,practical=True,identity=True,detailed=detailed,
                                    pilot=(k,list(apports.evidence(others,today))))
        decisions=next(t["decisions"] for t in before["cibles"] if (t["nature"],t["id"])==k)
        for f in contributions:
            if f["municipal"] and f["status"]=="new":
                old=decisions.get(f["field"],{})
                f["previousMunicipal"]=old.get("action")=="ajouter" and (
                    tarifs.value_key(f["field"],old["proposition"])==tarifs.value_key(f["field"],f["value"]))
    return dict(kind=p["kind"], id=p["id"], type=p["type"], name=p.get("name"), slug=p["slug"],
                lat=p["lat"], lon=p["lon"], owner=p.get("owner"), partial=p["partial"],
                contributions=contributions, confiance=confidence,
                groups=[g["info"]["groupe"] for g in groups], decisions=choices,
                score=result["score"], niveau=result["niveau"], motif=result["motif"],
                alerte=result["alerte"], detail=result["detail"], penalite=result["penalite"],
                sources=list(evidence.values()), pistes=hints[:5])


def build(review):
    items = points(review)
    refs = references(review["groups"])
    osm = osm_sources(items)
    catalog = dt.latest()
    web = web_index()
    explorations = exploration.read_index()
    today = date.fromisoformat(review["meta"]["date"][:10])
    directory = pilot_urls.catalog(set())
    assigned = apports.assign(items,directory["pages"])
    spots = [p for p in items.values() if p["kind"]=="spot"]
    records = []
    for k,p in items.items():
        parent = items.get(("spot",p.get("owner")))
        records.append(dossier(p,parent,refs[k],osm[k],catalog,web or {},today,explorations,assigned[k],
                               detailed=review["meta"].get("detail_version") == 1, spots=spots))
    has_municipal=any(page.get("municipal") for page in directory["pages"])
    analysed=bool(directory["pages"]) and all("facts" in page for page in directory["pages"])
    zone = "territoire" in (review.get("nouveautes_dt") or {})
    stats = communal_status.summary(records,zone,review["meta"]["date"])
    if analysed and web is not None and catalog[0]:
        stats["exploration"]=communal_status.breakdown(records)
        if has_municipal:
            stats["municipal"]=communal_status.breakdown(records,municipal=True)
    return dict(stats=stats,
                date=review["meta"]["date"], osm=review["meta"].get("date_osm"), dt=catalog[0],
                zone=zone, web=web is not None,
                communes={slug:label for slug,(label,_,_) in COMMUNES.items()},
                records=records)
