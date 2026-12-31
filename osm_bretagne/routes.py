"""GET only. No import, download or external connection from these routes."""
import json

from fastapi import APIRouter, HTTPException
from psycopg import OperationalError
from psycopg.errors import UndefinedTable

from storage.discovery import connection

router = APIRouter()


def connect():
    try:
        db = connection("osm", readonly=True, mappings=True)
        try:
            if not db.execute("SELECT 1 FROM meta").fetchone():
                raise HTTPException(503, "Index Bretagne vide")
            return db
        except BaseException:
            db.close()
            raise
    except (OperationalError, UndefinedTable) as error:
        raise HTTPException(503, "Index Bretagne indisponible") from error


def meta(db):
    return json.loads(db.execute("SELECT payload FROM meta").fetchone()["payload"])


def detail(db, row):
    data=dict(row)
    for k in ("tags","reasons","nearby"):
        data[k]=json.loads(data[k])
    data.pop("search")
    data["vsf"]=[dict(json.loads(link["info"]),changes=json.loads(link["changes"])) for link in db.execute(
        "SELECT info,changes FROM links WHERE item=%s ORDER BY vsf_id",(row["id"],))]
    # Les anciens index conservent le tag partagé avec le parking.
    if data["kind"] == "service":
        data["tags"].pop("maxstay", None)
        for ref in data["vsf"]:
            ref.pop("maxstay", None)
            ref["changes"].pop("maxstay", None)
    data["docs"]=[dict(r) for r in db.execute("SELECT gid,relation,distance FROM documents WHERE item=%s ORDER BY relation DESC,distance NULLS FIRST,gid",(row["id"],))]
    if "candidates_within_500m" in meta(db):
        data["vicinity"]=[dict(r) for r in db.execute("SELECT spot,name,distance FROM vicinity WHERE item=%s ORDER BY distance",(row["id"],))]
    return data


@router.get("/api/osm/bretagne/dossier/{gid}")
def dossier(gid:int,kind:str="spot",target:int=0):
    with connect() as db:
        rows=db.execute("""SELECT i.* FROM items i JOIN links l ON i.id=l.item
               WHERE l.kind=%s AND l.vsf_id=%s ORDER BY i.key LIMIT 6""",(kind,target)).fetchall()
        nearby=db.execute("""SELECT i.key,i.kind,i.category,i.name,d.distance FROM items i
               JOIN documents d ON i.id=d.item WHERE d.gid=%s AND d.relation='distance'
               AND i.kind=%s AND i.mode='objet' ORDER BY d.distance LIMIT 4""",(gid,kind)).fetchall()
        return {"date":meta(db)["date"],"items":[detail(db,r) for r in rows],
                "nearby":[dict(r) for r in nearby]}
