"""Identité des fiches, exclusivement à partir des archives et des objets OSM liés."""
from functools import lru_cache
import gzip
from html import unescape
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import parse_qsl, urlsplit

from matching.service_evidence import distance_m
from matching import proximite

FIELDS = ("name", "category", "gps", "website")
ARCHIVES = Path(__file__).parents[1] / "data/raw"
SPOTS = {"camp_site":"Camping", "parking":"Parking", "parking_cc":"Parking CC", "rest_area":"Aire de repos"}
SERVICES = {"water":"Eau", "electricity":"Électricité", "dump":"Vidange", "picnic_table":"Table de pique-nique",
            "toilets":"Toilettes", "trash":"Poubelle", "shower":"Douche"}
GENERIC = {"parking", "airestationnement", "aireservices", "aireservice", "airecampingcar", "camping"}
SERVICE_TAGS = {"water":"water_point", "electricity":"power_supply", "dump":"sanitary_dump_station",
                "toilets":"toilets", "shower":"shower", "trash":"waste_basket", "picnic_table":"picnic_table"}
TITLE = re.compile(rb"<h1\b[^>]*>(.*?)</h1>", re.I | re.S)
CRITERIA = re.compile(rb'<(?:ul|span) [^>]*class="(?:criterias-list\b[^"]*|sheet-header-criterias)"[^>]*>(.*?)</(?:ul|span)>', re.S)
PROVIDER = re.compile(rb'<a\b[^>]*\bdata-event="website"[^>]*>', re.I)
HREF = re.compile(rb'\bhref="([^"]+)"', re.I)


def text(value):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", value.decode("utf8", "replace"))).split())


@lru_cache(maxsize=512)
def archived_fields(digest):
    """Les cartes contiennent les coordonnées et le hash du HTML, mais pas le titre."""
    if not re.fullmatch(r"[a-f0-9]{64}", digest or ""):
        return "", "", ()
    try:
        with gzip.open(ARCHIVES / digest[:2] / (digest+".html.gz")) as archive:
            page = archive.read()
    except (OSError, EOFError):
        return "", "", ()
    title = TITLE.search(page)
    criteria = CRITERIA.search(page, title.end(), title.end()+3000) if title else None
    urls = dict.fromkeys(unescape(m[1].decode("utf8","replace")).strip()
                         for tag in PROVIDER.findall(page) if (m := HREF.search(tag)))
    return text(title[1]) if title else "", text(criteria[1]) if criteria else "", tuple(urls)


def name_key(value):
    plain = "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))
    return "".join(w for w in re.findall(r"[a-z0-9]+", plain) if w not in {"de","du","la","le","les","des","l","d"})


def place_terms(title, slug):
    # Le même établissement peut publier une fiche camping et une fiche aire.
    common = {"aire", "aires", "services", "service", "stationnement", "parking", "accueil",
              "camping", "cars", "car", "chez", "habitant", "pour", "estivale", "municipal", slug}
    return tuple(word for w in re.findall(r"\w+", title) if len(word := name_key(w)) >= 3 and word not in common)


def website_key(value):
    try:
        parsed = urlsplit(value if "://" in value else "https://"+value)
        host = (parsed.hostname or "").removeprefix("www.")
        if parsed.scheme not in ("http","https") or "." not in host or parsed.username or re.search(r"\s", host):
            return None
        path = parsed.path.rstrip("/")
        if path in ("/fr","/en","/de"):
            path = ""
        return host, parsed.port, path, parsed.query
    except ValueError:
        return None


def municipal_homepage(value, commune):
    """Écarter l'accueil communal, jamais une page dédiée au lieu."""
    if not commune or not isinstance(value, str):
        return False
    key = website_key(value.strip())
    if not key:
        return False
    host, _, path, query = key
    if not re.fullmatch(r"(?:/fr)?(?:/(?:accueil|index|home)(?:\.html?|\.php)?)?", path, re.I):
        return False
    # Une URL telle que /?page=camping peut mener directement à la fiche.
    if any(not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")
           for k, _ in parse_qsl(query, keep_blank_values=True)):
        return False
    domain, _, suffix = host.rstrip(".").rpartition(".")
    if suffix not in ("fr", "bzh", "net", "org", "com"):
        return False
    # Conserver les articles des noms de communes et comparer le domaine entier.
    def compact(text):
        plain = unicodedata.normalize("NFD", text.casefold())
        return "".join(c for c in plain if c.isalnum())

    town = compact(commune)
    return bool(town) and compact(domain) in {
        prefix + town for prefix in ("", "ville", "villede", "mairie", "mairiede", "commune", "communede")
    }


def value_key(field, value):
    if field == "website":
        return website_key(value) or value
    if field == "name":
        return name_key(value) or value
    return value


def coords(point):
    lat, lon = point.get("lat"), point.get("lon")
    if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
        return f"{lat:.6f}, {lon:.6f}"


def current(point, field):
    if field == "gps":
        return coords(point)
    if field == "category":
        return SERVICES.get(point.get("type"), point.get("type"))
    return point.get(field)


def spot_category(criteria, title):
    if re.search(r"terrain de camping|graded campsite|klassifizierter campingplatz|aire dans un camping", criteria, re.I):
        return "Camping"
    if re.search(r"parking space for camper vans|avec une aire de stationnement intégrée|motorhome service area with parking|mit parkplätzen", criteria, re.I):
        return "Parking CC"
    if re.search(r"aire de (?:stationnement|camping[ -]?cars?)|parkfläche|parkplatz|parking area", criteria+" "+title, re.I):
        return "Parking CC" if re.search(r"camping[ -]?cars?|reisemobile|camper vans", criteria+" "+title, re.I) else None
    return None


def provider_domain(title, host):
    """Reconnaître aussi les noms de camping composés de mots courts."""
    domain = name_key(host.split(".")[0])
    key = name_key(title)
    if not key.startswith("camping") or len(key) < 12:
        return False
    return domain in (key, key.removeprefix("camping"))


def same_spot(spot, title, category, commune):
    """Au-delà du rayon usuel, exiger le type et un nom propre indépendant de la commune."""
    if not category or category != spot.get("type"):
        return False
    town = name_key(commune or "")
    ignore = set(place_terms(commune or "", town)) | {"municipale", "public", "publique", "gratuit", "payant"}

    def distinctive(name):
        return tuple(w for w in place_terms(name or "", town) if w not in ignore)

    terms = distinctive(title)
    return bool(terms) and terms == distinctive(spot.get("name"))


def corroborates(spot, doc, commune):
    title, criteria, _ = archived_fields(doc.get("hash"))
    return same_spot(spot, title, spot_category(criteria, title), commune)


def camping_identity(positions, spots, commune, sources):
    """Un parking proche peut être distinct du camping décrit par les sources.

    Chaque source doit désigner le même camping. Une URL absente ou
    contradictoire ne permet que de proposer une vérification humaine.
    """
    if not sources or any(category != "Camping" for _, category, _ in sources):
        return None
    limit = proximite.EXTENDED_LIMIT_M
    others = [p for p in spots if p.get("type") != "Parking"]
    match = proximite.common(positions, others, limit=limit)
    if not match:
        return None
    distance, spot = match

    def named(p):
        return all(same_spot(p, title, category, commune) for title, category, _ in sources)

    if not named(spot):
        return None
    # Ni les doublons ni les positions divergentes ne sont départagés par le site.
    neighbors = [p for pos in positions for _, p in proximite.within(pos, spots, limit=limit)
                 if p["id"] != spot["id"]]
    if any(named(p) for p in neighbors):
        return None
    site = spot.get("website") or ""
    key = website_key(site)
    verified = bool(key and not municipal_homepage(site, commune)
                    and all(sites and all(isinstance(url, str) and website_key(url) == key for url in sites)
                            for _, _, sites in sources)
                    and not any(website_key(p.get("website") or "") == key for p in neighbors))
    return distance, spot, verified


def camping_from_docs(positions, spots, commune, docs):
    sources = []
    for doc in docs:
        title, criteria, sites = archived_fields(doc.get("hash"))
        # L'accueil du portail documentaire ne prouve pas l'identité de l'exploitant.
        portal = website_key(doc.get("url") or "")
        if portal and any((key := website_key(url)) and key[0] == portal[0] and not key[2] for url in sites):
            sites = ()
        sources.append((title, spot_category(criteria, title), sites))
    return camping_identity(positions, spots, commune, sources)


def web_values(doc):
    title, criteria, sites = archived_fields(doc.get("hash"))
    if title:
        yield "name", title, "Titre de la fiche · "+title, 15, ""
    category = spot_category(criteria, title)
    if category:
        yield "category", category, "Titre · "+title+"\nRubrique · "+criteria, 15, ""
    gps = coords(doc)
    if gps:
        yield "gps", gps, "Position indiquée sur la fiche · "+gps, 15, ""
    for url in sites:
        key = website_key(url)
        if not key:
            continue
        # Un lien de prestataire peut mener à l'accueil d'une mairie ou à un portail de réservation.
        domain = name_key(key[0].split(".")[0])
        distinctive = [name_key(w) for w in re.findall(r"\w+", title) if len(w)>=4]
        matches = any(w in domain for w in distinctive if w not in {"camping","parking","aire","municipal","services"})
        matches = matches or provider_domain(title, key[0])
        issue = "" if matches else "Vérifier que le site du prestataire désigne bien ce lieu"
        yield "website", url, "Lien du prestataire · "+url, 15 if matches else 10, issue


def service_category(fact):
    ref = fact["metier"]["cible"]
    kind = ref["fonction"]
    if ref["type"]!="service" or kind not in SERVICES or fact["champ"]!=SERVICES[kind]:
        return []
    if ref["statut"] not in {"candidat","rattache","reference"} or fact["tag"] in {"history","near","delete"}:
        return []
    return [("category", SERVICES[kind], "")]


def osm_values(obj, point, host):
    """Un indice sur le terrain ne localise pas l'équipement lui-même."""
    if obj["mode"]=="ancien":
        return
    service = point["kind"]=="service"
    tags = obj["tags"]
    category = (SERVICES if service else SPOTS).get(obj.get("category"))
    if category:
        attrs = {k:tags[k] for k in ("amenity","tourism","highway","leisure","motorhome","sanitary_dump_station",
                 "power_supply","drinking_water","shower","toilets","waste_basket","picnic_table") if k in tags}
        yield "category", category, f"Classification OSM · {obj['category']}\n"+json.dumps(attrs,ensure_ascii=False)
    shared = obj["mode"]!="objet" or (service and obj["key"]==(host or {}).get("originId"))
    if shared and (not service or point["type"] not in SERVICE_TAGS):
        return
    prefix = SERVICE_TAGS[point["type"]]+":" if shared else ""
    # i.name peut être repris de VSF. Seuls les tags constituent une preuve indépendante de la copie.
    for key in (prefix+"name",prefix+"official_name",prefix+"name:fr"):
        if tags.get(key):
            yield "name", tags[key], key+" · "+tags[key]
            break
    gps = coords(obj)
    if gps and not shared:
        yield "gps", gps, obj["key"]+" · "+gps
    for key in (prefix+"website",prefix+"contact:website"):
        if tags.get(key) and website_key(tags[key]):
            yield "website", tags[key], key+" · "+tags[key]


def gps_blocker(point, choices):
    if not choices:
        return ""
    if not coords(point):
        return "Emplacement à valider sur la carte avant création"
    for option in choices:
        # Le texte affiché est arrondi à six décimales. Mesurer sur les positions originales.
        distances = []
        limit = proximite.LIMIT_M
        for proof in option["preuves"]:
            lat, lon = proof["source"].get("position") or (None, None)
            if not proximite.located(dict(lat=lat, lon=lon)):
                return "Coordonnées de la source à vérifier"
            gap = distance_m(lat, lon, point)
            if gap > proximite.LIMIT_M and proof["source"].get("gps_extended"):
                limit = proximite.EXTENDED_LIMIT_M
            distances.append(gap)
        if not distances:
            return "Coordonnées de la source à vérifier"
        option["distance_m"] = round(max(distances), 2)
        option["limite_m"] = limit
        if option is choices[0] and max(distances) > limit:
            return f"Position proposée à plus de {limit} m de la fiche VSF"
    return ""


def draft_position(info, neighbors, choices, decisions):
    """Préremplir un brouillon isolé. Ne jamais valider la création du spot."""
    if (len(choices) != 1 or info.get("gps_alert") or info.get("gps_resolution")
            or neighbors is None or any(decisions.get(k, {}).get("action") != "ajouter"
                                        for k in ("category", "name"))):
        return False
    position = dict(lat=info.get("latitude"), lon=info.get("longitude"))
    if not proximite.located(position) or coords(position) != choices[0]["valeur"]:
        return False
    if proximite.within(position, neighbors, limit=proximite.EXTENDED_LIMIT_M):
        return False
    return bool(choices[0]["preuves"]) and all(
        p["source"]["type"] in ("office", "organisme", "gestionnaire")
        and not p["reserve"] and p["source"].get("position")
        and coords(dict(zip(("lat", "lon"), p["source"]["position"]))) == coords(position)
        for p in choices[0]["preuves"])
