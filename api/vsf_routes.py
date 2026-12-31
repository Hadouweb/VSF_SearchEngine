import logging
from functools import lru_cache
from threading import Lock
import os
import json
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from matching.revue import read_review
from matching.revue_tarifs import with_decisions

router = APIRouter()

ROOT = Path(__file__).resolve().parents[1]


@router.get("/vsf/revue")
def review_page():
    return FileResponse(ROOT / "frontend" / "revue.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/vsf/datatourisme/{uuid}")
def datatourisme_record(uuid: str):
    from matching.datatourisme import latest
    stamp, _, records = latest()
    if uuid not in records:
        raise HTTPException(404, "Fiche DATAtourisme absente de la collecte")
    return {"source":"DATAtourisme","collecte":stamp,"fiche":records[uuid]}


_coverage_lock = Lock()


@lru_cache(maxsize=1)
def _coverage(path, stamp):
    # Construire une seule fois par lecture VSF, sans charger la revue sur mobile.
    from matching.inventory import build
    with path.open(encoding="utf-8") as stream:
        review=json.load(stream)
    from matching.communal_status import validate
    validate(review)
    return build(review)


def prepare_review():
    # Le rafraîchissement peut précéder ou suivre le démarrage du conteneur.
    if os.getenv("DISCOVERY_READONLY") == "1":
        try:
            path = Path("/cache/review.json")
            if path.is_file():
                from storage.discovery import enabled
                if enabled():
                    with _coverage_lock:
                        _dossiers(path, path.stat().st_mtime_ns)
        except Exception as exc:
            logging.getLogger(__name__).warning("Préparation de la revue indisponible (%s)", type(exc).__name__)


@lru_cache(maxsize=1)
def _dossiers(path, stamp):
    from matching.dossiers import build
    with path.open(encoding="utf-8") as file:
        review = json.load(file)
    cov = _coverage(path, stamp)
    if path.stat().st_mtime_ns != stamp or review["meta"]["date"] != cov["date"]:
        raise HTTPException(503, "Actualisation en cours")
    return build(cov, review.get("nouveautes_dt"))


@router.get("/api/vsf/revue")
def local_review(section: str = ""):
    if section not in ("", "dossiers", "status", "status.txt"):
        raise HTTPException(404, "Rubrique inconnue")
    try:
        if os.getenv("DISCOVERY_READONLY") == "1":
            path = Path("/cache/review.json")
            if not path.is_file():
                raise HTTPException(503, "Première lecture de production en attente")
            if section == "dossiers":
                with _coverage_lock:
                    result = _dossiers(path, path.stat().st_mtime_ns)
                return JSONResponse(result, headers={"Cache-Control":"no-store"})
            if section in ("status","status.txt"):
                with _coverage_lock:
                    result = _coverage(path, path.stat().st_mtime_ns)
                if section == "status.txt":
                    from matching.communal_status import render
                    return PlainTextResponse(render(result["stats"]),headers={
                        "Cache-Control":"no-store",
                        "Content-Disposition":'attachment; filename="discovery-status.txt"'})
                return JSONResponse(result["stats"], headers={"Cache-Control": "no-store"})
            return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-store"})
        if section in ("status","status.txt"):
            raise HTTPException(503, "Statistiques de production indisponibles en local")
        data = with_decisions(read_review())
        path = ROOT/"data/datatourisme/discovery/candidates.json"
        if path.is_file():
            candidates = json.loads(path.read_text(encoding="utf-8"))
            if candidates["meta"]["collecte"]==data["meta"].get("datatourisme",{}).get("date"):
                data["nouveautes_dt"] = candidates
                from matching.confiance import add_zone
                add_zone(data)
        if section == "dossiers":
            from matching import inventory, dossiers
            data = dossiers.build(inventory.build(data), data.get("nouveautes_dt"))
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    except FileNotFoundError:
        raise HTTPException(503, "Lecture Docker à préparer avec Revue-VSF.ps1")
