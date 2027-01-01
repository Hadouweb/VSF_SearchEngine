"""Décisions tarifaires hors ligne sur les preuves qualifiées de la revue."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from matching import confiance, identite, pratique, proximite
from matching.datatourisme import observations as dt_values

CONFIG = json.loads((Path(__file__).parents[1] / "config/price_sources.json").read_bytes())
FIELDS = ("pricing", "charge")
WEB_RATES = {"Nuitée", "Forfait journalier", "Forfait camping-car", "Tarif de nuit",
             "Prix anglais", "Tarif traduit", "Vidange seule", "Tarif vidange",
             "Tarif électricité", "Électricité · prix", "Forfait borne", "Tarif de la borne"}
WEB_FEES = {"Stationnement", "Stationnement gratuit", "Stationnement FR",
            "Stationnement EN", "Stationnement DE", "Services gratuits"}
MONEY = re.compile(r"(?:(?:€|EUR)\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*(?:€|EUR))", re.I)
DAY = re.compile(r"journalier|daily|/ ?jour|par jour|/ ?day", re.I)
NIGHT = re.compile(r"nuit|night", re.I)
RATE_YEAR = re.compile(r"\b(?:tarifs?|rates?|prix)\s+(20\d\d)\b(?!\s*(?:€|EUR))", re.I)


def source_for(url):
    host = (urlsplit(url).hostname or "").lower()
    for domain, source in CONFIG["domains"].items():
        if host == domain or host.endswith("." + domain):
            return source
    return "inconnu", host


def office_homepage(value):
    key = identite.website_key(value)
    return bool(key and key[0] in CONFIG["domains"] and not any(key[1:]))


def freshness(valid, as_of):
    """Date d'application attestée uniquement. Une année seule est datée au 1er janvier."""
    if not valid:
        return 5
    start = date.fromisoformat(valid if len(valid) > 4 else valid + "-01-01")
    months = (as_of.year - start.year)*12 + as_of.month - start.month - (as_of.day < start.day)
    return 0 if months < 0 else 15 if months < 6 else 12 if months <= 12 else 8 if months <= 24 else 5 if months <= 36 else 2


def amounts(text):
    return [int(Decimal((a or b).replace(",", "."))*100) for a, b in MONEY.findall(str(text))]


def positive_rate(text):
    numbers = amounts(text)
    return bool(numbers) and all(numbers) and not re.search(r"(?<!\d)[-−]\s*(?:\d|€|EUR)", text, re.I)


def unit(text):
    if NIGHT.search(text):
        return "nuit"
    if DAY.search(text):
        return "jour"
    if re.search(r"\b24\s*h", text, re.I):
        return "24h"
    for pattern in ("kWh", "litres?", "heure", "vidange"):
        if re.search(pattern, text, re.I):
            return text.split("/")[-1].strip().lower() if "/" in text else pattern
    return ""


def value_key(field, value):
    if field=="capacity":
        return str(value).strip()
    if field in identite.FIELDS:
        return identite.value_key(field, value)
    if field not in FIELDS:
        return pratique.normalize(field, value)[0]
    if field == "pricing":
        return value
    text = " ".join(value.lower().split())
    # Ne rapprocher automatiquement que les tarifs simples, à unité et minimum identiques.
    rest = MONEY.sub("", text)
    rest = re.sub(r"dès|à partir de|/|par |nuitée|nuit|jour|day|24\s*h", "", rest)
    if len(amounts(text)) == 1 and not rest.strip():
        return (amounts(text)[0], unit(text), bool(re.search("dès|à partir de", text)))
    return text


def evidence(field, value, source, as_of, issue="", precision=15):
    if field in identite.FIELDS or field=="capacity":
        if field=="name" and identite.name_key(value) in identite.GENERIC:
            precision = 5
    elif field not in FIELDS:
        value, precision, issue = pratique.measure(field, value, source, as_of, issue)
    else:
        # Seule l'année de la grille tarifaire fait foi. Une collecte en 2026
        # ou une date d'ouverture voisine ne suffit pas à dater un prix.
        source = source.copy()
        valid = str(source.get("validite") or "")
        if valid:
            source["validite"] = valid
            if as_of.year == 2027 and valid[:4] == "2026":
                source.update(reconduction="2027", valeur_origine=value)
                if field == "charge":
                    value = RATE_YEAR.sub(lambda m: m[0][:-4]+"2027" if m[1]=="2026" else m[0],value)
            elif valid[:4] != str(as_of.year):
                issue = issue or "Autre année tarifaire"
        period = unit(value)
        if field == "pricing" or period == "nuit" or (period and "camping" in value.lower()):
            precision = 15
        else:
            precision = 10 if period else 5
    parts = dict(autorite=CONFIG["authority"][source["type"]], lieu=source["lieu"],
                 actualite=freshness(source.get("validite"), as_of), precision=precision)
    if field == "gps" and source["type"] == "osm":
        parts = dict(gps_osm=confiance.OSM_GPS_SCORE)
    return dict(champ=field, valeur=value, source=source, detail=parts,
                score=sum(parts.values()), reserve=issue)


def indicative(field, value, kind, location, as_of, excerpt=""):
    """Note documentaire sans bonus, jamais transmise à decide ou à retain."""
    src = dict(type=kind, lieu=location, extrait=excerpt)
    proof = evidence(field, value, src, as_of)
    return dict(score=proof["score"], detail=proof["detail"])


def independent_origins(proofs):
    """Relier les diffusions d'une même source, même entre deux collecteurs."""
    families = []
    for proof in proofs:
        src = proof["source"]
        if src["type"] == "inconnu":
            continue
        keys = {("origine", src["origine"])}
        if src.get("empreinte"):
            keys.add(("empreinte", src["empreinte"]))
        if host := urlsplit(src.get("url") or "").hostname:
            keys.add(("domaine", host.removeprefix("www.")))
        # Une nouvelle preuve peut raccorder deux familles déjà rencontrées.
        separate = []
        for family in families:
            if keys.isdisjoint(family):
                separate.append(family)
            else:
                keys.update(family)
        families = [*separate, keys]
    return len(families)


def candidates(field, observations):
    grouped = defaultdict(list)
    selected = [obs for obs in observations if obs["champ"] == field]
    superseded = []
    if field == "seasonal":
        selected, superseded = pratique.season_fallback(selected)
    elif field in FIELDS and any(pratique.published_2027(p) for p in selected):
        superseded = [p for p in selected if p["source"].get("reconduction")]
        selected = [p for p in selected if not p["source"].get("reconduction")]
    for obs in selected:
        grouped[value_key(field, obs["valeur"])].append(obs)
    historical = []
    annual = pratique.IMPLICIT["seasonal"]
    if field == "seasonal" and any(not o["reserve"] for o in grouped.get(annual, ())):
        # Une ancienne ouverture annuelle concordante reste consultable, sans
        # participer au score ni créer une autre saison face à seasonal=no.
        for key, proofs in list(grouped.items()):
            if all(p["source"].get("annee_passee") for p in proofs):
                historical.extend(grouped.pop(key))
    result = []
    for group in grouped.values():
        best = max(group, key=lambda x: x["score"])
        bonus = (0, 0, 8, 12, 15)[min(4, independent_origins(group))]
        candidate = dict(valeur=best["valeur"], score=best["score"]+bonus,
                         detail={**best["detail"], "confirmation": bonus}, preuves=group)
        if historical and best["valeur"] == annual:
            candidate["archives"] = historical
        result.append(candidate)
    result.sort(key=lambda c: -c["score"])
    if superseded:
        result[0]["remplacees"] = superseded
    return result


def daily_total(fact, document):
    """Relier une nuitée de 24 h à son total journalier, taxe comprise."""
    if fact["champ"] not in ("Nuitée", "Tarif de nuit") or fact["tag"] == "conflict":
        return None
    summary = " ".join(str(fact["documentaire"]).split())
    if not re.fullmatch(MONEY.pattern + r" dont (?:la )?taxe (?:de séjour )?de "
                        + MONEY.pattern + r"(?:, services inclus)?", summary, re.I):
        return None
    total, tax = amounts(summary)
    text = " ".join((document or fact.get("extrait") or "").split())
    # La fenêtre courte de l'observation peut omettre le détail du calcul.
    # Exiger un seul décompte explicite, sans fourchette ni tarif conditionnel.
    matches = list(re.finditer(
        r"\bnuitée de 24\s*(?:h|heures?)\b.{0,240}?\btaxe de séjour\b.{0,180}?"
        r"\bau total\b[^€]{0,40}?" + MONEY.pattern + r"\s*(?:par|/)\s*jour\b", text, re.I))
    if len(matches) != 1:
        return None
    detail = matches[0][0]
    if re.search(r"\b(?:saison|dès|à partir|sauf|selon|par personne|supplément)\b", detail, re.I):
        return None
    prices = amounts(detail)
    if not (0 < tax < total and prices == [total-tax, tax, total]):
        return None
    # Garder le détail de la taxe et des prestations, sans les ajouter au total.
    value = MONEY.sub(lambda m: m[0]+" / 24 h", summary, count=1)
    return value, detail


def web_values(fact):
    label, text = fact["champ"], str(fact["documentaire"]).strip()
    if label not in WEB_FEES | WEB_RATES:
        return []
    numbers = amounts(text)
    issue = ""
    if fact["tag"] == "conflict":
        issue = "Contradiction documentaire"
    if label in ("Forfait borne", "Services gratuits", "Tarif de la borne"):
        issue = "Prestation collective à attribuer"
    if label in WEB_FEES or not numbers:
        if re.search(r"\b(?:gratuit\w*|free)\b", text, re.I):
            if numbers or re.search(r"\b(?:payant\w*|sauf|uniquement|hors|réservé\w*|clients?|si|non|pas|not|only)\b", text, re.I):
                issue = issue or "Conditions de gratuité à vérifier"
            return [("pricing", "free", issue)]
        if re.search("payant", text, re.I):
            return [("pricing", "paid", issue)]
        return []
    # Un ancien libellé de nuitée ne doit pas transformer un prix par jour.
    daily = label in ("Nuitée", "Tarif de nuit") and any(
        amounts(m[0]) == numbers[:1] for m in re.finditer(
            MONEY.pattern + r"\s*(?:par|/)\s*jour\b", fact.get("extrait") or "", re.I))
    if label in ("Nuitée", "Tarif de nuit") and not NIGHT.search(text) and not daily:
        text += " / nuit"
    if label == "Vidange seule":
        text += " / vidange"
    if label == "Forfait journalier" and not DAY.search(text):
        text += " / jour"
    if not positive_rate(text) or (len(numbers) > 1 and numbers[-1] < numbers[0] and "dont taxe" not in text):
        issue = "Montant ou fourchette incohérente"
    if re.search(r"cabanétape|locatif", text, re.I):
        issue = "Prestation potentiellement différente"
    rate_issue = issue
    if not unit(text) or "unité à" in text:
        rate_issue = "Unité à préciser"
    if "daily rate" in text.lower():
        rate_issue = "Vérifier la traduction de la formule"
    if re.search(r"saison|juillet|juin|septembre|dont taxe|services inclus", text, re.I):
        rate_issue = "Conditions de séjour ou saisons à interpréter"
    if daily:
        rate_issue = "L’extrait indique un tarif par jour, le relevé indique une nuitée. Vérifier l’unité."
    return [("pricing", "paid", issue), ("charge", text, rate_issue)]


def web_source(fact, doc, location):
    kind, family = source_for(fact["url"])
    # Seul un millésime de grille tarifaire lié à l'extrait peut dater le tarif.
    valid = None
    if fact["champ"] in WEB_FEES | WEB_RATES:
        years = set(RATE_YEAR.findall(str(fact["documentaire"])))
        if len(years) == 1:
            valid = years.pop()
    if not valid and fact["champ"] in ("Forfait camping-car", "Forfait journalier"):
        before = re.split("forfait journalier|daily rate", doc["extrait"], maxsplit=1, flags=re.I)
        years = set(RATE_YEAR.findall(before[0]))
        if len(years) == 1 and len(before) > 1:
            valid = years.pop()
    return dict(ref=f"D{fact['document']}", type=kind, origine=family, lieu=location,
                url=fact["url"], collecte=fact["date"][:10], validite=valid,
                extrait=fact["extrait"], empreinte=fact.get("sha256"))


def osm_values(obj, point, host):
    """Ne pas transférer le prix de l'hébergement aux équipements d'un même objet."""
    if obj["mode"] == "ancien":
        return
    tags = obj["tags"]
    prefix = ""
    service = point["kind"] == "service"
    if service and (obj["mode"] != "objet" or obj["key"] == (host or {}).get("originId")):
        tag = {"electricity":"power_supply", "dump":"sanitary_dump_station",
               "water":"water_point", "shower":"shower", "toilets":"toilets"}.get(point["type"])
        if not tag:
            return
        prefix = tag + ":"
    elif obj["mode"] != "objet":
        return
    fee, charge = tags.get(prefix+"fee"), tags.get(prefix+"charge")
    conditional = [prefix+k for k in ("fee:conditional", "charge:conditional") if tags.get(prefix+k)]
    src = dict(ref=obj["key"], type="osm", origine="osm", lieu=20,
               url="https://www.openstreetmap.org/"+obj["key"].replace(":", "/"),
               version=obj["version"], revision=obj["ts"], validite=None,
               extrait=json.dumps({k:tags[k] for k in [prefix+"fee", prefix+"charge", *conditional]
                                   if k in tags}, ensure_ascii=False))
    issue = "Conditions OSM à vérifier" if conditional else ""
    if fee in ("yes", "no"):
        yield "pricing", "paid" if fee == "yes" else "free", src, issue if fee == "no" or prefix+"fee:conditional" in conditional else ""
    if charge and positive_rate(charge):
        yield "charge", charge, src, issue
        if fee != "yes":
            yield "pricing", "paid", src, issue


def decide(field, current, choices, blocker, *, allow_implicit=True, scores=None, draft=False):
    baseline = 0 if confiance.unknown(current) else scores.get(field) if scores is not None else None
    def result(action, reason, value=None):
        return dict(actuel=current, action=action, proposition=value, motif=reason, valeurs=choices,
                    score_vsf=baseline)
    if not choices:
        return result("sans_preuve", "Aucune preuve tarifaire ciblée" if field in FIELDS else "Aucune preuve ciblée")
    best = choices[0]
    value = best["valeur"]
    if not confiance.present(value):
        return result("arbitrer", "Aucune valeur exploitable dans la source")
    if blocker:
        if field not in FIELDS and len(choices) > 1:
            blocker += " · Plusieurs valeurs ou conditions différentes"
        return result("arbitrer", blocker)
    if field == "gps":
        if draft and not current and len(choices) == 1 and best["score"] >= CONFIG["thresholds"]["add"]:
            return result("ajouter", "Position unique pour le brouillon, aucun spot à 200 m. Création à valider.", value)
        if not current or best.get("distance_m") is None or best["distance_m"] > best.get("limite_m", proximite.LIMIT_M):
            return result("arbitrer", "Emplacement à valider sur la carte")
        # L'arrondi des exports peut faire varier le dernier chiffre. Ne pas
        # déplacer une position à moins d'un mètre ni gonfler sa confiance.
        tied = len(choices) > 1 and best["score"] == choices[1]["score"]
        leaders = [c for c in choices if c["score"] == best["score"]]
        if ((tied or current != value) and baseline is not None and best["score"] <= baseline
                and len(leaders) <= 2 and all(c.get("distance_m", 201) <= proximite.LIMIT_M for c in leaders)
                and any(c["distance_m"] <= 1 and c["preuves"]
                        and not any(p["reserve"] for p in c["preuves"]) for c in leaders)):
            return result("maintenir", "Position VSF retrouvée à un mètre près parmi les meilleures sources.", current)
        if tied:
            return result("arbitrer", "Plusieurs positions différentes à confiance égale")
        if current == value:
            return result("conserver", "La source confirme la position VSF", current)
        if baseline is None:
            return result("arbitrer", "Confiance initiale VSF non définie")
    # La réapparition de l'objet OSM d'origine ne constitue pas un second avis.
    # Le garder parmi les preuves consultables, après la proposition indépendante.
    # Une période OSM limitée aux mois ne contredit pas des dates plus précises
    # couvrant ces mêmes mois. Ne lui accorder aucun bonus de corroboration.
    summary = (field == "seasonal" and len(choices) == 2 and best["score"] > choices[1]["score"]
               and pratique.compatible_months(value, choices[1]["valeur"])
               and all(p["source"]["type"] == "osm" and p["reserve"] == "Période OSM sans année précisée"
                       for p in choices[1]["preuves"]))
    if field != "gps" and len(choices) > 1 and not summary and not (len(choices) == 2 and choices[1].get("miroir")
                                 and not choices[0].get("miroir")):
        return result("arbitrer", "Plusieurs valeurs ou conditions différentes")
    if field in identite.FIELDS and current and value_key(field, current)==value_key(field, value):
        return result("conserver", "La source confirme la valeur VSF", current)
    issue = next((p["reserve"] for p in best["preuves"] if p["reserve"]), "")
    if (field == "pricing" and value == current == "paid" and issue
            and any(not p["reserve"] for p in best["preuves"])
            and all(p["reserve"] in ("", "Tarif conditionnel à vérifier selon la saison et l’horaire",
                                     "Tarification partielle ou saisonnière", "Conditions OSM à vérifier")
                    for p in best["preuves"])):
        return result("maintenir", "Caractère payant déjà renseigné. Conserver les conditions de la fiche.", current)
    if (field == "charge" and baseline is not None and baseline > best["score"] and confiance.present(current)
            and len(amounts(value)) == 1 and amounts(value) == amounts(current)
            and all(p["reserve"] == "Conditions OSM à vérifier" for p in best["preuves"])):
        return result("maintenir", "Même montant, conditions VSF plus fiables. Aucun changement de formule.", current)
    if (field == "website" and current and (url := identite.website_key(value))
            and not any(url[1:]) and (existing := identite.website_key(current))
            and existing[:2] == url[:2] and existing[2]):
        return result("maintenir", "La fiche VSF indique une page plus précise du même domaine.", current)
    if issue:
        return result("arbitrer", issue)
    if field == "name" and identite.name_key(value) in identite.GENERIC:
        if confiance.present(current):
            return result("maintenir", "Un intitulé générique ne remplace pas le nom de la fiche.", current)
        return result("arbitrer", "Nom trop générique pour identifier le lieu")
    if field == "hours" and value == "Terrain fermé la nuit":
        if (confiance.blank(current) and (baseline == 0 or draft) and best["score"] >= 55
                and any(p["source"]["type"] in ("organisme", "office", "gestionnaire") for p in best["preuves"])):
            return result("ajouter", "Fermeture nocturne déclarée, sans heure précise ni déduction sur les nuitées.", value)
        if current != value:
            return result("arbitrer", "Vérifier la fermeture nocturne et les horaires existants")
    if draft and field == "seasonal" and confiance.blank(current) and best["score"] >= 60 and all(
            pratique.RANGE.fullmatch(p.lower()) for p in value.split(pratique.PERIOD_SEPARATOR)):
        return result("ajouter", "Calendrier daté et explicite pour le brouillon du lieu.", value)
    if field == "seasonal" and value == pratique.IMPLICIT["seasonal"]:
        # La saison vide signifie déjà toute l'année. Ne pas inscrire une
        # ouverture permanente à partir du calendrier d'une seule année.
        if allow_implicit and confiance.blank(current):
            if any(p["source"].get("reconduction") for p in best["preuves"]):
                return dict(result("conserver", "Ouverture annuelle de 2026 reconduite en 2027 faute d’information plus récente. La saison reste vide."),
                            implicite=True)
            year = next((p["source"]["validite"] for p in best["preuves"] if p["source"].get("validite")), None)
            period = f" en {year}" if year else ""
            return dict(result("conserver", f"Ouverture toute l’année confirmée{period}. La saison reste vide."),
                        implicite=True)
        if pratique.annual_with_payment(current):
            return result("conserver", "Ouverture annuelle confirmée. La période payante reste indiquée.", current)
        if not current or value_key(field, current) != value:
            return result("arbitrer", "Vérifier la saison existante avant de conclure à une ouverture annuelle")
    if baseline == 0 and confiance.blank(current) and best["score"] > 0 and confiance.present(value):
        return result("ajouter", "Champ VSF vide, valeur documentée par la source", value)
    if (allow_implicit and confiance.blank(current) and field in pratique.IMPLICIT
            and value == pratique.IMPLICIT[field]):
        return dict(result("conserver", "Aucune restriction à préciser. Le champ reste vide."),
                    implicite=True)
    if current and value_key(field, current) == value_key(field, value):
        return result("conserver", "Valeur déjà présente", current)
    if field == "maxstay" and value == "unlimited":
        return result("arbitrer", "Vérifier la levée de la durée maximale existante")
    if field == "category" and current == "Parking" and value == "Camping":
        return result("arbitrer", "Vérifier si le parking et le camping sont le même lieu")
    if baseline is not None:
        if best["score"] < baseline:
            return result("maintenir", "La valeur VSF a un score supérieur", current)
        if best["score"] == baseline:
            return result("arbitrer", "Valeurs différentes à confiance égale")
        if field == "gps":
            return result("modifier", "La position proposée a le meilleur score et dépasse celui de VSF", value)
        if field == "category" and current == "Parking" and value == "Parking CC":
            return result("modifier", "La catégorie Parking CC a un score supérieur à la catégorie Parking", value)
    if best["score"] < CONFIG["thresholds"]["add"]:
        return result("arbitrer", "Preuve trop faible pour changer la fiche")
    if confiance.blank(current):
        return result("ajouter", "Valeur documentée et champ non renseigné", value)
    if not confiance.present(current):
        return result("arbitrer", "Valeur actuelle masquée")
    if field=="category" or (field in identite.FIELDS and scores is None):
        return result("arbitrer", "Vérifier la différence avec la fiche avant tout remplacement")
    if field in pratique.IMPLICIT and value == pratique.IMPLICIT[field]:
        return result("arbitrer", "Vérifier la levée de la restriction existante")
    if field == "charge":
        old, new = value_key(field, current), value_key(field, value)
        if not isinstance(old, tuple) or not isinstance(new, tuple) or not old[1] or old[1:] != new[1:]:
            return result("arbitrer", "Formule, minimum ou unité à comparer")
    if scores is not None:
        if baseline is None:
            return result("arbitrer", "Confiance initiale VSF non définie")
        return result("modifier", "La nouvelle valeur a un score supérieur à la valeur VSF", value)
    if best["score"] >= CONFIG["thresholds"]["replace"] and any(
        p["source"]["type"] == "gestionnaire" and p["detail"]["actualite"] >= 12
        for p in best["preuves"]
    ):
        return result("modifier", "Tarif récent du gestionnaire pour la même prestation" if field in FIELDS
                      else "Information récente du gestionnaire pour cette fiche", value)
    return result("arbitrer", "Remplacement à justifier")


def ranked(point, field, observations):
    choices = candidates(field, observations)
    if field == "seasonal" and len(choices) == 1 and confiance.blank(point.get(field)):
        option = choices[0]
        # Le tag opening_hours est récurrent. Garder la précision au mois,
        # sans inventer d'année ou de dates de début et de fin.
        if (re.fullmatch(r"[A-Za-z]{3}\s*-\s*[A-Za-z]{3}", option["valeur"])
                and all(p["source"].get("tag") == "opening_hours" and p["source"]["type"]=="osm"
                        and p["reserve"] == "Période OSM sans année précisée" for p in option["preuves"])):
            option["preuves"] = [dict(p, reserve="") for p in option["preuves"]]
    if field == "gps" or not confiance.osm_field(point, field):
        return choices
    current = identite.current(point, field)
    if not confiance.present(current) or not point.get("originId"):
        return choices
    for choice in choices:
        if (value_key(field, current) == value_key(field, choice["valeur"])
                and all(p["source"]["type"]=="osm" and p["source"].get("ref")==point["originId"]
                        and not p["reserve"] for p in choice["preuves"])):
            choice["miroir"] = True
    return sorted(choices, key=lambda c: bool(c.get("miroir")))


def evaluate(point, observations, blocker="", *, scores=None):
    # Un montant récent peut être la seule indication de paiement. Il remplace
    # une ancienne classe 2026, jamais une gratuité elle aussi attestée en 2027.
    if (any(p["champ"]=="pricing" and p["source"].get("reconduction") for p in observations)
            and not any(p["champ"]=="pricing" and pratique.published_2027(p) for p in observations)):
        observations = [*observations, *(dict(p,champ="pricing",valeur="paid",
                        source={k:v for k,v in p["source"].items() if k!="observation"})
                        for p in observations if p["champ"]=="charge" and pratique.published_2027(p)
                        and not p["reserve"] and positive_rate(p["valeur"]))]
    options = {k:ranked(point,k,observations) for k in FIELDS}
    if scores is None and point.get("id") and point.get("kind"):
        scores = confiance.reference(point)["vsf"]
    pricing = point.get("pricing")
    current_rate = point.get("charge")
    rates = options["charge"]
    # Une gratuité récente rend le montant 2026 caduc. Un simple « payant »
    # ne renseigne pas le montant et laisse le tarif transposé utilisable.
    obsolete = []
    if any(p["valeur"] in ("free","included") and pratique.published_2027(p)
           for c in options["pricing"] for p in c["preuves"]):
        obsolete = [p for c in rates for p in c["preuves"] if p["source"].get("reconduction")]
        if obsolete:
            rates = ranked(point,"charge",[p for p in observations if p not in obsolete])
    # Un montant positif qualifié prouve le caractère payant pour cette cible
    # seulement. Réutiliser la preuve, sans créer un second vote.
    if not options["pricing"] and confiance.blank(pricing) and rates:
        positive = []
        for obs in (p for c in rates for p in c["preuves"]):
            if not obs["reserve"] and positive_rate(obs["valeur"]):
                source = obs["source"].copy()
                source.pop("observation", None)  # Seul le tarif peut valider l'observation du montant.
                positive.append(dict(obs, champ="pricing", valeur="paid", source=source))
        options["pricing"] = candidates("pricing", positive)
    fee = decide("pricing", pricing, options["pricing"], blocker, scores=scores)
    if fee["proposition"] in ("free", "included"):
        if not confiance.blank(current_rate) or rates:
            fee = decide("pricing", pricing, options["pricing"], "Montant incompatible avec la gratuité ou l’inclusion", scores=scores)
        elif fee["action"] == "ajouter" and point.get("paidFlag"):
            fee = decide("pricing", pricing, options["pricing"], "Mention de paiement à vérifier", scores=scores)
    # Le tarif dépend de la tarification finale. Une information Payant
    # reste valide même si le montant est absent ou encore à arbitrer.
    effective = fee["proposition"] or pricing
    rate_blocker = blocker
    if fee["action"] in ("arbitrer", "maintenir"):
        rate_blocker = rate_blocker or "Tarification à résoudre avant le montant"
    elif rates and effective != "paid":
        rate_blocker = rate_blocker or "Un tarif exige une tarification payante pour cette prestation"
    elif rates and not positive_rate(rates[0]["valeur"]):
        rate_blocker = rate_blocker or "Aucun montant positif identifié"
    rate = decide("charge", current_rate, rates, rate_blocker, scores=scores)
    if (not blocker and fee["action"] == "maintenir" and pricing == "paid"
            and all(c["valeur"] == "paid" for c in fee["valeurs"])):
        same = decide("charge", current_rate, rates, "", scores=scores)
        if same["action"] == "maintenir":
            rate = same
    if obsolete:
        rate["remplacees"] = obsolete
    if effective == "paid" and confiance.blank(current_rate) and not rates and not rate_blocker:
        rate["motif"] = "Montant facultatif, à compléter si disponible"
        rate["facultatif"] = True
    return dict(pricing=fee, charge=rate)


def analyse_group(group, objects, as_of, *, practical=False, identity=False, pilot=None, detailed=True):
    """Une cible principale et les services rattachés ou explicitement cités."""
    info = group["info"]
    spot = group["spot"]
    # Une seule vérification du lieu. Ne pas déclencher un arbitrage par champ
    # pour des documents dont le rattachement GPS a été écarté.
    if info.get("gps_alert"):
        group = dict(group, docs=[], facts=[], datatourisme=None)
    docs = {d["id"]:d for d in group["docs"]}
    targets = {}
    observations = defaultdict(list)
    excluded = []
    cited = {i for f in group["facts"] for i in f["services"] if i not in f["indirect"]}
    direct = {f["metier"]["cible"]["id"] for f in group["facts"]
              if f["tag"] not in ("near", "delete", "history") and f["metier"]["cible"]["type"]=="service"}
    points = [p for p in group["services"] if p["linked"] or p["id"] in cited]
    key = ("spot", (spot or {}).get("id"), "spot")
    targets[key] = (spot or {}, "existant" if spot else
                    "candidat" if info["categorie"] == "Lieu candidat" else "à qualifier")
    for p in points:
        targets["service", p["id"], p["type"]] = p, "existant"
    if identity and (spot or info["categorie"]=="Lieu candidat"):
        for doc in docs.values():
            kind, family = source_for(doc["url"])
            src = dict(ref=f"D{doc['id']}", type=kind, origine=family, url=doc["url"],
                       lieu=20 if group["strong"] or not spot else 10, collecte=doc["date"][:10],
                       empreinte=doc.get("hash"), validite=None)
            for field,value,excerpt,precision,issue in identite.web_values(doc):
                source = dict(src, extrait=excerpt)
                if field=="gps":
                    source["position"] = (doc["lat"], doc["lon"])
                    if group["strong"] and (info.get("gps_extended") or doc.get("gps_extended")):
                        source["gps_extended"] = True
                observations[key].append(evidence(field,value,source,as_of,issue,precision))
    for index, fact in enumerate(group["facts"]):
        total = daily_total(fact, docs.get(fact.get("document"), {}).get("extrait"))
        if total:
            fact = dict(fact, extrait=total[1])
            pairs = [("pricing", "paid", ""), ("charge", total[0], "")]
        else:
            pairs = web_values(fact)
        if practical:
            pairs += pratique.web_values(fact)
        if identity:
            pairs += identite.service_category(fact)
            if fact["champ"]=="Site web" and not any(o["champ"]=="website" and
                    o["source"]["ref"]==f"D{fact['document']}" for o in observations[key]):
                pairs.append(("website", str(fact["documentaire"]), "Lien à vérifier dans la page d’origine"))
        if not pairs:
            continue
        ref = fact["metier"]["cible"]
        if ref["type"] == "service":
            kind = ref["fonction"] or ("dump" if fact["champ"] == "Vidange seule" else "collectif")
            if (kind == "collectif" and not ref["id"] and ref["statut"] == "a_identifier"
                    and not fact["services"] and fact["champ"] in
                    ("Borne 24 h/24", "Services gratuits", "Forfait borne", "Tarif de la borne")):
                # La mention reste sur le spot. Aucun équipement individuel ne
                # peut recevoir le prix ou les horaires d'un bouquet de services.
                excluded.append([fact["document"], fact["champ"], "mention collective"])
                continue
            k = ("service", ref["id"], kind)
            if ref["statut"] in {"historique","voisin","indirect"} or ref["id"] and k not in targets:
                excluded.append([fact["document"], fact["champ"], ref["statut"]])
                continue
            if k not in targets:
                targets[k] = {}, "candidat" if kind != "collectif" and ref["statut"] != "ambigu" else "à qualifier"
        else:
            k = key
        p, status = targets[k]
        location = 20 if status == "candidat" or (group["strong"] and p) else 10 if p else 5
        src = web_source(fact, docs[fact["document"]], location)
        for field, value, issue in pairs:
            source = dict(src, fact_index=index)
            if field in pratique.SPOT or field in pratique.SERVICE or field == "charge" or (field == "pricing" and value == "free"):
                source["observation"] = index
            observations[k].append(evidence(field, value, source, as_of, issue))
    results = []
    host_pending = False
    for k,(p,status) in targets.items():
        nature, ident, function = k
        obs = observations[k]
        dt = group.get("datatourisme")
        for field,value,excerpt,issue in dt_values(dt,nature,function,p):
            if (field in identite.FIELDS and not identity) or (field in pratique.SPOT and not practical):
                continue
            # Une seconde diffusion identique ne révoque pas une preuve préalable qualifiée.
            if field in ("website","category") and any(
                    o["champ"]==field and not o["reserve"] and value_key(field,o["valeur"])==value_key(field,value)
                    for o in obs):
                issue = ""
            src = dict(ref=dt["ref"],type="organisme",origine=dt["origine"],url=dt["url"],
                       collecte=dt["collecte"][:10],maj=dt["maj"],producteur=dt["producteur"],
                       lieu=20 if group["strong"] or not p else 10,empreinte=dt["uuid"],
                       validite=None,extrait=excerpt)
            if field=="gps":
                src["position"] = (dt["position"]["lat"],dt["position"]["lon"])
                if group["strong"] and dt.get("gps_extended"):
                    src["gps_extended"] = True
            obs.append(evidence(field,value,src,as_of,issue))
        if ident:
            for obj in objects.get((nature, ident), []):
                for field, value, src, issue in osm_values(obj, p, spot):
                    obs.append(evidence(field, value, src, as_of, issue))
                if practical and (nature=="spot" or p["linked"] or ident in direct):
                    for field, value, src, issue in pratique.osm_values(obj, p, spot):
                        obs.append(evidence(field, value, src, as_of, issue))
                if identity and (nature=="spot" or p["linked"] or ident in direct):
                    for field,value,excerpt in identite.osm_values(obj,p,spot):
                        src = dict(ref=obj["key"], type="osm", origine="osm", lieu=20,
                                   url="https://www.openstreetmap.org/"+obj["key"].replace(":", "/"),
                                   version=obj["version"], revision=obj["ts"], validite=None, extrait=excerpt)
                        if field=="gps":
                            src["position"] = (obj["lat"], obj["lon"])
                        obs.append(evidence(field,value,src,as_of))
        if pilot and (nature,ident)==pilot[0]:
            # Ne pas compter deux fois une preuve du même document.
            existing={(o["champ"],value_key(o["champ"],o["valeur"]),o["source"].get("empreinte")) for o in obs}
            for o in pilot[1]:
                signature=(o["champ"],value_key(o["champ"],o["valeur"]),o["source"]["empreinte"])
                if signature not in existing:
                    obs.append(o)
                    existing.add(signature)
        # Filtrer avant de comparer les valeurs, quelle que soit la source.
        obs = [o for o in obs if o["champ"] != "website"
               or not (identite.municipal_homepage(o["valeur"], info.get("commune"))
                       or office_homepage(o["valeur"]))]
        for o in obs:
            if o["champ"] == "website" and not o["reserve"]:
                idx = next((i for i,f in enumerate(group["facts"]) if f["champ"] == "Site web"
                            and "D"+str(f["document"]) == o["source"]["ref"]
                            and identite.website_key(f["documentaire"]) == identite.website_key(o["valeur"])), None)
                if idx is not None:
                    o["source"]["observation"] = idx
        if identity and nature == "service" and ident and not p["linked"]:
            # Ne confirmer que le type du service par son objet OSM direct.
            # La mention voisine ne confirme ni le rattachement ni le score.
            category = identite.current(p, "category")
            if any(o["champ"] == "category" and o["valeur"] == category and o["source"]["type"] == "osm"
                   and o["source"]["ref"] == p.get("originId") and not o["reserve"] for o in obs):
                obs = [o for o in obs if o["champ"] != "category" or o["source"]["type"] == "osm"
                       or o["valeur"] != category]
        if identity and nature == "spot" and p.get("type") == "Parking":
            # Une rubrique absente ne doit pas laisser passer les tarifs d'un
            # camping sous le nom du parking. Exiger deux indices du même document.
            for o in list(obs):
                src = o["source"]
                if (o["champ"] == "name" and src["type"] in ("office", "organisme")
                        and re.match(r"^camping\b(?![ -]?cars?\b)", o["valeur"], re.I)
                        and not any(a["champ"] == "category" and a["source"]["ref"] == src["ref"] for a in obs)
                        and any(a["champ"] == "hours" and a["valeur"] == "Terrain fermé la nuit"
                                and a["source"]["ref"] == src["ref"] for a in obs)):
                    obs.append(evidence("category", "Camping", src, as_of))
        draft = nature == "spot" and status == "candidat"
        camping = any(o["champ"] == "category" and o["valeur"] == "Camping"
                      and o["source"]["type"] != "osm" for o in obs)
        category_pending = identity and nature == "spot" and p.get("type") == "Parking" and camping
        # Le rejet du document web ne rompt pas le lien direct de VSF avec
        # son objet OSM. Ne jamais étendre cette exception à un voisin.
        original_osm = (info.get("gps_alert") and nature == "spot" and not pilot
                        and p.get("origin") == "osm" and p.get("originId")
                        and all(obj["mode"] == "objet" and obj["key"] == p["originId"]
                                for obj in objects.get((nature, ident), []))
                        and bool(obs))
        identified = group["strong"] or bool(original_osm)
        blocker = ""
        if status == "à qualifier" or (nature == "spot" and ident and not identified):
            blocker = "Identité du lieu à confirmer" if nature == "spot" else "Prestation à attribuer"
        elif nature == "service" and status == "candidat" and info["categorie"] not in ("Correspondance forte", "Lieu candidat"):
            blocker = "Lieu du service à confirmer"
        def scope(fields):
            if nature == "service" and ident and not p["linked"] and any(
                    o["champ"] in fields and o["source"]["type"] != "osm" for o in obs):
                return "Lien au service à confirmer"
            return blocker
        rate_blocker = scope(FIELDS)
        if not rate_blocker and len(candidates("pricing",obs)) > 1:
            rate_blocker = "Contradiction sur le caractère payant"
        scores = confiance.reference(p, detailed=detailed)["vsf"] if ident else None
        decisions = evaluate(p, obs, rate_blocker, scores=scores)
        if nature=="spot" and any(o["champ"]=="capacity" for o in obs):
            decisions["capacity"]=decide("capacity",p.get("capacity"),ranked(p,"capacity",obs),
                                          blocker or ("Capacité non lue" if "capacity" not in p else ""), scores=scores)
        if practical:
            known = (detailed and bool(ident) and identified and not p.get("partial")
                     and (nature == "spot" or p.get("linked")))
            for field in pratique.SERVICE if nature == "service" else pratique.SPOT:
                restriction = scope((field,))
                if field == "hours" and any(o["champ"]=="hours" and o["valeur"]=="Terrain fermé la nuit" for o in obs):
                    if not (p.get("type") == "Camping" or draft and camping):
                        restriction = restriction or "Vérifier le terrain concerné par la fermeture nocturne"
                if field in pratique.IMPLICIT and confiance.blank(p.get(field)):
                    if not detailed or p.get("partial"):
                        restriction = restriction or "Champ VSF non lu"
                    elif p.get("restrictedFlag") or (field == "hours" and
                            (p.get("extra") or {}).get("motorhome:overnight") in ("no", "private")):
                        restriction = restriction or "Restriction à vérifier sur la fiche VSF"
                decisions[field] = decide(field, p.get(field), ranked(p,field,obs), restriction,
                                          allow_implicit=known or draft, scores=scores, draft=draft)
        if identity:
            for field in identite.FIELDS:
                options = ranked(p,field,obs)
                location = identite.gps_blocker(p, options) if field=="gps" else ""
                use_position = field == "gps" and draft and identite.draft_position(
                    info, group.get("neighbors"), options, decisions)
                if use_position:
                    location = ""
                decisions[field] = decide(field, identite.current(p,field), options, scope((field,)) or location,
                                          scores=scores, draft=use_position)
        if category_pending and decisions["category"]["action"] == "arbitrer" and not blocker:
            # Un appariement spatial ne justifie pas de renommer le parking
            # d'un camping ni de lui attribuer le forfait d'un emplacement.
            host_pending = True
            wait_for_category(decisions, spot=True)
        elif nature == "service" and host_pending:
            wait_for_category(decisions)
        results.append(dict(nature=nature, id=ident, fonction=p.get("type", function),
                            statut=status, origine=p.get("origin"), objet=p.get("originId"),
                            decisions=decisions))
    return dict(groupe=info["groupe"], lieu=info["nom"], commune=info["commune"],
                documents=sorted(docs), cibles=results, exclus=excluded)


def wait_for_category(decisions, *, spot=False):
    for field, decision in decisions.items():
        if (spot and field == "category") or decision["action"] in ("conserver", "maintenir"):
            continue
        if any(proof["source"]["type"] != "osm" for option in decision["valeurs"]
               for proof in option["preuves"]):
            decision.update(action="attendre", proposition=None,
                            motif="Valider d’abord que le parking et le camping sont le même lieu.")
