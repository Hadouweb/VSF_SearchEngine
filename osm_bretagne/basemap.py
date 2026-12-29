"""Build the local display background from the current regional PBF, independently of VSF."""
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from contextlib import closing

import osmium as osm
from shapely import MultiLineString, Polygon, clip_by_rect, line_merge, get_parts

from .extract import DATA, header
from .routes import connect, meta

ROADS = {
    "motorway": 6, "trunk": 6, "primary": 8, "secondary": 10, "tertiary": 11,
    "residential": 13, "unclassified": 13, "living_street": 13, "pedestrian": 14,
    "service": 15, "footway": 16, "path": 16, "track": 16, "cycleway": 16,
}
CITIES = {"city": 6, "town": 8, "village": 11, "suburb": 13, "hamlet": 14, "neighbourhood": 15}


def feature(tags):
    nature = tags.get("natural")
    if nature == "coastline":
        return "coast", 6
    road = (tags.get("highway") or "").removesuffix("_link")
    if road in ROADS:
        z = ROADS[road]
        return ("main" if z <= 8 else "road" if z <= 11 else "street" if z <= 15 else "path"), z
    if nature == "water" or tags.get("landuse") == "reservoir":
        return "water", 11
    if tags.get("waterway") in ("river", "canal"):
        return "river", 10
    if nature == "wood" or tags.get("landuse") == "forest" or tags.get("leisure") == "park":
        return "park", 11
    if nature == "beach":
        return "sand", 12
    return None


def write(db, kind, z, points, name="", end=19):
    lons, lats = zip(*points)
    payload = json.dumps([kind, z, name, [[round(y, 6), round(x, 6)] for x, y in points]],
                         ensure_ascii=False, separators=(",", ":"))
    key = db.execute("INSERT INTO shapes(payload) VALUES (?)", (payload,)).lastrowid
    db.execute("INSERT INTO bounds VALUES(?,?,?,?,?,?,?)",
               (key, min(lons), max(lons), min(lats), max(lats), z, end))


def land(db, segments):
    # OSM coastlines run with land to the left. The Breton mainland is cut at
    # the two eastern limits of the extract. Keep island rings separate.
    for line in get_parts(line_merge(MultiLineString(segments))):
        points = list(line.coords)
        if not line.is_closed:
            if not (points[0][0] > -2 and points[-1][0] > -3 and points[0][1] > points[-1][1]):
                raise ValueError("Découpage du littoral à vérifier pour ce nouvel extrait")
            points.extend([(points[-1][0], 46.5), (0, 46.5), (0, points[0][1])])
        if len(points) < 4:
            continue
        poly = Polygon(points)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty:
            continue
        for z, end, tolerance, step in [(6, 10, .0009, 1), (11, 14, .000075, .2), (15, 19, .000002, .05)]:
            if poly.area < tolerance**2:
                continue
            simplified = poly.simplify(tolerance, preserve_topology=False)
            x0, y0, x1, y1 = poly.bounds
            for i in range(math.floor(x0/step), math.ceil(x1/step)):
                for j in range(math.floor(y0/step), math.ceil(y1/step)):
                    cut = clip_by_rect(simplified, i*step, j*step, (i+1)*step, (j+1)*step)
                    for part in get_parts(cut):
                        if isinstance(part, Polygon) and not part.is_empty:
                            write(db, "land", z, list(part.exterior.coords), end=end)


def build(db, src):
    db.executescript("""
        CREATE TABLE info(payload TEXT);
        CREATE TABLE shapes(id INTEGER PRIMARY KEY, payload TEXT);
        CREATE VIRTUAL TABLE bounds USING rtree(id, west, east, south, north, first_z, last_z);
    """)
    bounds = osm.FileProcessor(str(src)).header.box()
    extent = [bounds.bottom_left.lon, bounds.bottom_left.lat,
              bounds.top_right.lon, bounds.top_right.lat]
    db.execute("INSERT INTO info VALUES (?)", (json.dumps(dict(header(src), bounds=extent)),))
    for node in osm.FileProcessor(str(src), osm.osm.NODE).with_filter(osm.filter.KeyFilter("place")):
        z = CITIES.get(node.tags.get("place"))
        if z and node.tags.get("name"):
            write(db, "city", z, [(node.location.lon, node.location.lat)], node.tags["name"])

    print("Lecture des voies et du littoral", flush=True)
    coast = []
    filters = osm.filter.TagFilter(*([("highway", k) for k in ROADS] +
        [("highway", k+"_link") for k in list(ROADS)[:5]] +
        [("natural", k) for k in ("wood", "coastline", "water", "beach")] +
        [("landuse", "reservoir"), ("landuse", "forest"), ("leisure", "park"),
         ("waterway", "river"), ("waterway", "canal")]))
    reader = osm.FileProcessor(str(src)).with_locations("sparse_mem_array").with_filter(
        osm.filter.EntityFilter(osm.osm.WAY)).with_filter(filters)
    for way in reader:
        style = feature(way.tags)
        if not style:
            continue
        kind, z = style
        points = [(n.lon, n.lat) for n in way.nodes if n.location.valid()]
        if len(points) < 2:
            continue
        if kind == "coast":
            coast.append(points)
            continue
        if kind in ("water", "park", "sand"):
            if points[0] != points[-1] or len(points)<4:
                continue
            if len(points) < 30:
                z = max(z, 14)
        name = way.tags.get("name", "") if kind in ("main","road","street") else ""
        write(db, kind, z, points, name)
    print("Découpage de la côte", len(coast), flush=True)
    if not coast:
        raise ValueError("Littoral absent")
    land(db, coast)
    db.commit()
    print(db.execute("SELECT COUNT(*) FROM shapes").fetchone()[0], "tracés", flush=True)


if __name__ == "__main__":
    with connect() as db:
        source = DATA / Path(meta(db)["file"]).name
    with tempfile.NamedTemporaryFile(dir=DATA, suffix=".sqlite", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with closing(sqlite3.connect(path)) as cache:
            build(cache, source)
        os.replace(path, DATA / "fond.sqlite")
    finally:
        path.unlink(missing_ok=True)
