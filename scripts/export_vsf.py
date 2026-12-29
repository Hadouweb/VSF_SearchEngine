"""Export carte VSF via SSH. Uniquement des SELECT et COPY TO STDOUT en production."""
from collections import Counter
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/database'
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
BASE = """id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL,
 lat REAL NOT NULL CHECK(lat BETWEEN -90 AND 90),lon REAL NOT NULL CHECK(lon BETWEEN -180 AND 180),
 name TEXT NOT NULL,description TEXT,content_locale TEXT,score_confiance INTEGER,
 is_paid INTEGER,opening_hours TEXT,charge TEXT,maxstay TEXT,seasonal TEXT,website TEXT,
 created_at TEXT,updated_at TEXT,pricing_type TEXT NOT NULL"""
END = "raw TEXT NOT NULL CHECK(json_valid(raw)), UNIQUE(source,source_id)"
DDL = f"""
CREATE TABLE spots({BASE} CHECK(pricing_type IN ('unknown','free','paid')),
 spot_type TEXT NOT NULL,admin_score INTEGER,height_limit_m REAL,{END});
CREATE TABLE services({BASE} CHECK(pricing_type IN ('unknown','free','paid','included')),
 service_type TEXT NOT NULL,sub_type TEXT,is_restricted INTEGER,proximity_keys TEXT NOT NULL CHECK(json_valid(proximity_keys)),
 access_type TEXT NOT NULL CHECK(access_type IN ('public','customers')),owner_spot_id INTEGER REFERENCES spots(id),
 {END}, CHECK(NOT (access_type='public' AND pricing_type='included' OR access_type='customers' AND pricing_type='free')));
CREATE TABLE spot_services(id INTEGER PRIMARY KEY,spot_id INTEGER NOT NULL REFERENCES spots(id),
 service_id INTEGER NOT NULL REFERENCES services(id),service_type TEXT NOT NULL,
 service_key TEXT NOT NULL,distance_m REAL NOT NULL,UNIQUE(spot_id,service_key));
CREATE TABLE photos(id INTEGER PRIMARY KEY,target_type TEXT,target_id INTEGER,display_order INTEGER,created_at TEXT);
CREATE TABLE rating_summary(target_type TEXT,target_id INTEGER,review_count INTEGER,average_rating REAL,PRIMARY KEY(target_type,target_id));
CREATE TABLE content_translations(id INTEGER PRIMARY KEY,target_type TEXT,target_id INTEGER,field_name TEXT,
 locale TEXT,text TEXT,source TEXT,status TEXT CHECK(status='published'),created_at TEXT,updated_at TEXT);
CREATE TABLE retired_points(kind TEXT CHECK(kind IN ('spot','service')),id INTEGER,keeper INTEGER,PRIMARY KEY(kind,id));
CREATE TABLE export_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""
INDEXES = """
CREATE INDEX spot_type ON spots(spot_type);
CREATE INDEX service_type ON services(service_type);
CREATE INDEX spots_geo ON spots(lat,lon);
CREATE INDEX services_geo ON services(lat,lon);
CREATE INDEX service_owner ON services(owner_spot_id,service_type) WHERE owner_spot_id IS NOT NULL;
CREATE UNIQUE INDEX unique_reserved ON services(owner_spot_id,service_type) WHERE access_type='customers';
CREATE INDEX proximity_service ON spot_services(service_id);
CREATE INDEX proximity_key ON spot_services(service_key);
CREATE INDEX photos_target ON photos(target_type,target_id);
CREATE INDEX translations_target ON content_translations(target_type,target_id);
"""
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
        n=len(db.execute(f'PRAGMA table_info({table})').fetchall())
        total=db.executemany(f"INSERT INTO {table} VALUES({','.join('?'*n)})",records()).rowcount
        if total!=expected:
            raise RuntimeError((table,total,expected))
        counts[table]=total
        print(table,total,flush=True)
    if stream.readline().strip()!=b'done':
        raise RuntimeError('Flux incomplet')
    meta=dict(snapshot_utc=stamp,production_transaction_read_only=readonly,isolation=isolation,
              migration=migration,source='VanSpot Finder PostgreSQL production',
              coordinate_system='WGS84 / EPSG:4326',expected_counts=compact(counts),redactions=compact(redacted))
    db.executemany('INSERT INTO export_metadata VALUES(?,?)',meta.items())
    return meta

def validate(db):
    if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
        raise RuntimeError('Intégrité SQLite')
    for table in ('photos','rating_summary','content_translations'):
        if db.execute(f"""SELECT 1 FROM {table} t WHERE NOT
            ((target_type='spot' AND EXISTS(SELECT 1 FROM spots WHERE id=t.target_id))
            OR (target_type='service' AND EXISTS(SELECT 1 FROM services WHERE id=t.target_id))) LIMIT 1""").fetchone():
            raise RuntimeError('Cible absente '+table)
    for kind in ('spot','service'):
        if db.execute(f"""SELECT 1 FROM retired_points r WHERE kind=? AND
           (EXISTS(SELECT 1 FROM {kind}s WHERE id=r.id) OR
           (keeper IS NOT NULL AND NOT EXISTS(SELECT 1 FROM {kind}s WHERE id=r.keeper))) LIMIT 1""",(kind,)).fetchone():
            raise RuntimeError('Renvoi ambigu')
    if db.execute("""SELECT 1 FROM spot_services l JOIN services s ON s.id=l.service_id
       WHERE l.service_type<>s.service_type OR (s.access_type='customers' AND s.owner_spot_id IS NOT l.spot_id)
       LIMIT 1""").fetchone():
        raise RuntimeError('Proximité incohérente')

def main():
    ssh = json.loads(SSH_CONFIG.read_bytes())
    tmp=OUT/('vsf_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.partial')
    tmp.touch(exist_ok=False)
    with closing(sqlite3.connect(tmp)) as db:
        db.executescript('PRAGMA temp_store=MEMORY;PRAGMA cache_size=-128000;PRAGMA foreign_keys=ON;'+DDL)
        with subprocess.Popen(ssh,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(('\n'.join(sql())+'\n').encode())
                proc.stdin.close()
                meta=receive(proc.stdout,db)
                if proc.wait(timeout=30):
                    raise RuntimeError('SSH')
            finally:
                if proc.poll() is None:
                    proc.kill()
        db.commit()
        db.executescript(INDEXES)
        validate(db)
    stamp=datetime.fromisoformat(meta['snapshot_utc']).strftime('%Y%m%dT%H%M%SZ')
    path=OUT/f'vsf_spots_{stamp}.db'
    with tmp.open('rb') as f:
        meta['sha256']=hashlib.file_digest(f,'sha256').hexdigest()
    if path.exists():
        raise FileExistsError(path)
    tmp.rename(path)
    with path.with_suffix('.json').open('x',encoding='utf8') as f:
        json.dump(meta,f,indent=2,ensure_ascii=False)
    print(path,meta['sha256'],flush=True)

if __name__=='__main__':
    main()
