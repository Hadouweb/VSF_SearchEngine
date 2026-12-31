import os
import unittest
import requests

BASE_URL = "http://127.0.0.1:9998"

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


TESTS = [
    ("/tika", "text/plain"),
    ("/tika", "text/html"),
    ("/tika", "application/json"),
    ("/rmeta", "application/json"),
    ("/rmeta/text", "application/json"),
    ("/rmeta/html", "application/json"),
    ("/meta", "application/json")
]


@unittest.skipUnless(os.getenv("DISCOVERY_TEST_TIKA") == "1", "Tika local optionnel")
class TikaEndpoints(unittest.TestCase):
    def test_document(self):
        for endpoint, accept in TESTS:
            with self.subTest(endpoint=endpoint, accept=accept):
                response = requests.put(BASE_URL + endpoint, data=HTML, timeout=30,
                                        headers={"Content-Type": "text/html; charset=UTF-8", "Accept": accept})
                response.raise_for_status()
                self.assertTrue(response.content)
