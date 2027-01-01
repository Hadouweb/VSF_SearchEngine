"""Extrait régional OSM hors Git pour la revue, sans dépendance SIG sur le VPS."""
import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import osmium as osm

from .extract import header
from matching.contours import FILE


def build(path, output=FILE):
    meta = header(path)
    areas = (osm.FileProcessor(str(path)).with_locations("sparse_mem_array").with_areas()
             .with_filter(osm.filter.EntityFilter(osm.osm.AREA))
             .with_filter(osm.filter.TagFilter(("amenity", "parking"), ("tourism", "camp_site"),
                                               ("tourism", "caravan_site"))))
    factory = osm.geom.GeoJSONFactory()
    count = 0
    with NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        target = Path(tmp.name)
    try:
        with gzip.open(target, "wt", encoding="utf-8", compresslevel=5) as out:
            print(json.dumps(meta), file=out)

            def emit(key, tags, polygons):
                nonlocal count
                category = {"camp_site":"Camping", "caravan_site":"Parking CC"}.get(tags.get("tourism"), "Parking")
                names = [tags[k] for k in ("name", "old_name", "alt_name", "name:fr") if k in tags]
                print(json.dumps([key, category, names, polygons], ensure_ascii=False, separators=(",", ":")), file=out)
                count += 1

            for area in areas:
                try:
                    polygons = json.loads(factory.create_multipolygon(area))["coordinates"]
                except (osm.InvalidLocationError, RuntimeError):
                    continue
                if polygons:
                    prefix = "way:" if area.from_way() else "relation:"
                    emit(prefix + str(area.orig_id()), area.tags, polygons)
            # Les points sans polygone peuvent aussi avoir changé d’enseigne.
            nodes = (osm.FileProcessor(str(path), osm.osm.NODE)
                     .with_filter(osm.filter.TagFilter(("tourism","camp_site"), ("tourism","caravan_site")))
                     .with_filter(osm.filter.KeyFilter("old_name","alt_name")))
            for node in nodes:
                emit("node:" + str(node.id), node.tags, [])
        if not count:
            raise ValueError("Aucun contour OSM")
        target.replace(output)
    finally:
        target.unlink(missing_ok=True)
    print(meta["date"], count, "objets OSM", output.stat().st_size, "octets")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("pbf", type=Path)
    build(parser.parse_args().pbf)
