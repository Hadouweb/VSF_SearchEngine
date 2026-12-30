import logging
import sqlite3
from functools import lru_cache
from threading import Lock
import os
import json
from pathlib import Path
from contextlib import closing

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from matching import vsf_reader as vsf
from matching.revue import read_review, discovery_index
from matching.faits import TYPES, observations
from matching.revue_tarifs import with_decisions
from matching.ia import archived, preview
from osm_bretagne.routes import dossier as osm_dossier

router = APIRouter()

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "database"


def connect(name):
    if name == "vsf_spots.db":
        return vsf.connect()
    path = DATA / name
    c = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )
    c.row_factory = sqlite3.Row
    return c


def parse_json(value, default):
    try:
        return json.loads(value or "")
    except (ValueError, TypeError):
        return default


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
    from matching.couverture import build
    with path.open(encoding="utf-8") as stream:
        review=json.load(stream)
    from matching.communal_status import validate
    validate(review)
    return build(review)


@lru_cache(maxsize=1)
def _depart(path, stamp):
    from matching.depart_zero import production
    with path.open(encoding="utf-8") as file:
        return production(json.load(file))


def read_depart(path):
    with _coverage_lock:
        return _depart(path, path.stat().st_mtime_ns)


def prepare_depart():
    # Le rafraîchissement peut précéder ou suivre le démarrage du conteneur.
    if os.getenv("DISCOVERY_READONLY") == "1":
        try:
            path = Path("/cache/review.json")
            if path.is_file():
                from storage.discovery import enabled
                if enabled():
                    with _coverage_lock:
                        _dossiers(path, path.stat().st_mtime_ns)
                else:
                    read_depart(path)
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
    try:
        if os.getenv("DISCOVERY_READONLY") == "1":
            path = Path("/cache/review.json")
            if not path.is_file():
                raise HTTPException(503, "Première lecture de production en attente")
            if section == "dossiers":
                with _coverage_lock:
                    result = _dossiers(path, path.stat().st_mtime_ns)
                return JSONResponse(result, headers={"Cache-Control":"no-store"})
            if section in ("depart", "depart.txt"):
                try:
                    data = read_depart(path)
                except (KeyError, ValueError, TypeError, OSError):
                    raise HTTPException(503, "Comparaison de production indisponible")
                headers = {"Cache-Control":"no-store"}
                if section == "depart.txt":
                    from matching.depart_zero import render
                    headers["Content-Disposition"] = 'attachment; filename="discovery-depart-zero.txt"'
                    return PlainTextResponse(render(data), headers=headers)
                return JSONResponse(data, headers=headers)
            if section in ("couverture","exploration","status","status.txt"):
                with _coverage_lock:
                    result = _coverage(path, path.stat().st_mtime_ns)
                if section == "status.txt":
                    from matching.communal_status import render
                    return PlainTextResponse(render(result["stats"]),headers={
                        "Cache-Control":"no-store",
                        "Content-Disposition":'attachment; filename="discovery-status.txt"'})
                if section == "status":
                    result = result["stats"]
                elif section == "exploration":
                    from matching.pilot_urls import exploration
                    result = exploration(result)
                return JSONResponse(result, headers={"Cache-Control": "no-store"})
            return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-store"})
        if section in ("status","status.txt","depart","depart.txt"):
            raise HTTPException(503, "Statistiques de production indisponibles en local")
        data = with_decisions(read_review())
        path = ROOT/"data/datatourisme/discovery/candidates.json"
        if path.is_file():
            candidates = json.loads(path.read_text(encoding="utf-8"))
            if candidates["meta"]["collecte"]==data["meta"].get("datatourisme",{}).get("date"):
                data["nouveautes_dt"] = candidates
        if section == "dossiers":
            from matching import couverture, dossiers
            data = dossiers.build(couverture.build(data), data.get("nouveautes_dt"))
        elif section in ("couverture","exploration"):
            from matching.couverture import build
            data = build(data)
            if section == "exploration":
                from matching.pilot_urls import exploration
                data = exploration(data)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    except FileNotFoundError:
        raise HTTPException(503, "Lecture Docker à préparer avec Revue-VSF.ps1")


@router.get("/api/vsf/revue/{gid}/ia")
def review_ai(gid: int, kind: str = "spot", target: int = 0, category: str = ""):
    try:
        review = read_review()
        group = next(g for g in review["groups"] if g["info"]["groupe"] == gid)
    except StopIteration:
        raise HTTPException(404, "Dossier inconnu")
    except FileNotFoundError:
        raise HTTPException(503, "Copie locale indisponible")
    if kind == "spot":
        point = group["spot"]
    elif kind == "service":
        point = next((p for p in group["services"] if p["id"] == target), None)
        if not target and category not in TYPES.values():
            raise HTTPException(400, "Type de service manquant ou inconnu")
    else:
        raise HTTPException(400, "Type de cible inconnu")
    if target and (not point or point["id"] != target):
        raise HTTPException(404, "Cible absente du dossier")
    objects, warning = [], None
    if point:
        try:
            objects = osm_dossier(gid, kind, point["id"])["items"]
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            warning = "Index OSM indisponible pour cet aperçu."
    current = preview(group, point, kind, category if kind == "service" else "", objects,
                      detailed=review["meta"].get("detail_version") == 1)
    return JSONResponse({"apercu": current, "historique": list(archived(gid)), "alerte": warning},
                        headers={"Cache-Control": "no-store"})


@router.get("/api/vsf/faits")
def business_facts(groupe: int | None = None):
    try:
        review = read_review()
    except FileNotFoundError:
        raise HTTPException(503, "Copie locale de revue absente")
    rows = list(observations(review, groupe))
    if groupe is not None and not any(g["info"]["groupe"] == groupe for g in review["groups"]):
        raise HTTPException(404, "Dossier inconnu")
    return {"meta": review["meta"], "total": len(rows), "observations": rows}


@router.get("/api/vsf/stats")
def stats():
    with closing(connect("vsf_spots.db")) as c:
        meta = dict(c.execute("SELECT key,value FROM export_metadata"))
        spots = c.execute(
            "SELECT COUNT(*) FROM spots"
        ).fetchone()[0]

        services = c.execute(
            "SELECT COUNT(*) FROM services"
        ).fetchone()[0]

        c.execute("ATTACH DATABASE ? AS historical",
                  ((DATA / "matching.db").resolve().as_uri() + "?mode=ro",))
        existing = """FROM historical.matches m WHERE
            (m.target_type='spot' AND EXISTS (SELECT 1 FROM spots WHERE id=m.target_id))
            OR (m.target_type='service' AND EXISTS (SELECT 1 FROM services WHERE id=m.target_id))"""
        levels = {
            r["confidence"]: r["total"]
            for r in c.execute("""
                SELECT confidence, COUNT(*) AS total
            """ + existing + " GROUP BY confidence")
        }

        matched = c.execute("""
            SELECT COUNT(*) FROM (
                SELECT target_type, target_id
            """ + existing + """
                GROUP BY target_type, target_id
            )
        """).fetchone()[0]

    return {
        "snapshot_utc": meta["snapshot_utc"],
        "migration": meta.get("migration"),
        "historical_matches": True,
        "spots": spots,
        "services": services,
        "matched_places": matched,
        "confidence": levels
    }


@router.get("/api/vsf/places")
def places(
    q: str = "",
    kind: str = "all",
    confidence: str = "medium",
    scope: str = "matched",
    sort: str = "quality",
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0)
):
    if kind not in ("all", "spot", "service"):
        raise HTTPException(400, "Invalid kind")

    levels = {
        "high": ("high",),
        "medium": ("high", "medium"),
        "all": ("high", "medium", "low")
    }

    if confidence not in levels:
        raise HTTPException(400, "Invalid confidence")

    selected = levels[confidence]
    placeholders = ",".join("?" for _ in selected)

    with closing(connect("vsf_spots.db")) as c:
        c.execute(
            "ATTACH DATABASE ? AS matching",
            ((DATA / "matching.db").resolve().as_uri()
             + "?mode=ro",)
        )

        parts = []
        modern = vsf.modern(c)
        price = "pricing_type" if modern else "CASE WHEN is_paid=1 THEN 'paid' ELSE 'unknown' END"
        access = "access_type,owner_spot_id" if modern else "'unknown' AS access_type,NULL AS owner_spot_id"

        if kind in ("all", "spot"):
            parts.append(f"""
                SELECT 'spot' AS target_type,
                    id, name, spot_type AS category,
                    lat, lon, {price} AS pricing_type,charge,
                    NULL AS access_type, NULL AS owner_spot_id
                FROM spots
            """)

        if kind in ("all", "service"):
            parts.append(f"""
                SELECT 'service' AS target_type,
                    id, name, service_type AS category,
                    lat, lon, {price} AS pricing_type,charge,{access}
                FROM services
            """)

        union = " UNION ALL ".join(parts)

        filters = ["1=1"]
        params = list(selected)

        if scope == "matched":
            filters.append("COALESCE(m.documents,0)>0")
        elif scope == "zone":
            filters.append("""
                p.lat BETWEEN 48.0 AND 49.0
                AND p.lon BETWEEN -3.8 AND -1.9
            """)
        elif scope != "all":
            raise HTTPException(400, "Invalid scope")

        if q.strip():
            if q.strip().isdigit():
                filters.append("(p.id=? OR p.name LIKE ?)")
                params.extend([
                    int(q.strip()), "%" + q.strip() + "%"
                ])
            else:
                text = q.strip()
                category = "Accueil privé" if text.lower() == "hosted stopover" else text
                filters.append("(p.name LIKE ? OR p.category LIKE ?)")
                params.extend(["%" + text + "%", "%" + category + "%"])

        where = " AND ".join(filters)

        orders = {
            "quality": """
                high_count DESC, medium_count DESC,
                best_score DESC, documents DESC
            """,
            "documents": "documents DESC, best_score DESC",
            "name": "p.name COLLATE NOCASE ASC"
        }

        order = orders.get(sort, orders["quality"])

        base = f"""
            WITH p AS ({union}),
            m AS (
                SELECT target_type, target_id,
                    COUNT(*) AS documents,
                    SUM(CASE WHEN confidence='high'
                        THEN 1 ELSE 0 END) AS high_count,
                    SUM(CASE WHEN confidence='medium'
                        THEN 1 ELSE 0 END) AS medium_count,
                    SUM(CASE WHEN confidence='low'
                        THEN 1 ELSE 0 END) AS low_count,
                    MAX(score) AS best_score
                FROM matching.matches
                WHERE confidence IN ({placeholders})
                GROUP BY target_type, target_id
            )
            SELECT p.*,
                COALESCE(m.documents,0) AS documents,
                COALESCE(m.high_count,0) AS high_count,
                COALESCE(m.medium_count,0) AS medium_count,
                COALESCE(m.low_count,0) AS low_count,
                COALESCE(m.best_score,0) AS best_score
            FROM p
            LEFT JOIN m
                ON m.target_type=p.target_type
                AND m.target_id=p.id
            WHERE {where}
        """

        total = c.execute(
            "SELECT COUNT(*) FROM (" + base + ")",
            params
        ).fetchone()[0]

        rows = c.execute(
            base + " ORDER BY " + order
            + ", p.target_type, p.id LIMIT ? OFFSET ?",
            params + [limit, offset]
        ).fetchall()

        discoveries = discovery_index()
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "places": [dict(r, discoveries=discoveries.get((r["target_type"],r["id"]), {})) for r in rows]
        }


@router.get("/api/vsf/place/{kind}/{place_id}")
def place_detail(kind: str, place_id: int):
    tables = {"spot": "spots", "service": "services"}

    if kind not in tables:
        raise HTTPException(400, "Invalid kind")

    table = tables[kind]

    with closing(connect("vsf_spots.db")) as c:
        row = c.execute(
            f"SELECT * FROM {table} WHERE id=?",
            (place_id,)
        ).fetchone()

        if row is None:
            decision = vsf.retirement(c, kind, place_id)
            if decision:
                raise HTTPException(410, decision)
            raise HTTPException(404, "Place not found")

        place = vsf.normalize_place(row, kind)

        related = []

        if kind == "spot":
            related = vsf.services_for_spot(c, place_id)

    with closing(connect("matching.db")) as c:
        matches = []

        for row in c.execute("""
            SELECT * FROM matches
            WHERE target_type=? AND target_id=?
            ORDER BY score DESC, document_id
        """, (kind, place_id)):
            item = dict(row)
            item["reasons"] = parse_json(
                item.pop("reasons_json", ""), []
            )
            matches.append(item)

    return {
        "kind": kind,
        "discoveries": discovery_index().get((kind, place_id), {}),
        "historical_matches": True,
        "place": place,
        "matches": matches,
        "related_services": related
    }


@router.get("/api/vsf/document/{document_id}")
def document(document_id: int):
    with closing(connect("documents.db")) as c:
        row = c.execute("""
            SELECT id, document_json
            FROM documents WHERE id=?
        """, (document_id,)).fetchone()

        if row is None:
            raise HTTPException(404, "Document not found")

        doc = parse_json(row["document_json"], {})
        doc["id"] = document_id

        return doc
