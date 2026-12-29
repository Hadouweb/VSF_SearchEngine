import json
import time
from pathlib import Path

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


results = []

for endpoint, accept in TESTS:

    print()
    print("=" * 70)
    print(f"ENDPOINT: {endpoint}")
    print(f"ACCEPT: {accept}")
    print("=" * 70)

    started = time.perf_counter()

    try:

        response = requests.put(
            BASE_URL + endpoint,
            data=HTML,
            headers={
                "Content-Type": "text/html; charset=UTF-8",
                "Accept": accept
            },
            timeout=30
        )

        duration = round(
            (time.perf_counter() - started) * 1000,
            2
        )

        print("HTTP STATUS:", response.status_code)
        print("CONTENT TYPE:", response.headers.get("Content-Type"))
        print("RESPONSE SIZE:", len(response.content))
        print("DURATION:", duration, "ms")

        try:
            body = response.json()
        except ValueError:
            body = response.text

        print()
        print("RESPONSE:")

        if isinstance(body, (dict, list)):
            print(json.dumps(body, indent=2, ensure_ascii=False))
        else:
            print(body)

        results.append({
            "endpoint": endpoint,
            "accept": accept,
            "status": response.status_code,
            "duration_ms": duration,
            "response_size": len(response.content),
            "response": body
        })

    except Exception as exc:

        print("ERROR:", str(exc))

        results.append({
            "endpoint": endpoint,
            "accept": accept,
            "error": str(exc)
        })


ROOT = Path(__file__).resolve().parents[1]

report = ROOT / "benchmarks/results/tika_endpoints.json"

report.parent.mkdir(parents=True, exist_ok=True)

report.write_text(
    json.dumps(results, indent=2, ensure_ascii=False),
    encoding="utf-8"
)

print()
print("=" * 70)
print("DIAGNOSTIC COMPLETED")
print("REPORT:", report)