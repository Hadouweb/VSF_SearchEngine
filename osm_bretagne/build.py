"""Build a versioned regional comparison. No connection to a VSF server."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sqlite3
import unicodedata

from matching import vsf_reader as vsf
from matching.revue import read_review
from .extract import DATA, dumps, extract, header, references, osm_keys
from .rules import roles, checks, VERSION, FIELDS


def normalize(s):
    return "".join(c for c in unicodedata.normalize("NFD",s.lower()) if not unicodedata.combining(c))


def diffs(tags, raw):
    # The historical export has only a subset of OSM tags. Missing != removed.
    return {k:[raw[k],tags[k]] for k in FIELDS if k in tags and k in raw and "[masqué]" not in str(raw[k])
            and str(tags[k]).strip().lower()!=str(raw[k]).strip().lower()}


def distance(a,b,c,d):
    return round(111195*math.hypot(a-c,(b-d)*math.cos(math.radians((a+c)/2))),1)


def cell(lat,lon):
    return math.floor(lat*250),math.floor(lon*250)


def neighbors(grid,lat,lon):
    if lat is None:
        return
    a,b = cell(lat,lon)
    for i in range(a-1,a+2):
        for j in range(b-1,b+2):
            yield from grid.get((i,j),())


def documents():
    review=read_review()
    direct,geo=defaultdict(set),defaultdict(list)
    for g in review["groups"]:
        i=g["info"]["groupe"]
        if g["info"]["spot"]:
            direct["spot",g["info"]["spot"]].add(i)
        for f in g["facts"]:
            for sid in f["services"]:
                direct["service",sid].add(i)
        for d in g["docs"]:
            geo[cell(d["lat"],d["lon"])].append((i,d["lat"],d["lon"]))
    return direct,geo,review["meta"]["date"]


def classify(kind,category,mode,matched,issues,restrictions,changes,near):
    if issues:
        return "schema"
    if mode=="ancien":
        return "reclass"
    if restrictions:
        return "restricted"
    if matched:
        return "diff" if changes else "linked"
    if mode=="indice":
        return "hint"
    if near:
        return "near"
    if kind=="spot" and category in ("parking","camp_site"):
        return "usage"
    return "candidate"


def update_retirements(previous):
    """Conserver les identifiants OSM retirés, sans recopier les fiches VSF."""
    path = vsf.DATA / "retired_osm.json"
    refs = json.loads(path.read_bytes()) if path.exists() else {}
    with closing(vsf.connect()) as current, closing(vsf.connect(previous)) as old:
        for kind, sid in current.execute("SELECT kind,id FROM retired_points"):
            ident = f"{kind}:{sid}"
            if ident in refs:
                continue
            table = vsf.TABLES[kind]
            row = old.execute(f"SELECT source_id,raw,{kind}_type AS category FROM {table} "
                              "WHERE id=? AND source LIKE 'osm%'", (sid,)).fetchone()
            refs[ident] = [row["category"], sorted(osm_keys(row))] if row else None
    temp = path.with_suffix(".tmp")
    temp.write_text(dumps(refs), encoding="utf-8")
    temp.replace(path)


def retired_objects():
    """Un retrait ou une fusion ne constitue pas un nouveau lieu."""
    retired = defaultdict(list)
    path = vsf.DATA / "retired_osm.json"
    refs = json.loads(path.read_bytes()) if path.exists() else {}
    with closing(vsf.connect()) as current:
        for kind, sid, keeper in current.execute("SELECT kind,id,keeper FROM retired_points"):
            ident = f"{kind}:{sid}"
            if ident not in refs:
                raise ValueError("Références OSM des retraits à compléter avant reconstruction")
            if refs[ident]:
                category, keys = refs[ident]
                for key in keys:
                    retired[key, kind, category if kind == "service" else "spot"].append(
                        f"VSF #{sid} fusionné vers #{keeper}" if keeper else f"VSF #{sid} retiré sans cible")
    return retired


def build(rawfile, refs):
    retired=retired_objects()
    direct,geo,review_date=documents()
    with closing(vsf.connect(rawfile)) as source:
        meta=json.loads(source.execute("SELECT payload FROM meta").fetchone()[0])
        if meta["vsf"]!=vsf.DATABASE.name:
            raise ValueError("Reconstituer l'extraction avec la nouvelle référence VSF")
        objects=list(source.execute("SELECT * FROM objects ORDER BY key"))
    run=DATA/"runs"/(str(meta["sequence"])+"-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ"))
    run.mkdir(parents=True)
    physical=defaultdict(list)
    nearby_spots=[]
    for r in objects:
        if r["lat"] is None:
            continue
        for kind,cat,mode in roles(json.loads(r["tags"])):
            if mode=="objet" and kind=="service":
                physical[cell(r["lat"],r["lon"])].append((cat,r["key"],r["lat"],r["lon"]))
    with closing(vsf.connect()) as db:
        meta["vsf_date"]=dict(db.execute("SELECT key,value FROM export_metadata"))["snapshot_utc"]
        for kind,table in vsf.TABLES.items():
            for r in db.execute(f"""SELECT id,name,lat,lon,{kind}_type AS category FROM {table}
                WHERE lat BETWEEN 46.9 AND 49.6 AND lon BETWEEN -6.1 AND -0.8"""):
                cat=r["category"] if kind=="service" else "spot"
                physical[cell(r["lat"],r["lon"])].append((cat,kind+" VSF "+str(r["id"]),r["lat"],r["lon"]))
                if kind=="spot":
                    nearby_spots.append((r["id"],r["lat"],r["lon"],r["name"]))
    counts=Counter()
    matched_ids=defaultdict(set)
    docids=set()
    meta.update(rules=VERSION,review_date=review_date,raw=rawfile.name)
    with closing(sqlite3.connect(run/"index.sqlite")) as db:
        db.executescript("""
        CREATE TABLE items(id INTEGER PRIMARY KEY,key TEXT,kind TEXT,category TEXT,mode TEXT,
        status TEXT,name TEXT,lat REAL,lon REAL,version INTEGER,ts TEXT,tags TEXT,
        reasons TEXT,nearby TEXT,search TEXT,linked INTEGER,documented INTEGER,changed INTEGER);
        CREATE TABLE links(item INTEGER,kind TEXT,vsf_id INTEGER,info TEXT,changes TEXT);
        CREATE TABLE documents(item INTEGER,gid INTEGER,relation TEXT,distance REAL);
        CREATE TABLE vicinity(item INTEGER,spot INTEGER,distance REAL,name TEXT);
        CREATE TABLE meta(payload TEXT);
        """)
        for r in objects:
            key,version,ts,tags_text,lat,lon=tuple(r)
            tags=json.loads(tags_text)
            current=list(roles(tags))
            historical=refs.get(key,[])
            for ref in historical:
                if not any(k==ref["kind"] and (k=="spot" or c==ref["category"]) for k,c,m in current):
                    current.append((ref["kind"],ref["category"],"ancien"))
            for kind,cat,mode in current:
                matched=[x for x in historical if x["kind"]==kind and (kind=="spot" or x["category"]==cat)]
                issues,restrictions,notes=checks(tags,kind,cat,mode)
                if lat is None:
                    issues.append("Géométrie incomplète")
                if mode=="ancien":
                    notes.append("Objet toujours présent · ancien type non détecté")
                if lat is not None and not key.startswith("node:"):
                    notes.append("Position indicative calculée sur la géométrie")
                near=[]
                if not matched or mode=="indice":
                    for c,nid,x,y in neighbors(physical,lat,lon):
                        if c!=("spot" if kind=="spot" else cat) or nid==key:
                            continue
                        delta=distance(lat,lon,x,y)
                        if delta<=(100 if kind=="spot" else 20):
                            near.append((delta,nid))
                    near=sorted(near)[:5]
                    if near:
                        notes.append("Voisin à examiner avant toute création")
                linked_docs=set()
                links=[]
                for x in matched:
                    linked_docs.update(direct[kind,x["id"]])
                    matched_ids[kind].add(x["id"])
                    diff=diffs(tags,x["raw"])
                    if kind=="service":
                        diff.pop("maxstay",None)
                    brief={k:v for k,v in x.items() if k not in ("raw","source_id")}
                    links.append((x["id"],dumps(brief),diff))
                dists={}
                for gid,x,y in neighbors(geo,lat,lon):
                    delta=distance(lat,lon,x,y)
                    if delta<=150 and gid not in linked_docs:
                        dists[gid]=min(delta,dists.get(gid,151))
                changed=any(z for _,_,z in links)
                status=classify(kind,cat,mode,matched,issues,restrictions,changed,near)
                previous=retired.get((key,kind,cat if kind=="service" else "spot"))
                if previous:
                    notes.extend(previous)
                    if not matched:
                        status="retired"
                if status=="candidate" and cat=="rest_area":
                    status="usage"
                vicinity=[]
                if status=="candidate" and kind=="spot" and lat is not None:
                    for sid,x,y,label in nearby_spots:
                        delta=distance(lat,lon,x,y)
                        if delta<=500:
                            vicinity.append((delta,sid,label))
                    if vicinity:
                        notes.append("Un spot VSF existe entre 100 et 500 m · vérifier le nom et les limites")
                name=tags.get("name") or next((x["name"] for x in matched if x.get("name")),None) or ""
                search=normalize(" ".join([key,name,cat,tags.get("addr:city",""),tags.get("addr:postcode",""),
                                            *(str(x[0]) for x in links),*("g"+str(i) for i in linked_docs|set(dists))]))
                reasons=issues+restrictions+notes
                item=db.execute("INSERT INTO items VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (key,kind,cat,mode,status,name,lat,lon,version,ts,tags_text,
                          dumps(reasons),dumps(near),search,int(bool(links)),int(bool(linked_docs or dists)),int(changed))).lastrowid
                db.executemany("INSERT INTO links VALUES(?,?,?,?,?)",
                               [(item,kind,sid,brief,dumps(diff)) for sid,brief,diff in links])
                db.executemany("INSERT INTO documents VALUES(?,?,?,?)",
                               [(item,i,"id",None) for i in sorted(linked_docs)]+
                               [(item,i,"distance",m) for i,m in dists.items()])
                db.executemany("INSERT INTO vicinity VALUES(?,?,?,?)",
                               [(item,sid,delta,label) for delta,sid,label in sorted(vicinity)])
                docids.update(linked_docs)
                counts[status]+=1
        db.executescript("""
        CREATE INDEX ix_status ON items(status,kind);
        CREATE INDEX ix_key ON items(key);
        CREATE INDEX ix_docs ON documents(gid);
        CREATE INDEX ix_doc_item ON documents(item);
        CREATE INDEX ix_links ON links(kind,vsf_id);
        CREATE INDEX ix_item ON links(item);
        """)
        meta.update(status=dict(counts),linked_ids={k:len(v) for k,v in matched_ids.items()},
                    candidates_within_500m=db.execute("SELECT count(distinct item) FROM vicinity").fetchone()[0],
                    direct_groups=len(docids),total=sum(counts.values()),
                    categories=dict(db.execute("SELECT category,count(*) FROM items GROUP BY category")),
                    differences=db.execute("SELECT count(*) FROM items WHERE changed=1").fetchone()[0])
        if not meta["total"] or not matched_ids["spot"] or not matched_ids["service"]:
            raise ValueError("Couverture Bretagne insuffisante")
        db.execute("INSERT INTO meta VALUES(?)",(dumps(meta),))
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise ValueError("Index incomplet")
        with (run/"comparaison.csv").open("x",encoding="utf-8-sig",newline="") as out:
            w=csv.writer(out,delimiter=";")
            w.writerow(["osm","objet","type","origine","statut","nom","latitude","longitude","ids_vsf","dossiers_par_id","ecart_tags"])
            for row in db.execute("""SELECT key,kind,category,mode,status,name,lat,lon,
                  (SELECT group_concat(vsf_id) FROM links WHERE item=i.id),
                  (SELECT group_concat(gid) FROM documents WHERE item=i.id AND relation='id'),changed
                  FROM items i"""):
                w.writerow(["'"+s if isinstance(s,str) and s.lstrip().startswith(("=","+","-","@")) else s for s in row])
    (run/"bilan.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf8")
    pointer=DATA/(run.name+".tmp")
    pointer.write_text(run.name,encoding="ascii")
    os.replace(pointer,DATA/"actif.txt")
    print(run,meta,flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("pbf",type=Path)
    parser.add_argument("--previous", type=Path, help="Export VSF qui précède le relevé actif")
    args=parser.parse_args(argv)
    if args.previous:
        update_retirements(args.previous)
    path=args.pbf.resolve()
    if path.parent!=DATA.resolve():
        raise ValueError("Placer le PBF dans data/osm/bretagne")
    seq=header(path)["sequence"]
    refs=references()
    rawfile=DATA/f"objets-{seq}-{VERSION}.sqlite"
    if not rawfile.exists():
        temp=rawfile.with_suffix(".partial")
        if temp.exists():
            temp=DATA/(rawfile.name+"."+str(os.getpid())+".partial")
        extract(path,temp,refs)
        temp.rename(rawfile)
    else:
        from .extract import digest
        with closing(vsf.connect(rawfile)) as db:
            if digest(path)!=json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])["sha256"]:
                raise ValueError("Séquence déjà présente avec un autre fichier")
    build(rawfile,refs)


if __name__=="__main__":
    main()
