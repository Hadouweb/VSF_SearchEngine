"""Read the Geofabrik regional file. Keep historical targets even after a tag change."""
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
from storage.discovery import connection
from storage.regional import SOURCE
from .rules import VERSION

import osmium as osm

from matching import vsf_reader as vsf
from .rules import TARGETS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/osm/bretagne"
SERVER = "https://download.geofabrik.de/europe/france/bretagne/updates"
TYPES = {"n":"node", "w":"way", "r":"relation"}


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",",":"))


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,algorithm).hexdigest()


def header(path):
    h = osm.FileProcessor(str(path)).header
    utc = h.get("osmosis_replication_timestamp")
    seq = int(h.get("osmosis_replication_sequence_number"))
    if h.get("osmosis_replication_base_url").rstrip("/") != SERVER or not utc:
        raise ValueError("En-tête de réplication Bretagne inattendu")
    return {"date":utc,"sequence":seq,"server":SERVER,"file":path.name}


def osm_keys(row):
    raw = json.loads(row["raw"])
    key = f"{raw.get('osm_type')}:{raw.get('osm_id')}"
    if not re.fullmatch(r"(node|way|relation):[1-9]\d*",key):
        key = ":".join(row["source_id"].split(":")[:2])
    keys = [key] + (raw.get("member_osm_ids") or [])
    return {k for k in keys if isinstance(k,str) and re.fullmatch(r"(node|way|relation):[1-9]\d*",k)}


def references():
    refs = defaultdict(list)
    with closing(vsf.connect()) as db:
        for kind, table in vsf.TABLES.items():
            cols = "owner_spot_id,access_type" if kind=="service" else "NULL AS owner_spot_id,NULL AS access_type"
            for row in db.execute(f"""SELECT id,name,source_id,raw,lat,lon,charge,pricing_type,
                    opening_hours,{"maxstay," if kind=="spot" else ""}{kind}_type AS category,{cols} FROM {table}
                    WHERE source IN ('osm','osm_picnic_table')
                    AND lat BETWEEN 46.9 AND 49.6 AND lon BETWEEN -6.1 AND -0.8"""):
                ref = dict(row,kind=kind)
                ref["raw"] = json.loads(ref["raw"])
                for key in osm_keys(row):
                    refs[key].append(ref)
    return refs


def coords(obj):
    if obj.is_node():
        if obj.location.valid():
            return obj.location.lat, obj.location.lon
    elif obj.is_way():
        pts = [(n.lat,n.lon) for n in obj.nodes if n.location.valid()]
        if pts and len(pts)==len(obj.nodes):
            lat,lon = zip(*pts)
            return (min(lat)+max(lat))/2, (min(lon)+max(lon))/2
    return None


def extract(path, refs):
    meta = header(path)
    checksum = Path(str(path)+".md5")
    if checksum.exists() and digest(path,"md5")!=checksum.read_text().split()[0].lower():
        raise ValueError("Fichier PBF incomplet")
    meta.update(sha256=digest(path),vsf_date=vsf.snapshot(), rules=VERSION)
    selected, members = set(refs), {}
    print("Sélection des objets OSM",meta["date"],flush=True)
    for obj in osm.FileProcessor(str(path)).with_filter(osm.filter.TagFilter(*TARGETS)):
        selected.add(f"{TYPES[obj.type_str()]}:{obj.id}")
    rel_ids = [int(k[9:]) for k in selected if k.startswith("relation:")]
    for obj in osm.FileProcessor(str(path),osm.osm.RELATION).with_filter(osm.filter.IdFilter(rel_ids)):
        members["relation:"+str(obj.id)] = [
            f"{TYPES[m.type]}:{m.ref}" for m in obj.members
            if m.type in ("n","w") and m.role!="inner"]
    required = {key for keys in members.values() for key in keys}
    ids = {int(k.split(":")[1]) for k in selected | required}
    print(len(selected),"clés recherchées · calcul des positions",flush=True)
    positions = {}
    objects = {}
    reader = osm.FileProcessor(str(path)).with_locations("sparse_mem_array").with_filter(osm.filter.IdFilter(ids))
    for obj in reader:
        key = f"{TYPES[obj.type_str()]}:{obj.id}"
        if key not in selected and key not in required:
            continue
        pos = coords(obj)
        if pos:
            positions[key] = pos
        if key in selected:
            objects[key] = (obj.version,obj.timestamp.isoformat(),dumps(dict(obj.tags)))
    for key,children in members.items():
        pts = [positions[c] for c in children if c in positions]
        if pts and len(pts)==len(children):
            lat,lon = zip(*pts)
            positions[key] = (min(lat)+max(lat))/2,(min(lon)+max(lon))/2
    meta["count"] = len(objects)
    if not objects or not positions:
        raise ValueError("Extrait vide")
    with connection("osm_source") as db:
        db.execute("SELECT pg_advisory_xact_lock(927122)")
        if not db.execute("SELECT to_regclass('osm_source.objects')").fetchone()[0]:
            db.execute(SOURCE)
        db.execute("TRUNCATE objects, meta")
        db.execute("INSERT INTO meta VALUES(%s)", (dumps(meta),))
        with db.cursor().copy("COPY objects FROM STDIN") as copy:
            for key, obj in objects.items():
                copy.write_row((key, *obj, *positions.get(key, (None, None))))
    print(len(objects),"objets enregistrés",flush=True)
