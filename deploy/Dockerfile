FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DISCOVERY_READONLY=1 DISCOVERY_CAPTURE=/cache/production.json
RUN pip install --no-cache-dir fastapi uvicorn requests pyyaml beautifulsoup4 lxml tzdata "psycopg[binary]==3.3.11"
COPY --chown=65532:65532 . .
RUN python -c "import api.main, matching.discoveries"
USER 65532:65532
CMD ["uvicorn","api.main:app","--host","0.0.0.0","--port","8017","--no-proxy-headers","--no-access-log"]
