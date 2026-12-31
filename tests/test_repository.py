import unittest
from contextlib import closing, nullcontext
from unittest.mock import patch

from crawler import scheduler
from storage import document_repository as repo
from storage.database import SCHEMA
from tests.pg import fixture


class RepositoryTests(unittest.TestCase):
    def test_storage_and_versions(self):
        with closing(fixture()) as db, patch.object(repo, "get_connection", return_value=nullcontext(db)), \
                patch.object(scheduler, "get_connection", return_value=nullcontext(db)):
            db.execute(SCHEMA)
            url = "https://example.org/doc"
            scheduler.register_external_domains(["example.org", "example.org"])
            scheduler.register_url(url, "example.org")
            scheduler.mark_checked(url, "processed", 200)
            self.assertEqual(scheduler.get_url_state(url)["http_status"], 200)
            doc = dict(url=url, domain="example.org", full_content="Été", text_hash="one",
                       links=[dict(target_url=url)]*2, images=[dict(image_url=url)]*2)
            ident = repo.save_document(doc)
            self.assertEqual(repo.save_document(dict(doc, text_hash="two")), ident)
            self.assertEqual(repo.get_document(ident)["full_content"], "Été")
            self.assertEqual([r["id"] for r in repo.iter_documents(1)], [ident])
            for table in ("document_versions", "document_links", "document_images"):
                self.assertEqual(db.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"], 1)
