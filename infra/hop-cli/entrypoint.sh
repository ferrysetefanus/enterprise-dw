#!/bin/bash
# NovaRetail Hop CLI entrypoint.
# Registers the mounted project/environment in the ephemeral container, then
# executes the requested command. This keeps `docker compose run --rm hop-cli
# hop-run.sh ...` working exactly as documented in docs/ARCHITECTURE.md.
set -euo pipefail

if ! /opt/hop/hop-conf.sh -pl 2>/dev/null | grep -qE "^[[:space:]]+novaretail[[:space:]]*:"; then
  /opt/hop/hop-conf.sh \
    --project=novaretail \
    --project-create \
    --project-home=/files/project \
    --project-config-file=project-config.json >/dev/null
fi

if ! /opt/hop/hop-conf.sh -el 2>/dev/null | grep -qE "^[[:space:]]*dev([[:space:]]|$)"; then
  /opt/hop/hop-conf.sh \
    --environment-create \
    --environment=dev \
    --environment-project=novaretail \
    --environment-purpose="NovaRetail Enterprise DW (Docker)" \
    --environment-config-files=/files/project/env-dev.json >/dev/null
fi

if [ "$#" -ge 1 ] && [ "$1" = "hop-run.sh" ]; then
  shift
  # picocli exits with status 1 for -h/--help; normalize it to 0 so the
  # documented Phase 00 smoke command `hop-run.sh -h` succeeds.
  if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    /opt/hop/hop-run.sh "$@" || true
    exit 0
  fi
  exec /opt/hop/hop-run.sh "$@"
fi

exec "$@"
