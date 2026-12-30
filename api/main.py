from contextlib import asynccontextmanager
from pathlib import Path
import os
import gzip

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, RedirectResponse, JSONResponse
from urllib.parse import urlencode

from storage.database import get_statistics
from storage.document_repository import get_document
from search.search_engine import search_documents


ROOT = Path(__file__).resolve().parents[1]

@asynccontextmanager
async def lifespan(app):
    from api.vsf_routes import prepare_depart
    prepare_depart()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Découvertes VSF",
    version="0.1.0"
)

@app.get("/static/{asset:path}", include_in_schema=False)
def review_assets(asset: str):
    if asset in {"maptiler.js", "maptiler.css"}:
        path = ROOT / "data/revue/sdk" / asset
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)
    if asset not in {"dossiers.js", "dossiers.css", "revue.js", "revue.css", "fiche.js", "fiche.css", "vsf-logo.png", "pictos.js",
                     "propositions.js", "voisinage.js", "voisinage.css", "ia.js", "ia.css", "tarifs.js", "tarifs.css",
                     "fiabilite.js", "fiabilite.css", "nouveautes-dt.js"}:
        raise HTTPException(404)
    return FileResponse(ROOT / "frontend" / asset)


@app.get("/api/vsf/fond", include_in_schema=False)
def review_map(request: Request):
    local = (request.client and request.client.host in {"127.0.0.1", "::1"}
             and request.url.hostname in {"127.0.0.1", "localhost", "::1"})
    discovery = (os.getenv("DISCOVERY_READONLY") == "1"
                 and request.url.hostname == "discovery.vanspotfinder.com"
                 and request.headers.get("x-forwarded-proto") == "https")
    if (not (local or discovery)
            or request.headers.get("sec-fetch-site") != "same-origin"
            or request.headers.get("x-vsf-review") != "map"):
        raise HTTPException(403)
    key = os.getenv("VITE_MAPTILER_API_KEY") or os.getenv("MAPTILER_API_KEY", "")
    return Response(content=key.strip(), media_type="text/plain",
                    headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin"})


@app.get("/", include_in_schema=False)
@app.get("/vsf", include_in_schema=False)
@app.get("/vsf/carte", include_in_schema=False)
@app.get("/vsf/osm", include_in_schema=False)
def home(request: Request):
    query = request.query_params
    fields = {k: query[k] for k in ("groupe","type","spot","service","q") if query.get(k)}
    if "spot" in fields or "service" in fields:
        fields.pop("q", None)
    if request.url.path == "/vsf/carte":
        kind, _, key = query.get("focus","").partition(":")
        if kind in ("spot","service","doc") and key.isdecimal():
            fields = {"groupe" if kind=="doc" else kind: key}
    if request.url.path == "/vsf/osm" and not fields.get("q","").lower().startswith(("spot ","service ","g")):
        fields.pop("q", None)
    if query.get("document","").isdecimal():
        fields = {"document":query["document"]}
    return RedirectResponse("/vsf/revue" + ("?" + urlencode(fields) if fields else ""))


@app.get("/api/stats")
def statistics():

    return get_statistics()


@app.get("/api/search")
def search(
    q: str = "",
    language: str | None = None,
    document_type: str | None = None,
    domain: str | None = None,
    category: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    family: str = "document",
    lat: float | None = Query(None, ge=-90, le=90),
    lon: float | None = Query(None, ge=-180, le=180),
    radius: int = Query(500, ge=1, le=100000)
):
    from storage import discovery
    if family == "dossier":
        if (lat is None) != (lon is None):
            raise HTTPException(422, "Coordonnées incomplètes")
        if not discovery.enabled():
            raise HTTPException(503, "PostGIS en attente")
        from api.vsf_routes import local_review
        local_review("dossiers")
        center = None if lat is None else (lat,lon,radius)
        return JSONResponse(discovery.find("dossier",q,limit,offset,center=center),
                            headers={"Cache-Control":"no-store"})
    if family != "document":
        raise HTTPException(422,"Collection inconnue")
    return search_documents(
        query=q,
        language=language,
        document_type=document_type,
        domain=domain,
        category=category,
        limit=limit,
        offset=offset
    )


@app.get("/api/documents/{document_id}")
def document(document_id: int):

    doc = get_document(document_id)

    if doc is None:
        raise HTTPException(404, "Document not found")

    return doc


@app.get("/api/documents/{document_id}/raw")
def raw_document(document_id: int):

    doc = get_document(document_id)

    if not doc or not doc.get("raw_file_path"):
        raise HTTPException(404, "Original unavailable")

    path = (ROOT / doc["raw_file_path"]).resolve()

    if not path.is_relative_to(
        (ROOT / "data/raw").resolve()
    ):
        raise HTTPException(403, "Invalid path")

    if not path.is_file():
        raise HTTPException(404, "Original unavailable")

    with gzip.open(path, "rb") as f:
        content = f.read()

    extensions = {
        "html": "html",
        "pdf": "pdf",
        "json": "json",
        "xml": "xml"
    }

    ext = extensions.get(
        doc.get("document_type"), "bin"
    )

    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition":
                f'attachment; filename="document-{document_id}.{ext}"',
            "X-Content-Type-Options": "nosniff"
        }
    )
from api.vsf_routes import router as vsf_router
app.include_router(vsf_router)
from osm_bretagne.routes import router as osm_router
app.include_router(osm_router)
