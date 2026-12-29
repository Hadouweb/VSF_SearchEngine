"""Aggregate only. Never read credentials, personal values or production data."""
import json
import subprocess

from read_local_vsf import COMMAND, ROOT

COLUMNS = """SELECT json_build_object('date',transaction_timestamp(),
    'database',current_database(), 'read_only',current_setting('transaction_read_only'),
    'migration',(SELECT max(filename) FROM public.schema_migrations),
    'columns',(SELECT json_agg(json_build_object('table',table_name,'name',column_name,
    'type',udt_name,'nullable',is_nullable='YES') ORDER BY table_name, ordinal_position)
    FROM information_schema.columns WHERE table_schema='public' AND table_name IN ('spots','services')));"""


def query(kind):
    common = ["name","description","charge","maxstay","seasonal","opening_hours","website","content_locale"]
    metrics = [f"count(nullif(trim({key}),'')) AS {key}" for key in common]
    metrics += ["count(*) AS total", "count(*) FILTER(WHERE pricing_type<>'unknown') AS known_price",
                "count(*) FILTER(WHERE pricing_type='paid') AS paid",
                "count(*) FILTER(WHERE pricing_type='paid' AND nullif(trim(charge),'') IS NOT NULL) AS paid_charge",
                "count(*) FILTER(WHERE source='user') AS user_fiches",
                "count(*) FILTER(WHERE source='user' AND nullif(trim(description),'') IS NOT NULL) AS user_descriptions"]
    if kind=="spot":
        metrics += ["count(height_limit_m) AS height_limit_m"]
        keys = ["capacity","capacity:caravans","motorhome:overnight","maxheight","maxwidth","maxlength","maxweight","surface"]
    else:
        metrics += ["count(owner_spot_id) AS owner_spot_id","count(sub_type) AS sub_type",
                    "count(*) FILTER(WHERE access_type='customers') AS customers",
                    "count(*) FILTER(WHERE pricing_type='included') AS included"]
        keys = ["drinking_water","power_supply","hot_water","wheelchair","sanitary_dump_station","table_count","waste"]
    for key in keys:
        metrics.append(f"""count(nullif(trim(coalesce(raw->>'{key}',raw->'tags'->>'{key}')),'')) AS "raw.{key}" """)
    return f"""SELECT json_agg(s ORDER BY s.total DESC) FROM
        (SELECT {kind}_type AS category, {','.join(metrics)}
         FROM public.{kind}s WHERE source IS DISTINCT FROM 'vsf_test_plehedel_10_v1'
         GROUP BY {kind}_type) s;"""


if __name__=="__main__":
    sql="\n".join(["BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;",
                  "SET LOCAL statement_timeout='120s';",COLUMNS,query("spot"),query("service"),"ROLLBACK;"])
    # -tA emits JSON arrays with embedded newlines. Parse each statement in order.
    result=subprocess.run(COMMAND,input=sql.encode("utf8"),stdout=subprocess.PIPE,check=True)
    decoder=json.JSONDecoder()
    buf=result.stdout.decode("utf8").strip()
    values=[]
    while buf:
        item,end=decoder.raw_decode(buf)
        values.append(item)
        buf=buf[end:].strip()
    audit,spots,services=values
    if audit["read_only"]!="on" or audit["database"]!="vsf_api_test":
        raise RuntimeError("Copie inattendue")
    audit.update(spots=spots,services=services,excluded_source="vsf_test_plehedel_10_v1")
    path=ROOT/"docs"/"metier"/("profil-"+audit["date"][:10]+".json")
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as f:
        json.dump(audit,f,indent=2,ensure_ascii=False)
    print(path)
