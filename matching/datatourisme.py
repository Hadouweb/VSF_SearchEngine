"""Rapprochement hors ligne des fiches DATAtourisme avec les dossiers documentaires."""
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import lru_cache
import gzip
import json
import re

from crawler.datatourisme import DIRECTORY
from matching.identite import SERVICES, coords, name_key, same_spot, website_key, municipal_homepage
from matching import lieux
from matching.service_evidence import distance_m
from matching import proximite
from matching.pratique import MONTHS, PERIOD_SEPARATOR

EQUIPMENT = {"Shower":"shower", "Toilet":"toilets", "ElectricalConnections":"electricity",
             "WastwaterEvacuation":"dump", "ChemicalToiletEmptying":"dump",
             "DrinkingWaterFaucet":"water", "WaterConnections":"water"}
GENERIC = {"parking","camping","aire","airestationnement","aireservice","aireservices","airepiquenique"}
PAID_HOURS = re.compile(r"\bpayante? de \d+h à \d+h", re.I)


def fr(obj):
    return (obj or {}).get("@fr","").strip()


def first(items):
    return (items or [{}])[0]


@lru_cache(maxsize=1)
def snapshot(path):
    with gzip.open(path,"rt",encoding="utf-8") as source:
        data = json.load(source)
    towns = defaultdict(list)
    by_id = {}
    for item in data["objects"]:
        by_id[item["uuid"]] = item
        name = fr(item.get("label"))
        for location in item.get("isLocatedAt",[]):
            addr = first(location.get("address"))
            city = addr.get("addressLocality") or fr(addr.get("hasAddressCity",{}).get("label"))
            geo = location.get("geo",{})
            pos = dict(lat=geo.get("latitude"), lon=geo.get("longitude"))
            if name and city and coords(pos):
                towns[name_key(city)].append((item,name,pos,addr))
    return data["date"],towns,by_id


def latest():
    path = max(DIRECTORY.glob("*.json.gz"),default=None)
    return snapshot(path) if path else (None,{},{})


def locality(name):
    return name_key(re.sub(r"\b(?:aire|stationnement|parking|plage|pique.nique|camping|cars?|jeux|corniche)\b"," ",name,flags=re.I))


def find(info, towns, *, spot_source=False):
    if not proximite.located(dict(lat=info.get("latitude"), lon=info.get("longitude"))):
        return None
    town = name_key(info["commune"])
    name = name_key(info["nom"])
    place = locality(info["nom"])
    choices = []
    for item,title,pos,addr in towns.get(town,[]):
        distance = distance_m(info["latitude"],info["longitude"],pos)
        if distance>600:
            continue
        # Le catalogue contient aussi des commerces et équipements isolés.
        # Les fiches de spots sont départagées uniquement par leur distance.
        if spot_source and {"CamperVanArea","Camping","CampingAndCaravanning"}.intersection(item.get("type",())):
            if distance <= proximite.LIMIT_M:
                choices.append((0,distance,item,title,pos,addr))
                continue
        key = name_key(title)
        same = name==key and name not in GENERIC
        if name=="campingmunicipal" and key==name+town and distance<60:
            same = True
        related = len(place)>=5 and locality(title)==place and distance<=200
        if not same and not related:
            continue
        rank = 0 if not spot_source and same and distance<=proximite.LIMIT_M else 1
        choices.append((rank,distance,item,title,pos,addr))
    if not choices:
        return None
    choices.sort(key=lambda c:c[:2])
    candidate = choices[0]
    ambiguous = any(x[:2]==candidate[:2] and x[2]["uuid"]!=candidate[2]["uuid"] for x in choices[1:])
    return candidate, ambiguous


def seasons(location):
    def local(value):
        return datetime.fromisoformat(value).astimezone(ZoneInfo("Europe/Paris")).date()

    def label(day):
        return f"{day.day} {MONTHS[day.month-1]} {day.year}"

    periods = set()
    for period in location.get("openingHoursSpecification",[]):
        if period.get("validFrom") and period.get("validThrough"):
            start,end = local(period["validFrom"]),local(period["validThrough"])
            if end>=start:
                periods.add((start,end))
    return ["Du "+label(a)+" au "+label(b) for a,b in sorted(periods)]


def practical(text, area):
    values = {}
    if not area:
        return values
    if re.search(r"\b(?:places?|stationnement) gratuit(?:e?s?)\b",text,re.I) and not re.search("payant",text,re.I):
        values["pricing"] = "free"
    limit = re.search(r"\b(\d{1,3})\s*h(?:eures?)?\s+maximum\b",text,re.I)
    if limit:
        values["maxstay"] = limit[1]+" h"
    # Les heures facturées ne limitent pas l'ouverture du lieu.
    if PAID_HOURS.search(text):
        values["pricing"] = "paid"
    if re.search(r"\b(?:ouverte?|places? (?:gratuites?|sur parking mixte)) toute l.année",text,re.I):
        values["seasonal"] = "Toute l’année"
    return values


def spot_type(item, title):
    types = set(item["type"])
    area = "CamperVanArea" in types
    title_area = re.search(r"^aire (?:d.accueil|de stationnement|de camping.cars?|de services?)", title, re.I)
    if area and title_area:
        return "Parking CC"
    if "Camping" in types or ("CampingAndCaravanning" in types and (
            not area or re.search(r"\bcamping\b(?![- ]cars?)|yelloh", title, re.I)
            or any(re.search(r"(?:notre|ce) camping|^camping familial", fr(d.get("description")), re.I)
                   for d in item.get("hasDescription", [])))):
        return "Camping"
    if area:
        return "Parking CC"


def match(group, data, source_for):
    stamp,towns,_ = data
    if not stamp:
        return None
    spot_source = bool(group.get("spot") or group["info"].get("categorie")=="Lieu candidat")
    result = find(group["info"],towns,spot_source=spot_source)
    if not result:
        return dict(etat="absent",collecte=stamp)
    (rank,distance,item,title,pos,addr), ambiguous = result
    exact = not rank and not ambiguous
    # La distance au document web peut être nulle alors que le spot VSF est loin.
    alert = group["info"].get("gps_alert")
    limit = proximite.LIMIT_M
    category = spot_type(item, title)
    target = group.get("spot") or {}
    identity = group["info"].get("gps_identity") and target.get("type") == "Camping"
    reason = ""
    if target and not alert and category == "Camping" and target["type"] != "Camping":
        alert = "Le camping décrit ne correspond pas au type du spot."
    if group.get("spot") and not alert and identity:
        # La concordance d'un document web ne vaut pas pour un autre producteur.
        sites = [url for c in item.get("hasContact", []) for url in c.get("homepage", [])]
        candidate = lieux.camping([pos], [target, *group.get("neighbors", ())],
                                   group["info"]["commune"], [(title, category, sites)])
        if not (candidate and candidate.spot["id"] == target["id"] and candidate.confirmed):
            alert = "Les preuves propres à DATAtourisme ne confirment pas le camping retenu."
        else:
            reason = candidate.reason
            if distance_m(pos["lat"], pos["lon"], target) > limit:
                limit = proximite.EXTENDED_LIMIT_M
    elif group.get("spot") and not alert:
        if (exact and same_spot(group["spot"], title, spot_type(item, title), group["info"]["commune"])
                and proximite.located(group["spot"]) and distance_m(pos["lat"], pos["lon"], group["spot"]) > limit):
            limit = proximite.EXTENDED_LIMIT_M
        alert = proximite.check(pos, group["spot"], group.get("neighbors", ()), limit=limit)
    record = describe(stamp,item,title,pos,addr,source_for(group["info"]["source"]),
                      round(distance, 1),exact and not alert,ambiguous, commune=group["info"]["commune"])
    if alert:
        record["motif"] = alert
    elif exact and spot_source:
        record["motif"] = reason or f"Fiche de spot la plus proche à {limit} m maximum"
        if limit == proximite.EXTENDED_LIMIT_M:
            record["gps_extended"] = True
    return record


def describe(stamp,item,title,pos,addr,origin=("inconnu",""),distance=0,exact=True,ambiguous=False,*,commune=None):
    types = set(item["type"])
    area = "CamperVanArea" in types
    category = spot_type(item, title)
    txt = " ".join(" ".join(fr(d.get("description")) for d in item.get("hasDescription",[])).split())
    equipment = {e["key"]:fr(e.get("label")) or e["key"] for e in item.get("isEquippedWith",[])}
    services = defaultdict(list)
    for code,label in equipment.items():
        if code in EQUIPMENT:
            services[EQUIPMENT[code]].append(label)
    if re.search(r"\bdouches? gratuites?\b",txt,re.I):
        services["shower"].append("Douches gratuites")
    fields = dict(name=title,gps=coords(pos),description=txt,
                  address=" · ".join([*addr.get("streetAddress",[]),addr.get("postalCode",""),addr.get("addressLocality","")]))
    if category:
        fields["category"] = category
    city = commune or addr.get("addressLocality") or fr(addr.get("hasAddressCity",{}).get("label"))
    for contact in item.get("hasContact",[]):
        for site in contact.get("homepage",[]):
            if website_key(site) and not municipal_homepage(site, city):
                fields.setdefault("website",site)
    fields.update(practical(txt,category == "Parking CC"))
    location = next(loc for loc in item["isLocatedAt"] if loc.get("geo",{}).get("latitude")==pos["lat"]
                    and loc.get("geo",{}).get("longitude")==pos["lon"])
    dates = seasons(location)
    if dates:
        fields["seasonal"] = dates
    if "CamperPitch" in equipment:
        fields["motorhomes"] = equipment["CamperPitch"]
    # Les portails touristiques et DATAtourisme peuvent redistribuer le même enregistrement.
    # Pour un dossier donné, pas de deuxième vote indépendant pour cette diffusion.
    kind,family = origin
    creator = item["hasBeenCreatedBy"]["legalName"]
    if kind=="inconnu":
        family = name_key(creator)
    status = "rapproche" if exact else "piste"
    reason = "Nom et commune concordants" if exact else "Plusieurs lieux possibles" if ambiguous else "Lieu voisin ou position à vérifier"
    return dict(etat=status, motif=reason, collecte=stamp, maj=item["lastUpdate"], producteur=creator,
                identifiant=item["identifier"], uuid=item["uuid"], uri=item["uri"], distance=distance,
                origine=family, famille_web=kind!="inconnu", ref="DT-"+item["uuid"][:8],
                fields={k:v for k,v in fields.items() if v}, services=dict(services), position=pos,
                equipements=list(equipment.values()), camping_car=area or "CamperPitch" in equipment,
                url="/api/vsf/datatourisme/"+item["uuid"])


def observations(dt,nature,function,point):
    if not dt or dt["etat"]!="rapproche":
        return
    if nature=="service":
        if function not in dt["services"] or point and not point["linked"]:
            return
        issue = "Un branchement d’eau ne garantit ni la potabilité ni un point public" if function=="water" else ""
        yield "category",SERVICES[function]," · ".join(dt["services"][function]),issue
        if function=="shower" and "Douches gratuites" in dt["services"][function]:
            yield "pricing","free","Douches gratuites","Vérifier si la gratuité est réservée aux clients"
        return
    for field,value in dt["fields"].items():
        if field not in ("name","gps","website","category","pricing","maxstay","seasonal","hours"):
            continue
        if field=="seasonal" and isinstance(value,list):
            if value:
                calendar = PERIOD_SEPARATOR.join(value)
                yield field,calendar,calendar+" · Dates du lieu, heure de Paris",""
            continue
        excerpt = value
        issue = ""
        if field in ("pricing","maxstay","seasonal","hours"):
            excerpt = dt["fields"].get("description","")[:550]
            if field == "pricing" and value == "paid" and PAID_HOURS.search(dt["fields"].get("description","")):
                issue = "Tarif conditionnel à vérifier selon la saison et l’horaire"
        if field=="website":
            issue = "Vérifier le lien du prestataire avant modification"
        yield field,value,excerpt,issue


def proof(dt,group,point):
    if not dt or dt["etat"]=="absent":
        return None
    service = point["kind"]=="service"
    if service and point["type"] not in dt["services"]:
        return None
    valid = dt["etat"]=="rapproche" and group["strong"] and (not service or point["linked"])
    usage = (24 if service else 30 if dt["camping_car"] else 0) if valid else 0
    detail = " · ".join(dt["services"][point["type"]]) if service else (
        "Accueil camping-car indiqué" if dt["camping_car"] else "Lieu identifié, usage van à préciser")
    return dict(ref=dt["ref"],url=dt["url"],origine=dt["origine"],date=dt["maj"],osm=0,
                extrait=dt["fields"]["name"]+" · "+detail,producteur=dt["producteur"],
                motif="Rapprochement à vérifier, sans incidence sur le score" if not valid else
                "Équipement déclaré sur le site, accès à vérifier" if service else detail,
                web=20 if valid else 0,usage=usage,exclusion="",reserve="",fiable=valid,
                empreinte=dt["uuid"])
