"""Reconstitution des essais locaux et aperçu hors ligne, sans client IA."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ESSAIS = ROOT / "data/essais"
PROMPT = (ROOT / "config/prompt_luna_v1.txt").read_text(encoding="utf-8").strip()
FIELDS = ["fiche", "pricing", "charge", "hours", "maxstay", "seasonal", "description"]
ACTIONS = ["conserver", "ajouter", "remplacer", "verifier", "fait_interne", "abstention"]
TAGS = {"fee", "charge", "maxstay", "opening_hours", "capacity", "access", "seasonal",
        "sanitary_dump_station", "motorhome:overnight", "drinking_water", "power_supply",
        "maxheight", "shower"}


def schema(fields, batch):
    properties = {"action": {"type": "string", "enum": ACTIONS + (["creer_candidat"] if batch else [])},
                  "valeur": {"type": "string"}, "preuve": {"type": "string"}, "motif": {"type": "string"}}
    one = {"type": "object", "properties": properties, "required": list(properties),
           "additionalProperties": False}
    return {"type": "object", "properties": dict.fromkeys(fields, one), "required": fields,
            "additionalProperties": False}


def request_body(data, trial=None):
    """Le lot et le premier essai G191 avaient des rubriques et des consignes différentes."""
    if trial:
        fields = list(trial.get("propositions") or trial["propositions_qwen"])
        system, task = trial["consigne"], trial["rubriques"]
    else:
        service = data["cible"]["nature"] == "service"
        fields = FIELDS + (["owner", "access", "specificites"] if service else
                           ["capacite", "nuit_a_bord", "alerte"])
        system, task = PROMPT, "Analyse la cible pour les dix rubriques du schéma."
    output = schema(fields, trial is None)
    prompt = task + "\n" + json.dumps(data, ensure_ascii=False)
    if trial and trial["modele"] == "qwen3.5:4b":
        opts = trial.get("mesures", trial)
        return {"model": trial["modele"], "stream": False, "think": opts["think"],
                "keep_alive": "2m", "options": opts["options"], "format": output,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    return {"model": "gpt-6-luna", "instructions": system, "input": prompt,
            "store": False, "service_tier": "default", "reasoning": {"effort": "medium"},
            "max_output_tokens": 6100, "text": {"format": {"type": "json_schema",
            "name": "faits_vsf", "strict": True, "schema": output}}}


def archived(gid):
    if gid == 191:
        for name in ("G191-gpt6-luna-20261229T110708Z", "G191-qwen-reflexion-20261229T104824Z",
                     "G191-qwen-20261229T102623Z"):
            path = ESSAIS / (name + ".json")
            if path.is_file():
                trial = json.loads(path.read_bytes())
                data = trial["entree"]
                timestamp = datetime.strptime(name.split("-")[-1], "%Y%m%dT%H%M%SZ")
                yield {"archive": True, "date": timestamp.replace(tzinfo=timezone.utc).isoformat(),
                       "cible": {"nature": "spot", "id": data["copie_VSF"]["id"]},
                       "requete": request_body(data, trial)}
    folder = ESSAIS / "luna20-20261229"
    result, inputs = folder / f"G{gid}.json", folder / "entrees.json"
    if result.is_file() and inputs.is_file():
        record = json.loads(result.read_bytes())
        data = json.loads(inputs.read_bytes()).get(str(gid))
        if data and record["cible"] == data["cible"]:
            yield {"archive": True, "date": record["date"], "cible": data["cible"],
                   "requete": request_body(data)}


def clean(text):
    return re.sub(r"(?:\+33\s*(?:\(0\))?|0)\s*[1-9](?:[. -]*\d{2}){4}\b|\S+@\S+",
                  "[contact]", " ".join(text.split()))


def compact(point):
    if not point:
        return None
    data = {k: point.get(k) for k in ("kind", "id", "type", "name", "distance", "pricing",
            "charge", "hours", "seasonal", "maxstay", "description", "owner", "access",
            "capacity", "extra", "origin", "originId")}
    if data["origin"] == "user":
        for key in ("name", "description", "extra", "originId"):
            data[key] = "masked"
    elif data["description"]:
        data["description"] = clean(data["description"])
    return data


def preview(group, point, kind, category, objects):
    info, spot = group["info"], group["spot"]
    service = kind == "service"
    target = {"nature": kind, "id": point["id"] if point else None,
              "fonction": point["type"] if point else category or "spot candidat",
              "statut": "existant" if point else "candidat" if service or group["tags"].get("spot")
              else "à qualifier"}
    pool = group["services"] if service else group["neighbors"]
    neighbors = [p for p in pool if p["id"] != target["id"] and
                 (not service or p["type"] == target["fonction"])]
    nearby = [compact(p) for p in sorted(neighbors, key=lambda p: p["distance"])[:3]]
    data = dict(groupe=info["groupe"], lieu=info["nom"], commune=info["commune"], cible=target,
                copie_VSF=compact(point), spot_contexte=compact(spot) if service else None,
                lien_au_lieu="fort" if group["strong"] else "incertain" if spot else "non attribué",
                voisins=[{k: p[k] for k in ("id", "name", "type", "distance", "owner")} for p in nearby],
                retraits_sur_site=[{k:e[k] for k in ("ancien_service", "decision", "conserve")}
                                   for e in group["events"]],
                OSM=[dict(id=o["key"], date=o["ts"], tags={k:v for k,v in o["tags"].items() if k in TAGS})
                     for o in objects],
                documents=[dict(id=f"D{d['id']}", langue=d["lang"], collecte=d["date"][:10],
                                extrait=clean(d["extrait"])) for d in group["docs"]])
    return {"archive": False, "cible": target, "requete": request_body(data)}
