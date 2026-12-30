"""Essai manuel à froid. Aucun accès à VSF, aucun changement de la file du pilote."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import gzip
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic

from crawler import exploration as ex, mairies as m, observations, qualification
from crawler.annuaire import References

EXTRA="abbayebeauport.com"


class Meter(m.Budget):
    def __init__(self,root,limits):
        super().__init__(root,limits)
        self.compare=True
        self.network=Counter()
        self.download=Counter()
        self.active=self.peak=0

    def check(self):
        super().check()
        if (ex.ROOT/"PAUSE").exists():
            raise ex.Stop("Pause demandée")

    @contextmanager
    def reserve(self,host,cap):
        with super().reserve(host,cap) as receipt:
            with self.lock:
                self.active+=1
                self.peak=max(self.peak,self.active)
            start=monotonic()
            try:
                yield receipt
            finally:
                with self.lock:
                    self.active-=1
                    self.network[host]+=monotonic()-start
                    self.download[host]+=receipt["size"]


def verify(root,pages,journal):
    for p in pages:
        digest=p["sha256"]
        evidence=journal["current"][p["url"]]
        if evidence["sha256"]!=digest or evidence["mode"]!=p["retention"]:
            raise ValueError("Source incohérente")
        if p.get("facts"):
            key=hashlib.sha256(p["url"].encode()).hexdigest()+":"+digest
            proof=journal["proofs"][key]
            if not proof["quotes"] or proof["facts"]!=p["facts"]:
                raise ValueError("Preuve manquante")
        if p["packed"]:
            with gzip.open(root/f"{digest}.{p['kind']}.gz") as f:
                if hashlib.sha256(f.read()).hexdigest()!=digest:
                    raise ValueError("Archive altérée")


def measure(seconds,*,soak=False):
    if type(seconds) is not int or seconds<1:
        raise ValueError("Durée positive requise")
    payload=json.loads(ex.OUTPUT.read_bytes())
    extra=next(r for r in payload["exploration"]["directory"]["records"] if r["host"]==EXTRA)
    if extra["state"]!="active" or not extra["qualification"]["allowed"]:
        raise ex.Stop("Source complémentaire indisponible")
    hosts=[*ex.HOSTS,EXTRA]
    if len(set(hosts))!=10 or len(hosts)!=10:
        raise ex.Stop("Dix hôtes distincts requis")
    with ex.locked(ex.ROOT), TemporaryDirectory(dir=ex.ROOT.parent,prefix="mesure-") as tmp:
        base=sum(p.stat().st_size for p in ex.ROOT.iterdir() if p.is_file())
        meter=Meter(Path(tmp),dict(ex.LIMITS,storage=ex.LIMITS["storage"]-base))
        towns={h:m.Town(h,meter,{},selective=True) for h in m.TOWNS}
        gate=Barrier(len(hosts))
        def task(host):
            gate.wait(timeout=30)
            start=monotonic()
            stats=Counter()
            pages=[]
            mode="ciblé"
            reason="Fin de file"
            try:
                if host in towns:
                    mode="municipal"
                    town=towns[host].run()
                    summary=town.summary()
                    for k in ("html","pdf","maps","errors","ocr"):
                        stats[k]=summary[k]
                    stats["pending"]=summary["pending"]+summary["mapPending"]
                    stats["metadataOnly"]=summary["metadataOnly"]
                    reason=town.stop
                    pages=list(town.pages(m.utc()))
                elif host==EXTRA:
                    mode="URL qualifiée"
                    pages.extend(qualification.collect(extra,meter,stats=stats))
                else:
                    summary,rows=ex.visit(host,meter,0,References())
                    for k in ("html","pdf","maps","errors","pending"):
                        stats[k]=summary[k]
                    reason=summary["stop"] or reason
                    pages=list(rows.values())
            except ex.Stop as err:
                reason=str(err)
            except (ex.Skip,OSError,ValueError,m.HTTPException) as err:
                reason=str(err) if isinstance(err,ex.Skip) else type(err).__name__
                stats["errors"]+=1
            if host not in towns:
                observations.enrich(pages,meter.root)
            facts=sum(len(r.get("facts",[])) for r in pages)
            sizes={r["sha256"]:r["packed"] for r in pages}
            row=dict(mode=mode,seconds=round(monotonic()-start,3),network=round(meter.network[host],3),
                     requests=meter.by_host[host],traffic=meter.download[host],retained=len(pages),
                     documents=stats["html"]+stats["pdf"],facts=facts,withFacts=sum(bool(p.get("facts")) for p in pages),
                     retainedBytes=sum(sizes.values()),reason=reason,**stats)
            print(host,row,flush=True)
            return row,pages
        start=monotonic()
        meter.deadline=start+seconds
        with ThreadPoolExecutor(max_workers=len(hosts)) as pool:
            result=dict(zip(hosts,pool.map(task,hosts)))
        sites={k:v[0] for k,v in result.items()}
        pages=[page for _,rows in result.values() for page in rows]
        catalog=meter.root/"catalog.json"
        meter.save(catalog,dict(pages=pages))
        if json.loads(catalog.read_bytes())["pages"]!=pages:
            raise ValueError("Échec de relecture")
        elapsed=monotonic()-start
        storage=sum(p.stat().st_size for p in meter.root.iterdir() if p.is_file())
        total={k:sum(r.get(k,0) for r in sites.values()) for k in (
            "requests","traffic","html","pdf","maps","documents","retained","withFacts","facts","ocr","errors","metadataOnly")}
        if total["requests"]!=meter.session["requests"] or total["traffic"]!=meter.session["traffic"]:
            raise ValueError("Compteurs non concordants")
        total.update(seconds=round(elapsed,3),perSecond=round(total["documents"]/elapsed,4),
                     bytesOnDisk=storage,archiveBytes=sum(meter.archives.values()),catalogBytes=catalog.stat().st_size,
                     peakNetwork=meter.peak,siteSeconds=round(sum(x["seconds"] for x in sites.values()),2),
                     networkSeconds=round(sum(meter.network.values()),2))
        journal=json.loads(meter.journal.path.read_bytes()) if meter.journal.path.exists() else {}
        if journal:
            if journal!=meter.journal.data:
                raise ValueError("Échec de relecture des preuves")
            verify(meter.root,pages,journal)
            total.update(baselineBytes=sum(meter.journal.baseline.values()),
                         modes=dict(Counter(r["mode"] for r in journal["current"].values())),
                         proofs=len(journal["proofs"]),journalBytes=meter.journal.path.stat().st_size)
        total["checks"]=1
        if soak and pages and all(row["reason"]=="Fin de file" for row in sites.values()):
            # Une file épuisée ne justifie pas de relancer des téléchargements en boucle.
            while monotonic()<meter.deadline:
                try:
                    meter.wait(min(meter.remaining(),60))
                except ex.Expired:
                    pass
                verify(meter.root,json.loads(catalog.read_bytes())["pages"],
                       json.loads(meter.journal.path.read_bytes()))
                total["checks"]+=1
                print("Relecture",total["checks"],flush=True)
        total["windowSeconds"]=round(monotonic()-start,3)
        return dict(date=m.utc(),hosts=sites,total=total,baseBytes=base,secondsRequested=seconds)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds",type=int,required=True)
    parser.add_argument("--soak",action="store_true",help="Contrôler les preuves jusqu’à la fin de la fenêtre")
    args=parser.parse_args()
    data=measure(args.seconds,soak=args.soak)
    print(data["total"])
    ex.write(ex.ROOT.parent/"mesure-pilote.json",data)
