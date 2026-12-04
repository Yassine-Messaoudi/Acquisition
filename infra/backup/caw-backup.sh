#!/bin/sh
# Backup, restore rehearsal and restore for the workspace database. Runs inside the `backup` compose service
# (postgres image, same major version as the database). Files land in ./backups on the host.
#
#   docker compose run --rm backup backup                 # pg_dump -Fc + sha256 + row counts
#   docker compose run --rm backup verify <file.dump>     # restore into a scratch database and compare
#   docker compose run --rm backup restore <file.dump> --yes-replace-database
#
# Results are recorded in the backup_runs table so Diagnostics can show backup and restore-check age.
set -eu

DB="${PGDATABASE:-caw}"
DIR=/backups
# Tables whose counts must survive a restore; suppressions and provenance first.
KEY_TABLES="suppressions source_policies companies locations contacts evidence opportunities eligibility_reviews \
contact_permissions proposals invoices payment_entries payment_allocations projects time_entries expenses audit_events"

counts_json() { # $1 = database
  sql="select json_build_object("
  sep=""
  for t in $KEY_TABLES; do
    sql="$sql$sep'$t', (select count(*) from $t)"
    sep=", "
  done
  sql="$sql, 'schema_revision', (select version_num from alembic_version)"
  sql="$sql, 'suppression_keys_sha256', (select coalesce(encode(sha256(string_agg(email_key || '|' || scope, ',' order by email_key, scope)::bytea), 'hex'), '') from suppressions))"
  psql -d "$1" -tAqc "$sql"
}

record() { # kind status file size sha counts details
  psql -d "$DB" -v ON_ERROR_STOP=1 -qc "insert into backup_runs (id, created_at, kind, status, filename, size_bytes, sha256, counts, details)
    values (gen_random_uuid(), now(), '$1', '$2', '$3', ${4:-null}, nullif('$5',''), nullif('$6','')::jsonb, nullif(\$d\$$7\$d\$,''))"
}

cmd="${1:-}"
case "$cmd" in
backup)
  mkdir -p "$DIR"
  stamp=$(date -u +%Y%m%d-%H%M%S)
  f="$DIR/caw-$stamp.dump"
  pg_dump -d "$DB" -Fc --no-owner --no-privileges -f "$f.partial"
  mv "$f.partial" "$f"
  sha=$(sha256sum "$f" | cut -d' ' -f1)
  size=$(wc -c < "$f" | tr -d ' ')
  counts=$(counts_json "$DB")
  printf '%s\n' "$counts" > "$f.counts.json"
  printf '%s  %s\n' "$sha" "$(basename "$f")" > "$f.sha256"
  record backup ok "$(basename "$f")" "$size" "$sha" "$counts" ""
  echo "backup ok: $f ($size bytes, sha256 $sha)"
  echo "$counts"
  ;;
verify)
  f="${2:?usage: verify <file.dump>}"
  case "$f" in /*) ;; *) f="$DIR/$f" ;; esac
  base=$(basename "$f")
  sha=$(sha256sum "$f" | cut -d' ' -f1)
  if [ -f "$f.sha256" ] && [ "$(cut -d' ' -f1 "$f.sha256")" != "$sha" ]; then
    record restore_check failed "$base" "" "$sha" "" "checksum mismatch"
    echo "FAILED: checksum does not match $f.sha256" >&2; exit 1
  fi
  scratch="caw_restore_check"
  psql -d postgres -qc "drop database if exists $scratch with (force)"
  psql -d postgres -qc "create database $scratch"
  if ! pg_restore -d "$scratch" --no-owner --no-privileges --exit-on-error "$f"; then
    psql -d postgres -qc "drop database if exists $scratch with (force)"
    record restore_check failed "$base" "" "$sha" "" "pg_restore failed"
    echo "FAILED: pg_restore" >&2; exit 1
  fi
  got=$(counts_json "$scratch")
  psql -d postgres -qc "drop database if exists $scratch with (force)"
  want=""
  [ -f "$f.counts.json" ] && want=$(cat "$f.counts.json")
  if [ -n "$want" ] && [ "$want" != "$got" ]; then
    record restore_check failed "$base" "" "$sha" "$got" "restored counts differ from the backup: expected $want"
    echo "FAILED: restored counts differ" >&2; echo "expected $want" >&2; echo "got      $got" >&2; exit 1
  fi
  record restore_check ok "$base" "" "$sha" "$got" "restored into a fresh scratch database; counts and suppression keys match"
  echo "restore check ok: $base"
  echo "$got"
  ;;
restore)
  f="${2:?usage: restore <file.dump> --yes-replace-database}"
  case "$f" in /*) ;; *) f="$DIR/$f" ;; esac
  [ "${3:-}" = "--yes-replace-database" ] || { echo "Refusing: pass --yes-replace-database. Stop api and worker first." >&2; exit 2; }
  psql -d postgres -qc "drop database if exists $DB with (force)"
  psql -d postgres -qc "create database $DB"
  pg_restore -d "$DB" --no-owner --no-privileges --exit-on-error "$f"
  record restore_check ok "$(basename "$f")" "" "$(sha256sum "$f" | cut -d' ' -f1)" "$(counts_json "$DB")" "restored as the live database"
  echo "restored $f into $DB"
  counts_json "$DB"
  ;;
*)
  echo "usage: caw-backup.sh backup | verify <file.dump> | restore <file.dump> --yes-replace-database" >&2
  exit 2
  ;;
esac
