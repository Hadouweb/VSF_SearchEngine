"""GET only. No import, download or external connection from these routes."""
from contextlib import closing
import json
from pathlib import Path
import re
import unicodedata

from fastapi import APIRouter, HTTPException, Query

from matching import vsf_reader as vsf

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data/osm/bretagne"
router=APIRouter()


def connect():
    try:
        name=(DATA/"actif.txt").read_text(encoding="ascii").strip()
        if re.fullmatch(r"\d+-\d{8}T\d{6}_\d{6}Z",name):
            path=DATA/"runs"/name/"index.sqlite"
            if path.is_file():
                return closing(vsf.connect(path))
    except FileNotFoundError:
        pass
    raise HTTPException(503,"Index Bretagne indisponible. Relancer la construction locale.")


def meta(db):
    return json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])


def detail(db, row):
    data=dict(row)
    for k in ("tags","reasons","nearby"):
        data[k]=json.loads(data[k])
    data.pop("search")
    data["vsf"]=[dict(json.loads(info),changes=json.loads(diff)) for info,diff in db.execute(
        "SELECT info,changes FROM links WHERE item=?",(row["id"],))]
    # Les anciens index conservent le tag partagé avec le parking.
    if data["kind"] == "service":
        data["tags"].pop("maxstay", None)
        for ref in data["vsf"]:
            ref.pop("maxstay", None)
            ref["changes"].pop("maxstay", None)
    data["docs"]=[dict(r) for r in db.execute("SELECT gid,relation,distance FROM documents WHERE item=? ORDER BY relation DESC,distance",(row["id"],))]
    if "candidates_within_500m" in meta(db):
        data["vicinity"]=[dict(r) for r in db.execute("SELECT spot,name,distance FROM vicinity WHERE item=? ORDER BY distance",(row["id"],))]
    return data


@router.get("/api/osm/bretagne")
def browse(q:str="",status:str="",kind:str="",category:str="",offset:int=Query(0,ge=0)):
    filters,params=[],[]
    for field,v in [("kind",kind),("category",category),("status",status)]:
        if v:
            if field=="status" and v in ("changed","documented","linked_id"):
                filters.append(("linked" if v=="linked_id" else v)+"=1")
            else:
                filters.append(field+"=?")
                params.append(v)
    q="".join(c for c in unicodedata.normalize("NFD",q.lower().strip()) if not unicodedata.combining(c))
    match=re.fullmatch(r"(spot|service|g)\s*#?(\d{1,12})",q)
    if match and match[1]=="g":
        filters.append("id IN (SELECT item FROM documents WHERE gid=?)")
        params.append(int(match[2]))
    elif match:
        filters.append("id IN (SELECT item FROM links WHERE kind=? AND vsf_id=?)")
        params.extend([match[1],int(match[2])])
    elif q.isascii() and q.isdigit() and len(q)<=12:
        filters.append("(key IN ('way:'||?,'node:'||?,'relation:'||?) OR id IN (SELECT item FROM links WHERE vsf_id=?))")
        params.extend([q,q,q,int(q)])
    elif q:
        filters.append("instr(search,?)>0")
        params.append(q.replace("/",":"))
    where=" WHERE "+" AND ".join(filters) if filters else ""
    with connect() as db:
        total=db.execute("SELECT count(*) FROM items"+where,params).fetchone()[0]
        rows=db.execute("""SELECT id,key,name,kind,category,mode,status,linked,changed FROM items"""+where+
                        """ ORDER BY documented DESC,changed DESC,kind DESC,linked DESC,id LIMIT 40 OFFSET ?""",params+[offset])
        return {"meta":meta(db),"total":total,"items":[dict(r) for r in rows]}


@router.get("/api/osm/bretagne/objet/{key}/{kind}/{category}")
def by_key(key:str,kind:str,category:str):
    with connect() as db:
        row=db.execute("SELECT * FROM items WHERE key=? AND kind=? AND category=?",(key,kind,category)).fetchone()
        if not row:
            raise HTTPException(404,"Objet absent de l’index courant")
        return detail(db,row)


@router.get("/api/osm/bretagne/dossier/{gid}")
def dossier(gid:int,kind:str="spot",target:int=0):
    with connect() as db:
        rows=db.execute("""SELECT i.* FROM items i JOIN links l ON i.id=l.item
               WHERE l.kind=? AND l.vsf_id=? ORDER BY i.key LIMIT 6""",(kind,target)).fetchall()
        nearby=db.execute("""SELECT i.key,i.kind,i.category,i.name,d.distance FROM items i
               JOIN documents d ON i.id=d.item WHERE d.gid=? AND d.relation='distance'
               AND i.kind=? AND i.mode='objet' ORDER BY d.distance LIMIT 4""",(gid,kind)).fetchall()
        return {"date":meta(db)["date"],"items":[detail(db,r) for r in rows],
                "nearby":[dict(r) for r in nearby]}
