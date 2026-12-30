"""Importer uniquement les traces techniques d'une collecte locale vers Discovery."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from storage import discovery


def traces(source):
    journal=source.get("journal",source)
    for url,r in journal["current"].items():
        parsed = urlsplit(url)
        if parsed.scheme not in ("https","http") or not parsed.hostname or parsed.username:
            raise ValueError("URL publique requise")
        yield dict(url=url,sha256=r["sha256"],checked=r["checked"],status=r["mode"],
                   validators=r.get("validators"),extractor=r.get("extractor","web-1" if "journal" in source else "pilot-1"))


def ingest(source):
    rows = list(traces(source))
    discovery.initialize()
    with discovery.connection() as db:
        discovery.track(db,rows)
    return len(rows)


def run(path):
    return ingest(json.loads(path.read_bytes()))


def after_collect(source):
    if discovery.enabled():
        ingest(source)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal",type=Path)
    print(run(parser.parse_args().journal),"URL")
