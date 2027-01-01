import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from api import vsf_routes
from scripts.mairies22 import compare, load_pages, candidates, signals


class MunicipalBatch(unittest.TestCase):
    def setUp(self):
        self.manifest = dict(communes=[dict(code_insee="22001", commune="Ville")],
                             sites=[dict(domain="test.fr", origins=[dict(role="mairie", code="22001")])])
        self.page = dict(event="page", domain="test.fr", at="2026-12-30", title="Aire", kind="html",
                         url="https://test.fr/aire", sha256="0"*64,
                         excerpts=[dict(page=1, excerpt="Deux places pour camping-cars")])
        self.end = dict(event="done", domain="test.fr", reason="quota", remaining=1)
        self.notes = {self.page["url"]: dict(reason="Lieu documenté", sha256="0"*64)}

    def test_import_idempotent(self):
        first = load_pages(self.manifest, [self.page, self.end], self.notes)
        repeated = load_pages(self.manifest, [self.page, self.page, self.end], self.notes)
        self.assertEqual(first, repeated)
        self.assertEqual(first[2], 1)
        self.assertEqual(first[1]["22001"]["pending"], 1)

    def test_reject_stale_or_outside(self):
        for p in (dict(self.page, sha256="a"*64), dict(self.page, url="https://other.fr/"),
                  dict(self.page, url="javascript:alert(1)")):
            with self.assertRaises(ValueError):
                load_pages(self.manifest, [p, self.end], self.notes)

    def test_not_a_camper(self):
        self.page["excerpts"][0]["excerpt"] = "Camping Cardreux"
        pages, _, _ = load_pages(self.manifest, [self.page, self.end], {})
        self.assertFalse(next(iter(pages.values()))["priority"])

    def test_values(self):
        self.assertEqual(compare("Capacité", "4", {"capacity":"4"})[1], "Concordance")
        self.assertEqual(compare("Tarif daté", "9 €", {"charge":"11 €"})[1], "Historique")
        self.assertEqual(compare("Capacité", "4", {"capacity":"6"})[1], "Écart à examiner")
        self.assertEqual(compare("Durée maximale", "72 heures", {"maxstay":None})[1], "À compléter")

    def test_extract_context(self):
        hits = list(signals([dict(excerpt="4 emplacements spécifiques camping-cars et 12 places voitures"),
                             dict(excerpt="Durée maximum de stationnement sur l’aire de 72 heures.")]))
        self.assertEqual([x["index"] for x in hits], [0, 1])
        self.assertNotIn("12", hits[0]["value"])

    def test_proximity(self):
        case = dict(name="Aire municipale", gps=[48.2, -2.7])
        near = dict(ref="VSF", id=1, name="Parking", lat=48.2, lon=-2.7)
        self.assertEqual([x["id"] for x in candidates(case, [near, dict(near,id=2,lat=49)], None)], [1])

    def test_routes(self):
        self.assertEqual(vsf_routes.review_page().path.name, "revue.html")
        self.assertEqual(vsf_routes.review_page("mairies22").path.name, "mairies.html")
        with tempfile.TemporaryDirectory() as tmp, patch.object(vsf_routes, "ROOT", Path(tmp)):
            with self.assertRaises(HTTPException):
                vsf_routes.local_review("mairies22")
            path = Path(tmp)/"data"/"mairies22.json"
            path.parent.mkdir()
            path.write_bytes(b"{}")
            self.assertEqual(vsf_routes.local_review("mairies22").path, path)
