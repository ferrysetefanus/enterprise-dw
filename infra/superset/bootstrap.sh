#!/bin/bash
# Idempotent Superset bootstrap: migrate metadata, create the local admin,
# initialise permissions, and register the NovaRetail DW database connection.
set -euo pipefail

ADMIN_USER="${SUPERSET_ADMIN_USER:-admin}"
ADMIN_PASSWORD="${SUPERSET_ADMIN_PASSWORD:-admin}"
ADMIN_EMAIL="${SUPERSET_ADMIN_EMAIL:-admin@novaretail.local}"

echo "[superset-bootstrap] Upgrading metadata database"
superset db upgrade

echo "[superset-bootstrap] Initialising Superset roles and permissions"
superset init

if superset fab list-users 2>/dev/null | grep -qE "^username: ${ADMIN_USER}$|, username: ${ADMIN_USER},|username: ${ADMIN_USER},"; then
  echo "[superset-bootstrap] Admin user ${ADMIN_USER} already exists"
else
  echo "[superset-bootstrap] Creating admin user ${ADMIN_USER}"
  superset fab create-admin \
    --username "${ADMIN_USER}" \
    --firstname NovaRetail \
    --lastname Admin \
    --email "${ADMIN_EMAIL}" \
    --password "${ADMIN_PASSWORD}"
fi

echo "[superset-bootstrap] Registering NovaRetail DW connection"
python /app/init_superset.py

echo "[superset-bootstrap] Starting Superset web server"
exec /usr/bin/run-server.sh
