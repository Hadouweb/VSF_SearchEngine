"""Reconstitution des essais locaux et aperçu hors ligne, sans client IA."""
import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from matching import ia_v4

ROOT = Path(__file__).resolve().parents[1]
ESSAIS = ROOT / "data/essais"
PROMPT = (ROOT / "config/prompt_luna_v1.txt").read_text(encoding="utf-8").strip()
COMPACT_PROMPT = (ROOT / "config/prompt_luna_v3.txt").read_text(encoding="utf-8").strip()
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


def archived_request(data, trial=None):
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
    return luna_request(system, prompt, output)


def luna_request(system, prompt, output):
    return {"model": "gpt-6-luna", "instructions": system, "input": prompt,
            "store": False, "service_tier": "default", "reasoning": {"effort": "medium"},
            "max_output_tokens": 6100, "text": {"format": {"type": "json_schema",
            "name": "faits_vsf", "strict": True, "schema": output}}}


def archived(gid):
    exported = ROOT / "data/history.json.gz"
    if exported.is_file():
        with gzip.open(exported, "rt", encoding="utf-8") as stream:
            yield from json.load(stream).get(str(gid), [])
        return
    # Les lots récents conservent le corps envoyé. Ne pas le reconstruire avec le prompt courant.
    for version in ("v4", "v3", "v2"):
        folder = ESSAIS / f"luna20-{version}-20261229"
        result, requests = folder / f"G{gid}.json", folder / "requetes.json"
        if result.is_file() and requests.is_file():
            record = json.loads(result.read_bytes())
            request = json.loads(requests.read_bytes()).get(str(gid))
            if request and record["groupe"] == gid and record["statut"] == "completed":
                entry = {"archive": True, "version": version.upper(), "date": record["date"],
                         "cible": record["cible"], "requete": request}
                if version == "v4":
                    entry["decisions"] = record["propositions"]
                    notes = folder / "relecture.json"
                    if notes.is_file():
                        entry["relecture"] = json.loads(notes.read_bytes()).get(str(gid), {})
                yield entry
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
                       "requete": archived_request(data, trial)}
    folder = ESSAIS / "luna20-20261229"
    result, inputs = folder / f"G{gid}.json", folder / "entrees.json"
    if result.is_file() and inputs.is_file():
        record = json.loads(result.read_bytes())
        data = json.loads(inputs.read_bytes()).get(str(gid))
        if data and record["cible"] == data["cible"]:
            yield {"archive": True, "version": "V1", "date": record["date"], "cible": data["cible"],
                   "requete": archived_request(data)}


def without_empty(value):
    """Les zéros et les booléens sont des valeurs métier."""
    if isinstance(value, dict):
        return {k: item for k, v in value.items() if (item := without_empty(v)) is not None} or None
    if isinstance(value, list):
        return [item for v in value if (item := without_empty(v)) is not None] or None
    return None if isinstance(value, str) and not value.strip() else value


def request_body(data, detailed=True):
    """Une seule entrée pour la cible et tous ses documents, une liste de propositions variable."""
    target = data["cible"]
    service = target["nature"] == "service"
    editable = [k for k in FIELDS[1:] if not service or k != "maxstay"] + (["owner", "access"] if service else [])
    internal = ["specificites"] if service else ["capacite", "nuit_a_bord", "alerte"]
    actions = ["verifier", "fait_interne"]
    if target["statut"] == "existant":
        actions.append("remplacer")
        task = "Champs éditables : " + ", ".join(editable) + ". "
        if detailed:
            actions.append("ajouter")
            task += "Champ éditable omis de copie_VSF = vide."
        else:
            task += "Relevé partiel, valeur absente = inconnue."
        if service:
            task += " owner = identifiant du spot hôte, access = public visé."
    else:
        actions.append("creer_candidat")
        task = "Aucune fiche attribuée. Ne propose aucune édition."
    fields = ["fiche", *editable, *internal] if target["statut"] == "existant" else ["fiche", *internal]
    props = {"champ": {"type": "string", "enum": fields},
             "action": {"type": "string", "enum": actions},
             "valeur": {"type": "string"}, "preuve": {"type": "string"}, "motif": {"type": "string"}}
    item = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    output = {"type": "object", "properties": {"propositions": {"type": "array", "items": item}},
              "required": ["propositions"], "additionalProperties": False}
    prompt = task + "\n" + json.dumps(without_empty(data), ensure_ascii=False, separators=(",", ":"))
    return luna_request(COMPACT_PROMPT, prompt, output)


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
    if isinstance(data["extra"], dict) and data["capacity"] is not None:
        data["extra"] = {k: v for k, v in data["extra"].items()
                         if k != "capacity" or v != data["capacity"]}
    return data


def preview(group, point, kind, category, objects, detailed=True, retired_id=None):
    info, spot = group["info"], group["spot"]
    service = kind == "service"
    target = {"nature": kind, "id": point["id"] if point else None,
              "fonction": point["type"] if point else category or "spot candidat",
              "statut": "existant" if point else "candidat" if service or group["tags"].get("spot")
              else "à qualifier"}
    if retired_id:
        target.update(id=retired_id, statut="retiré")
    # Pour un spot déjà identifié avec un lien fort, les parkings voisins ne sont pas la cible.
    pool = group["services"] if service else ([] if group["strong"] else group["neighbors"])
    neighbors = [p for p in pool if p["id"] != target["id"] and
                 (not service or p["type"] == target["fonction"])]
    nearby = [compact(p) for p in sorted(neighbors, key=lambda p: p["distance"])[:3]]
    # L'identité figure déjà dans la cible. Ne pas modifier le relevé partagé en cache.
    current = compact(point)
    if current:
        for key in ("kind", "id", "type"):
            del current[key]
    host = compact(spot) if service else None
    if host:
        # Le spot situe le service. Ne pas répéter son descriptif ou ses attributs techniques.
        host = {k: host[k] for k in ("id", "name", "type", "distance", "pricing", "charge",
                                     "hours", "seasonal", "maxstay", "originId")}
    data = dict(groupe=info["groupe"], lieu=info["nom"], commune=info["commune"], cible=target,
                copie_VSF=current, spot_contexte=host,
                lien_au_lieu="fort" if group["strong"] else "incertain" if spot else "non attribué",
                voisins=[{k: p[k] for k in ("id", "name", "type", "distance", "owner")} for p in nearby],
                retraits_sur_site=[{k:e[k] for k in ("ancien_service", "decision", "conserve")}
                                   for e in group["events"]],
                OSM=[dict(id=o["key"], date=o["ts"], tags={k:v for k,v in o["tags"].items() if k in TAGS})
                     for o in objects],
                documents=[dict(id=f"D{d['id']}", langue=d["lang"], collecte=d["date"][:10],
                                extrait=clean(d["extrait"])) for d in group["docs"]])
    mapping = ia_v4.prepare(group, point, data, objects, detailed)
    fields = data.pop("champs")
    request = None
    if fields:
        content = without_empty(data)
        content["champs"] = fields
        task = "Décide pour chaque clé de champs. VSF omis = vide sur fiche détaillée. Indices à contrôler dans les extraits."
        request = luna_request(ia_v4.SERVICE_PROMPT if service else ia_v4.PROMPT, task + "\n" + json.dumps(content, ensure_ascii=False, separators=(",",":")),
                               ia_v4.schema(fields))
    return {"archive": False, "version":"V4", "cible": target, "requete": request,
            "champs":list(fields), "lignes":mapping}
