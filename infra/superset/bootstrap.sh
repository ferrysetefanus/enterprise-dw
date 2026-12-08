#!/usr/bin/env bash
# =============================================================================
# NovaRetail Superset bootstrap
#  1. upgrade the Superset metadata database
#  2. create the admin/admin user (idempotent)
#  3. run `superset init`
#  4. register the `NovaRetail DW (PostgreSQL)` connection
#  5. start the Superset web server
# =============================================================================
set -euo pipefail

ADMIN_USER="${SUPERSET_ADMIN_USER:-admin}"
ADMIN_PASSWORD="${SUPERSET_ADMIN_PASSWORD:-admin}"
ADMIN_EMAIL="${SUPERSET_ADMIN_EMAIL:-admin@novaretail.local}"
DW_URI="${DW_URI:-postgresql+psycopg2://dw_user:dw_pass@pg-dw:5432/novaretail_dw}"

echo "[bootstrap] Upgrading Superset metadata database..."
superset db upgrade

echo "[bootstrap] Ensuring admin user '${ADMIN_USER}' exists..."
superset fab create-admin \
  --username "${ADMIN_USER}" \
  --firstname "NovaRetail" \
  --lastname "Admin" \
  --email "${ADMIN_EMAIL}" \
  --password "${ADMIN_PASSWORD}" >/dev/null 2>&1 || true

echo "[bootstrap] Running superset init..."
superset init

echo "[bootstrap] Registering database connection 'NovaRetail DW (PostgreSQL)'..."
superset set-database-uri \
  -d "NovaRetail DW (PostgreSQL)" \
  -u "${DW_URI}" >/dev/null 2>&1 || true

echo "[bootstrap] Starting Superset on port ${SUPERSET_PORT:-8088}..."
exec /usr/bin/run-server.sh
