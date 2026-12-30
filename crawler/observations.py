"""Extraire des faits publics courts, sans données VSF ni texte intégral."""
import gzip
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from crawler.annuaire import OPERATORS, PORTALS
from crawler.communes import DIRECTORY
from matching import identite

SERVICES = {"water":r"borne eau", "electricity":r"borne électricité|branchements électriques",
            "dump":r"vidange des eaux usées", "toilets":r"WC", "shower":r"douche",
            "picnic_table":r"aire de pique-nique", "trash":r"poubelle/container"}
RATE = re.compile(r"Forfait journalier(?: camping car)? \([^)]{0,85}\)(?: électricité, wifi fibre compris)? "
                  r"(?:À partir de |De )?\d+(?:[.,]\d+)? *€(?: à \d+(?:[.,]\d+)? *€)?",re.I)


def extract(page,body):
    host = urlsplit(page["url"]).hostname
    soup = BeautifulSoup(body,"lxml")
    for tag in soup.select("header,nav,footer,script,style,noscript,form,aside"):
        tag.decompose()
    text = " ".join((soup.find("main") or soup).get_text(" ",strip=True).split())
    facts=[]
    def add(field,value,excerpt=None,**meta):
        facts.append(dict(field=field,value=value,excerpt=excerpt or value,**meta))
    single = host in PORTALS or host==DIRECTORY
    title = page["title"]
    if single:
        add("name",title)
        if gps:=identite.coords(page):
            add("gps",gps)
        category = identite.spot_category("",title)
        if category:
            add("category",category)
        for tag in soup.select('a[data-event="website"][href]'):
            url=tag["href"].strip()
            key=identite.website_key(url)
            if key and key[0] and not key[3] and not urlsplit(url).fragment and not urlsplit(url).password and len(url)<180 and url.startswith("https://"):
                add("website",url,issue="Site du prestataire à vérifier")
                break
    if host in OPERATORS:
        name = OPERATORS[host][1]
        if urlsplit(page["url"]).path==OPERATORS[host][2]:
            add("website","https://"+host+OPERATORS[host][2],name)
    # Une grille communale peut concerner plusieurs parkings et plusieurs années.
    if host=="plehedel.fr":
        rate=re.search(r"Roudou-Hellou.{0,520}?aux usagers en (20\d\d) est la suivante ?[: ]+24 heures = (\d+ ?€)",text,re.I)
        if rate:
            page["place"]="Roudou-Hellou"
            add("charge",rate[2]+" / 24 h",rate[0][-102:],year=rate[1],issue="Grille municipale par durée à vérifier")
    if not ((single or page.get("qualified")) and re.search(r"\baire\b|camping|parking", title,re.I)):
        return facts
    facts.extend(place_facts(text))
    return facts


def place_facts(text):
    """Tarifs, accès et services d’un passage déjà attribué à un seul lieu."""
    facts=[]
    def add(field,value,excerpt=None,**meta):
        facts.append(dict(field=field,value=value,excerpt=excerpt or value,**meta))
    for rate in RATE.finditer(text):
        if "camping car" in rate[0].lower():
            year = re.search(r"Tarifs (20\d\d) $",text[:rate.start()])
            add("rate",rate[0],year=year[1] if year else None)
    if m:=re.search(r"\bstationnement gratuit\b(?! hors| de | du | pour )",text,re.I):
        add("pricing","free",m[0])
    elif m:=re.search(r"(?:stationnement|aire) payante? de \d+h à \d+h[^.]{0,62}",text,re.I):
        add("pricing","paid",m[0],issue="Tarification partielle ou saisonnière")
    if re.search(r"\bOuverture 24/24\b",text,re.I):
        add("hours","24 h/24","Ouverture 24/24")
    if m:=re.search(r"(?:aire ouverte|places réservées aux camping-cars) toute l.année",text,re.I):
        add("seasonal","Toute l’année",m[0])
    if m:=re.search(r"Ouvert d.avril à septembre|ouverte en juillet-août",text,re.I):
        add("seasonal",m[0],issue="Période sans millésime")
    for key,pattern in (("maxstay",r"durée maximale de stationnement (?:de |est de )?(\d+ ?(?:h|heures|jours))\b"),
                        ("height",r"hauteur maximale (?:de |: ?)?(\d(?:[.,]\d+)? ?m)\b")):
        if m:=re.search(pattern,text,re.I):
            add(key,m[1],m[0])
    # Isoler la liste de prestations pour éviter les mentions de lieux voisins.
    section = text.split("Prestations ")[-1] if "Prestations " in text else ""
    section = re.split("Durée de Stationnement|Moyens de paiement|Localisation|Tarifs",section)[0][:800]
    for kind,pattern in SERVICES.items():
        if m:=re.search(r"\b(?:"+pattern+r")\b",section,re.I):
            if not re.search(r"(?:sans|pas de|aucune?) $",section[:m.start()],re.I):
                add("category",identite.SERVICES[kind],m[0],service=kind)
    return facts


def enrich(pages,root):
    for p in pages:
        digest=p.get("sha256","")
        if not digest:
            continue
        if not re.fullmatch("[a-f0-9]{64}",digest) or p["kind"] not in ("html","pdf"):
            raise ValueError("Référence d’archive invalide")
        if p.get("retention") in ("facts","excerpt","metadata","retry"):
            if not isinstance(p.get("facts"),list) or p.get("packed")!=0:
                raise ValueError("Extrait compact invalide")
            continue
        path=Path(root)/f"{digest}.{p['kind']}.gz"
        with gzip.open(path) as archive:
            body=archive.read()
        if hashlib.sha256(body).hexdigest()!=digest:
            raise ValueError("Empreinte invalide")
        p["packed"]=path.stat().st_size
        if not p.get("municipal"):
            p["facts"]=extract(p,body) if p["kind"]=="html" else []
