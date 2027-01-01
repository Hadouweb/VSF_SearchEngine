"""Contours OSM issus de l'extrait régional, attribution © contributeurs OpenStreetMap."""
from collections import defaultdict
from functools import lru_cache
import gzip
import json
from math import cos, floor, hypot, radians
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data/osm_contours.jsonl.gz"


def _ring(point, ring):
    """Parité des intersections et distance au segment le plus proche, en mètres."""
    x, y = point["lon"], point["lat"]
    scale = 111195 * cos(radians(y))
    inside, best = False, float("inf")
    a, b = ring[-1]
    for c, d in ring:
        if (b > y) != (d > y) and x < a + (c-a)*(y-b)/(d-b):
            inside = not inside
        dx, dy = (c-a)*scale, (d-b)*111195
        if dx or dy:
            px, py = (x-a)*scale, (y-b)*111195
            t = min(1, max(0, (px*dx+py*dy)/(dx*dx+dy*dy)))
            best = min(best, hypot(px-t*dx, py-t*dy))
        a, b = c, d
    return inside, best


def distance(point, polygons):
    best = float("inf")
    for outer, *holes in polygons:
        inside, gap = _ring(point, outer)
        if inside:
            for hole in holes:
                excluded, edge = _ring(point, hole)
                if excluded:
                    gap = edge
                    break
            else:
                return 0
        best = min(best, gap)
    return best


def _cell(value):
    return floor(value * 400)


class Index:
    def __init__(self, path):
        self.cells = defaultdict(list)
        self.entries = {}
        self.date = None
        if not path.is_file():
            return
        with gzip.open(path) as source:
            self.date = json.loads(next(source))["date"]
            for line in source:
                key, category, names, polygons = json.loads(line)
                # Garder les anneaux sous forme compacte dans le processus de synchronisation.
                self.entries[key] = (category, names, line)
                if polygons:
                    xs, ys = zip(*(p for poly in polygons for p in poly[0]))
                    for x in range(_cell(min(xs)), _cell(max(xs))+1):
                        for y in range(_cell(min(ys)), _cell(max(ys))+1):
                            self.cells[x,y].append(key)

    def nearby(self, point, radius=30):
        # 0,0025° de longitude représente plus de 170 m en Bretagne.
        x, y = _cell(point["lon"]), _cell(point["lat"])
        keys = {k for a in range(x-1,x+2) for b in range(y-1,y+2) for k in self.cells.get((a,b), ())}
        return sorted((gap, key) for key in keys if (gap := self.gap(point, key)) <= radius)

    def gap(self, point, key):
        return distance(point, json.loads(self.entries[key][2])[3]) if key in self.entries else float("inf")


@lru_cache(maxsize=1)
def _index(path, stamp):
    return Index(path)


def index():
    return _index(FILE, FILE.stat().st_mtime_ns if FILE.is_file() else None)


def osm_id(spot):
    return spot.get("originId") or spot.get("osm")


def around(point, spot):
    """Contours de la cible et des terrains proches de la source, y compris sans fiche VSF."""
    idx = index()
    keys = [osm_id(spot or {}), *(key for _,key in idx.nearby(point))]
    result = []
    for key in dict.fromkeys(keys):
        if key in idx.entries:
            category, names, line = idx.entries[key]
            polygons = json.loads(line)[3]
            if polygons:
                result.append(dict(key=key, type=category, name=names[0] if names else category, polygons=polygons))
    return result
