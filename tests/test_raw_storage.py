"""Exercise the actual raw archive implementation without touching private evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from storage import raw_storage


class RawStorageTests(unittest.TestCase):
    def test_round_trip_and_path_boundary(self):
        content = b"Document de test" * 100
        with TemporaryDirectory() as tmp, patch.multiple(
                raw_storage, ROOT=Path(tmp), RAW_DIR=Path(tmp)/"raw", RAW_CONFIG={"enabled": True}):
            first = raw_storage.save_raw_document(content, "text/html")
            second = raw_storage.save_raw_document(content, "text/html")
            self.assertTrue(second["already_exists"])
            self.assertEqual(first["raw_file_path"], second["raw_file_path"])
            self.assertEqual(raw_storage.load_raw_document(first["raw_file_path"]), content)
            with self.assertRaises(ValueError):
                raw_storage.load_raw_document("raw/../outside.gz")

    def test_disabled_storage(self):
        with patch.object(raw_storage, "RAW_CONFIG", {"enabled": False}):
            result = raw_storage.save_raw_document(b"test")
            self.assertFalse(result["stored"])
            self.assertIsNone(result["raw_file_path"])
