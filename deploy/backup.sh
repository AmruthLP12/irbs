#!/usr/bin/env bash
# Back up the IRBS database and uploaded files into a dated folder.
#   deploy/backup.sh [backup-root]        (default: ./backups)
# Reads DATABASE_URL and MEDIA_ROOT from the environment or .env. Supports PostgreSQL and SQLite.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && set -a && . ./.env && set +a
root="${1:-backups}"
dest="$root/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$dest"
url="${DATABASE_URL:-sqlite:///irbs_dev.sqlite3}"
case "$url" in
  postgres*|psql*) pg_dump --format=custom --no-owner --file "$dest/db.dump" "$url" ;;
  sqlite:///*)
    f="${url#sqlite:///}"; [ "${f#/}" = "$f" ] && f="$PWD/$f"
    sqlite3 "$f" ".backup '$dest/db.sqlite3'" ;;
  *) echo "Unsupported DATABASE_URL for this script; dump it with your database's own tool." >&2; exit 1 ;;
esac
media="${MEDIA_ROOT:-media}"
[ -d "$media" ] && tar -czf "$dest/media.tar.gz" -C "$media" .
( cd "$dest" && sha256sum * > SHA256SUMS )
echo "Backup written to $dest"
