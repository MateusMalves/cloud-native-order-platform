#!/usr/bin/env bash
# backup.sh — dump the PostgreSQL database to a timestamped, gzipped file
# and rotate old backups. No credentials are hardcoded.
#
# Two modes:
#   1. DATABASE_URL set   -> pg_dump "$DATABASE_URL" (needs pg_dump locally)
#   2. otherwise          -> docker compose exec into the db service
#
# Usage:   scripts/backup.sh
# Env:     DATABASE_URL     e.g. postgresql://user:pass@localhost:5432/orders
#          BACKUP_DIR       default ./backups
#          RETENTION_DAYS   default 7 (backups older than this are deleted)
#          DB_SERVICE       compose service name, default postgres
#          POSTGRES_USER    default orders     (compose mode, matches docker-compose.yml)
#          POSTGRES_DB      default orders     (compose mode)
#          COMPOSE_FILE     optional explicit compose file path
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
DB_SERVICE="${DB_SERVICE:-postgres}"
POSTGRES_USER="${POSTGRES_USER:-orders}"
POSTGRES_DB="${POSTGRES_DB:-orders}"

log() { printf '[backup] %s\n' "$*"; }
fail() { printf '[backup] ERROR: %s\n' "$*" >&2; exit 1; }

mkdir -p "$BACKUP_DIR"
timestamp="$(date +%Y%m%d-%H%M%S)"
target="${BACKUP_DIR}/orders-${timestamp}.sql.gz"
tmp_target="${target}.tmp"
trap 'rm -f "$tmp_target"' EXIT

if [[ -n "${DATABASE_URL:-}" ]]; then
  command -v pg_dump >/dev/null 2>&1 || fail "pg_dump is required when DATABASE_URL is set"
  log "dumping via DATABASE_URL -> ${target}"
  pg_dump --no-owner --no-privileges "$DATABASE_URL" | gzip -9 > "$tmp_target"
else
  command -v docker >/dev/null 2>&1 || fail "docker is required (or set DATABASE_URL)"
  compose_args=()
  [[ -n "${COMPOSE_FILE:-}" ]] && compose_args=(-f "$COMPOSE_FILE")
  log "dumping via 'docker compose exec ${DB_SERVICE}' (db=${POSTGRES_DB}) -> ${target}"
  docker compose "${compose_args[@]}" exec -T "$DB_SERVICE" \
    pg_dump --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB" \
    | gzip -9 > "$tmp_target"
fi

# A backup that is empty or not valid gzip is worse than no backup: verify
# before publishing it under its final name.
[[ -s "$tmp_target" ]] || fail "dump produced an empty file"
gzip -t "$tmp_target" || fail "dump is not a valid gzip file"
mv "$tmp_target" "$target"
trap - EXIT
log "backup written: ${target} ($(du -h "$target" | cut -f1))"

# Rotation: delete our own dumps older than RETENTION_DAYS.
if [[ "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  deleted="$(find "$BACKUP_DIR" -maxdepth 1 -name 'orders-*.sql.gz' -type f \
    -mtime "+${RETENTION_DAYS}" -print -delete | wc -l)"
  log "rotation: removed ${deleted} backup(s) older than ${RETENTION_DAYS} day(s)"
else
  fail "RETENTION_DAYS must be a non-negative integer, got '${RETENTION_DAYS}'"
fi
