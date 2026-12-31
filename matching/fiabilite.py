"""Fiabilité des fiches existantes dans la copie locale. Aucun score n'est écrit dans VSF."""
from collections import defaultdict
from datetime import date
import re

from matching.identite import archived_fields, SERVICES, SERVICE_TAGS
from matching.tarifs import source_for
from matching.exploration import supplement
from matching.datatourisme import proof as dt_proof

WEB = {"gestionnaire":25, "office":23, "organisme":20, "specialiste":16, "blog":9, "commentaire":4}
CAMPER = r"(?:campings?[ -]?cars?|vans? aménagés?|camper ?vans?|motorhomes?|reisemobile?)"
EXPLICIT = re.compile(
    rf"(?:emplacements?|forfait(?: journalier)?|accueil|aire d[eu]|places? réservées? aux|stationnement autorisé (?:aux|au))\s+{CAMPER}"
    rf"|{CAMPER} (?:pitch|admis|autorisés?)|(?:caravanes? (?:et|ou) |tentes? et ){CAMPER}", re.I)
EXCLUSION = re.compile(
    rf"(?:interdit(?:e)? aux|aucun|pas de|sans accès pour les)\s+{CAMPER}\b|{CAMPER} (?:non admis|interdits?|non autorisés?)\b", re.I)
NIGHT = re.compile(r"tarif emplacement \(nuitée\)|stationnement autorisé à la nuitée|parking space for camper vans", re.I)
PERMANENT = re.compile(r"ferm(?:é|ée|eture) définitive?ment|fermeture définitive|définitivement fermé", re.I)
LIMITED = re.compile(r"\b(?:nuit|jour|journée|sauf|entre|pendant|été|hiver|de \d+|du \d+|20\d\d)\b",re.I)
OSM_KEYS = ("name","tourism","amenity","motorhome","motorhomes","motor_vehicle","vehicle","access","caravans",
            "disused","abandoned","motorcar","access:conditional","motorhome:conditional",
            "capacity","parking","fee","sanitary_dump_station","drinking_water","power_supply","shower","toilets")


def freshness(stamp, today):
    """Âge du relevé documentaire ou de la révision OSM, pas de l'autorisation."""
    if not stamp:
        return 0
    days = (today-date.fromisoformat(stamp[:10])).days
    return 0 if days < 0 else 10 if days <= 90 else 7 if days <= 365 else 4 if days <= 730 else 1


def osm_proof(point, obj, host):
    service = point["kind"] == "service"
    tags = obj["tags"]
    shared = service and (obj["mode"]=="indice" or obj["key"]==(host or {}).get("originId"))
    prefix = SERVICE_TAGS.get(point["type"], point["type"])+":" if shared else ""
    access = tags.get(prefix+"access")
    vehicle = tags.get("motorhome") or tags.get("motorhomes")
    negative = caution = ""
    if obj["mode"]=="ancien":
        osm, usage, message = 0, 0, "Ancienne fonction OSM"
        caution = "Fonction disparue d’OSM, à contrôler sur place"
    elif service:
        osm = 12 if shared else 18 + (2 if access else 0)
        usage = 30 if access in ("yes","public") else 24 if access=="customers" else 14 if shared else 18
        message = "Équipement signalé sur le lieu" if shared else "Équipement cartographié séparément"
        if access in ("yes","public"):
            message += " · accès public"
        elif access=="customers":
            message += " · réservé aux clients"
    else:
        osm = {"parking_cc":18,"camp_site":15,"rest_area":10,"parking":4}.get(obj["category"], 3)
        osm += min(2, sum(bool(tags.get(k)) for k in ("name","capacity","fee","website")))
        if vehicle in ("yes","designated","permissive"):
            usage, message = 30, "Usage camping-car explicite dans OSM"
        elif obj["category"]=="parking_cc":
            usage, message = 22, "Aire spécialisée dans OSM"
        elif obj["category"]=="camp_site":
            usage, message = 8, "Camping, accueil des camping-cars à établir"
        else:
            usage, message = 0, "Aucun usage camping-car explicite dans OSM"
    if obj["mode"]!="ancien":
        if not shared and (tags.get("abandoned")=="yes" or tags.get("disused")=="yes"):
            negative = "Équipement ou lieu explicitement hors service dans OSM"
        elif tags.get(prefix+"access:conditional") or not service and tags.get("motorhome:conditional"):
            caution = "Accès conditionnel dans OSM, vérifier les exceptions"
        elif not service and vehicle=="no":
            negative = "Camping-cars explicitement interdits dans OSM"
        elif not service and tags.get("motor_vehicle")=="no" and not vehicle:
            negative = "Accès des véhicules à moteur interdit dans OSM"
        elif access=="no":
            negative = "Accès interdit dans OSM"
        elif access=="private":
            caution = "Accès privé, autorisation à vérifier"
        if negative or caution:
            usage = 0
    keys = [k for k in tags if k.startswith(prefix)] if shared else list(OSM_KEYS)
    if shared:
        keys.append(prefix[:-1])
    excerpt = " · ".join(f"{k}={tags[k]}" for k in keys if k in tags)
    return dict(ref=obj["key"], url="https://www.openstreetmap.org/"+obj["key"].replace(":","/"),
                origine="osm", date=obj["ts"], extrait=excerpt or obj["category"], motif=message,
                osm=osm, web=0, usage=usage, exclusion=negative, reserve=caution, fiable=bool(osm))


def spot_use(doc, facts):
    title, criteria, _ = archived_fields(doc.get("hash"))
    text = " · ".join(filter(None,[title,criteria,doc["extrait"]]))
    negative = next((f for f in facts if f["champ"]=="Exclusion" and EXCLUSION.search(str(f["documentaire"]))
                     and not LIMITED.search(str(f["documentaire"]))), None)
    if negative:
        return 0,"Exclusion documentée",negative["extrait"],str(negative["documentaire"])
    for sentence in re.split(r"[.!?\n]", doc["extrait"]):
        if re.match(r"^(?:description )?(?:parking |stationnement |accès )?(?:interdit aux camping[ -]?cars?|réservé (?:uniquement )?aux voitures)\s*$",
                    sentence.strip(), re.I):
            return 0,"Usage incompatible",sentence.strip(),"Stationnement interdit aux camping-cars"
    for regex,points,reason in (
            (EXPLICIT,30,"Accueil de véhicules de loisirs mentionné"),
            (NIGHT,25,"Stationnement ou nuitée documenté"),
            (re.compile(CAMPER, re.I),12,"Mention de camping-car sans preuve suffisante de stationnement")):
        m = regex.search(text)
        if m:
            extract = text[max(0,m.start()-65):m.end()+90]
            if EXCLUSION.search(extract):
                return 0,"Restriction à vérifier",extract,""
            return points,reason,extract,""
    return 0,"Lieu identifié, usage van à préciser",text[:200],""


def web_proofs(group, point):
    service = point["kind"]=="service"
    facts = defaultdict(list)
    for f in group["facts"]:
        ref = f["metier"]["cible"]
        if ref["type"]!=point["kind"] or f["tag"] in ("near","history","delete"):
            continue
        if service and (ref["id"]!=point["id"] or ref["fonction"] not in (point["type"],None)
                        or point["id"] in f["indirect"]):
            continue
        facts[f["document"]].append(f)
    for doc in group["docs"]:
        selected = facts[doc["id"]]
        source, family = source_for(doc["url"])
        if service:
            if not selected:
                continue
            linked = point["linked"]
            best = next((f for f in selected if f["champ"]==SERVICES.get(point["type"])), selected[0])
            usage, message, excerpt = 24, "Présence de l’équipement documentée", best["extrait"]
            negative = ""
        else:
            linked = group["strong"]
            usage, message, excerpt, negative = spot_use(doc, selected)
        closed = next((f for f in selected if f["champ"] in ("Fermeture", "Indisponibilité")
                       and PERMANENT.search(str(f["documentaire"]))),None)
        if closed:
            usage, message, excerpt, negative = 0, "Fermeture documentée", closed["extrait"], "Fermeture définitive"
        if not linked:
            message, usage, negative = "Rapprochement incertain, usage non attribué", 0, ""
        authority = 0 if group.get("info", {}).get("gps_alert") else WEB.get(source, 0)
        yield dict(ref=f"D{doc['id']}", url=doc["url"], origine=family, date=doc["date"],
                   extrait=excerpt, motif=message, osm=0, web=authority if linked else min(5,authority),
                   usage=usage if authority else 0, exclusion=negative if authority else "",
                   reserve="", fiable=linked and bool(authority), empreinte=doc.get("hash"))


def score(point, proofs, today):
    # Le meilleur appui par critère, puis une seule confirmation par famille et contenu.
    parts = dict(osm=0, web=0, usage=0, confirmation=0, actualite=0)
    families, hashes = set(), set()
    for p in proofs:
        p["apports"] = {}
        p["actualite"] = freshness(p["date"],today) if p["fiable"] else 0
    for key in ("osm","web","usage","actualite"):
        if proofs:
            best = max(proofs, key=lambda p:p[key])
            if best[key]:
                parts[key] = best["apports"][key] = best[key]
    for p in sorted(proofs,key=lambda p:(-p["usage"],-p["web"])):
        digest = p.get("empreinte")
        if not p["fiable"] or p["origine"] in families or digest and digest in hashes:
            continue
        families.add(p["origine"])
        if digest:
            hashes.add(digest)
        bonus = {2:10,3:5}.get(len(families),0)
        if bonus:
            parts["confirmation"] += bonus
            p["apports"]["confirmation"] = bonus
    negative = next((p["exclusion"] for p in proofs if p["exclusion"]), "")
    caution = next((p["reserve"] for p in proofs if p["reserve"]), "")
    penalty = 40 if negative else 15 if caution else 0
    value = max(0,sum(parts.values())-penalty)
    if negative and parts["usage"]>=20:
        level, reason = "contradictoire", "Une interdiction contredit un usage documenté"
    elif negative:
        level, reason = "suppression", "Incompatibilité explicite à vérifier avant toute suppression"
    elif caution or not parts["usage"] or value < 50:
        level, reason = "documenter", "Rechercher une preuve d’accès ou d’usage propre à cette fiche"
    elif value>=75 and parts["usage"]>=20 and len(families)>=2:
        level, reason = "fiable", "Usage étayé par des sources concordantes"
    else:
        level, reason = "probable", "Indices favorables, confirmation complémentaire utile"
    if point["kind"]=="service" and point.get("access")=="customers":
        reason += " · Réservé aux clients selon VSF"
    return dict(id=point["id"], kind=point["kind"], historique=point.get("score"), score=value,
                niveau=level, motif=reason, detail=parts, penalite=penalty, alerte=negative or caution,
                origines=len(families), sources=proofs)


def evaluate(group, objects, today, index=None):
    direct = {f["metier"]["cible"]["id"] for f in group["facts"]
              if f["metier"]["cible"]["type"]=="service" and f["tag"] not in ("near","delete","history")}
    points = [s for s in group["services"] if s["linked"] or s["id"] in direct]
    if group["spot"]:
        points.insert(0,group["spot"])
    results = []
    for p in points:
        proofs = [osm_proof(p,obj,group["spot"]) for obj in objects.get((p["kind"],p["id"]),[])]
        proofs.extend(web_proofs(group,p))
        status, evidence = supplement(group,p,index or {})
        result = score(p,proofs,today)
        if status:
            status["avant"] = result["score"]
            if evidence:
                result = score(p,[evidence,*proofs],today)
            result["exploration"] = status
        dt = group.get("datatourisme")
        if dt:
            source = dt_proof(dt,group,p)
            before = result["score"]
            if source:
                result = score(p,[source,*result["sources"]],today)
                if status:
                    result["exploration"] = status
            result["datatourisme"] = dict(avant=before,etat=dt["etat"] if source else "absent")
        results.append(result)
    return results


def compare(groups):
    """Rangs ex æquo par nature. Deux échelles différentes ne se soustraient pas."""
    summary = {"dossiers":len(groups), "rapproches":sum(bool(g["fiabilite"]) for g in groups)}
    for kind in ("spot","service"):
        rows = [r for g in groups for r in g["fiabilite"] if r["kind"]==kind]
        summary[kind] = {"total":len(rows)}
        for key in ("historique","score"):
            values = sorted((r[key] for r in rows if r[key] is not None),reverse=True)
            ranks = {v:i+1 for i,v in reversed(list(enumerate(values)))} if len(set(values))>1 else {}
            summary[kind][key] = dict(min=min(values,default=None),max=max(values,default=None),n=len(values))
            for r in rows:
                r["rang_"+key] = ranks.get(r[key])
    return summary
