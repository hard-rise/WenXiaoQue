#!/bin/sh
# Run as the deployment operator from this checkout; never copy a MySQL data directory.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
dc() { docker compose --env-file .env.cloud -f deploy/compose.yaml "$@"; }
running="$(dc ps --services --status running)"
restart_services() {
  for service in api worker scheduler web; do
    if printf '%s\n' "$running" | grep -qx "$service"; then dc start "$service"; fi
  done
}
trap restart_services EXIT
# API pause freezes user changes; worker SIGTERM waits for its current task to finish.
dc stop web scheduler api worker
dc run --rm --no-deps api python backend/manage.py rotate_backups \
  --directory /app/backups --key-file /app/runtime/private/backup.key
printf '%s\n' 'Local encrypted copies are ready. Transfer only *.enc to your chosen offsite storage.'
