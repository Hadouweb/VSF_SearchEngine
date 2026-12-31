"""Export carte VSF via SSH. Uniquement des SELECT et COPY TO STDOUT en production."""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from storage.discovery import connection
from storage.regional import DDL, INDEXES

ROOT = Path(__file__).resolve().parents[1]
SSH_CONFIG = ROOT / 'config/export_vsf.local.json'
KEYS = """osm_id osm_type parent_osm_id parent_osm_type member_osm_ids anfr_station_id
support_id support_type_id support_nature_id height_m operator_slugs group_radius_m table_count
row_count department_code insee_code postcode city country addr:city addr:postcode addr:country
nearest_place_name nearest_place_type amenity leisure tourism parking access wheelchair covered
material surface smoothness waste drinking_water toilets:disposal unisex changing_table bottle
lit capacity fountain power_supply level backrest toilets indoor male female tents caravans
sanitary_dump_station shower water_point internet_access seasonal dog caravan_site caravan_site:type
seats hot_water motorhome static_caravans cabins supervised sanitary_dump_station:chemical_toilet
sanitary_dump_station:grey_water picnic_table picnic_area shelter_type reservation bin portable
sport backcountry maxheight maxlength maxwidth maxweight capacity:caravans capacity:pitches
capacity:persons fee fee:conditional opening_hours charge maxstay shower:fee access:conditional
motor_vehicle motorhome:overnight shelter swimming_pool playground shade fire_platform highway
ele building man_made barrier recycling water_supply water_source operational_status club_facilities
club_services is_24_7 drinking_water:legal power_supply:fee water_point:fee stars payment:cash
laundry washing_machine cold_water toilets:handwashing fire_hydrant:type openfire""".split()
# Filtrer les deux niveaux en amont. Aucune colonne de compte ni objet raw intégral.
RAW = """(SELECT coalesce(jsonb_object_agg(k,v),'{}'::jsonb)
 FROM jsonb_each((CASE WHEN jsonb_typeof(t.raw->'tags')='object' THEN t.raw->'tags'
 ELSE '{}'::jsonb END) || (CASE WHEN jsonb_typeof(t.raw)='object' THEN t.raw ELSE '{}'::jsonb END)) e(k,v)
 WHERE k IN (""" + ','.join("'"+k+"'" for k in KEYS) + """)
 AND (jsonb_typeof(v) IN ('boolean','number','string') OR
 (jsonb_typeof(v)='array' AND k IN ('member_osm_ids','operator_slugs','club_facilities','club_services'))))"""
COMMON = """id,source,CASE WHEN source='user' THEN 'point:'||id::text ELSE source_id END,
 ST_Y(geom::geometry),ST_X(geom::geometry),
 CASE WHEN source='user' THEN 'Point VSF '||id::text ELSE name END,
 CASE WHEN source<>'user' THEN description END,content_locale,score_confiance,
 (pricing_type='paid')::int,opening_hours,charge,maxstay,seasonal,
 CASE WHEN source<>'user' THEN website END,created_at,updated_at,pricing_type,"""
QUERIES = {
    'spots': (COMMON+'spot_type,admin_score,height_limit_m,'+RAW, 'public.spots t'),
    'services': (COMMON+"""service_type,sub_type,(access_type='customers')::int,
        proximity_keys,access_type,owner_spot_id,"""+RAW, 'public.services t'),
    'spot_services': ('id,spot_id,service_id,service_type,service_key,distance_m','public.spot_services'),
    'photos': ('id,target_type,target_id,display_order,created_at','public.photos'),
    'rating_summary': ('target_type,target_id,count(*),avg(rating)',
        """public.reviews r WHERE (target_type='spot' AND EXISTS
        (SELECT FROM public.spots WHERE id=r.target_id)) OR (target_type='service'
        AND EXISTS (SELECT FROM public.services WHERE id=r.target_id)) GROUP BY target_type,target_id"""),
    'content_translations': ('id,target_type,target_id,field_name,locale,text,source,status,created_at,updated_at',
        "public.content_translations WHERE status='published' AND field_name IN ('name','description')"),
    'retired_points': ('kind,id,keeper','vsf_carte_reprise.plan')
}

SENSITIVE = re.compile(
    r"(?i)(?:https?://|www\.)\S+|[^\s@]+@[^\s@]+|@[\w.-]+|(?:\+?\d[\s()./-]*){8,}\d"
    r"|\b(?:digicode|pin|code(?: d.acc[eè]s)?|password|mdp|mot de passe|wifi)\s*[:= -]*\s*(?=\w*\d)\w{3,}")
IDENTIFIERS = {'osm_id','parent_osm_id','member_osm_ids','anfr_station_id','support_id'}

def clean(text):
    return SENSITIVE.sub('[masqué]',text) if text else text

def domain(value):
    if not value or value.lower().startswith(("mailto:", "tel:")) or ("://" not in value and "@" in value):
        return None
    try:
        u = urlsplit(value if '://' in value else 'https://'+value)
        host = u.hostname or ''
        if u.scheme in ('http','https') and '.' in host and re.fullmatch(r'[\w.-]+',host) and clean(host)==host:
            return u.scheme+'://'+host
    except ValueError:
        pass
    return None

def compact(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':'))

def sanitize(table,row,counts):
    if table == 'content_translations':
        row[5] = clean(row[5])
    if table not in ('spots','services'):
        return row
    for i in (5,6,10,11,12,13,14):
        old = row[i]
        if not old:
            continue
        row[i] = domain(old) if i==14 else clean(old)
        if old!=row[i]:
            counts[table+'.'+('website' if i==14 else 'text')]+=1
    tags = {}
    for key,v in row[-1].items():
        if isinstance(v,list):
            v = [x for x in v if isinstance(x,(int,str))]
            if key=='member_osm_ids':
                v = [x for x in v if re.fullmatch(r'(?:node:|way:|relation:)?\d+',str(x))]
            else:
                v = [clean(x) if isinstance(x,str) else x for x in v]
        elif isinstance(v,str) and not (key in IDENTIFIERS and re.fullmatch(r'[\d_-]+',v)):
            v = clean(v)
        tags[key] = v
    if row[-1]!=tags:
        counts[table+'.raw']+=1
    row[-1] = compact(tags)
    if table=='services':
        row[21]=compact(row[21] or [])
    return row

def sql():
    yield """BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL max_parallel_workers_per_gather=0;
SELECT json_build_array(current_setting('transaction_read_only'),current_setting('transaction_isolation'),
transaction_timestamp(),(SELECT max(filename) FROM public.schema_migrations));"""
    for table,(cols,src) in QUERIES.items():
        yield f"SELECT json_build_array('{table}',count(*)) FROM (SELECT 1 FROM {src}) q;"
        # Les caractères de contrôle sont échappés dans le JSON. Une ligne par enregistrement.
        yield rf"""COPY (SELECT json_build_array({cols}) FROM {src})
 TO STDOUT WITH (FORMAT CSV,DELIMITER E'\x1f',QUOTE E'\x1e');"""
        yield "SELECT 'end';"
    yield "ROLLBACK;\nSELECT 'done';"

def receive(stream,db):
    readonly,isolation,stamp,migration=json.loads(stream.readline())
    if (readonly,isolation,migration)!=('on','repeatable read','086_map_access.sql'):
        raise RuntimeError('Transaction ou schéma inattendu')
    print(stamp,migration,isolation,readonly,flush=True)
    redacted=Counter()
    counts={}
    for table in QUERIES:
        label,expected=json.loads(stream.readline())
        if label!=table:
            raise RuntimeError('Flux inattendu')
        def records():
            for line in stream:
                if line.strip()==b'end':
                    return
                yield sanitize(table,json.loads(line),redacted)
            raise EOFError(table)
        total = 0
        with db.cursor().copy(f"COPY {table} FROM STDIN") as copy:
            for row in records():
                copy.write_row(row)
                total += 1
        if total!=expected:
            raise RuntimeError((table,total,expected))
        counts[table]=total
        print(table,total,flush=True)
    if stream.readline().strip()!=b'done':
        raise RuntimeError('Flux incomplet')
    meta=dict(snapshot_utc=stamp,production_transaction_read_only=readonly,isolation=isolation,
              migration=migration,source='VanSpot Finder PostgreSQL production',
              coordinate_system='WGS84 / EPSG:4326',expected_counts=compact(counts),redactions=compact(redacted))
    db.cursor().executemany('INSERT INTO export_metadata VALUES(%s,%s)',meta.items())
    return meta

def validate(db):
    db.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for table in ('photos','rating_summary','content_translations'):
        if db.execute(f"""SELECT 1 FROM {table} t WHERE NOT
            ((target_type='spot' AND EXISTS(SELECT 1 FROM spots WHERE id=t.target_id))
            OR (target_type='service' AND EXISTS(SELECT 1 FROM services WHERE id=t.target_id))) LIMIT 1""").fetchone():
            raise RuntimeError('Cible absente '+table)
    for kind in ('spot','service'):
        if db.execute(f"""SELECT 1 FROM retired_points r WHERE kind=%s AND
           (EXISTS(SELECT 1 FROM {kind}s WHERE id=r.id) OR
           (keeper IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {kind}s WHERE id=r.keeper))) LIMIT 1""",(kind,)).fetchone():
            raise RuntimeError('Renvoi ambigu')
    if db.execute("""SELECT 1 FROM spot_services l JOIN services s ON s.id=l.service_id
       WHERE l.service_type<>s.service_type OR (s.access_type='customers' AND s.owner_spot_id IS DISTINCT FROM l.spot_id)
       LIMIT 1""").fetchone():
        raise RuntimeError('Proximité incohérente')

TABLES = (*QUERIES, "export_metadata")


def fingerprint(db):
    result = hashlib.sha256()
    for table in TABLES:
        result.update(table.encode())
        with db.cursor().copy(f"COPY (SELECT * FROM {table} ORDER BY 1,2) TO STDOUT") as copy:
            for block in copy:
                result.update(block)
    return result.hexdigest()


def activate(db, expected):
    validate(db)
    if not re.fullmatch("[0-9a-f]{64}", expected) or fingerprint(db) != expected:
        raise ValueError("Empreinte de la référence inattendue")
    if db.execute("SELECT to_regclass('vsf_reference.export_metadata')").fetchone()[0]:
        if db.execute("SELECT to_regclass('vsf_previous.export_metadata')").fetchone()[0]:
            raise RuntimeError("Vérifier et libérer la référence précédente avant activation")
        for table in TABLES:
            db.execute(f"ALTER TABLE vsf_reference.{table} SET SCHEMA vsf_previous")
    for table in TABLES:
        db.execute(f"ALTER TABLE vsf_candidate.{table} SET SCHEMA vsf_reference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activate", metavar="SHA256", help="Activer le candidat vérifié sans contacter VSF")
    args = parser.parse_args()
    with connection("vsf_candidate") as db:
        db.execute("SET LOCAL statement_timeout='30min'")
        db.execute("SELECT pg_advisory_xact_lock(927124)")
        if args.activate:
            activate(db, args.activate)
            return
        ssh = json.loads(SSH_CONFIG.read_bytes())
        db.execute(DDL)
        with subprocess.Popen(ssh,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(("\n".join(sql())+"\n").encode())
                proc.stdin.close()
                receive(proc.stdout,db)
                if proc.wait(timeout=30):
                    raise RuntimeError("SSH")
            finally:
                if proc.poll() is None:
                    proc.kill()
        db.execute(INDEXES)
        validate(db)
        checksum = fingerprint(db)
    print("Candidat validé", checksum, flush=True)


if __name__ == "__main__":
    main()
