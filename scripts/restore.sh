#!/usr/bin/env bash
# Restore a backup created by scripts/backup.sh. This REPLACES current data.
#
#   ./scripts/restore.sh backups/20260101T000000Z
set -euo pipefail

cd "$(dirname "$0")/.."
SOURCE="${1:?Usage: $0 <backup-directory>}"
[[ -f "$SOURCE/database.dump" && -f "$SOURCE/storage.tar.gz" ]] || { echo "Missing backup files in $SOURCE" >&2; exit 1; }

read -r -p "This replaces the current database and documents. Type 'restore' to continue: " answer
[[ "$answer" == "restore" ]] || { echo "Aborted."; exit 1; }

docker compose stop backend frontend
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < "$SOURCE/database.dump"
docker compose run --rm --no-deps -T --entrypoint sh backend -c 'find /data/storage -mindepth 1 -delete && tar -C /data/storage -xzf -' < "$SOURCE/storage.tar.gz"
docker compose up -d
echo "Restore complete."
