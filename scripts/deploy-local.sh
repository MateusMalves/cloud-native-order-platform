#!/usr/bin/env bash
# deploy-local.sh — build and start the whole stack locally with Docker
# Compose, then block until the app passes its healthcheck.
#
# Usage:   scripts/deploy-local.sh
# Env:     BASE_URL      default http://localhost:8000 (passed to healthcheck)
#          COMPOSE_FILE  optional explicit compose file path
#          NO_BUILD=1    skip image rebuild (faster restarts)
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "${script_dir}/.." && pwd)"
cd "$project_root"

log() { printf '[deploy-local] %s\n' "$*"; }
fail() { printf '[deploy-local] ERROR: %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "docker is required but not installed"
docker compose version >/dev/null 2>&1 || fail "docker compose v2 is required"

compose_args=()
if [[ -n "${COMPOSE_FILE:-}" ]]; then
  compose_args=(-f "$COMPOSE_FILE")
else
  found=""
  for candidate in compose.yaml compose.yml docker-compose.yaml docker-compose.yml; do
    if [[ -f "$candidate" ]]; then found="$candidate"; break; fi
  done
  [[ -n "$found" ]] || fail "no compose file found in ${project_root} (expected compose.yaml or docker-compose.yml)"
  log "using compose file: ${found}"
fi

up_args=(up -d)
if [[ "${NO_BUILD:-0}" != "1" ]]; then
  up_args+=(--build)
fi

log "starting stack: docker compose ${up_args[*]}"
docker compose "${compose_args[@]}" "${up_args[@]}"

log "waiting for the app to become healthy at ${BASE_URL} ..."
if ! BASE_URL="$BASE_URL" "${script_dir}/healthcheck.sh"; then
  log "healthcheck failed — recent app logs:"
  docker compose "${compose_args[@]}" logs --tail=50 app || true
  fail "stack started but the app did not become healthy"
fi

docker compose "${compose_args[@]}" ps
log "stack is up and healthy: ${BASE_URL}"
log "next steps: make smoke   # create a test order"
