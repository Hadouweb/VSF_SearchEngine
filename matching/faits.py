"""Lecture métier des observations de la revue, sans accès réseau ni écriture."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal
from matching.pratique import night_schedule

DICTIONARY = json.loads((Path(__file__).resolve().parents[1]
                         / "docs/metier/dictionnaire-vsf-v0.1.json").read_bytes())
DEFINITIONS = {row["key"]: row for row in DICTIONARY["faits"]}
LABELS = DICTIONARY["correspondance_revue"]

TYPES = {"Eau": "water", "Électricité": "electricity", "Vidange": "dump",
         "Douche": "shower", "Toilettes": "toilets", "Table de pique-nique": "picnic_table",
         "Poubelle": "trash", "Potabilité": "water", "Tarif électricité": "electricity",
         "Tarif vidange": "dump"}

# Noms dans la capture, distincts des noms SQL et des clés du dictionnaire.
FIELDS = {"rate": "charge", "price_text": "charge", "service_fee": "charge",
          "price_class": "pricing", "hours": "hours", "season": "seasonal",
          "stay_limit": "maxstay", "website_verified": "website", "audience": "access",
          "host": "owner", "presence": "type", "capacity_total": "capacity"}
TAGS = {"overnight": "motorhome:overnight", "potability": "drinking_water",
        "grey_water": "sanitary_dump_station:grey_water",
        "cassette": "sanitary_dump_station:chemical_toilet", "length": "maxlength",
        "reservation": "reservation", "tables": "table_count"}


def service_type(label):
    return next((TYPES[part] for part in label.split(" · ") if part in TYPES), None)


@dataclass(frozen=True)
class Cible:
    type: Literal["spot", "service"]
    id: int | None
    statut: str
    fonction: str | None = None


@dataclass(frozen=True)
class Lecture:
    cle: str
    libelle: str
    destination: str
    champ_copie: str | None
    valeur_actuelle: str | int | float | bool | None
    etat_lecture: str


def target(fact, spot, strong, services, keys):
    function = service_type(fact["champ"])
    scope = DEFINITIONS[keys[0]]["scope"] if keys else "tous"
    if not function and scope in TYPES.values():
        function = scope
    if function or scope == "service" or fact["champ"] in ("Forfait borne", "Services gratuits", "Accès à la borne"):
        matches = [services[s] for s in fact["services"] if s in services
                   and s not in fact["indirect"] and (not function or services[s]["type"] == function)]
        if fact["tag"] in ("history", "near"):
            state = "historique" if fact["tag"] == "history" else "voisin"
        elif len(matches) == 1:
            point = matches[0]
            return Cible("service", point["id"], "rattache" if point.get("linked") else "reference",
                         point["type"]), point
        elif matches:
            state = "ambigu"
        elif fact["indirect"]:
            state = "indirect"
        else:
            state = "candidat" if fact["tag"] == "service" else "a_identifier"
        return Cible("service", None, state, function), None
    state = ("fort" if strong else "incertain" if spot else
             "candidat" if fact["categorie"] == "Lieu candidat" else "a_identifier")
    return Cible("spot", spot["id"] if spot else None, state), spot


def read_value(key, label, point, detailed):
    definition = DEFINITIONS[key]
    field = FIELDS.get(key)
    if key == "service_period":
        field = "seasonal" if label == "Période de la borne" else "hours"
    tag = TAGS.get(key)
    value = None
    if point is None:
        state = "sans_cible"
    elif key == "address":
        extra = point.get("extra", {})
        parts = [extra.get("addr:" + k) for k in ("housenumber", "street", "postcode", "city")]
        parts[-1] = parts[-1] or extra.get("city")
        value = " ".join(str(part) for part in parts if part) or None
        field = "extra.addr:*"
        state = "absent_du_releve" if detailed else "non_lu"
    elif tag:
        value = point.get("extra", {}).get(tag)
        state = "absent_du_releve" if detailed else "non_lu"
    elif field:
        value = point.get(field)
        # La capture omet les NULL. Seule la version détaillée est décrite ici.
        state = ("absent_du_releve" if field == "capacity" else
                 "vide_verifie_copie" if detailed else "non_lu")
    else:
        state = "non_lu"
    if value is not None and str(value).strip():
        state = {"masked": "masque", "[masqué]": "masque", "unknown": "inconnu", "inconnu": "inconnu"}.get(
            str(value).strip().casefold(), "renseigne")
    return Lecture(key, definition["label"], definition["destination"],
                   "extra." + tag if tag else field, value, state)


def interpret(fact, spot, strong, services, detailed):
    keys = LABELS.get(fact["champ"], {}).get("candidats", [])
    if night_schedule(fact):
        keys = ["hours"]
    # La nature d'une vidange peut couvrir deux usages. Ne pas en déduire une cassette.
    if fact["champ"] == "Vidange · nature":
        text = str(fact["documentaire"]).casefold()
        terms = {"grey_water": "grise", "black_water": "noire", "cassette": "cassette"}
        keys = [k for k in keys if terms[k] in text]
    cible, point = target(fact, spot, strong, services, keys)
    return {"cible": asdict(cible),
            "lectures": [asdict(read_value(k, fact["champ"], point, detailed)) for k in keys]}


def observations(review, groupe=None):
    """Une ligne par observation. Plusieurs pistes peuvent partager la même preuve."""
    for group in review["groups"]:
        gid = group["info"]["groupe"]
        if groupe is not None and gid != groupe:
            continue
        for f in group["facts"]:
            yield {"groupe": gid, "libelle_source": f["champ"], "valeur_documentaire": f["documentaire"],
                   **f["metier"], "statut_source": f["statut"], "classement_revue": f["tag"],
                   "references_services": f["services"], "references_indirectes": f["indirect"],
                   "motif": f["reason"], "repere_historique": f["vsf"],
                   "preuve": {"document": f["document"], "url": f["url"], "sha256": f["sha256"],
                              "extrait": f["extrait"], "collecte": f["date"]}}
