#!/usr/bin/env bash
# Run inside a fresh release extraction with the dev environment active.
set -euo pipefail
test ! -e artifacts/desktop/account.sqlite3 || { echo "Use a clean extraction."; exit 1; }
test ! -e .env || { echo "Use a clean extraction without credentials."; exit 1; }
: "${CHROMIUM_PATH:?Provide the Chromium executable}"
for program in initdb pg_ctl pg_dump pg_restore createdb psql python node uvicorn ruff pytest; do
  command -v "$program" >/dev/null
done
umask 077
base=$(mktemp -d)
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
  if test -f "$base/pg/postmaster.pid"; then pg_ctl -D "$base/pg" -m fast -w stop; fi
  rm -rf "$base"
}
trap cleanup EXIT
mkdir -p artifacts "$base/export"
unset PGUSER PGDATABASE PGSERVICE PGHOSTADDR
export PGHOST=127.0.0.1 PGPORT=55386
export PGPASSWORD=$(python -c 'import secrets; print(secrets.token_hex(24))')
printf '%s\n' "$PGPASSWORD" > "$base/init"
initdb -D "$base/pg" --pwfile="$base/init" -A scram-sha-256 --no-locale -E UTF8 >/dev/null
pg_ctl -D "$base/pg" -l "$base/db.log" -o "-h 127.0.0.1 -p $PGPORT -c unix_socket_directories=''" -w start
createdb cyber_test
createdb sim_restore
export DATABASE_URL="dbname=postgres host=$PGHOST port=$PGPORT" TEST_DATABASE_URL="dbname=cyber_test host=$PGHOST port=$PGPORT"
export RESTORE_URL="dbname=sim_restore host=$PGHOST port=$PGPORT" CYBER_TEST_TEMP_CLUSTER=1
export DATABASE_URL="$DATABASE_URL password=$PGPASSWORD" RESTORE_URL="$RESTORE_URL password=$PGPASSWORD"
export DISPOSABLE_REPLAY=yes
ruff check .
ruff format --check .
pytest -q
python -m nifds.manage migrate
python -m nifds.manage seed
python -m nifds.manage seed
psql -d postgres -v ON_ERROR_STOP=1 -f tests/forecast_checks.sql
export API_PASSWORD=$(python -c 'import secrets; print(secrets.token_hex(24))')
export WORKER_PASSWORD=$(python -c 'import secrets; print(secrets.token_hex(24))')
python -m deploy.provision
export LOCAL_CHECK_TOKEN=$(python -m nifds.manage token --role owner --launcher)
DATABASE_URL="$DATABASE_URL user=nifds_api password=$API_PASSWORD" uvicorn apps.api.main:app --host 127.0.0.1 --port 18134 --no-access-log --ws-max-size 8192 >artifacts/server.log 2>&1 &
pids+=("$!")
DATABASE_URL="$DATABASE_URL user=nifds_worker password=$WORKER_PASSWORD" python -m nifds.worker >artifacts/worker.log 2>&1 &
pids+=("$!")
python -S -m apps.desktop --no-browser --port 18133 >artifacts/laptop.log 2>&1 &
pids+=("$!")
for url in http://127.0.0.1:18133/account http://127.0.0.1:18134/readyz; do
  for n in {1..90}; do
    for pid in "${pids[@]}"; do kill -0 "$pid"; done
    if curl --noproxy '*' -sf "$url" >/dev/null; then break; fi
    sleep .5
  done
  curl --noproxy '*' -sf "$url" >/dev/null
done
node checks/desktop.mjs
node checks/shared.mjs
node checks/private.mjs
node checks/outlook.mjs
node checks/nse.mjs
node checks/terminal.mjs
node checks/nse_direct.mjs
node checks/public_session.mjs
node checks/fyers.mjs
if test -n "${ARCHIVE_INPUT:-}"; then python -S -m checks.outlook_archive; python -S -m checks.public_history; fi
python -m checks.benchmark
kill "${pids[1]}"
wait "${pids[1]}" || true
python -m deploy.backup keygen --key "$base/key"
capture_start=$(date +%s)
python -m deploy.backup nightly --key "$base/key" --folder "$base/export"
archive=$(find "$base/export" -name 'shared-*.enc' -type f)
test -s "$archive"
head -c 128 "$archive" > "$base/export/truncated.enc"
if python -m deploy.backup restore --key "$base/key" --archive "$base/export/truncated.enc" >"$base/negative.log" 2>&1; then
    echo "Corrupt archive was accepted"
    exit 1
fi
grep -q InvalidToken "$base/negative.log"
restore_start=$(date +%s)
python -m deploy.backup restore --key "$base/key" --archive "$archive"
python -m checks.recovery
elapsed=$(( $(date +%s) - restore_start ))
age=$((restore_start - capture_start))
echo "Isolated recovery drill. Snapshot age upper estimate $age seconds. Restore and verification took $elapsed seconds."
test "$age" -le 86400 && test "$elapsed" -le 14400 || exit 1
