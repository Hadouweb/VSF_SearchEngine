"""python -B -m benchmarks.benchmark_tarifs — lecture locale, sans modèle ni serveur VSF."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
from html import escape
import json
from pathlib import Path
import re
from time import perf_counter

from matching.revue import CACHE, read_review
from matching.tarifs import CONFIG, FIELDS, amounts, analyse_group, unit
from matching.vsf_reader import new_run_directory
from osm_bretagne.routes import connect, meta

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = ROOT / "data/essais/luna20-v4-20261229"
LABELS = {"charge":"Tarif", "pricing":"Tarification", "ajouter":"Ajouter",
          "modifier":"Modifier", "conserver":"Conserver", "arbitrer":"À arbitrer",
          "sans_preuve":"Sans preuve", "verifier":"Vérifier", "free":"Gratuit", "paid":"Payant",
          "unknown":"Inconnu", "included":"Inclus", "sans_cible":"Cible absente"}


def osm_index(groups):
    wanted = {(p["kind"], p["id"]) for g in groups for p in [g["spot"], *g["services"]] if p}
    objects = defaultdict(list)
    with connect() as db:
        stamp = meta(db)["date"]
        for row in db.execute("""SELECT DISTINCT l.kind,l.vsf_id,i.key,i.mode,i.version,i.ts,i.tags
            FROM links l JOIN items i ON l.item=i.id
            WHERE i.tags LIKE '%fee%' OR i.tags LIKE '%charge%' ORDER BY i.key"""):
            key = row["kind"], row["vsf_id"]
            if key in wanted:
                objects[key].append(dict(dict(row), tags=json.loads(row["tags"])))
    return stamp, objects


def fields(group):
    for target in group["cibles"]:
        for key, decision in target["decisions"].items():
            yield target, key, decision


def status(group):
    actions = {d["action"] for _,_,d in fields(group)}
    return next(k for k in ("arbitrer","modifier","ajouter","conserver","sans_preuve") if k in actions)


def summary(results):
    counts, web, eligible, scope = Counter(), Counter(), Counter(), Counter()
    for g in results:
        scope[status(g)] += 1
        for t,k,d in fields(g):
            if d["action"] == "sans_preuve":
                continue
            counts[d["action"]] += 1
            if any(p["source"]["type"] != "osm" for c in d["valeurs"] for p in c["preuves"]):
                web[d["action"]] += 1
            eligible[t["statut"],k,d["action"]] += 1
    return dict(dossiers=len(results), documents=len({doc for g in results for doc in g["documents"]}),
                etats=scope, decisions=counts, avec_web=web,
                ventilation=[dict(statut=t, champ=k, action=a, total=n)
                             for (t,k,a),n in sorted(eligible.items())])


def value_check(field, v4, decision):
    if v4["action"] not in ("ajouter","modifier") or v4["action"] != decision["action"]:
        return ""
    a, b = v4["valeur"], decision["proposition"]
    if field == "pricing":
        return "Même valeur" if a == b else "Valeur à contrôler"
    if amounts(a) != amounts(b):
        return "Montants différents"
    if unit(a) != unit(b) or bool(re.search("partir de|dès", a, re.I)) != bool(re.search("partir de|dès", b, re.I)):
        return "Unité ou minimum différent"
    return "Montants et unité concordants"


def compare(results, folder):
    """L'absence de question V4 ne constitue jamais une confirmation."""
    index = {g["groupe"]:g for g in results}
    requests = json.loads((folder/"requetes.json").read_bytes())
    notes = json.loads((folder/"relecture.json").read_bytes())
    comparisons, scope = [], []
    for gid in sorted(map(int, requests)):
        archive = json.loads((folder/f"G{gid}.json").read_bytes())
        if (archive["statut"], archive["groupe"], archive["modele"]) != ("completed",gid,"gpt-6-luna"):
            raise ValueError(f"Archive V4 invalide G{gid}")
        ref = archive["cible"]
        keys = [k for k in FIELDS if k in archive["propositions"]]
        scope.append(dict(groupe=gid, cible=ref, champs=keys, secondes=archive["secondes"],
                          cout_usd=archive["cout_usd"]))
        for key in keys:
            candidates = [t for t in index[gid]["cibles"]
                          if t["nature"] == ref["nature"] and t["id"] == ref.get("id")
                          and t["statut"] == ref["statut"]
                          and (t["nature"] == "spot" or t["fonction"] == ref["fonction"])]
            if len(candidates) != 1:
                raise ValueError(f"Cible V4 non appariée G{gid} {ref}")
            decision = candidates[0]["decisions"][key]
            v4 = archive["propositions"][key]
            same = decision["action"] == ("arbitrer" if v4["action"] == "verifier" else v4["action"])
            comparisons.append(dict(groupe=gid, champ=key, cible=ref, action=decision["action"],
                                    proposition=decision["proposition"], v4=v4, accord_action=same,
                                    comparaison_valeur=value_check(key, v4, decision),
                                    relecture=notes.get(str(gid),{}).get(key)))
    return dict(lot=scope, comparaisons=comparisons,
                accords_action=sum(c["accord_action"] for c in comparisons),
                duree_cumulee_s=round(sum(x["secondes"] for x in scope),3),
                cout_archive_usd=round(sum(x["cout_usd"] for x in scope),9))


def e(text):
    return escape(str(text if text is not None else "—"))


def label(value):
    return e(LABELS.get(value, value))


def dossier_link(gid):
    return f'<a href="http://127.0.0.1:8017/vsf/revue?groupe={gid}" target="_blank" rel="noopener">G{gid} ↗</a>'


def detail(d):
    blocks = []
    for choice in d["valeurs"]:
        lines = []
        for proof in choice["preuves"]:
            src = proof["source"]
            href = src["url"]
            ref = e(src["ref"])
            if href.startswith(("http://","https://")):
                ref = f'<a href="{e(href)}" target="_blank" rel="noopener noreferrer">{ref} ↗</a>'
            when = "Tarif " + src["validite"] if src.get("validite") else "Validité inconnue"
            stamp = "Collecte " + src["collecte"] if "collecte" in src else "Version OSM " + str(src["version"]) + " du " + src["revision"][:10]
            lines.append(f'<p>{ref} · {e(src["origine"])} · {proof["score"]}/100 · {e(when)} · {e(stamp)}'
                         f'<br>{e(src["extrait"])}<br><em>{e(proof["reserve"])}</em></p>')
        parts = " + ".join(f"{e(k)} {v}" for k,v in choice["detail"].items())
        blocks.append(f'<details><summary><b>{choice["score"]}/100</b> · {label(choice["valeur"])}</summary>'
                      f'<small>{parts}</small>{"".join(lines)}</details>')
    return "".join(blocks)


def render(result):
    s, v = result["bilan"], result["v4"]
    n, web, states = s["decisions"], s["avec_web"], s["etats"]
    count = sum(n.values())
    covered = s["dossiers"] - states["sans_preuve"]
    done = count - n["arbitrer"]
    rows = []
    for g in result["dossiers"]:
        action = status(g)
        parts = []
        for t,k,d in fields(g):
            if d["action"] == "sans_preuve":
                continue
            target = f'{t["nature"]} · {t["fonction"]} · '+(f'#{t["id"]}' if t["id"] else t["statut"])
            parts.append(f'<section><small>{e(target)} · {label(k)} · VSF {label(d["actuel"])}</small>'
                         f'<h4 class="{d["action"]}">{label(d["action"])} · {label(d["proposition"]) if d["proposition"] else e(d["motif"])}</h4>'
                         f'{detail(d)}</section>')
        info = "Aucun tarif ni régime directement attribuable dans les preuves retenues."
        rows.append(f'<details class="place" data-action="{action}"><summary><span class="{action}">{label(action)}</span>'
                    f'G{g["groupe"]} · {e(g["lieu"])} · {e(g["commune"])}</summary>'
                    f'{dossier_link(g["groupe"])}{"".join(parts) or info}</details>')
    comparison = []
    for c in v["comparaisons"]:
        old = c["v4"]
        target = c["cible"]
        message = c["comparaison_valeur"] or ("Même action" if c["accord_action"] else "Actions différentes")
        comparison.append(f'<tr><td>{dossier_link(c["groupe"])}<br>{label(c["champ"])} · {e(target["fonction"])}</td>'
                          f'<td><b>{label(c["action"])}</b><br>{label(c["proposition"] or "")}</td>'
                          f'<td><b>{label(old["action"])}</b><br>{label(old["valeur"])}</td>'
                          f'<td>{e(message)}<br><small>{e(c["relecture"] or "")}</small></td></tr>')
    tiles = [(s["dossiers"],"dossiers examinés"),(f"{done}/{count}","champs décidés sans IA"),
             (n["ajouter"]+n["modifier"],"changements proposés"),(n["arbitrer"],"champs à arbitrer")]
    stats = "".join(f"<div><strong>{a}</strong>{b}</div>" for a,b in tiles)
    options = "".join(f'<option value="{a}">{label(a)} ({states[a]})</option>'
                      for a in ("ajouter","modifier","conserver","arbitrer","sans_preuve"))
    breakdown = "".join(f'<tr><td>{e(x["statut"])}</td><td>{label(x["champ"])}</td><td>{label(x["action"])}</td><td>{x["total"]}</td></tr>'
                        for x in s["ventilation"])
    return f"""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>VSF · Comparatif des tarifs</title><style>
*{{box-sizing:border-box}}body{{background:#f4f6f1;color:#203b32;font:16px/1.5 system-ui;margin:auto;max-width:1150px;padding:4vw}}
h1{{font-size:clamp(28px,4vw,48px);line-height:1.1;margin:.4em 0}} h2{{margin:1.6em 0 .4em}}
nav{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}}
nav div{{background:#164f42;color:white;padding:16px;border-radius:12px}}strong{{display:block;font-size:30px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:12px;border-bottom:1px solid #d5dfd9;vertical-align:top}}
th{{background:#e2ede6}}details,table,input,select{{background:white;border-radius:8px}}details{{padding:13px;margin:6px 0}}
summary{{cursor:pointer}}a,.ajouter,.modifier{{color:#006d50}}span{{float:right;margin-left:10px;font-weight:600}}.arbitrer,em{{color:#a24512}}
section{{padding:12px;margin:12px 0;background:#f2f6f4}}h4{{margin:6px 0}}small,.sans_preuve{{color:#526860}}
input,select{{border:1px solid #c7d7ce;padding:12px;font:inherit;max-width:100%;margin:0 6px 10px 0}}.scroll{{overflow:auto}}
</style><header>VANSPOT FINDER · SIMULATION LOCALE · {e(result["date_reference"])}</header>
<h1>Tarif et tarification</h1><p>{s["documents"]} documents et index OSM du {e(result["osm"][:10])}. Aucun appel IA. Aucune écriture dans VSF.</p>
<nav>{stats}</nav><p><b>{covered} dossiers avec preuve tarifaire</b> dont {covered-states["arbitrer"]} entièrement décidés et {states["arbitrer"]} à arbitrer au moins en partie. Les {states["sans_preuve"]} autres dossiers ne comptent pas dans le taux de décision.</p>
<p>{n["conserver"]} conservations, {n["ajouter"]} ajouts et {n["modifier"]} remplacements. Un champ désigne une combinaison dossier, cible et attribut. Les candidats sont inclus. Un même lieu peut apparaître dans plusieurs dossiers.</p>
<p>Avec au moins une preuve Web, {sum(web.values())-web["arbitrer"]} champs décidés sur {sum(web.values())}. Les autres résultats reposent sur OSM seul. Une confirmation de la source initiale ne donne aucun bonus.</p>
<details><summary>Répartition par champ et type de cible</summary><table><tr><th>Cible</th><th>Champ</th><th>Décision</th><th>Nombre</th></tr>{breakdown}</table></details>
<details><summary>Comment lire le score</summary>
<p>Autorité sur 35, identification du lieu sur 20, actualité du tarif sur 15 et précision sur 15. La meilleure preuve reçoit un bonus de 8, 12 ou 15 points selon le nombre d’origines concordantes (2, 3 ou 4 et plus). Une date de collecte ne date pas un tarif.</p>
<p>Barème expérimental. Ajout à partir de {CONFIG["thresholds"]["add"]}/100. Un remplacement exige {CONFIG["thresholds"]["replace"]}/100 et une preuve récente du gestionnaire. Les contradictions et unités incertaines passent en arbitrage. Seuls les faits qualifiés et les tags OSM directement attribuables sont utilisés.</p></details>
<h2>Comparaison avec GPT-6 Luna V4</h2>
<p>{v["accords_action"]} accords d’action sur {len(comparison)} décisions tarifaires dans les {len(v["lot"])} dossiers archivés. « Vérifier » correspond à « À arbitrer ». L’accord ne mesure pas l’exactitude. Pour les ajouts, la vérification des montants et unités ne garantit pas des conditions identiques.</p>
<div class="scroll"><table><tr><th>Cible</th><th>Moteur</th><th>GPT-6 V4</th><th>Comparaison et notes de relecture V4</th></tr>{"".join(comparison)}</table></div>
<p><small>Traitement local {result["secondes"]} s, chargement des entrées inclus. Le lot V4 historique tous champs a cumulé {v["duree_cumulee_s"]} s et {v["cout_archive_usd"]} USD. Les périmètres diffèrent.</small></p>
<h2>Dossiers et sources</h2><p>Le statut du dossier donne priorité aux arbitrages, puis aux modifications et ajouts. Seuls les champs étayés sont affichés. Ouvrir un montant pour voir ses preuves.</p>
<input id="q" type="search" placeholder="Lieu, G191, identifiant…" aria-label="Recherche">
<select id="status" aria-label="État du dossier"><option value="">Tous les dossiers</option>{options}</select> <output></output>
<main>{"".join(rows)}</main><script>
const q=document.querySelector('#q'),filter=document.querySelector('#status'),items=[...document.querySelectorAll('.place')];
function update(){{let n=0;for(const item of items){{
item.hidden=!!(filter.value&&filter.value!==item.dataset.action)||!item.textContent.toLowerCase().includes(q.value.trim().toLowerCase());
if(!item.hidden)n++}}document.querySelector('output').textContent=n+' dossiers'}}
q.oninput=filter.onchange=update;update();
</script></html>"""


def run(as_of):
    start = perf_counter()
    review = read_review()
    if not review["meta"]["read_only"] or review["meta"]["detail_version"] != 1:
        raise ValueError("Copie détaillée en lecture seule requise")
    groups = review["groups"]
    if len({g["info"]["groupe"] for g in groups}) != 205 or len(groups) != 205:
        raise ValueError("Lot de référence incomplet")
    stamp, osm = osm_index(groups)
    dossiers = [analyse_group(g, osm, as_of) for g in groups]
    elapsed = round(perf_counter()-start, 4)
    result = dict(date_reference=as_of.isoformat(), copie=review["meta"]["date"],
                  sha256_copie=hashlib.sha256(CACHE.read_bytes()).hexdigest(), osm=stamp,
                  referentiel=CONFIG, secondes=elapsed, bilan=summary(dossiers),
                  v4=compare(dossiers, ARCHIVES), dossiers=dossiers)
    html = render(result)
    folder = new_run_directory("tarifs")
    (folder/"resultats.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder/"rapport.html").write_text(html, encoding="utf-8")
    print(folder)
    print(elapsed, result["bilan"])
    print("V4", [(c["groupe"],c["accord_action"],c["comparaison_valeur"]) for c in result["v4"]["comparaisons"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, default=date(2026,12,29))
    run(parser.parse_args().date)
