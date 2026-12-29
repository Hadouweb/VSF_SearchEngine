"""Spatial reads over the existing local snapshots. No Docker or network access."""
from contextlib import closing
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from matching import vsf_reader as vsf
from matching.revue import read_review
from osm_bretagne import routes as osm

router = APIRouter()
BACKGROUND = osm.DATA / "fond.sqlite"


@router.get("/vsf/carte")
def page():
    return FileResponse(Path(__file__).resolve().parents[1] / "frontend/carte.html")


def viewport(west: float, south: float, east: float, north: float, z: int = Query(ge=6, le=19)):
    span = 360 * 36 / (2**z)
    if not (-180 <= west < east <= 180 and -86 <= south < north <= 86
            and east-west <= span and north-south <= span):
        raise HTTPException(400, "Emprise de carte invalide")
    return west, south, east, north, z


def packed(text):
    return Response(gzip.compress(text.encode(), compresslevel=2), media_type="application/json",
                    headers={"Content-Encoding": "gzip", "Cache-Control": "no-store"})


@router.get("/api/vsf/carte/fond")
def background(view=Depends(viewport)):
    west, south, east, north, z = view
    if not BACKGROUND.is_file():
        raise HTTPException(503, "Fond local absent")
    with closing(vsf.connect(BACKGROUND)) as db:
        info = db.execute("SELECT payload FROM info").fetchone()[0]
        rows = db.execute("""SELECT payload FROM bounds JOIN shapes USING(id)
            WHERE west<=? AND east>=? AND south<=? AND north>=? AND first_z<=? AND last_z>=?""",
            (east, west, north, south, z, z))
        return packed('{"info":' + info + ',"shapes":[' + ",".join(row[0] for row in rows) + "]}")


def layer(db, table, fields, view, where="", params=()):
    west, south, east, north, z = view
    condition = "lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?" + where
    values = (south, north, west, east, *params)
    # Keep names and identifiers for sparse views. For dense views, a cell
    # stores only its centroid and exact count, never a representative place.
    if z < 15:
        count = db.execute(f"SELECT count(*) FROM {table} WHERE {condition}", values).fetchone()[0]
        if count > 1100:
            dx = 360 * 26 / (256 * 2**z)
            dy = dx * math.cos(math.radians((north+south)/2))
            rows = db.execute(f"""SELECT avg(lat),avg(lon),count(*) FROM {table} WHERE {condition}
                GROUP BY CAST((lat+90)/? AS INTEGER),CAST((lon+180)/? AS INTEGER)""",
                (*values, dy, dx))
            return [dict(lat=round(a, 6), lon=round(b, 6), count=n) for a,b,n in rows]
    if table=="items":
        fields+=""", (SELECT group_concat(kind||':'||vsf_id) FROM links
                       WHERE item=items.id) AS refs"""
    return [dict(row) for row in db.execute(f"SELECT lat,lon,{fields} FROM {table} WHERE {condition}", values)]


def document_point(g):
    i = g["info"]
    try:
        lat, lon = float(i["latitude"]), float(i["longitude"])
    except (ValueError, TypeError, KeyError):
        return None
    if not (-85 <= lat <= 85 and -180 <= lon <= 180):
        return None
    return dict(lat=lat, lon=lon, id=i["groupe"], name=i["nom"], city=i["commune"],
                spot=i["spot"], tags=g["tags"], docs=len(g["docs"]), facts=len(g["facts"]))


@router.get("/api/vsf/carte/points")
def points(view=Depends(viewport), status: str = "", tag: str = ""):
    west, south, east, north, _ = view
    data = {"errors": [], "layers": {}}
    layers = data["layers"]
    try:
        with closing(vsf.connect()) as db:
            for kind, table in vsf.TABLES.items():
                layers[kind] = layer(db, table, f"id,name,{kind}_type AS category", view)
    except (sqlite3.Error, RuntimeError, OSError):
        data["errors"].append("Export VSF indisponible")
    try:
        with osm.connect() as db:
            data["osm_date"] = osm.meta(db)["date"]
            where = " AND changed=1" if status=="changed" else " AND status=?" if status else ""
            layers["osm"] = layer(db,"items","key,category,name,kind,status,mode,changed",view,
                                  where,(status,) if "?" in where else ())
    except (sqlite3.Error, RuntimeError, OSError, HTTPException):
        data["errors"].append("Index OSM indisponible")
    try:
        review = read_review()
        data["review_date"] = review["meta"]["date"]
        layers["doc"] = [p for g in review["groups"] if not tag or g["tags"].get(tag)
                         if (p:=document_point(g)) and south<=p["lat"]<=north and west<=p["lon"]<=east]
    except (OSError, ValueError):
        data["errors"].append("Revue indisponible")
    return packed(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.lower()) if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def localities(path, mtime):
    # The basemap builder stores named place nodes before any geometry.
    cities = []
    with closing(vsf.connect(path)) as db:
        for row in db.execute("SELECT payload FROM shapes ORDER BY id"):
            kind, rank, name, coords = json.loads(row[0])
            if kind!="city":
                break
            cities.append((rank,fold(name),name,coords[0]))
    return sorted(cities)


@router.get("/api/vsf/carte/recherche")
def search(q: str = Query(min_length=1, max_length=100)):
    q = q.strip().lower()
    if not q:
        return []
    ref = re.fullmatch(r"(spot|service|g)?\s*#?(\d{1,10})",q)
    results = []
    key = fold(q)
    if not ref and BACKGROUND.is_file():
        names = localities(BACKGROUND, BACKGROUND.stat().st_mtime_ns)
        matches = [r for r in names if key in r[1]]
        matches.sort(key=lambda r:r[1]!=key)
        for rank,_,name,(lat,lon) in matches[:5]:
            results.append(dict(layer="city",name=name,lat=lat,lon=lon,zoom=max(13,rank)))
    try:
        for g in read_review()["groups"]:
            p = document_point(g)
            if p and ((ref and ref[1] in (None,"g") and int(ref[2])==p["id"]) or
                      (not ref and key in fold(p["name"]+" "+p["city"]))):
                results.append(dict(p, layer="doc"))
                if sum(r["layer"]=="doc" for r in results)>=5:
                    break
    except (OSError, ValueError):
        pass
    try:
        with closing(vsf.connect()) as db:
            for kind, table in vsf.TABLES.items():
                if ref and ref[1] not in (kind,None):
                    continue
                field, value = ("id=?", int(ref[2])) if ref else ("instr(lower(name),?)>0",q)
                # A global substring search via the (lat,lon) index would cause a
                # random read for each name in the 1.4M-row snapshot.
                source = table if ref else table+" NOT INDEXED"
                rows = db.execute(f"""SELECT id,lat,lon,name,{kind}_type AS category FROM {source}
                    WHERE {field} AND lat BETWEEN -85 AND 85 AND lon BETWEEN -180 AND 180 LIMIT 5""",(value,))
                results.extend(dict(r, layer=kind) for r in rows)
    except (sqlite3.Error, RuntimeError, OSError):
        pass
    if not ref:
        try:
            with osm.connect() as db:
                rows = db.execute("""SELECT key,kind,category,name,lat,lon,status,mode,changed FROM items
                    WHERE (key=? OR instr(lower(name),?)>0) AND lat IS NOT NULL AND lon IS NOT NULL LIMIT 5""",
                    (q.replace("/",":"),q))
                results.extend(dict(row,layer="osm") for row in rows)
        except (sqlite3.Error, HTTPException, OSError):
            pass
    return results
