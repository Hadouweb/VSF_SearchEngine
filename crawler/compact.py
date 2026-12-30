"""Convertir les archives connues du pilote après contrôle de leurs preuves."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from crawler import exploration as ex, mairies as m, retention, observations


def archive(root,entry):
    sha=entry["sha256"]
    kind=entry["kind"]
    if not re.fullmatch("[0-9a-f]{64}",sha) or kind not in ("html","pdf"):
        raise ValueError("Nom d’archive invalide")
    path=root/f"{sha}.{kind}.gz"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Archive non disponible")
    body=gzip.decompress(path.read_bytes())
    if hashlib.sha256(body).hexdigest()!=sha:
        raise ValueError("Empreinte invalide")
    return path,body


def convert(root,output,*,apply=False):
    with ex.locked(root):
        if not (root/"budget.json").is_file():
            raise ex.Stop("Journal du pilote absent")
        budget=m.Budget(root,ex.LIMITS)
        budget.check()
        data=json.loads(output.read_bytes())
        pages={p["url"]:p for p in data["pages"]}
        states={}
        changes=set()
        protected=set()
        # Tout le calcul précède le remplacement des fichiers de reprise.
        # On ne compacte que les archives identifiées par leur URL et leur empreinte.
        with TemporaryDirectory(dir=root.parent,prefix="compact-") as work:
            dest=Path(work)
            temp=m.Budget(dest,dict(ex.LIMITS,storage=ex.LIMITS["storage"]-budget.used))
            journal=temp.journal
            journal.data=budget.journal.data

            def convert_one(entry,url,municipal):
                if entry.get("retention") or entry.get("metadataOnly"):
                    return
                path,body=archive(root,entry)
                if municipal:
                    info,_=m.analyse(url,body,budget)
                    if any(info[k]!=entry.get(k) for k in ("facts","topics","readable","ocr")):
                        raise ValueError("L’analyse municipale a changé, retraiter avant conversion")
                    if not info["readable"]:
                        protected.add(path)
                        return
                    if not info["topics"]:
                        info=None
                else:
                    if entry["kind"]!="html":
                        protected.add(path)
                        return
                    title,text,_=m.parse_html(body)
                    facts=observations.extract(dict(entry),body)
                    if facts!=entry.get("facts"):
                        raise ValueError("Observations du catalogue différentes")
                    if not text and not facts:
                        protected.add(path)
                        return
                    info=dict(facts=facts,readable=True,
                              quotes=retention.excerpts([text],facts,[ex.TOPIC],title or entry["title"],False))
                result=journal.record(url,body,entry["kind"],info,checked=entry["checked"])
                entry.update(result)
                if result["packed"]:
                    protected.add(path)
                else:
                    changes.add(path)
                    if municipal:
                        entry["metadataOnly"]=True
                        if info is None:
                            entry.pop("title",None)
                if municipal and url in pages and pages[url].get("municipal"):
                    page=pages[url]
                    if (page["sha256"]!=entry["sha256"] or page.get("facts")!=entry["facts"]
                            or not info):
                        raise ValueError("Inventaire et catalogue différents")
                    page.update(result)

            for slug in m.TOWNS.values():
                path=root/f"mairie-{slug}.json"
                state=json.loads(path.read_bytes())
                states[path]=state
                for e in state["entries"].values():
                    if not e.get("kind"):
                        continue
                    if e.get("error"):
                        if e.get("sha256") and not e.get("metadataOnly"):
                            protected.add(archive(root,e)[0])
                        continue
                    convert_one(e,e["final"],True)
                print(slug,len(journal.data["current"]),flush=True)
            for page in pages.values():
                if not page.get("sha256"):
                    continue
                if not page.get("municipal"):
                    convert_one(page,page["url"],False)
                if page.get("packed") or not page.get("retention"):
                    protected.add(archive(root,page)[0])
                if page.get("facts") and page.get("retention"):
                    journal.validate(page)
            if not journal.data["current"]:
                raise ex.Stop("Aucune archive à convertir")
            # Protéger les preuves partagées entre plusieurs URL ou versions.
            for record in journal.data["proofs"].values():
                if record["mode"]=="proof":
                    protected.add(archive(root,record)[0])
            purge=changes-protected
            before=sum(p.stat().st_size for p in root.iterdir() if p.is_file())
            removed=sum(p.stat().st_size for p in purge)
            stats=dict(files=len(purge),removed=removed,kept=len(protected),before=before)
            if not apply:
                return stats
            # Une interruption avant le dernier passage peut laisser des originaux
            # excédentaires. Le catalogue ne les exige déjà plus à ce stade.
            budget.save(budget.journal.path,journal.data)
            if json.loads(budget.journal.path.read_bytes())!=journal.data:
                raise ex.Stop("Relecture des preuves impossible")
            for path,state in states.items():
                budget.save(path,state)
            x=data["exploration"]
            x["archives"]=dict(budget.archives)
            for path in purge:
                x["archives"][path.name.split(".")[-2]]-=path.stat().st_size
            x["storage"]=sum(p.stat().st_size for p in root.iterdir() if p.is_file())-removed
            x["retention"]=retention.snapshot(budget)
            x["warning"]=x["storage"]*100>=ex.LIMITS["storage"]*ex.LIMITS["warning"]
            ex.write(output,data)
            if json.loads(output.read_bytes())!=data:
                raise ex.Stop("Relecture du catalogue impossible")
            for path in purge:
                path.unlink()
            return dict(stats,after=x["storage"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true",help="Appliquer après vérification")
    args=parser.parse_args()
    print(convert(ex.ROOT,ex.OUTPUT,apply=args.apply))
