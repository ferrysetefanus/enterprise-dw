#!/bin/bash
#
# Registers the mounted Apache Hop project/environment inside the short-lived
# apache/hop CLI container, then executes the command supplied by Compose.
# This keeps `docker compose run --rm hop-cli hop-run.sh ...` self-contained.
#
set -euo pipefail

HOP_HOME="${DEPLOYMENT_PATH:-/opt/hop}"

if [ -n "${HOP_PROJECT_FOLDER:-}" ] && [ -n "${HOP_PROJECT_NAME:-}" ]; then
  if ! "${HOP_HOME}/hop-conf.sh" -pl 2>/dev/null | grep -q -E "^  ${HOP_PROJECT_NAME} :"; then
    echo "[hop-cli-entrypoint] Registering project ${HOP_PROJECT_NAME} -> ${HOP_PROJECT_FOLDER}"
    "${HOP_HOME}/hop-conf.sh" \
      --project="${HOP_PROJECT_NAME}" \
      --project-create \
      --project-home="${HOP_PROJECT_FOLDER}" \
      --project-config-file="${HOP_PROJECT_CONFIG_FILE_NAME:-project-config.json}"
  fi

  if [ -n "${HOP_ENVIRONMENT_CONFIG_FILE_NAME_PATHS:-}" ]; then
    if [ -z "${HOP_ENVIRONMENT_NAME:-}" ]; then
      echo "[hop-cli-entrypoint] HOP_ENVIRONMENT_NAME is required when environment config files are set" >&2
      exit 9
    fi
    if ! "${HOP_HOME}/hop-conf.sh" -el 2>/dev/null | grep -q -E -x "^  ${HOP_ENVIRONMENT_NAME}$"; then
      echo "[hop-cli-entrypoint] Registering environment ${HOP_ENVIRONMENT_NAME}"
      "${HOP_HOME}/hop-conf.sh" \
        --environment="${HOP_ENVIRONMENT_NAME}" \
        --environment-create \
        --environment-project="${HOP_PROJECT_NAME}" \
        --environment-purpose="Development" \
        --environment-config-files="${HOP_ENVIRONMENT_CONFIG_FILE_NAME_PATHS}"
    fi
  fi
fi

exec "$@"
