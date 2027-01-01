import logging
from functools import lru_cache
from threading import Lock
import os
import json
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from matching import rapprochements
from storage import discovery
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from matching.revue import read_review
from matching.revue_tarifs import with_decisions

router = APIRouter()

ROOT = Path(__file__).resolve().parents[1]


@router.get("/vsf/revue")
def review_page(section: str = ""):
    page = "mairies.html" if section == "mairies22" else "revue.html"
    return FileResponse(ROOT / "frontend" / page, headers={"Cache-Control": "no-cache"})


@router.get("/api/vsf/datatourisme/{uuid}")
def datatourisme_record(uuid: str):
    from matching.datatourisme import latest
    stamp, _, records = latest()
    if uuid not in records:
        raise HTTPException(404, "Fiche DATAtourisme absente de la collecte")
    return {"source":"DATAtourisme","collecte":stamp,"fiche":records[uuid]}


_coverage_lock = Lock()
REVIEW = Path("/cache/review.json")


@lru_cache(maxsize=1)
def _review(path, stamp, choices):
    review = json.loads(path.read_bytes())
    try:
        result = rapprochements.apply(review, dict(choices), path.with_name("production.json"))
    except ValueError as exc:
        raise HTTPException(503, "Recalcul indisponible") from exc
    if path.stat().st_mtime_ns != stamp:
        raise HTTPException(503, "Actualisation en cours")
    return result


class GPSReview(BaseModel):
    group: int
    key: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["accept","reject","undo"]
    previous: Literal["accept","reject"] | None = None


@router.post("/api/vsf/rapprochement")
def review_gps(request: Request, body: GPSReview):
    if (os.getenv("DISCOVERY_READONLY") != "1" or not discovery.enabled()
            or request.url.hostname != "discovery.vanspotfinder.com"
            or request.headers.get("x-forwarded-proto") != "https"
            or request.headers.get("origin") != "https://discovery.vanspotfinder.com"
            or request.headers.get("sec-fetch-site") != "same-origin"
            or request.headers.get("x-vsf-review") != "gps"):
        raise HTTPException(403, "Revue privée requise")
    with _coverage_lock:
        if not REVIEW.is_file():
            raise HTTPException(503, "Première lecture de production en attente")
        stamp = REVIEW.stat().st_mtime_ns
        choices = discovery.gps_reviews()
        data = _review(REVIEW, stamp, choices)
        info = next((g["info"] for g in data["groups"] if g["info"]["groupe"] == body.group), None)
        if (not info or info.get("gps_key") != body.key or info.get("gps_resolution") != body.previous
                or (body.decision == "undo") != bool(body.previous)):
            raise HTTPException(409, "Rapprochement déjà traité ou source modifiée")
        # Vérifier le recalcul avant de conserver le choix. Aucun accès en écriture à VSF.
        updated = dict(choices)
        if body.decision == "undo":
            del updated[body.key]
        else:
            updated[body.key] = body.decision
        _review(REVIEW, stamp, tuple(sorted(updated.items())))
        if REVIEW.stat().st_mtime_ns != stamp or not discovery.save_gps_review(
                body.key, body.group, info.get("gps_previous") or info["spot"], body.decision, body.previous):
            raise HTTPException(409, "La revue a changé")
    return {"ok":True}


@lru_cache(maxsize=1)
def _coverage(path, stamp, choices):
    # Construire une seule fois par lecture VSF, sans charger la revue sur mobile.
    from matching.inventory import build
    review = _review(path, stamp, choices)
    from matching.communal_status import validate
    validate(review)
    return build(review)


def prepare_review():
    # Le rafraîchissement peut précéder ou suivre le démarrage du conteneur.
    if os.getenv("DISCOVERY_READONLY") == "1":
        try:
            if discovery.enabled():
                with _coverage_lock:
                    discovery.initialize()
                    if REVIEW.is_file():
                        _dossiers(REVIEW, REVIEW.stat().st_mtime_ns, discovery.gps_reviews())
        except Exception as exc:
            logging.getLogger(__name__).warning("Préparation de la revue indisponible (%s)", type(exc).__name__)


@lru_cache(maxsize=1)
def _dossiers(path, stamp, choices):
    from matching.dossiers import build
    review = _review(path, stamp, choices)
    cov = _coverage(path, stamp, choices)
    if path.stat().st_mtime_ns != stamp or review["meta"]["date"] != cov["date"]:
        raise HTTPException(503, "Actualisation en cours")
    return dict(build(cov, review.get("nouveautes_dt")), gps_version=review["meta"]["gps_version"])


@router.get("/api/vsf/revue")
def local_review(section: str = ""):
    if section == "mairies22":
        batch = ROOT / "data" / "mairies22.json"
        if not batch.is_file():
            raise HTTPException(503, "Lot municipal en attente")
        return FileResponse(batch, media_type="application/json", headers={"Cache-Control": "no-store"})
    if section not in ("", "dossiers", "status", "status.txt", "version"):
        raise HTTPException(404, "Rubrique inconnue")
    try:
        if os.getenv("DISCOVERY_READONLY") == "1":
            path = REVIEW
            if not path.is_file():
                raise HTTPException(503, "Première lecture de production en attente")
            if section == "dossiers":
                with _coverage_lock:
                    result = _dossiers(path, path.stat().st_mtime_ns, discovery.gps_reviews())
                return JSONResponse(result, headers={"Cache-Control":"no-store"})
            if section in ("status","status.txt"):
                with _coverage_lock:
                    result = _coverage(path, path.stat().st_mtime_ns, discovery.gps_reviews())
                if section == "status.txt":
                    from matching.communal_status import render
                    return PlainTextResponse(render(result["stats"]),headers={
                        "Cache-Control":"no-store",
                        "Content-Disposition":'attachment; filename="discovery-status.txt"'})
                return JSONResponse(result["stats"], headers={"Cache-Control": "no-store"})
            with _coverage_lock:
                data = _review(path, path.stat().st_mtime_ns, discovery.gps_reviews())
            if section == "version":
                return JSONResponse({k:data["meta"][k] for k in ("date","gps_version")},
                                    headers={"Cache-Control":"no-store"})
            return JSONResponse(data, headers={"Cache-Control": "no-store"})
        if section == "version":
            return JSONResponse({"date":read_review()["meta"]["date"]}, headers={"Cache-Control":"no-store"})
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
