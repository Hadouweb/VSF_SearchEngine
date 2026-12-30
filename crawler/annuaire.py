"""Annuaire du pilote. Seules les règles relues ci-dessous autorisent une visite."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from lxml import etree

from crawler.communes import DIRECTORY, SITEMAP, TOWNS, local
from matching.territoire import locate

REGISTRY = Path(__file__).with_name("annuaire_pilote.json")
OFFICE = "www.guingamp-paimpol.com"
REGION = "www.tourismebretagne.com"
PORTALS = {OFFICE:"Office de tourisme Guingamp – Baie de Paimpol", REGION:"Tourisme Bretagne"}
# Commune vérifiée sur l'adresse de l'établissement, y compris si le titre
# publicitaire du camping Le Neptune mentionne la ville voisine de Paimpol.
OPERATORS = {
    "www.camping-paimpol.com": ("paimpol", "Camping de Cruckin", "/",
        {"/emplacements/", "/listes/les-services/", "/stationnement-camping-car/", "/tarifs/"}),
    "www.leneptune.com": ("lanloup", "Camping Le Neptune", "/fr/",
        {"/fr/camping-services-paimpol/", "/fr/location-emplacements-paimpol/", "/fr/camping-pas-cher-cote-armor/"}),
    "www.lafermedekerloury.fr": ("paimpol", "La Ferme de Kerloury", "/camping", set()),
}
STARTS = {**dict.fromkeys(TOWNS,"/"), DIRECTORY:SITEMAP, **dict.fromkeys(PORTALS,"/sitemap.xml/"),
          **{h:entry[2] for h,entry in OPERATORS.items()}}
NAMES = {**{host:"Mairie" for host in TOWNS}, DIRECTORY:"Côtes d’Armor Destination",
         **PORTALS, **{host:item[1] for host,item in OPERATORS.items()}}
OFFER = re.compile(r"-(paimpol|lanloup|plehedel)-fr-[0-9]+/$")
THEME = re.compile(r"^(?:aire-|parking-|plage-|cale-|pointe-de-guilben-|port-de-paimpol-)|(?:^|-)(?:camping|stationnement|vidange|pique-nique|toilettes|sanitaires|eau-potable)-")
DOMAIN = re.compile(r"(?=.{1,180}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,30}$")


def offer_town(url, host):
    if host not in PORTALS or not local(url,host):
        return None
    path = urlsplit(url).path
    name = path.rstrip("/").split("/")[-1]+"/"
    match = OFFER.search(name)
    if match and THEME.search(name):
        return match[1]


def portal_links(body,host,depth):
    """Plan principal, sous-plan, puis fiche. Seuls les deux premiers niveaux sont lus en XML."""
    tree = etree.fromstring(body,etree.XMLParser(resolve_entities=False,no_network=True))
    for node in tree.iter("{*}loc"):
        url = (node.text or "").strip()
        if not local(url,host):
            continue
        if depth == 0 and re.fullmatch(r"/sitemap-[1-9][0-9]?\.xml/",urlsplit(url).path):
            yield url,None
        elif (slug:=offer_town(url,host)):
            yield url,slug


def portal_position(soup):
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or "")
        except (ValueError,RecursionError):
            continue
        nodes = data if isinstance(data,list) else data.get("@graph",[data]) if isinstance(data,dict) else []
        if not isinstance(nodes,list):
            continue
        for node in nodes:
            if not isinstance(node,dict) or node.get("@type") in ("TouristInformationCenter","Organization"):
                continue
            geo = node.get("geo")
            if isinstance(geo,dict):
                try:
                    return dict(lat=float(geo["latitude"]),lon=float(geo["longitude"]))
                except (KeyError,ValueError,TypeError):
                    continue


def datatourisme(stream, stamp):
    """Export régional de data.gouv.fr. Aucun nom de contact, téléphone ou courriel conservé."""
    by_domain = defaultdict(set)
    totals, linked = Counter(), Counter()
    for row in csv.DictReader(stream):
        try:
            slug = locate(dict(lat=float(row["Latitude"]),lon=float(row["Longitude"])))
        except (TypeError,ValueError):
            continue
        if not slug:
            continue
        totals[slug] += 1
        found = False
        for link in re.findall(r"https?://[^|;\s]+",row["Contacts_du_POI"] or ""):
            try:
                parts = urlsplit(link)
                host = parts.hostname or ""
                if DOMAIN.fullmatch(host) and not parts.username and not parts.port:
                    by_domain[host].add(slug)
                    found = True
            except ValueError:
                continue
        if found:
            linked[slug] += 1
    return dict(date=date.fromisoformat(stamp).isoformat(),places=dict(totals),linked=dict(linked),
                hosts={k:sorted(v) for k,v in sorted(by_domain.items())})


def status(host):
    if host in STARTS:
        return "active",NAMES[host]
    if host == "www.plehedel.fr":
        return "excluded","Alias de la mairie de Pléhédel"
    if host in {"www.lanloup-hebergements.com","www.abbayebeauport.com","abbayebeauport.com"}:
        return "pending","Accès ou domaine à vérifier"
    if host in {"www.guingamp-paimpol-agglo.bzh","www.guingamp-paimpol.mobi","www.cad22.com","www.itirando.bzh"}:
        return "pending","Source locale à qualifier"
    if re.search(r"(?:^|\.)(facebook|twitter|x|instagram|youtube|pinterest|tiktok|linkedin|google|googleapis|secureholiday|booking|tripadvisor)\.",host):
        return "excluded","Réseau social, carte ou réservation"
    if host in {"www.bretagna-vacanze.com","www.bretagne-reisen.de","www.bretagne-tabi.jp",
                "www.bretagne-vakantie.com","www.brittanytourism.com","www.brittanytourism.com.cn",
                "www.vacaciones-bretana.com"}:
        return "excluded","Version étrangère de Tourisme Bretagne"
    if host in {"maps.apple.com","www.waze.com","fr.mappy.com","youtu.be","share.google",
                "www.intagram.com","admin.trustindex.io","www.camping2be.com"}:
        return "excluded","Carte, avis ou plateforme de partage"
    if host in {"www.geek-tonic.com","www.idevstudio.fr","www.meteoblue.com","www.zoo-tregomeur.com",
                "voyagistes.tourismebretagne.com","pro.tourismebretagne.bzh","boutique.guingamp-paimpol.com",
                "tourisme-broceliande.bzh","www.creasit.fr","www.ajoca.fr","www.just.fr","www.impulsionpro.fr","www.prevision-meteo.ch",
                "www.brest.aeroport.bzh","www.rennes.aeroport.fr","www.bison-fute.gouv.fr","www.breizhgo.bzh",
                "portail-associations.3douest.com","affaires.cotesdarmor.com","groupes.cotesdarmor.com",
                "toutvivre.cotesdarmor.com","a6tkqnzvrt.zite.so"}:
        return "excluded","Hors périmètre du pilote"
    return "pending","Pertinence à vérifier"


class References(set):
    """Les domaines découverts et leurs sources ne peuvent pas modifier STARTS."""
    def __init__(self):
        super().__init__()
        self.referrers = defaultdict(set)

    def record(self,host,source):
        if host not in STARTS and DOMAIN.fullmatch(host) and (host in self or len(self)<500):
            self.add(host)
            self.referrers[host].add(source)


def directory(external, previous=()):
    data = json.loads(REGISTRY.read_bytes())
    dt = data["datatourisme"]
    original = set(data["external"])
    origins = defaultdict(set)
    referrers = defaultdict(set)
    for h,refs in data.get("referrers",{}).items():
        referrers[h].update(refs)
    for h,refs in getattr(external,"referrers",{}).items():
        referrers[h].update(refs)
    for h in STARTS:
        origins[h].add("Tourisme" if h in PORTALS or h==DIRECTORY else "Mairie" if h in TOWNS else "Exploitant")
    for h in original:
        origins[h].add("35 domaines initiaux")
    for h in dt["hosts"]:
        origins[h].add("DATAtourisme")
    for row in previous:
        referrers[row["host"]].update(row.get("via",[]))
        if row["host"] not in origins:
            origins[row["host"]].add("Lien externe")
    for h in sorted(external):
        if h not in origins and len(origins)<500 and DOMAIN.fullmatch(h):
            origins[h].add("Lien externe")
    records = []
    for h in sorted(origins):
        state,label = status(h)
        records.append(dict(host=h,state=state,label=label,origins=sorted(origins[h]),
                            via=sorted(referrers[h]),towns=dt["hosts"].get(h,[])))
    return dict(records=records,date=dt["date"],places=dt["places"],linked=dt["linked"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv",type=Path,required=True)
    parser.add_argument("--date",required=True)
    args=parser.parse_args()
    data=json.loads(REGISTRY.read_bytes())
    with args.csv.open(encoding="utf-8-sig",newline="") as stream:
        parsed=datatourisme(stream,args.date)
    if set(parsed["places"])!=set(TOWNS.values()) or not parsed["hosts"]:
        raise ValueError("Export incomplet, annuaire inchangé")
    data["datatourisme"]=parsed
    REGISTRY.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
