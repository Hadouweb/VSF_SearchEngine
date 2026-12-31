"""Recherche de créations DATAtourisme. La revue ne se connecte jamais à Docker."""
import argparse
from datetime import datetime, timezone
import gzip
import json
import subprocess

from crawler.datatourisme import DIRECTORY
from matching.discoveries import discover
from matching.revue import read_review
from matching.territoire import POLYGONS
from scripts.read_local_vsf import COMMAND, FIELD_SOURCES, local_sources_available

FOLDER = DIRECTORY / "discovery"


def zone_query(*, with_sources=True):
    path = max(DIRECTORY.glob("*.json.gz"))
    with gzip.open(path,"rt",encoding="utf-8") as source:
        bounds = json.load(source)["bounds"]
    north,west,south,east = map(float,bounds.split(","))
    # Hors des communes pilotes, le flux sert seulement à la recherche de doublons.
    boxes = " OR ".join(
        f"(ST_X(geom::geometry) BETWEEN {w} AND {e} AND ST_Y(geom::geometry) BETWEEN {s} AND {n})"
        for _,(w,s,e,n),_ in POLYGONS)
    # Marge supérieure au rayon du contrôle de voisinage. Inclure les services
    # rattachés par identifiant, même lorsque le point est en dehors de la zone.
    sql = f"""
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '75s';
SELECT json_build_object('date',transaction_timestamp(),'database',current_database(),
 'read_only',current_setting('transaction_read_only'));
WITH zone AS (SELECT ST_MakeEnvelope({west-.09},{south-.06},{east+.09},{north+.06},4326)::geography AS box),
local_spots AS MATERIALIZED (
 SELECT s.id,s.name,s.spot_type::text AS type,s.geom,s.website,s.source,s.source_id,
        s.score_confiance,s.created_by_user_id IS NOT NULL AS creator,
        s.updated_by_user_id IS NOT NULL AS editor
 FROM public.spots s,zone WHERE s.geom && zone.box
), pts AS (
 SELECT 'spot' AS kind,id,type,name,geom,website,NULL::bigint AS owner,source,source_id,
        score_confiance,creator,editor FROM local_spots
 UNION ALL
 SELECT 'service',s.id,s.service_type::text,s.name,s.geom,NULL,s.owner_spot_id,s.source,s.source_id,
        s.score_confiance,s.created_by_user_id IS NOT NULL,s.updated_by_user_id IS NOT NULL
 FROM public.services s,zone
 WHERE s.service_type IN ('water','dump','electricity','shower','picnic_table','toilets')
 AND (s.geom && zone.box OR s.owner_spot_id IN (SELECT id FROM local_spots))
)
SELECT json_build_object('kind',kind,'id',id,'type',type,'name',name,
 'lat',ST_Y(geom::geometry),'lon',ST_X(geom::geometry),'owner',owner,
 'score',score_confiance,'origin',source,'creator',creator,'editor',editor,
 'fieldSources',CASE WHEN {boxes} THEN {FIELD_SOURCES if with_sources else "NULL"} END,
 'website',CASE WHEN source='osm' THEN website END,
 'osm',CASE WHEN source='osm' THEN source_id END) FROM pts AS target;
ROLLBACK;
"""
    return bounds, sql


def capture():
    bounds, sql = zone_query(with_sources=local_sources_available())
    result = subprocess.run(COMMAND,input=sql.encode("ascii"),stdout=subprocess.PIPE,timeout=100,check=True)
    metadata,*points = map(json.loads,result.stdout.decode("utf-8").splitlines())
    if (metadata["read_only"]!="on" or metadata["database"]!="vsf_api_test"
            or {p["kind"] for p in points}!={"spot","service"}):
        raise RuntimeError("Copie locale indisponible ou incomplète")
    FOLDER.mkdir(exist_ok=True)
    target = FOLDER/datetime.now(timezone.utc).strftime("vsf-%Y%m%dT%H%M%SZ.json.gz")
    with gzip.open(target,"wt",encoding="utf-8") as stream:
        json.dump(dict(meta=metadata,bounds=bounds,points=points),stream,ensure_ascii=False)
    print(metadata,len(points))


def build():
    with gzip.open(max(FOLDER.glob("vsf-*.json.gz")),"rt",encoding="utf-8") as source:
        capture_data = json.load(source)
    with gzip.open(max(DIRECTORY.glob("*.json.gz")),"rt",encoding="utf-8") as source:
        if capture_data["bounds"]!=json.load(source)["bounds"]:
            raise RuntimeError("Zone modifiée, relancer avec --capture")
    data = discover(capture_data,read_review()["groups"])
    target = FOLDER/"candidates.json"
    tmp = target.with_suffix(".partial")
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    tmp.replace(target)
    print(data["meta"],len(data["records"]))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true",help="Lire la copie Docker en transaction READ ONLY")
    if parser.parse_args().capture:
        capture()
    build()
