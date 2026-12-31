"""Lecture locale des passages municipaux avec les règles métier de Discovery."""
from functools import lru_cache
import re
from urllib.parse import unquote, urlsplit

from crawler.observations import place_facts
from matching import faits, identite, pratique, tarifs

VERSION=1


@lru_cache(maxsize=1)
def extractor():
    # La revue VPS lit le catalogue déjà calculé. L’extraction ne tourne que sur le poste documentaire.
    from extraction.semantic.passage_extractor import PassageExtractor
    return PassageExtractor()


def observations(url,pages,ocr,locations=None):
    """Une observation porte sa propre cible, même si le document décrit plusieurs aires."""
    host=urlsplit(url).hostname
    pdf=url.lower().endswith(".pdf")
    temporary=re.search("temporaire|provisoire",unquote(url),re.I)
    out=[]
    seen=set()
    for number,page in enumerate(pages,1):
        for passage in extractor().extract({"content":page})["passages"]:
            if passage.get("noise") or not passage["has_matches"]:
                continue
            text=passage["text"]
            values=passage["values"]

            def add(place,field,value,excerpt,*,issue="",**meta):
                if temporary or re.search(r"réglementation temporaire|stationnement temporaire",text,re.I):
                    issue="Mesure temporaire, vérifier sa période"
                if ocr:
                    issue=issue or "Lecture du scan à vérifier"
                key=(place,field,value,meta.get("service"),meta.get("year"),number)
                if key in seen:
                    return
                seen.add(key)
                row=dict(place=place,field=field,value=value,excerpt=excerpt,**meta)
                if issue:
                    row["issue"]=issue
                if place=="Secteur de l’arrêté" or field in ("project","restriction") or temporary:
                    row["contextOnly"]=True
                if pdf:
                    row["page"]=number
                out.append(row)

            def service(place,label,match,issue=""):
                kind=faits.service_type(label)
                add(place,"category",identite.SERVICES[kind],match,service=kind,issue=issue)

            def practical(place,label,value,excerpt,issue=""):
                fact=dict(champ=label,documentaire=value,tag="info",metier={"cible":{"type":"spot"}})
                for key,val,warning in pratique.web_values(fact):
                    add(place,key,val,excerpt,issue=issue or warning)

            # Réutiliser les règles des fiches touristiques uniquement sur une phrase
            # attribuable à un seul lieu. Un nom dans le menu ne suffit pas.
            for sentence in re.split(r"(?<=[.!?])\s+",text):
                if not re.search(r"\b(?:aire|parking|camping|stationnement)\b",sentence,re.I):
                    continue
                names=[place for place,rx in (locations or {}).items() if re.search(r"\b"+rx+r"\b",sentence,re.I)]
                if len(names)!=1 or re.search(r"\b(?:projet|ancien|ancienne|propos[eé]|sans|sauf|interdit|pas|fermé|prévu)\b",sentence,re.I):
                    continue
                for item in place_facts(sentence):
                    if item["field"]=="rate":
                        # Conserver les réserves de la grille tarifaire et du scan.
                        for key,val,warning in tarifs.web_values(dict(champ="Forfait journalier",documentaire=item["value"],tag="info")):
                            add(names[0],key,val,item["excerpt"],issue=warning,year=item.get("year"))
                    else:
                        add(names[0],**item)

            # Les valeurs extraites doivent être reliées au bon lieu, pas simplement à la page.
            for v in values:
                start,end=v["start"],v["end"]
                left=text[max(0,start-205):start]
                right=text[end:end+90]
                if v["type"]=="capacity" and host=="www.ville-paimpol.fr":
                    amount=re.match(r"\d+",v["value"])[0]
                    if "emplacement" in v["value"].lower() and (
                        re.search(r"camping municipal de Cruckin.{0,150}dispose de $",left,re.I) or
                        (re.search(r"camping (?:municipal )?de Cruckin",text,re.I)
                         and re.search(r"Camping à taille humaine, on y trouve $",left,re.I))):
                        issue="Distinguer les emplacements et les hébergements locatifs"
                        add("Cruckin","capacity",amount,v["value"],issue=issue)
                    elif "places" in v["value"].lower():
                        site=re.search(r"Aire (Pierre Loti|Chateaubriand) (?:Rue|Avenue) \1[^\d]{0,80}\. $",left,re.I)
                        if site and re.search(r"aires de stationnement pour camping.car",text[:start],re.I):
                            add(site[1],"capacity",amount,site[0]+v["value"],
                                issue="Capacité réservée aux camping-cars, vérifier le périmètre")
                        line=re.search(r"(Gare|Place de Bretagne|Champ de foire|Vieux Paimpol) : $",left,re.I)
                        if line and re.search(r"parkings? gratuits? : [^.?]{0,160}$",left,re.I):
                            name=line[1]
                            add(name,"capacity",amount,line[0]+v["value"])
                            for field,val,issue in tarifs.web_values(dict(champ="Stationnement gratuit",documentaire="gratuit",tag="info")):
                                add(name,field,val,"Parkings gratuits · "+line[0]+v["value"],issue=issue)
                if v["type"]=="price" and host=="plehedel.fr":
                    # Ne jamais reprendre les amendes, le tarif de vidange ou les prix voisins.
                    rate=re.search(r"(24 heures = )$",left,re.I)
                    fee=re.match(r" les 24 heures\b",right,re.I)
                    context=text[max(0,start-900):start]
                    if not (rate or fee) or not re.search(r"tarifs (?:de l.)?aire.{0,42}camping[ -]cars?",context,re.I):
                        continue
                    years=re.findall(r"(?:usagers en |janvier )(20\d\d)\b",context,re.I)
                    if not years or not tarifs.amounts(v["value"]):
                        continue
                    excerpt=(rate[0] if rate else "")+v["value"]+(fee[0] if fee else "")
                    year=years[-1]
                    add("Roudou-Hellou","charge",v["value"]+" / 24 h",excerpt,year=year,
                        issue="Grille municipale par durée à vérifier")
                if v["type"]=="duration" and host=="www.ville-paimpol.fr":
                    m=re.search(r"Bornes de services Avenue Chateaubriand [^.]{0,100}Le stationnement consécutif est de $",left,re.I)
                    if m and right.startswith(" maximum"):
                        practical("Chateaubriand","Séjour maximal",v["value"],"Le stationnement consécutif est de "+v["value"]+" maximum",
                                  "Vérifier à quelles aires la limite s’applique")

            # Un arrêté peut viser un secteur entier. Garder la preuve sans lui inventer un spot.
            if pdf and "stationnement" in text.lower():
                for m in re.finditer(r"durée maximale de stationnement est (?:de |limitée à )(\d+|une|deux) (heures?|minutes?)",text,re.I):
                    qty={"une":"1","deux":"2"}.get(m[1].lower(),m[1].lstrip("0") or "0")
                    practical("Secteur de l’arrêté","Zone bleue",qty+" "+m[2],m[0],"Périmètre et dérogations à vérifier")
            if host=="plehedel.fr":
                m=re.search(r"Roudou[ -]Hellou dispose de bornes de distribution d.eau, d.électricité, de sanitaires et d.une aire de vidange",text,re.I)
                if m:
                    for label in ("Eau","Électricité","Vidange"):
                        service("Roudou-Hellou",label,m[0])
                m=re.search(r"propose d.interdire les caravanes sur l.aire de service pour camping-cars à compter du \d+(?:er)? \w+ 20\d\d",text,re.I)
                if m:
                    add("Aire de camping-cars","restriction","Caravanes",m[0],issue="Proposition municipale, application à vérifier")
            if host=="www.lanloup.bzh":
                m=re.search(r"Camping « le Neptune »[^/]{0,75}(https://www\.leneptune\.com/fr)\b",text,re.I)
                if m:
                    add("Neptune","website",m[1],"Camping « le Neptune » · "+m[1])
                m=re.search(r"projet de fourniture et pose de \d+ bornes prises de courant au « Parking du Bourg",text,re.I)
                if m:
                    add("Parking du Bourg","project","Bornes électriques",m[0],issue="Projet, mise en service non établie")
            if host=="www.ville-paimpol.fr":
                m=re.search(r"Bornes de services Avenue Chateaubriand Eau potable, eaux usées, électricité",text,re.I)
                if m:
                    for label in ("Eau","Électricité","Vidange"):
                        service("Chateaubriand",label,m[0])
                if re.search(r"camping municipal de Cruckin",text,re.I):
                    m=re.search(r"Les emplacements sont équipés de bornes électriques et des fontaines à eau",text,re.I)
                    if m:
                        for label in ("Eau","Électricité"):
                            service("Cruckin",label,m[0])
                    m=re.search(r"Le camping municipal est ouvert (du .{1,32}? au \d+ \w+)",text,re.I)
                    if m:
                        practical("Cruckin","Dates d’ouverture",m[1],m[0],"Saison sans année à vérifier")
    return out
