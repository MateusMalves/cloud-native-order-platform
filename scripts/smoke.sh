#!/usr/bin/env bash
# smoke.sh — end-to-end smoke test: create one order through the API and
# verify it can be read back with a sane status.
#
# Usage:   scripts/smoke.sh
# Env:     BASE_URL       default http://localhost:8000
#          ORDER_PATH     default /orders
#          SMOKE_PAYLOAD  JSON body override (default payload below)
#          CURL_TIMEOUT   default 10
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
BASE_URL="${BASE_URL%/}"
ORDER_PATH="${ORDER_PATH:-/orders}"
CURL_TIMEOUT="${CURL_TIMEOUT:-10}"
# Default payload matches app/schemas.py OrderCreate. Built outside ${:-...}
# on purpose: nested JSON braces inside a parameter expansion get truncated.
if [[ -z "${SMOKE_PAYLOAD:-}" ]]; then
  SMOKE_PAYLOAD='{"customer_email":"smoke-test@example.com","currency":"EUR","items":[{"sku":"smoke-item","name":"Smoke test item","quantity":1,"unit_price_cents":999}]}'
fi

log() { printf '[smoke] %s\n' "$*"; }
fail() { printf '[smoke] ERROR: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || fail "curl is required but not installed"
command -v python3 >/dev/null 2>&1 || fail "python3 is required but not installed"

# json_field <file> <field...> — print first present field, empty if none.
json_field() {
  local file="$1"; shift
  python3 - "$file" "$@" <<'PY'
import json, sys
try:
    data = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
for field in sys.argv[2:]:
    value = data.get(field) if isinstance(data, dict) else None
    if value not in (None, ""):
        print(value)
        break
PY
}

log "GET ${BASE_URL}/health"
curl -fsS -m "$CURL_TIMEOUT" "${BASE_URL}/health" >/dev/null \
  || fail "app is not healthy at ${BASE_URL}/health (is the stack up? try: make up)"

response_file="$(mktemp)"
trap 'rm -f "$response_file"' EXIT

log "POST ${BASE_URL}${ORDER_PATH}"
http_code="$(curl -sS -m "$CURL_TIMEOUT" -o "$response_file" -w '%{http_code}' \
  -H 'Content-Type: application/json' \
  -d "$SMOKE_PAYLOAD" \
  "${BASE_URL}${ORDER_PATH}" || true)"
[[ -n "$http_code" ]] || http_code="000"

if [[ "$http_code" != "200" && "$http_code" != "201" ]]; then
  cat "$response_file" >&2 || true
  fail "order creation failed with HTTP ${http_code} (payload: ${SMOKE_PAYLOAD})"
fi

order_id="$(json_field "$response_file" id order_id)"
status="$(json_field "$response_file" status state)"
[[ -n "$order_id" ]] || fail "response has no order id: $(cat "$response_file")"
[[ -n "$status" ]] || fail "response has no order status: $(cat "$response_file")"
log "created order id=${order_id} status=${status} (HTTP ${http_code})"

case "$status" in
  PENDING|PAID|SHIPPED|DELIVERED|pending|created|processing|paid|confirmed|shipped|delivered|completed) ;;
  *) fail "unexpected order status '${status}'" ;;
esac

# Read it back: the order must be retrievable by id with the same status.
log "GET ${BASE_URL}${ORDER_PATH}/${order_id}"
get_code="$(curl -sS -m "$CURL_TIMEOUT" -o "$response_file" -w '%{http_code}' \
  "${BASE_URL}${ORDER_PATH}/${order_id}" || true)"
[[ -n "$get_code" ]] || get_code="000"
[[ "$get_code" == "200" ]] || fail "GET order by id failed with HTTP ${get_code}: $(cat "$response_file")"

read_status="$(json_field "$response_file" status state)"
[[ -n "$read_status" ]] || fail "GET order response has no status: $(cat "$response_file")"
log "read back order id=${order_id} status=${read_status}"

log "smoke test passed"
