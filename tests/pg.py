"""Local SQL fixtures. Closing without committing discards all test data."""
import os
import unittest

from storage.discovery import connection


def fixture():
    if os.getenv("DISCOVERY_TEST_POSTGIS") != "1":
        raise unittest.SkipTest("Activer la base PostGIS locale de test")
    if os.environ.get("DISCOVERY_PG_HOST", "127.0.0.1") not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("PostGIS de test local requis")
    return connection("discovery_tests", mappings=True)
