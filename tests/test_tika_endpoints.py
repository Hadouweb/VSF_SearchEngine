import os
import unittest
from extraction.tika_extractor import TIKA_URL, extract_document


HTML = """
<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="utf-8">
    <title>Parking camping-car de Lanleff</title>
    <meta name="author" content="Office de tourisme">
    <meta name="description" content="Aire de stationnement">
</head>
<body>
    <main>
        <h1>Parking camping-car de Lanleff</h1>
        <p>Parking gratuit accessible toute l'annee.</p>
        <p>Point d'eau potable et toilettes publiques.</p>
    </main>
</body>
</html>
""".encode("utf-8")


@unittest.skipUnless(os.getenv("DISCOVERY_TEST_TIKA") == "1", "Tika local optionnel")
class TikaEndpoints(unittest.TestCase):
    def test_document(self):
        self.assertEqual(TIKA_URL, "http://127.0.0.1:9998")
        result = extract_document(HTML, "text/html; charset=UTF-8")
        self.assertTrue(result["success"], result["error"])
        self.assertIn("Parking gratuit", result["content"])
        self.assertIn("Lanleff", result["title"])
        self.assertEqual(result["raw_size_bytes"], len(HTML))
