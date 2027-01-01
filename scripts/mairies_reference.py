"""Construire les index territoriaux privés à partir des copies locales, sans réseau."""
from pathlib import Path
import gzip
import json

import osmium
import shapely

from matching.datatourisme import latest
from matching.vsf_reader import connect
from scripts.mairies22 import ROOT, DATA
from storage.discovery import connection


def contours(codes):
    [source] = (DATA / "osm/bretagne").glob("*.pbf")
    reader = (osmium.FileProcessor(str(source))
              .with_areas(osmium.filter.TagFilter(("admin_level", "8")))
              .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA))
              .with_filter(osmium.filter.KeyFilter("ref:INSEE")))
    factory = osmium.geom.WKBFactory()
    areas = {}
    for obj in reader:
        code = obj.tags.get("ref:INSEE")
        if code in codes and obj.tags.get("admin_level") == "8":
            areas[code] = factory.create_multipolygon(obj)
    if set(areas) != codes:
        raise ValueError("Contours communaux incomplets")
    return areas


def references(areas):
    codes = list(areas)
    tree = shapely.STRtree([shapely.from_wkb(areas[c]) for c in codes])
    refs = []

    def add(row):
        if not row.get("lat") or not row.get("lon"):
            return
        indexes = tree.query(shapely.Point(row["lon"], row["lat"]), predicate="within")
        if len(indexes) == 1:
            refs.append(dict(row, code=codes[indexes[0]]))

    with connect() as db:
        vsf = db.execute("SELECT value FROM export_metadata WHERE key='snapshot_utc'").fetchone()["value"]
        for spot in db.execute("""SELECT id,name,lat,lon,spot_type category,charge,pricing_type,
                opening_hours,maxstay,seasonal,raw::jsonb->>'capacity' capacity FROM spots
                WHERE lat BETWEEN 47.8 AND 49.1 AND lon BETWEEN -3.8 AND -1.85
                AND source <> 'vsf_test_plehedel_10_v1'"""):
            add(dict(spot, ref="VSF"))
        for service in db.execute("""SELECT id,lat,lon,service_type category,owner_spot_id owner
                FROM services WHERE lat BETWEEN 47.8 AND 49.1 AND lon BETWEEN -3.8 AND -1.85
                AND service_type <> 'mobile_antenna'"""):
            add(dict(service, ref="service"))
    with connection("osm", readonly=True, mappings=True) as db:
        osm = json.loads(db.execute("SELECT payload FROM meta").fetchone()["payload"])["date"]
        for obj in db.execute("""SELECT key AS id,name,lat,lon,category FROM items
                WHERE kind='spot' AND lat BETWEEN 47.8 AND 49.1 AND lon BETWEEN -3.8 AND -1.85"""):
            add(dict(obj, ref="OSM"))
    dt, by_town, _ = latest()
    allowed = {"Camping", "CampingAndCaravanning", "CamperVanArea", "Carpark", "Parking"}
    for spots in by_town.values():
        for item, title, pos, _ in spots:
            if allowed.intersection(item.get("type", [])):
                add(dict(id=item["uuid"], name=title, ref="DT", category=" ".join(item["type"][:3]), **pos))
    return dict(vsf=vsf, dt=dt, osm=osm, refs=refs)


if __name__ == "__main__":
    manifest = json.loads((ROOT / "manifest.json").read_bytes())
    areas = contours({r["code_insee"] for r in manifest["communes"]})
    work = ROOT / "travail"
    work.mkdir(exist_ok=True)
    for name, data in [("areas", areas), ("refs", references(areas))]:
        encoded = json.dumps(data, default=str).encode()
        tmp = work / (name + ".partial")
        tmp.write_bytes(gzip.compress(encoded, mtime=0))
        tmp.replace(work / (name + ".json.gz"))
