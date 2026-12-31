"""Informations pratiques de Découvertes. Les montants restent traités par tarifs."""
from datetime import date
import json
import re

SPOT = ("hours", "seasonal", "maxstay", "height")
SERVICE = ("hours", "seasonal", "access")
IMPLICIT = {"hours": "24 h/24", "seasonal": "Toute l’année"}
CONTINUOUS = re.compile(
    r"(?:(?:ouverture(?: borne)?|ouverte?) )?24\s*(?:h|heures)?\s*(?:/|sur)\s*"
    r"(?:7|24(?:\s*h)?(?:[ ,·]+7\s*(?:j|jours)?\s*(?:/|sur)\s*7)?)"
)
YEAR_ROUND = re.compile(r"(?:(?:ouverte?|ouverture) )?(?:(?:toute|à) l'année|365 jours (?:par an|sur 365))")
TAGS = dict(hours="opening_hours", seasonal="seasonal", maxstay="maxstay", height="maxheight", access="access")
LABELS = {
    "hours": {"Ouverture 24 h/24", "Ouverture", "Fermeture", "Fermeture de nuit du terrain",
              "Restriction nocturne", "Borne 24 h/24", "Disponibilité · Eau", "Disponibilité · Électricité"},
    "seasonal": {"Dates d’ouverture", "Ouverture annuelle", "Période de la borne"},
    "maxstay": {"Séjour maximal", "Durée de stationnement", "Durée autorisée", "Durée indiquée", "Zone bleue"},
    "height": {"Hauteur maximale"},
    "access": {"Conditions d’accès", "Accès au service"},
}
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
MONTH_NUM = {m:n for names in (MONTHS, "january february march april may june july august september october november december".split())
             for n,m in enumerate(names,1)}
RANGE = re.compile(r"(?:du|from) (\d{1,2}) (\w+) (20\d\d) (?:au|until) (\d{1,2}) (\w+) (20\d\d)")
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?: \d{1,2})?"
SEASON_ONLY = re.compile(rf"{MONTH}\s*-\s*{MONTH}(?: off)?", re.I)


def simple_confirmation(fact, key, value):
    """Seule une lecture certaine permet de lever une ancienne demande générique."""
    if fact["tag"] not in ("review", "restrict") or fact["metier"]["cible"].get("statut") not in ("fort", "rattache"):
        return False
    reading = next((r for r in fact["metier"].get("lectures", []) if r["champ_copie"] == key), {})
    normalized, _, caution = normalize(key, value)
    if caution:
        return False
    generic = fact.get("statut") == "À contrôler" and not fact.get("reason")
    if reading.get("etat_lecture") in ("vide_verifie_copie", "inconnu"):
        # L'ancien signalement d'une limite n'est pas une contradiction si
        # le champ est vide et la durée est explicite et sans condition.
        return (generic or (normalized == IMPLICIT.get(key) and fact.get("statut") == "Confirmation")
                or (key == "maxstay" and fact["tag"] == "restrict" and not fact.get("reason")))
    return (reading.get("etat_lecture") == "renseigne" and (generic or fact.get("statut") == "Apport")
            and normalize(key, reading["valeur_actuelle"])[0] == normalized)


def web_values(fact):
    label = fact["champ"]
    value = str(fact["documentaire"]).strip()
    if not value or fact["tag"] in ("history", "delete", "near"):
        return []
    key = next((k for k, labels in LABELS.items() if label in labels), None)
    if label == "Nuitée" and re.search(r"\d\s*h", value) and not re.search("€|EUR", value, re.I):
        key = "hours"
    service = fact["metier"]["cible"]["type"] == "service"
    if key not in (SERVICE if service else SPOT):
        return []
    issue = ""
    if fact["tag"] in ("conflict", "review", "restrict") and not simple_confirmation(fact, key, value):
        issue = fact.get("reason") or "Observation signalée à vérifier"
    if label == "Fermeture de nuit du terrain":
        value = "Terrain fermé la nuit"
        issue = "Plage de fermeture non précisée. La mention ne permet pas de conclure à une interdiction de nuitée."
    elif label.startswith("Disponibilité"):
        issue = "Interruption temporaire à vérifier"
    elif label in ("Durée indiquée", "Durée autorisée", "Zone bleue"):
        issue = "Durée dépendante du secteur ou de la plage horaire"
    return [(key, value, issue)]


def osm_values(obj, point, host):
    if obj["mode"] == "ancien":
        return
    service = point["kind"] == "service"
    prefix = ""
    if obj["mode"] != "objet" or (service and obj["key"] == (host or {}).get("originId")):
        tag = {"electricity":"power_supply", "dump":"sanitary_dump_station", "water":"water_point",
               "toilets":"toilets", "shower":"shower"}.get(point["type"])
        if not service or not tag:
            return
        prefix = tag + ":"
    tags = obj["tags"]
    for field in SERVICE if service else SPOT:
        key = prefix + TAGS[field]
        values = {k:tags[k] for k in (key, key+":conditional") if tags.get(k)}
        if field == "hours" and not service and tags.get("motorhome:overnight"):
            values["motorhome:overnight"] = tags["motorhome:overnight"]
        if not values:
            continue
        src = dict(ref=obj["key"], type="osm", origine="osm", lieu=20,
                   url="https://www.openstreetmap.org/"+obj["key"].replace(":", "/"),
                   version=obj["version"], revision=obj["ts"], validite=None,
                   extrait=json.dumps(values, ensure_ascii=False))
        issue = ""
        if key+":conditional" in values:
            issue = "Condition OSM à vérifier"
        if "motorhome:overnight" in values:
            issue = "Stationnement nocturne et horaires d’accès à distinguer"
        value = values.get(key) or src["extrait"]
        if field == "hours" and SEASON_ONLY.fullmatch(value):
            field = "seasonal"
            src["tag"] = key
        yield field, value, src, issue


def normalize(field, value):
    """Valeur comparable, précision, éventuelle réserve. Ne pas convertir une nuitée en 24 h."""
    raw = " ".join(str(value).split())
    text = raw.lower().replace("’", "'")
    if field == "maxstay":
        text = re.sub(r"^durée de stationnement | maximum$", "", text).replace("une nuit", "1 nuit")
        m = re.fullmatch(r"([1-9]\d*)\s*(h|heures?|hours?|j|jours?|days?|nuits?|nuitées?|nights?)", text)
        if m:
            n, unit = int(m[1]), m[2][0]
            if unit == "n":
                return f"{n} nuit" + ("s" if n > 1 else ""), 15, ""
            return f"{n if unit == 'h' else n*24} h", 15, ""
    if field == "height":
        m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(m|cm)?", text)
        if m:
            metres = float(m[1].replace(",", ".")) / (100 if m[2] == "cm" else 1)
            if 0 < metres <= 10:
                return f"{metres:g} m".replace(".", ","), 15, ""
    if field == "access":
        if text in ("yes", "public", "accès public", "ouvert à tous"):
            return "public", 15, ""
        if text in ("customers", "réservé aux clients", "clients uniquement"):
            return "customers", 15, ""
    if field == "hours":
        if CONTINUOUS.fullmatch(text):
            return "24 h/24", 15, ""
        m = re.fullmatch(r"(?:mo-su )?([01]?\d|2[0-3])[:h]([0-5]\d)\s*[-–]\s*([01]?\d|2[0-3])[:h]([0-5]\d)", text)
        if m:
            return f"{int(m[1]):02}:{m[2]}-{int(m[3]):02}:{m[4]}", 15, ""
    if field == "seasonal":
        if SEASON_ONLY.fullmatch(text):
            return text.title().replace(" Off", " off"), 10, "Période OSM sans année précisée"
        if text in ("non", "no") or YEAR_ROUND.fullmatch(text):
            return "Toute l’année", 15, ""
        if text == "yes":
            return "Saisonnier", 5, "Période non précisée"
        if RANGE.fullmatch(text):
            return raw, 15, ""
    return raw, 5, "Formulation ou conditions à vérifier"


def measure(field, value, source, as_of, issue):
    normalized, precision, caution = normalize(field, value)
    if normalized == IMPLICIT.get(field) and re.search(
            r"\b(?:sauf|excepté|uniquement|interdit\w*|fermé\w*|fermeture|hors saison|sur réservation)\b",
            source.get("extrait") or "", re.I):
        issue = issue or "Condition d’ouverture à vérifier dans l’extrait"
    if field == "seasonal":
        m = RANGE.fullmatch(normalized.lower())
        if m:
            try:
                start, end = [date(int(m[i+2]), MONTH_NUM[m[i+1]], int(m[i])) for i in (1,4)]
            except (ValueError, KeyError):
                return normalized, 5, "Dates non reconnues"
            normalized = f"Du {start.day} {MONTHS[start.month-1]} {start.year} au {end.day} {MONTHS[end.month-1]} {end.year}"
            source["validite"] = start.isoformat()
            if end < start or end < as_of:
                issue = "Période terminée ou incohérente. Ne pas reconduire les dates."
            elif start > as_of:
                issue = "Saison à venir. Vérifier la période avant publication."
        elif normalized == "Toute l’année":
            year = re.search(r"(?:toute l.année|à l.année|365 jours par an)\s*[(]?(20\d\d)", source.get("extrait") or "", re.I)
            if year:
                source["validite"] = year[1]
                normalized += " " + year[1]
                issue = "Ouverture attestée pour cette année uniquement"
    return normalized, precision, issue or caution
