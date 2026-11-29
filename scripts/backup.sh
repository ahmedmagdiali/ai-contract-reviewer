#!/usr/bin/env bash
# Back up the database and uploaded documents of a docker-compose deployment.
#
#   ./scripts/backup.sh [backup-dir]      (default: ./backups)
#
# Produces <dir>/<timestamp>/database.dump (pg_dump custom format) and storage.tar.gz.
# Backups contain sensitive contracts: store them encrypted and restrict access.
set -euo pipefail

cd "$(dirname "$0")/.."
BACKUP_ROOT="${1:-./backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="$BACKUP_ROOT/$STAMP"
umask 077
mkdir -p "$TARGET"

echo "Backing up database..."
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$TARGET/database.dump"

echo "Backing up uploaded documents..."
docker compose exec -T backend tar -C /data/storage --exclude=./tmp -czf - . > "$TARGET/storage.tar.gz"

echo "Backup written to $TARGET"
