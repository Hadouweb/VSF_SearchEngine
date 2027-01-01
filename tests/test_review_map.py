import unittest
from unittest.mock import patch

from fastapi import HTTPException, Request
from api.main import review_map, review_assets


def local_request(host="127.0.0.1:8017", client="127.0.0.1", site="same-origin", header="map"):
    return Request({"type": "http", "method": "GET", "scheme": "http", "path": "/api/vsf/fond",
                    "query_string": b"", "client": (client, 55555), "headers": [
                        (b"host", host.encode()), (b"sec-fetch-site", site.encode()),
                        (b"x-vsf-review", header.encode())]})


class MapTests(unittest.TestCase):
    def test_local_key_no_cache(self):
        with patch.dict("os.environ", {"MAPTILER_API_KEY":"browser-test","VITE_MAPTILER_API_KEY":""}):
            response = review_map(local_request())
            self.assertEqual(response.body, b"browser-test")
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.headers["cross-origin-resource-policy"], "same-origin")

    def test_refuse_nonlocal_or_cross_origin(self):
        for options in ({"client":"192.0.2.2"}, {"host":"example.com"}, {"site":"cross-site"},
                        {"site":"same-site"}, {"header":""}):
            with self.subTest(options=options), self.assertRaises(HTTPException) as exc:
                review_map(local_request(**options))
            self.assertEqual(exc.exception.status_code, 403)

    def test_local_files_are_not_assets(self):
        for name in ("../data/revue/docker.json", "sdk/../docker.json", "maptiler.js.map"):
            with self.assertRaises(HTTPException) as exc:
                review_assets(name)
            self.assertEqual(exc.exception.status_code, 404)


    def test_asset_graph(self):
        import re
        from pathlib import Path
        from api.main import ROOT, app
        allowed = {"/", "/vsf", "/vsf/revue", "/api/vsf/revue", "/api/vsf/fond",
                   "/api/vsf/datatourisme/{uuid}", "/api/documents/{document_id}",
                   "/api/documents/{document_id}/raw", "/api/search", "/static/{asset:path}",
                   "/api/osm/bretagne/dossier/{gid}", "/api/vsf/rapprochement"}
        from fastapi.routing import APIRoute
        from api.main import vsf_router, osm_router
        routes = [*app.routes, *vsf_router.routes, *osm_router.routes]
        self.assertEqual({r.path for r in routes if isinstance(r, APIRoute)}, allowed)
        self.assertEqual({r.path for r in routes if isinstance(r, APIRoute) and "POST" in r.methods},
                         {"/api/vsf/rapprochement"})
        self.assertIn("/api/vsf/revue", app.openapi()["paths"])
        for asset in (ROOT / "frontend").iterdir():
            if asset.suffix not in (".html", ".js", ".css"):
                continue
            for name in re.findall(r'(?:/static/|from "\./)([\w.-]+)', asset.read_text(encoding="utf-8")):
                if name not in ("maptiler.css", "maptiler.js"):
                    self.assertTrue(Path(review_assets(name).path).is_file(), name)

    def test_unknown_section_is_not_an_export(self):
        from api.vsf_routes import local_review
        with self.assertRaises(HTTPException) as exc:
            local_review("unknown")
        self.assertEqual(exc.exception.status_code, 404)
