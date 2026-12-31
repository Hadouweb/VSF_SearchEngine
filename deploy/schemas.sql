\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
  IF current_database() <> 'discovery' OR NOT EXISTS
    (SELECT 1 FROM pg_namespace WHERE nspname='discovery' AND nspowner='discovery_app'::regrole)
  THEN RAISE EXCEPTION 'Base Discovery requise';
  END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS corpus AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS osm AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS osm_source AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS vsf_reference AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS vsf_candidate AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS vsf_previous AUTHORIZATION discovery_app;
CREATE SCHEMA IF NOT EXISTS discovery_tests AUTHORIZATION discovery_app;
COMMIT;
