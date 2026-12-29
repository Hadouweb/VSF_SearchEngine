"""Manual bridge. No Docker access in the HTTP application."""
import csv
import hashlib
import json
import math
import os
import shutil
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "benchmarks/runs/vsf_spots_20261221T113352Z/metier_205/20261221T114129_669332Z"
PROOFS = RUN / "acces_086/preuves.json"
OUTPUT = ROOT / "data/revue/docker.json"
COMMAND = ["docker", "--context", "desktop-linux", "exec", "-i", "vsf-carte-local-db-1",
           "psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "vsf_api_test"]


def number(value, limit):
    v = float(value)
    if not math.isfinite(v) or abs(v) > limit:
        raise ValueError("Coordonnée invalide")
    return str(v)


def query(cards):
    # Only numbers enter SQL. Never pass document content, form input or environment URLs.
    values = []
    for c in cards:
        info = c["info"]
        for d in c["docs"]:
            values.append(f"({int(info['groupe'])},{int(info['spot'] or 0)},"
                          f"{number(d['lon'],180)},{number(d['lat'],90)})")
    return """
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '75s';
SELECT json_build_object('date',transaction_timestamp(),'database',current_database(),
 'read_only',current_setting('transaction_read_only'),'detail_version',1,
 'version',(SELECT max(filename) FROM public.schema_migrations));
WITH coords(gid,sid,lon,lat) AS (VALUES """ + ",".join(values) + """),
d AS MATERIALIZED (SELECT gid,sid,ST_SetSRID(ST_Point(lon::float8,lat::float8),4326)::geography AS p FROM coords),
matches AS (
 SELECT gid,'spot' AS kind,s.id,ST_Distance(s.geom,d.p) AS m
 FROM d JOIN public.spots s ON ST_DWithin(s.geom,d.p,2000)
 UNION ALL SELECT gid,'spot',s.id,ST_Distance(s.geom,d.p)
 FROM d JOIN public.spots s ON s.id=d.sid
 UNION ALL SELECT gid,'service',s.id,ST_Distance(s.geom,d.p)
 FROM d JOIN public.services s ON ST_DWithin(s.geom,d.p,500)
 WHERE s.service_type <> 'mobile_antenna'
 UNION ALL SELECT gid,'service',s.id,ST_Distance(s.geom,d.p)
 FROM d JOIN public.services s ON s.owner_spot_id=d.sid WHERE d.sid>0
), points AS (
 SELECT gid,kind,id,round(min(m))::int AS metres FROM matches GROUP BY gid,kind,id
), targets AS (
 SELECT p.*,s.name,s.description,s.website,s.charge,s.pricing_type,s.opening_hours,
 s.seasonal,s.maxstay,s.geom,s.raw,s.spot_type::text AS category,NULL::bigint AS owner,
 NULL::text AS access,s.height_limit_m,s.updated_at,
 s.created_at,s.content_locale,s.score_confiance,s.admin_score,s.source,s.source_id,s.is_paid,
 NULL::text sub_type,NULL::boolean is_restricted,NULL::text[] proximity_keys,
 s.created_by_user_id IS NOT NULL has_creator,s.updated_by_user_id IS NOT NULL has_editor
 FROM points p JOIN public.spots s USING(id)
 WHERE p.kind='spot' AND s.source IS DISTINCT FROM 'vsf_test_plehedel_10_v1'
 UNION ALL
 SELECT p.*,s.name,s.description,s.website,s.charge,s.pricing_type,s.opening_hours,
 s.seasonal,NULL::text,s.geom,s.raw,s.service_type::text,s.owner_spot_id,
 s.access_type::text,NULL,s.updated_at,
 s.created_at,s.content_locale,s.score_confiance,NULL,s.source,s.source_id,s.is_paid,
 s.sub_type,s.is_restricted,s.proximity_keys,s.created_by_user_id IS NOT NULL,s.updated_by_user_id IS NOT NULL
 FROM points p JOIN public.services s USING(id)
 WHERE p.kind='service' AND s.source IS DISTINCT FROM 'vsf_test_plehedel_10_v1'
)
SELECT json_strip_nulls(json_build_object(
 'group',gid,'kind',kind,'id',id,'name',name,'description',description,'website',website,
 'charge',charge,'pricing',pricing_type,'hours',opening_hours,'seasonal',seasonal,
 'maxstay',maxstay,'height',height_limit_m,'type',category,'owner',owner,'access',access,
 'lat',ST_Y(geom::geometry),'lon',ST_X(geom::geometry),'distance',metres,'updated',updated_at,
 'created',created_at,'locale',content_locale,'score',score_confiance,'adminScore',admin_score,
 'origin',source,'originId',CASE WHEN source='user' THEN 'masked' ELSE source_id END,
 'creator',has_creator,'editor',has_editor,'paidFlag',is_paid,
 'subtype',sub_type,'restrictedFlag',is_restricted,'proximity',proximity_keys,
 'extra',(SELECT jsonb_object_agg(k,v) FROM jsonb_each(
     (CASE WHEN jsonb_typeof(raw->'tags')='object' THEN raw->'tags' ELSE '{}'::jsonb END)
     || (CASE WHEN jsonb_typeof(raw)='object' THEN raw ELSE '{}'::jsonb END)
 ) kv(k,v) WHERE k IN ('addr:city','addr:street','addr:postcode','addr:housenumber','city',
   'capacity','drinking_water','power_supply','fee','charge:conditional','maxheight',
   'maxwidth','maxlength','maxweight','surface','shade','barrier','wheelchair','toilets',
   'waste_basket','sanitary_dump_station','shower','motorhome:overnight','capacity:caravans',
   'hot_water','table_count','covered','waste','power_supply:fee','access','reservation',
   'sanitary_dump_station:grey_water','sanitary_dump_station:chemical_toilet','power_supply:output')
    AND jsonb_typeof(v) IN ('boolean','string','number')),
 'capacity',coalesce(raw->>'capacity',raw->'tags'->>'capacity'),
 'water',coalesce(raw->>'drinking_water',raw->'tags'->>'drinking_water'),
 'electricity',coalesce(raw->>'power_supply',raw->'tags'->>'power_supply')))
FROM targets ORDER BY gid,kind,metres,id;
ROLLBACK;
"""


def capture():
    content = PROOFS.read_bytes()
    cards = json.loads(content)
    proc = subprocess.run(COMMAND, input=query(cards).encode("ascii"), stdout=subprocess.PIPE,
                          timeout=100, check=True)
    metadata, *points = map(json.loads, proc.stdout.decode("utf8").splitlines())
    if (metadata.get("database") != "vsf_api_test" or metadata.get("read_only") != "on"
            or not points or len(cards) != 205):
        raise ValueError("Lecture locale incomplète ou base inattendue")
    with (RUN / "retraits_fusions.csv").open(encoding="utf-8-sig", newline="") as f:
        events = list(csv.DictReader(f, delimiter=";"))
    payload = dict(meta=metadata, points=points, events=events, cards=cards,
                   source_sha256=hashlib.sha256(content).hexdigest())
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=OUTPUT.parent,
                                     suffix=".tmp", delete=False) as f:
        json.dump(payload, f, ensure_ascii=False)
    if OUTPUT.exists():
        previous = json.loads(OUTPUT.read_text(encoding="utf8"))
        if not previous["meta"].get("detail_version"):
            archive = OUTPUT.with_name("docker-avant-fiche-"+hashlib.sha256(OUTPUT.read_bytes()).hexdigest()[:12]+".json")
            if not archive.exists():
                shutil.copy2(OUTPUT, archive)
    os.replace(f.name, OUTPUT)
    print(metadata, len(points), "références, 205 groupes ·", OUTPUT)


if __name__ == "__main__":
    capture()
