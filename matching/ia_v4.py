"""V4 : ne soumettre que les écarts par champ, en gardant les sources du dossier ensemble."""
import re
from pathlib import Path
from urllib.parse import urlsplit

PROMPT = (Path(__file__).resolve().parents[1] / "config/prompt_luna_v4.txt").read_text(encoding="utf-8").strip()

# Garder les arbitrages archivés des spots quand leurs entrées restent identiques.
SERVICE_PROMPT = re.sub(r"maxstay [^.]+\. ", "", PROMPT).replace(
    "hours = ouverture,", "hours = horaires et restrictions horaires explicites du service,")

# Les clés sont aussi les identifiants de lignes dans la matrice Découvertes.
SPOT = {
    "Tarif de nuit":"charge", "Forfait camping-car":"charge", "Forfait journalier":"charge",
    "Prix anglais":"charge", "Tarif traduit":"charge", "Stationnement gratuit":"pricing",
    "Stationnement":"pricing", "Stationnement saisonnier":"pricing",
    "Places camping-cars":"motorhomes", "Durée de stationnement":"maxstay",
    "Durée indiquée":"maxstay", "Durée autorisée":"maxstay", "Séjour maximal":"maxstay",
    "Ouverture 24 h/24":"hours", "Ouverture":"hours", "Fermeture":"hours",
    "Fermeture de nuit du terrain":"hours", "Dates d’ouverture":"seasonal",
    "Ouverture annuelle":"seasonal", "Téléphone":"phone", "Adresse":"address",
    "Site web":"website", "Longueur maximale":"length", "Hauteur maximale":"height",
    "Accès":"barrier", "Réservation":"reservation", "Restriction nocturne":"overnight",
    "Configuration":"description", "Description":"description", "Identité":"proposal",
    "Accès camping-car":"barrier", "Exclusion":"barrier", "Zone bleue":"maxstay",
    "Travaux":"restriction", "Indisponibilité":"restriction", "Tolérance de débordement":"restriction",
}
SERVICE = {
    "Tarif électricité":"charge", "Tarif vidange":"charge", "Électricité · prix":"charge",
    "Électricité · prises":"sockets", "Électricité · bornes":"sockets",
    "Potabilité":"potable", "Vidange · nature":"dumpType", "Période de la borne":"seasonal",
    "Borne 24 h/24":"hours", "Tarif de la borne":"charge", "Forfait borne":"charge",
    "Tables":"tables", "Abri":"covered", "WC déportés":"proposal",
    "Disponibilité · Eau":"restriction", "Disponibilité · Électricité":"restriction",
}
TAGS = dict(charge="charge", pricing="fee", capacity="capacity", hours="opening_hours",
            maxstay="maxstay", seasonal="seasonal", overnight="motorhome:overnight",
            height="maxheight", length="maxlength", reservation="reservation", website="website",
            description="description", potable="drinking_water", hot="hot_water", tables="table_count",
            covered="covered", grey="sanitary_dump_station:grey_water",
            chemical="sanitary_dump_station:chemical_toilet", output="power_supply:output")
SPECIFIC = {"water":("potable","hot"), "electricity":("output",), "dump":("grey","chemical"),
            "shower":("hot",), "picnic_table":("tables","covered")}


def field_of(f, target):
    label, ref = f["champ"], f["metier"]["cible"]
    if target["nature"] == "spot":
        if ref["type"] != "spot":
            return None
        if label == "Nuitée":
            return "charge" if re.search(r"€|EUR", str(f["documentaire"]), re.I) else "overnight"
        if label.startswith("Capacité"):
            return "capacity"
        if label.startswith("Stationnement "):
            return "pricing"
        return SPOT.get(label)
    if SPOT.get(label) == "maxstay":
        return None
    kind = target["fonction"]
    if ref["type"] != "service" or ref["fonction"] not in (kind, None):
        return None
    if ref["id"] and ref["id"] != target["id"]:
        return None
    if f["tag"] == "history" and target["statut"] != "retiré":
        return None
    if not ref["fonction"] and kind not in ("water","dump","electricity"):
        return None
    if target["id"] in f["indirect"]:
        return None
    return SERVICE.get(label) or ("proposal" if ref["fonction"] == kind else None)


def normal(key, val):
    s = str(val).strip().lower()
    if key == "pricing":
        return {"yes":"paid","no":"free","stationnement gratuit":"free","gratuit":"free"}.get(s,s)
    if key == "hours" and s in ("ouverture 24/24","24/24","24/7"):
        return "24/7"
    if key == "charge":
        return s.replace("€","eur").replace(",",".").replace(" ","")
    if key == "website":
        return s.removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")
    return s


def address_gain(current, proposed):
    words = lambda text: set(re.findall(r"\w+", text.casefold()))
    return not current or words(current) < words(proposed)


def excerpt(text, service, kind, fields):
    # Écarter les menus et listes de prestations sans perdre les dates ni les contradictions.
    if not service:
        text = re.sub(r"\b(?:Equipements|Équipements|Activités)\b.*?(?=\b(?:Services|Tarifs|Capacité|Périodes|Ouverture|Terrain fermé|Durée|Stationnement)\b|$)", "… ", text)
        text = re.sub(r"\b(?:Borne (?:eau|électricité)|Douche|Vidange des eaux usées|Branchements électriques|WC|Poubelle/container)\b", "", text)
    text = " ".join(text.split())
    if len(text) <= 600:
        return text
    terms = [r"fermé|fermée|closed|geschlossen|non garanti|unsecured|ungesichert"]
    if service:
        terms += [dict(water=r"eau|water|wasser", electricity=r"électri|electri|strom|prise",
                       dump=r"vidange|eaux|wastewater|drain|abwasser", shower=r"douche|shower|dusche",
                       toilets=r"toilet|wc").get(kind,kind), r"borne|potable|accès|barrière"]
    if "charge" in fields or "pricing" in fields:
        terms += [r"camping.car.{0,30}€|€|gratuit|free|kostenlos|payant"]
    if "capacity" in fields:
        terms += [r"\d+ (?:emplacements?|places?|pitch|stellpl)|capacit"]
    if any(k in fields for k in ("hours","maxstay","seasonal","overnight")):
        terms += [r"ouvert|opening|öffnung|durée|nuitée|maximum|24/24|20\d\d|maximal"]
    windows = []
    for m in re.finditer("|".join(terms),text,re.I):
        start,end = max(0,m.start()-65), min(len(text),m.end()+80)
        if windows and start<=windows[-1][1]:
            windows[-1][1] = end
        else:
            windows.append([start,end])
    return " […] ".join(text[a:b] for a,b in windows) or text[:320]+"…"


def prepare(group, point, data, objects, detailed):
    target = data["cible"]
    service = target["nature"] == "service"
    existing = target["statut"] == "existant"
    kind = target["fonction"]
    p = point or {}
    current = data.get("copie_VSF") or {}
    extra = current.get("extra") or {}
    if not isinstance(extra,dict):
        extra = {}
    values = {k:v for k,v in current.items() if k != "extra"}
    values.update({k:extra[tag] for k,tag in TAGS.items() if tag in extra and values.get(k) is None})
    if p.get("origin") != "user":
        values.update(website=p.get("website"),height=p.get("height"))
        values["address"] = " ".join(str(extra.get("addr:"+k) or "") for k in ("housenumber","street","postcode","city")).strip()
    host = data.get("spot_contexte") or {}
    shared = bool(service and p.get("originId") and host.get("originId") == p["originId"])
    fields, mapping, hints = {}, {}, {}
    blocked = set()
    def include(key):
        fields.setdefault(key, {})
    if not existing:
        include("proposal")
    for f in group["facts"]:
        key = field_of(f,target)
        if not key:
            continue
        mapping[f["champ"]] = key
        if f["tag"] == "confirm":
            continue
        val = str(f["documentaire"])
        if key == "address" and (p.get("origin") == "user" or len(val.split())<2 or not address_gain(values.get(key,""),val)):
            continue
        if key == "phone":
            val = "numéro publié, titulaire à confirmer"
            blocked.add(key)
        if key == "website" and p.get("origin") == "user":
            continue
        if f["tag"] != "conflict" and normal(key,val) == normal(key,values.get(key)):
            continue
        if f["tag"] == "conflict" or key == "proposal" and existing:
            blocked.add(key)
        include(key)
        hints.setdefault(f["document"],{}).setdefault(key,[]).append(val)
    common = ("charge","pricing","hours","seasonal","description","website")
    allowed = common + (SPECIFIC.get(kind,()) if service else
                        ("maxstay","capacity","height","length","reservation","overnight"))
    for obj in objects:
        for key in allowed:
            tag = TAGS[key]
            value = obj["tags"].get(tag)
            if value is None or normal(key,value)==normal(key,values.get(key)):
                continue
            if key in ("website","description") and p.get("origin")=="user":
                continue
            if key == "charge" and re.fullmatch(r"\d+(?:\.\d+)?eur", normal(key,value)) and normal(key,values.get(key)).startswith(normal(key,value)+"/"):
                continue
            if shared and key in common:
                continue
            include(key)
    # Les valeurs communes peuvent viser le spot et non son équipement.
    if shared:
        for key in ("hours","seasonal","charge"):
            if values.get(key) and values.get(key)==host.get(key):
                include(key)
                blocked.add(key)
    if service and existing and not group["strong"]:
        include("proposal")
        blocked.add("proposal")
    capacities = {str(n) for doc in hints.values() for n in doc.get("capacity",[])}
    if len(capacities)>1:
        blocked.add("capacity")
    for key in fields:
        if values.get(key) not in (None,""):
            fields[key]["VSF"] = values[key]
        if (existing and not group["strong"]) or target["statut"] in ("à qualifier","retiré") or not detailed:
            blocked.add(key)
        if data["lien_au_lieu"]=="incertain" and key!="potable":
            blocked.add(key)
        if key in ("phone","proposal") and (existing or key=="phone"):
            blocked.add(key)
        if str(values.get(key)).lower() in ("masked","[masqué]","unknown"):
            blocked.add(key)
        if key in blocked:
            fields[key]["prudence"] = "vérification ou conservation uniquement"
    data["champs"] = fields
    data["copie_VSF"] = {k:current.get(k) for k in ("name","distance","origin","originId")}
    data["spot_contexte"] = {k:host.get(k) for k in ("id","name","distance","originId",*fields)}
    if shared:
        data["portee_OSM"] = "objet commun au service et au spot, vérifier la portée"
    if not service:
        data.pop("retraits_sur_site",None)
    data["OSM"] = [dict(id=o["key"],date=o["ts"],tags={
        TAGS[k]:o["tags"][TAGS[k]] for k in fields if k in TAGS and TAGS[k] in o["tags"]
    }) for o in objects if any(k in TAGS and TAGS[k] in o["tags"] for k in fields)]
    for doc,source in zip(data["documents"],group["docs"]):
        doc["source"] = urlsplit(source["url"]).hostname
        doc["extrait"] = excerpt(doc["extrait"],service,kind,fields)
        doc["indices"] = hints.get(source["id"])
    return mapping


def schema(fields):
    props = {}
    for key, spec in fields.items():
        choices = ["conserver","verifier"]
        if not spec.get("prudence"):
            choices.append("modifier" if "VSF" in spec else "ajouter")
        row = {k:{"type":"string"} for k in ("action","valeur","preuve","motif")}
        row["action"]["enum"] = choices
        props[key] = dict(type="object",properties=row,required=list(row),additionalProperties=False)
    return dict(type="object",properties=props,required=list(props),additionalProperties=False)
