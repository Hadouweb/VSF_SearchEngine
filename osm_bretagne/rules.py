"""Independent, conservative interpretation. A tag on a site is not a GPS fix."""
import re

VERSION = "bretagne-1.1"
DIRECT = {
    "drinking_water": "water", "water_point": "water", "toilets": "toilets",
    "shower": "shower", "sanitary_dump_station": "dump", "waste_basket": "trash",
    "waste_disposal": "trash"
}
EMBEDDED = {
    "water_point": "water", "drinking_water": "water", "power_supply": "electricity",
    "toilets": "toilets", "shower": "shower", "sanitary_dump_station": "dump",
    "picnic_table": "picnic_table"
}
TARGETS = [("amenity", k) for k in (*DIRECT, "parking")] + [
    ("tourism", "camp_site"), ("tourism", "caravan_site"),
    ("highway", "rest_area"), ("highway", "services"), ("man_made", "water_tap"),
    ("leisure", "picnic_table"), ("power_supply", "yes"), ("tourism","picnic_site")
]
PROTECTED = {"private", "customers", "residents", "employees", "no", "permit"}
COVERED = {"underground", "multi-storey", "rooftop", "garage_boxes", "sheds", "carports"}
MOTORHOME = {"yes", "designated", "permissive"}
FIELDS = ("fee","charge","capacity","capacity:motorhome","maxstay","maxheight",
          "maxheight:physical","access","motorhome","motorcar","opening_hours",
          "drinking_water","power_supply","sanitary_dump_station","shower","toilets",
          "water_point","caravans","tourism","amenity","highway","parking",
          "fee:conditional","access:conditional","power_supply:fee","water_point:fee")


def roles(t):
    """Return one spot and zero or more distinct service functions on the same object."""
    amenity, tourism = t.get("amenity"), t.get("tourism")
    spot = None
    if tourism == "caravan_site":
        spot = "parking_cc"
    elif tourism == "camp_site":
        spot = "camp_site"
    elif t.get("highway") in ("rest_area", "services"):
        spot = "rest_area"
    elif amenity == "parking":
        spot = "parking_cc" if t.get("motorhome") in MOTORHOME else "parking"
    functions = {}
    if amenity in DIRECT:
        functions[DIRECT[amenity]] = "objet"
    if t.get("man_made") == "water_tap":
        functions["water"] = "objet"
    if t.get("leisure") == "picnic_table":
        functions["picnic_table"] = "objet"
    elif tourism=="picnic_site" and t.get("picnic_table")!="no":
        functions["picnic_table"] = "indice"
    if spot or functions:
        for key, category in EMBEDDED.items():
            if t.get(key) == "yes":
                functions.setdefault(category, "indice")
    elif t.get("power_supply") == "yes":
        functions["electricity"] = "indice"
    if spot:
        yield "spot", spot, "objet"
    for category, mode in sorted(functions.items()):
        yield "service", category, mode


def checks(t, kind, category, mode):
    issues, restrictions, notes = [], [], []
    if t.get("access") in PROTECTED:
        restrictions.append("Accès · "+t["access"])
    if "access:conditional" in t:
        restrictions.append("Accès conditionnel")
    for key in ("capacity","capacity:motorhome"):
        if key in t and not re.fullmatch(r"[0-9]+",t[key]):
            issues.append(key+" non entier")
    if t.get("fee") not in (None,"yes","no","donation","interval","conditional"):
        issues.append("Valeur de fee à interpréter")
    if t.get("fee") == "no" and t.get("charge") and re.search(r"[1-9]",t["charge"]):
        issues.append("Gratuité et tarif à confronter")
    if "charge" in t and not re.search(r"\d",t["charge"]):
        issues.append("Montant non chiffré")
    if kind == "spot":
        if "gens du voyage" in t.get("name","").casefold() or t.get("caravan_site")=="travellers":
            restrictions.append("Aire dédiée aux gens du voyage · usage touristique non établi")
        if t.get("highway")=="services" and t.get("service")=="driveway":
            issues.append("Voie d’accès ou aire de services à distinguer")
        for key in ("motorhome","motorcar","vehicle"):
            if t.get(key) in PROTECTED:
                restrictions.append(key+"="+t[key])
        if t.get("parking") in COVERED:
            restrictions.append("Configuration du parking")
        for key in ("maxheight:physical","maxheight"):
            if key in t:
                val = t[key].strip()
                if re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?\s*m?",val):
                    if float(val.rstrip("m").replace(",",".")) < 2.8:
                        restrictions.append("Hauteur < 2,80 m · seuil historique")
                else:
                    issues.append(key+" à interpréter")
        if re.fullmatch("[0-9]+",t.get("capacity","")):
            reserved = sum(int(t[k]) for k in ("capacity:disabled","capacity:charging")
                           if re.fullmatch("[0-9]+",t.get(k,"")))
            if reserved >= int(t["capacity"]) > 0:
                restrictions.append("Capacité réservée")
        if category=="parking":
            notes.append("Parking ordinaire · usage camping-car à établir")
        if category=="camp_site" and t.get("motorhome") not in MOTORHOME:
            notes.append("Accueil des camping-cars à établir")
        if category=="parking_cc" and t.get("caravan_site")=="motorhome_stopover" and not t.get("capacity"):
            notes.append("Contrôler le stationnement et la nuitée")
        if t.get("maxstay") or t.get("opening_hours") not in (None,"24/7"):
            notes.append("Vérifier la durée et les horaires")
    else:
        if mode=="indice":
            notes.append("Mention sur un objet · position du service non établie")
            if category=="picnic_table" and t.get("tourism")=="picnic_site":
                notes.append("Aire de pique-nique · présence d’une table à confirmer")
            if t.get("tourism")=="camp_site":
                notes.append("Accès clientèle présumé, à confirmer")
        if category=="water":
            if t.get("drinking_water")=="no":
                restrictions.append("Eau non potable")
                if t.get("amenity")=="drinking_water":
                    issues.append("Potabilité contradictoire")
            elif t.get("drinking_water")!="yes" and t.get("amenity")!="drinking_water":
                notes.append("Potabilité inconnue")
    return issues, restrictions, notes
