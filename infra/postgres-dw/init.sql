-- =============================================================================
-- NovaRetail Data Warehouse (pg-dw / novaretail_dw)
-- Five-schema Kimball architecture: stg, dq, ods, dw, meta.
-- The container is initialised with POSTGRES_USER=dw_user, so this role owns
-- the database. Grants below keep the contract explicit and future-proof.
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS stg AUTHORIZATION dw_user;
CREATE SCHEMA IF NOT EXISTS dq  AUTHORIZATION dw_user;
CREATE SCHEMA IF NOT EXISTS ods AUTHORIZATION dw_user;
CREATE SCHEMA IF NOT EXISTS dw  AUTHORIZATION dw_user;
CREATE SCHEMA IF NOT EXISTS meta AUTHORIZATION dw_user;

GRANT USAGE, CREATE ON SCHEMA stg, dq, ods, dw, meta TO dw_user;
GRANT ALL PRIVILEGES ON DATABASE novaretail_dw TO dw_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA stg  GRANT ALL ON TABLES TO dw_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA dq   GRANT ALL ON TABLES TO dw_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA ods  GRANT ALL ON TABLES TO dw_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA dw   GRANT ALL ON TABLES TO dw_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA meta GRANT ALL ON TABLES TO dw_user;

-- Presentation-area queries should resolve unqualified names to dw first.
ALTER DATABASE novaretail_dw SET search_path TO dw, public;

-- Useful in later modules for MD5/SHA-256 row hashing and UUID helpers.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
