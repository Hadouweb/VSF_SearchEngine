"""Manual incremental OSM refresh. Never update VSF, and keep the previous active run."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import tempfile

from osmium.replication.server import ReplicationServer

from .extract import DATA, SERVER, header, digest
from .build import main as build_index


def check_state(meta, remote):
    if remote is None:
        raise RuntimeError("État Geofabrik inaccessible")
    if remote.sequence < meta["sequence"]:
        raise RuntimeError("Serveur de réplication en retard")
    return remote.sequence - meta["sequence"]


def update(check=False):
    name=(DATA/"actif.txt").read_text(encoding="ascii").strip()
    if name!=Path(name).name or not name:
        raise ValueError("Référence locale invalide")
    meta=json.loads((DATA/"runs"/name/"bilan.json").read_text(encoding="utf-8"))
    src=DATA/meta["file"]
    if src.resolve().parent!=DATA.resolve() or header(src)["sequence"]!=meta["sequence"]:
        raise ValueError("Source Bretagne incohérente")
    with ReplicationServer(SERVER) as server:
        server.set_request_parameter("timeout",45)
        remote=server.get_state_info()
        gap=check_state(meta,remote)
        print(f"Bretagne · séquence locale {meta['sequence']} · {gap} mise(s) à jour disponible(s)")
        if not gap or check:
            return
        if digest(src)!=meta["sha256"]:
            raise ValueError("Empreinte de départ invalide")
        with tempfile.TemporaryDirectory(dir=DATA) as work:
            temp=Path(work)/"bretagne.osm.pbf"
            result=server.apply_diffs_to_file(str(src),str(temp),meta["sequence"]+1,
                                              end_id=remote.sequence,max_size=65536)
            if result is None or result[0]!=remote.sequence:
                raise RuntimeError("Séquence incomplète. Conserver la base active et vérifier le flux régional.")
            new=header(temp)
            if new["sequence"]!=remote.sequence or datetime.fromisoformat(new["date"])<=datetime.fromisoformat(meta["date"]):
                raise ValueError("Séquence finale non vérifiée")
            dst=DATA/f"bretagne-seq-{remote.sequence}.osm.pbf"
            if dst.exists():
                raise FileExistsError(f"Fichier déjà présent, contrôler puis reconstruire depuis {dst}")
            temp.rename(dst)
    build_index([str(dst)])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true",help="Consulter le retard sans télécharger de données")
    update(parser.parse_args().check)
