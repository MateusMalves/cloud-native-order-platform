#!/usr/bin/env bash
# healthcheck.sh — wait until the app answers /health, /ready and /metrics.
#
# Usage:   scripts/healthcheck.sh
# Env:     BASE_URL      default http://localhost:8000
#          RETRIES       default 30 (attempts per endpoint)
#          RETRY_DELAY   default 2  (seconds between attempts)
#          CURL_TIMEOUT  default 5  (seconds per request)
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
BASE_URL="${BASE_URL%/}"
RETRIES="${RETRIES:-30}"
RETRY_DELAY="${RETRY_DELAY:-2}"
CURL_TIMEOUT="${CURL_TIMEOUT:-5}"

log() { printf '[healthcheck] %s\n' "$*"; }
fail() { printf '[healthcheck] ERROR: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || fail "curl is required but not installed"

# check_endpoint <path> [required-substring]
check_endpoint() {
  local path="$1" needle="${2:-}" attempt body http_code
  for ((attempt = 1; attempt <= RETRIES; attempt++)); do
    body="$(mktemp)"
    http_code="$(curl -sS -m "$CURL_TIMEOUT" -o "$body" -w '%{http_code}' \
      "${BASE_URL}${path}" 2>/dev/null || true)"
    [[ -n "$http_code" ]] || http_code="000"
    if [[ "$http_code" == "200" ]] && { [[ -z "$needle" ]] || grep -q -- "$needle" "$body"; }; then
      log "OK ${path} (HTTP 200, attempt ${attempt}/${RETRIES})"
      rm -f "$body"
      return 0
    fi
    rm -f "$body"
    if ((attempt < RETRIES)); then
      log "waiting for ${path} (HTTP ${http_code}, attempt ${attempt}/${RETRIES})..."
      sleep "$RETRY_DELAY"
    fi
  done
  fail "${path} did not return HTTP 200 after ${RETRIES} attempts (last HTTP ${http_code})"
}

log "checking ${BASE_URL}"
check_endpoint "/health"
check_endpoint "/ready"
# Prometheus exposition format: at least one HELP/TYPE or sample line.
check_endpoint "/metrics" "#"
log "all endpoints healthy"
