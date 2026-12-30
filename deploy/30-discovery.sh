# Sourced by the official PostgreSQL entrypoint only on an empty data volume.
(
    set -eu
    export DISCOVERY_SECRET
    DISCOVERY_SECRET=$(cat /run/secrets/discovery_app)
    test -n "$DISCOVERY_SECRET"
    psql --username "$POSTGRES_USER" --dbname discovery --set ON_ERROR_STOP=1 <<'SQL'
BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS unaccent;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE discovery FROM PUBLIC;
\getenv pass DISCOVERY_SECRET
CREATE ROLE discovery_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'pass';
GRANT CONNECT ON DATABASE discovery TO discovery_app;
CREATE SCHEMA discovery AUTHORIZATION discovery_app;
ALTER ROLE discovery_app IN DATABASE discovery SET search_path = discovery, public;
COMMIT;
SQL
)
