"""Candidatures inédites. Une absence dans l'index ne vaut jamais autorisation d'accès."""
from collections import Counter, defaultdict
from contextlib import closing
from math import floor, ceil
from difflib import SequenceMatcher
import re

from matching import datatourisme as dt, vsf_reader
from matching.identite import name_key, website_key
from matching.service_evidence import distance_m
from matching import proximite
from osm_bretagne.routes import connect as osm_connect

SERVICES = {"water", "dump", "toilets", "shower", "electricity", "picnic_table"}
SPECIAL = {"Camping","Parking CC","Accueil privé"}
INVALID = re.compile(r"\btest[s]?\b|ficti[fv]|fermé[e]? définitivement|fermeture définitive|travaux de fusion|fermé depuis|n.existe plus",re.I)
NO_VAN = re.compile(r"(?:interdit[s]? aux|ne (?:reçoit|accept\w*) pas (?:les|de)|sans emplacement pour les) camping.car|camping.cars? (?:non |interdit)|exclusivement (?:de |des )?mobil",re.I)
OUTDOOR = re.compile(r"\b(plage|grève|baignade|aire de jeux|esplanade|pique.nique|base de loisirs|plan d.eau|étang|jardin public|parc municipal)\b",re.I)
ONLY_SERVICE = re.compile(r"\bborne\b|^aire de (?:vidange|services?)\b|sans stationnement|stationnement interdit",re.I)
EXPLICIT = re.compile(r"\b(?:emplacements?|accueil|places?|stationnement|forfait)\b[^.]{0,40}\b(?:camping[ -]?cars?|vans? aménagés?)\b",re.I)


class Nearby:
    """Grille de présélection à la latitude de la campagne, puis distance en mètres."""
    def __init__(self):
        self.cells = defaultdict(list)
        self.names = defaultdict(list)
        self.sites = defaultdict(list)

    def add(self,p):
        self.cells[floor(p["lat"]*50),floor(p["lon"]*50)].append(p)
        if p.get("kind") in ("spot","web") or "proposals" in p:
            if len(p["key"])>=4:
                self.names[p["key"]].append(p)
            site = p.get("site") or website_key(p.get("website") or "")
            if site:
                self.sites[site].append(p)

    def distant_match(self,p):
        # Certains exports placent l'établissement au centre de la commune.
        for other in self.names.get(p["key"],[]):
            if other.get("type") in (None,*SPECIAL) and 3000<distance_m(p["lat"],p["lon"],other)<=15000:
                return True
        return any(distance_m(p["lat"],p["lon"],other)>3000
                   for other in self.sites.get(p["site"],[]))

    def around(self,p,radius):
        y,x = floor(p["lat"]*50),floor(p["lon"]*50)
        n = ceil(radius/1300)
        pairs = []
        for j in range(y-n,y+n+1):
            for i in range(x-n,x+n+1):
                for other in self.cells.get((j,i),()):
                    dist = distance_m(p["lat"],p["lon"],other)
                    if dist<=radius:
                        pairs.append((round(dist),other))
        return sorted(pairs,key=lambda pair:pair[0])


def key(name):
    return name_key(re.sub(r"\b(camping|municipal|village|aire|parking|stationnement|services?|caravaning|camping-car)\b"," ",name or "",flags=re.I))


def similar(a,b):
    if not a or not b or min(len(a),len(b))<4:
        return False
    return a==b or (min(len(a),len(b))>=6 and (a in b or b in a or SequenceMatcher(None,a,b).ratio()>=.84))


def location_index(capture,groups):
    index = Nearby()
    owned = set()
    bound = list(map(float,capture["bounds"].split(",")))
    north,west,south,east = bound
    points = {(p["kind"],p["id"]):p for p in capture["points"]}
    # L'export historique complète la copie locale, il ne remplace jamais une position actuelle.
    if capture["meta"].get("source") != "production":
        with closing(vsf_reader.connect()) as db:
            for kind,table in vsf_reader.TABLES.items():
                extra = "owner_spot_id" if kind=="service" else "NULL"
                for row in db.execute(f"""SELECT id,{kind}_type AS type,name,lat,lon,website,{extra} AS owner
                    FROM {table} WHERE ST_Point(lon,lat,4326) && ST_MakeEnvelope(%s,%s,%s,%s,4326)
                    AND lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s""",
                    (west-.09,south-.06,east+.09,north+.06,south-.06,north+.06,west-.09,east+.09)):
                    if kind=="service" and row["type"] not in SERVICES:
                        continue
                    points.setdefault((kind,row["id"]),dict(row,kind=kind,archive=True))
    for p in points.values():
        p["key"] = key(p["name"])
        index.add(p)
        if p.get("owner"):
            owned.add((p["owner"],p["type"]))
    for g in groups:
        i = g["info"]
        index.add(dict(kind="web",lat=i["latitude"],lon=i["longitude"],key=key(i["nom"]),
                       group=i["groupe"],history=bool(g["events"]),
                       services={f["metier"]["cible"].get("fonction") for f in g["facts"]
                                 if f["metier"]["cible"]["type"]=="service"}))
    with osm_connect() as db:
        for row in db.execute("""SELECT key,kind,category,lat,lon,status,linked FROM items
                WHERE ST_Point(lon,lat,4326) && ST_MakeEnvelope(%s,%s,%s,%s,4326)
                    AND lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s
                AND (kind='service' OR category IN ('camp_site','parking_cc')) ORDER BY id""",
                (west-.09,south-.06,east+.09,north+.06,south-.06,north+.06,west-.09,east+.09)):
            index.add(dict(row,kind="osm",target=row["kind"]))
    return index,owned


def extract(item,stamp):
    loc = dt.first(item["isLocatedAt"])
    addr = dt.first(loc.get("address"))
    pos = loc.get("geo",{})
    name = dt.fr(item["label"])
    city = addr.get("addressLocality") or dt.fr(addr.get("hasAddressCity",{}).get("label"))
    if not city or not name or pos.get("latitude") is None or pos.get("longitude") is None:
        return
    point = dict(lat=pos["latitude"],lon=pos["longitude"])
    record = dt.describe(stamp,item,name,point,addr)
    text = record["fields"].get("description","")
    if INVALID.search(name+" "+text) or NO_VAN.search(text):
        return
    types = set(item["type"])
    area = "CamperVanArea" in types
    label_area = re.search(r"^aire (?:d.accueil|de stationnement|de camping.cars?|de services?)",name,re.I)
    camp = "CampingAndCaravanning" in types and not label_area and (
        not area or "Camping" in types or re.search(r"\bcamping\b(?![- ]cars?)|yelloh",name,re.I)
        or re.search(r"(?:notre|ce) camping|^camping familial",text,re.I))
    camp = bool(camp)
    outdoor = OUTDOOR.search(name) and not set(types).intersection({"BeachClub","AmusementPark","ThemePark","SwimmingPool"})
    if not (camp or area or outdoor):
        return
    pitch = any(q.get("key")=="CamperPitch" for q in item.get("isEquippedWith",[]))
    mention = EXPLICIT.search(text)
    spot = None
    if (pitch or area or mention and camp) and not ONLY_SERVICE.search(name) and not re.search(
            r"(?:pas de|sans) stationnement|stationnement (?:est )?interdit|vidange uniquement",text,re.I):
        if not re.search(r"pique.nique|accueil jeunes|^borne",name,re.I):
            spot = "Camping" if camp else "Parking CC"
    services = dict(record["services"])
    if re.search(r"(?:vidange|eaux noires)[^.]{0,50}interdite",text,re.I):
        services.pop("dump",None)
    if not (camp or area):
        services.pop("electricity",None)
        if not any(k["key"]=="DrinkingWaterFaucet" for k in item.get("isEquippedWith",[])):
            services.pop("water",None)
    table = re.search(r"\btables? (?:de |pour (?:le )?)?pique[ -]nique\b",text,re.I)
    if table and outdoor:
        services["picnic_table"] = [table[0]]
    if not (spot or services):
        return
    reason = "Emplacement camping-car déclaré" if pitch else "Aire camping-car déclarée" if area else (
        mention[0] if mention else "")
    return dict(**point,uuid=item["uuid"],record=record,city=city,name=name,key=key(name),
                spot=spot,reason=reason,services=services,camp=camp,area=area,
                site=website_key(record["fields"].get("website","")),insee=addr.get("hasAddressCity",{}).get("insee"))


def reference(row,d):
    return dict(id=row["id"],kind=row["kind"],type=row["type"],name=row["name"] or row["type"],
                lat=row["lat"],lon=row["lon"],distance=d)


def shortlist(p,near,owned):
    spots = [(d,q) for d,q in near if q["kind"]=="spot"]
    web = [q for d,q in near if q["kind"]=="web" and (d<=300 or similar(p["key"],q["key"]))]
    same = [(d,q) for d,q in spots if similar(p["key"],q["key"]) or
            p["site"] and p["site"]==website_key(q.get("website") or "")]
    hosts = [(d,q) for d,q in spots if q["type"] in SPECIAL and
             (d<=120 or d<=600 and similar(p["key"],q["key"]))]
    compatible = [(d,q) for d,q in hosts if d <= proximite.radius(q)
                  and not q.get("archive") and (p["area"] or p["camp"])
                  and not any(other["id"] != q["id"] and gap <= d
                              and proximite.family(other) == proximite.family(q) for gap,other in spots)
                  and (not p["camp"] or q["type"]=="Camping" or "camping" in (q["name"] or "").lower()
                       and similar(p["key"],q["key"]))
                  and (similar(p["key"],q["key"]) or p["site"] and p["site"]==website_key(q.get("website") or ""))]
    host = reference(compatible[0][1],compatible[0][0]) if len(compatible)==1 else None
    osm = [(d,q) for d,q in near if q["kind"]=="osm"]
    suggestions = {}
    rejected = Counter()
    for kind in (["spot"] if p["spot"] else [])+sorted(p["services"]):
        spot = kind=="spot"
        radius = 300 if spot else 500
        candidates = spots if spot else [(d,q) for d,q in near if q["kind"]=="service" and q["type"]==kind]
        if any(d<=radius or spot and d<=500 and q["type"] in SPECIAL or
               similar(p["key"],q["key"]) for d,q in candidates) or spot and same:
            rejected["voisin_vsf"]+=1
            continue
        if not spot and any((q["id"],kind) in owned for d,q in hosts+same):
            rejected["service_rattache"]+=1
            continue
        if any(spot or kind in q["services"] or q["history"] for q in web):
            rejected["revue"]+=1
            continue
        if not spot and p["camp"] and not host and "spot" not in suggestions:
            rejected["hote_incertain"]+=1
            continue
        refs = [(d,q) for d,q in osm if d<=radius and (q["target"]=="spot" if spot else q["category"]==kind)]
        if any(q["linked"] or q["status"] in ("retired","reclass","restricted") for _,q in refs):
            rejected["osm_lie_ou_retrait"]+=1
            continue
        hint = next((dict(key=q["key"],distance=d) for d,q in refs if d<=120),None)
        nearest = reference(candidates[0][1],candidates[0][0]) if candidates else None
        suggestions[kind] = dict(nearest=nearest,osm=hint,
            evidence=p["reason"] if spot else " · ".join(p["services"][kind]))
    return suggestions,rejected,host,[reference(q,d) for d,q in spots[:4] if d<=800]


def discover(capture,groups):
    stamp,_,catalog = dt.latest()
    index,owned = location_index(capture,groups)
    selected = Nearby()
    records = []
    stats = Counter()
    eligible = [p for item in catalog.values() if (p:=extract(item,stamp))]
    eligible.sort(key=lambda p:(not p["spot"],-len(p["services"]),p["uuid"]))
    for p in eligible:
        if index.distant_match(p) or selected.distant_match(p):
            stats["identite_distante"]+=int(bool(p["spot"]))+len(p["services"])
            continue
        proposals,blocked,host,neighbors = shortlist(p,index.around(p,3000),owned)
        stats.update(blocked)
        for kind in list(proposals):
            for d,other in selected.around(p,3000):
                if kind not in other["proposals"]:
                    continue
                if d<=500 or (host and other["host"] and host["id"]==other["host"]["id"]) or (
                        similar(p["key"],other["key"]) or p["site"] and p["site"]==other["site"]):
                    del proposals[kind]
                    stats["doublon_dt"]+=1
                    break
        if p["camp"] and not host and "spot" not in proposals:
            stats["hote_incertain"]+=len(proposals)
            continue
        if not proposals:
            continue
        selected.add(dict(p,proposals=proposals,host=host))
        records.append(dict(dt=p["record"],commune=p["city"],insee=p["insee"],host=host,neighbors=neighbors,
                            proposals=proposals,spot=p["spot"],camp=p["camp"]))
    summary = dict(collecte=stamp,vsf=capture["meta"]["date"],total=len(catalog),eligible=len(eligible),
                   exclusions=stats,retenus=Counter(k for r in records for k in r["proposals"]))
    result = dict(meta=summary, records=records)
    # La seconde lecture contient aussi les lieux sans dossier documentaire.
    # Garder les points pilotes avant que le flux de proximité soit libéré.
    from matching.territoire import inventory
    result["territoire"] = inventory(capture["points"])
    return result
