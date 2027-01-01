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
ANNUAL_DATE = re.compile(YEAR_ROUND.pattern + r"\s+\(?(20\d\d)\b\)?", re.I)
NIGHT_WINDOW = re.compile(
    r"(?:stationnement de nuit de )?([01]?\d|2[0-3])\s*h\s*[-–à]\s*([01]?\d|2[0-3])\s*h"
    r"(?:,?\s*\(?renouvelable (?:une|1) fois\)?)?", re.I)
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
SCHOOL = re.compile(r"vacances scolaires de la zone ([abc]) uniquement", re.I)
PERIOD_SEPARATOR = " · "
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?: \d{1,2})?"
SEASON_ONLY = re.compile(rf"{MONTH}\s*-\s*{MONTH}(?: off)?", re.I)


def opening_facts(facts):
    """Un calendrier par document, sans mélanger les sources ni les services."""
    dates, rules = {}, {}
    for i, f in enumerate(facts):
        if f["champ"] == "Dates d’ouverture":
            dates.setdefault(f["document"], []).append(i)
        if f["champ"] == "Ouverture" and SCHOOL.fullmatch(str(f["documentaire"])):
            rules.setdefault(f["document"], []).append(i)
    if not dates and not rules:
        return facts
    result = dict(enumerate(facts))
    for doc in dates.keys() | rules.keys():
        indices = dates.get(doc, [])
        labels = rules.get(doc, [])
        if len(labels) > 1 or any(facts[i]["statut"] not in
                ("Donnée datée", "À contrôler", "Apport", "Fait candidat", "Restriction à vérifier")
                for i in indices + labels):
            continue
        periods = list(dict.fromkeys(str(facts[i]["documentaire"]) for i in indices))
        if any(not RANGE.fullmatch(p.lower()) for p in periods):
            continue
        calendar = PERIOD_SEPARATOR.join(periods)
        if labels:
            first = labels[0]
            rule = facts[first]
            zone = SCHOOL.fullmatch(rule["documentaire"])[1]
            excerpt = rule.get("extrait") or ""
            # Ne jamais déduire une zone scolaire des seules dates du calendrier.
            if not re.search(r"uniquement pendant les (?:périodes de )?vacances scolaires de la zone "
                             + zone + r"\s*(?:[.]|$)", excerpt, re.I):
                continue
            result[first] = dict(rule, champ="Dates d’ouverture",
                                 extrait=excerpt + ("\nCalendrier publié — "+calendar if calendar else ""))
        elif len(indices) > 1:
            first = indices[0]
            result[first] = dict(facts[first], documentaire=calendar, extrait=calendar)
        else:
            continue
        for i in indices:
            if i != first:
                del result[i]
    return list(result.values())


def night_schedule(fact):
    """Le libellé Nuitée désigne tantôt un prix, tantôt une plage de stationnement."""
    if fact["champ"] != "Nuitée":
        return False
    value = str(fact.get("documentaire") or "")
    return bool(re.search(r"\d\s*h", value, re.I)) and not re.search("€|EUR", value, re.I)


def night_rule(text):
    match = NIGHT_WINDOW.fullmatch(text)
    if not match or int(match[1]) <= int(match[2]):
        return None
    renewal = ", renouvelable une fois" if "renouvelable" in text.lower() else ""
    return f"Stationnement de nuit de {int(match[1])} h à {int(match[2])} h{renewal}"


def documented_night(value, excerpt):
    # L'autorisation, les deux heures et le renouvellement doivent être attestés
    # ensemble. Un tarif de nuit ou les horaires d'un équipement ne suffisent pas.
    text = " ".join(excerpt.split())
    if re.search(r"\b(?:sauf|excepté|uniquement|interdit\w*|fermé\w*|pas de|aucun|hors saison|sur réservation)\b",
                 text, re.I):
        return False
    matches = re.findall(
        r"\bstationnement autorisé (?:à la nuitée )?de ([^.;]{1,80}?)"
        r"(?: par arrêté municipal| limitée? à \d+ emplacements?)?(?=[.;]|$)", text, re.I)
    return len(matches) == 1 and night_rule(matches[0]) == value


def simple_confirmation(fact, key, value):
    """Seule une lecture certaine permet de lever une ancienne demande générique."""
    if (key == "seasonal" and fact["tag"] == "review" and not fact.get("reason")
            and fact.get("statut") in ("Donnée datée", "Fait candidat", "À contrôler")
            and fact["metier"]["cible"].get("statut") in ("fort", "rattache", "candidat")
            and all(RANGE.fullmatch(p.lower()) for p in value.split(PERIOD_SEPARATOR))):
        # Le millésime et la cohérence du calendrier sont contrôlés dans measure.
        return True
    if fact["tag"] not in ("review", "restrict") or fact["metier"]["cible"].get("statut") not in ("fort", "rattache"):
        return False
    reading = next((r for r in fact["metier"].get("lectures", []) if r["champ_copie"] == key), {})
    normalized, _, caution = normalize(key, value)
    if caution:
        return False
    generic = fact.get("statut") == "À contrôler" and not fact.get("reason")
    if key == "hours" and night_schedule(fact):
        state = reading.get("etat_lecture")
        same = state == "renseigne" and normalize(key, reading["valeur_actuelle"])[0] == normalized
        return (not fact.get("reason") and bool(night_rule(normalized))
                and (same or state in ("vide_verifie_copie", "inconnu")))
    if reading.get("etat_lecture") in ("vide_verifie_copie", "inconnu"):
        if (key == "seasonal" and normalized == IMPLICIT["seasonal"]
                and fact.get("statut") == "Donnée datée" and not fact.get("reason")
                and ANNUAL_DATE.search((fact.get("extrait") or "").replace("’", "'"))):
            return True
        if key == "seasonal" and (SCHOOL.fullmatch(normalized) or PERIOD_SEPARATOR in normalized):
            return not fact.get("reason")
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
    if night_schedule(fact):
        value = night_rule(value) or value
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
        if text.startswith("stationnement de nuit de ") and (rule := night_rule(text)):
            return rule, 15, ""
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
        if year := ANNUAL_DATE.fullmatch(text):
            return "Toute l’année " + year[1], 15, ""
        if text == "yes":
            return "Saisonnier", 5, "Période non précisée"
        if zone := SCHOOL.fullmatch(text):
            return f"Vacances scolaires de la zone {zone[1].upper()} uniquement", 15, ""
        if all(RANGE.fullmatch(period) for period in text.split(PERIOD_SEPARATOR)):
            return raw, 15, ""
    return raw, 5, "Formulation ou conditions à vérifier"


def annual_with_payment(value):
    """Reconnaître la saison sans enlever la précision tarifaire de la fiche VSF."""
    opening, sep, fee = str(value).lower().replace("’", "'").partition(";")
    return bool(sep and YEAR_ROUND.fullmatch(opening.strip()) and re.fullmatch(
        r"(?:stationnement )?payant du \d{1,2}/\d{1,2} au \d{1,2}/\d{1,2}", fee.strip()))


def published_2027(proof):
    """Une collecte récente ne date pas le contenu d’une source."""
    src = proof["source"]
    if src.get("reconduction") or src.get("annee_passee"):
        return False
    if src.get("validite"):
        return str(src["validite"])[:4] == "2027" or (
            proof["champ"] == "seasonal" and "2027" in proof["valeur"])
    return any(str(src.get(k, ""))[:4] == "2027" for k in ("maj", "revision"))


def season_fallback(proofs):
    """Arbitrer entre les calendriers d’une même cible avant de compter les votes."""
    past = [p for p in proofs if (p["source"].get("report_possible") and p["source"].get("annee_passee")) or p["source"].get("reconduction")]
    if not past:
        return proofs, []
    current = [p for p in proofs if p not in past]
    if any(published_2027(p) for p in current):
        return current, past
    if any(p["valeur"] == IMPLICIT["seasonal"] and not p["reserve"] for p in current):
        # La confirmation directe suffit, sans bonus pour le calendrier précédent.
        return proofs, []
    for proof in past:
        if proof["source"].get("reconduction"):
            current.append(proof)
            continue
        source = dict(proof["source"], reconduction="2027")
        source.pop("annee_passee")
        current.append(dict(proof, source=source, valeur=IMPLICIT["seasonal"], reserve=""))
    return current, []


def calendar_text(periods):
    return PERIOD_SEPARATOR.join(
        f"Du {a.day} {MONTHS[a.month-1]} {a.year} au {b.day} {MONTHS[b.month-1]} {b.year}"
        for a,b in periods)


def measure(field, value, source, as_of, issue):
    normalized, precision, caution = normalize(field, value)
    excerpt = source.get("extrait") or ""
    if field == "seasonal" and ANNUAL_DATE.fullmatch(normalized.replace("’", "'")):
        normalized = IMPLICIT["seasonal"]
    if field == "hours" and normalized.startswith("Stationnement de nuit de ") and not documented_night(normalized, excerpt):
        issue = issue or "Conditions du stationnement de nuit à vérifier dans la source"
    conditions = re.sub(r"\bgratuite? hors saison\b", "", excerpt, flags=re.I) if field=="seasonal" else excerpt
    if normalized == IMPLICIT.get(field) and re.search(
            r"\b(?:sauf|excepté|uniquement|interdit\w*|fermé\w*|fermeture|hors saison|sur réservation)\b",
            conditions, re.I):
        issue = issue or "Condition d’ouverture à vérifier dans l’extrait"
    if field == "seasonal":
        matches = [RANGE.fullmatch(period) for period in normalized.lower().split(PERIOD_SEPARATOR)]
        if all(matches):
            try:
                periods = sorted({tuple(date(int(m[i+2]), MONTH_NUM[m[i+1]], int(m[i]))
                                        for i in (1,4)) for m in matches})
            except (ValueError, KeyError):
                return normalized, 5, "Dates non reconnues"
            normalized = calendar_text(periods)
            if any(end < start for start,end in periods):
                return normalized, 5, "Période incohérente"
            if as_of.year == 2027:
                # Une période à cheval sur le Nouvel An est déjà applicable en 2027.
                explicit = [(a,b) for a,b in periods if a.year <= 2027 <= b.year]
                if explicit:
                    if explicit != periods:
                        source["valeur_origine"] = normalized
                        periods = explicit
                elif all(a.year == b.year == 2026 for a,b in periods):
                    source.update(reconduction="2027", valeur_origine=normalized,
                                  validite=periods[0][0].isoformat())
                    periods = [(a.replace(year=2027), b.replace(year=2027)) for a,b in periods]
                normalized = calendar_text(periods)
            active = next((start for start,end in periods if start <= as_of <= end), None)
            if not source.get("reconduction"):
                source["validite"] = (active or periods[0][0]).isoformat()
            if all(end < as_of for _,end in periods):
                issue = "Période terminée ou incohérente. Ne pas reconduire les dates."
            elif not active and not (as_of.year == 2027 and all(a.year <= 2027 <= b.year for a,b in periods)):
                issue = "Saison à venir. Vérifier la période avant publication."
        elif normalized == "Toute l’année":
            years = {y for text in (str(value), excerpt) for y in ANNUAL_DATE.findall(text.replace("’", "'"))}
            if re.fullmatch(r"20\d\d", str(source.get("validite"))):
                years.add(str(source["validite"]))
            if len(years) > 1:
                issue = issue or "Plusieurs années d’ouverture à vérifier"
            elif years:
                year = years.pop()
                source["validite"] = year
                if int(year) != as_of.year:
                    normalized += " " + year
                    if not issue and int(year) < as_of.year:
                        source["annee_passee"] = True
                        if year == "2026" and as_of.year == 2027:
                            source["report_possible"] = True
                    issue = issue or f"Ouverture attestée pour {year} uniquement"
    return normalized, precision, issue or caution
