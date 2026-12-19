#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-python3}"
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
PORT="${PART4_PORT:-8765}"
OUT="evidence/postgres-$(date -u +%Y%m%d-%H%M%S)-$$"
mkdir -p "$OUT"
"$PYTHON_BIN" -m tests.verify_source > "$OUT/source_manifest_sha256.txt"
"$PYTHON_BIN" - <<'PYVERS' > "$OUT/runtime_versions.txt"
import sys, importlib.metadata as m
if not __debug__: raise RuntimeError('Run with assertions enabled')
assert sys.version_info[:2] == (3, 11), 'Use Python 3.11'
assert m.version('playwright') == '1.50.0', 'Install the pinned Playwright version'
print('Python:', sys.version.split()[0])
for package in sorted(m.distributions(), key=lambda d: d.metadata['Name'].lower()):
    print(package.metadata['Name'] + ': ' + package.version)
PYVERS
"$PYTHON_BIN" -m tests.browser_runtime | tee -a "$OUT/runtime_versions.txt"
command -v docker >/dev/null
docker info >/dev/null
"$PYTHON_BIN" -m unittest -v tests.test_workflow 2>&1 | tee "$OUT/fixture_tests.txt"
"$PYTHON_BIN" -m pip check
"$PYTHON_BIN" ../part3/Data_Lake/scripts/validate_lake.py | tee "$OUT/data_lake_validation.txt"
NAME="bike-part4-demo-$(date -u +%Y%m%d%H%M%S)-$$"
PASS="$("$PYTHON_BIN" -c 'import secrets; print(secrets.token_hex(24))')"
SERVER_PID=''
cleanup() {
  if [[ -n "$SERVER_PID" ]]; then kill "$SERVER_PID" >/dev/null 2>&1 || true; wait "$SERVER_PID" >/dev/null 2>&1 || true; fi
  if [[ "${KEEP_PART4_DB:-0}" != 1 ]]; then docker rm -f "$NAME" >/dev/null 2>&1 || true; else echo "Local container retained: $NAME"; fi
}
if docker container inspect "$NAME" >/dev/null 2>&1; then
  echo "Unexpected existing container: $NAME"; exit 1
fi
docker run -d --name "$NAME" -p 127.0.0.1::5432 -e POSTGRES_USER=bikes -e POSTGRES_PASSWORD="$PASS" -e POSTGRES_DB=bikes postgres:16 >/dev/null
trap cleanup EXIT
trap 'exit 130' INT TERM
for i in $(seq 1 120); do
  if docker exec "$NAME" pg_isready -U bikes -d bikes >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$NAME" pg_isready -U bikes -d bikes >/dev/null
DB_PORT="$(docker port "$NAME" 5432/tcp | head -1 | awk -F: '{print $NF}')"
export DATABASE_URL="postgresql+psycopg://bikes:$PASS@127.0.0.1:$DB_PORT/bikes"
"$PYTHON_BIN" ../part3/Physical_Model/import_prediction.py > "$OUT/inherited_prediction.sql"
for file in ../part3/Physical_Model/01_postgresql_schema.sql ../part3/Physical_Model/02_postgresql_optimization_and_rules.sql ../part3/Physical_Model/03_synthetic_seed.sql ../part3/Physical_Model/04_validation_queries.sql ../part3/Physical_Model/05_import_real_public.sql ../part3/Physical_Model/06_physical_design.sql "$OUT/inherited_prediction.sql" ../part3/Physical_Model/07_validate_physical.sql ../part3/Physical_Model/08_benchmark.sql migration.sql invariants.sql; do
  echo "===== $(basename "$file") ====="
  docker exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U bikes -d bikes < "$file" 2>&1
  echo "[PASS] $(basename "$file")"
done | tee "$OUT/schema_replay.txt"
# Run cross-connection and negative DML tests on a separate database cloned before bootstrap.
# This preserves the main browser scenario's known cardinalities and pristine model state.
docker exec "$NAME" createdb -U bikes -T bikes bikes_concurrency
P4_CONCURRENCY_URL="${DATABASE_URL%/bikes}/bikes_concurrency" "$PYTHON_BIN" -m tests.postgres_concurrency 2>&1 | tee "$OUT/postgres_concurrency.txt"
grep -q 'ALL POSTGRESQL CONCURRENCY AND INVARIANT CHECKS PASSED' "$OUT/postgres_concurrency.txt"
docker exec "$NAME" dropdb -U bikes bikes_concurrency
"$PYTHON_BIN" -m uvicorn app.main:factory --factory --host 127.0.0.1 --port "$PORT" --no-access-log > "$OUT/server.log" 2>&1 &
SERVER_PID=$!
"$PYTHON_BIN" -m tests.capture --url "http://127.0.0.1:$PORT" --out "$OUT/browser" --backend 'PostgreSQL ODS' | tee "$OUT/browser_run.txt"
docker exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U bikes -d bikes < validate.sql 2>&1 | tee "$OUT/postgresql_validation.txt"
docker exec "$NAME" psql -X -U bikes -d bikes -Atc 'SHOW server_version' > "$OUT/postgresql_version.txt"
# Run backup/recovery on the same PostgreSQL instance, restoring into an isolated database.
docker exec "$NAME" pg_dump -U bikes -d bikes -Fc > "$OUT/database.dump"
docker exec "$NAME" createdb -U bikes bikes_restore
docker exec -i "$NAME" pg_restore -U bikes -d bikes_restore --exit-on-error < "$OUT/database.dump"
docker exec -i "$NAME" psql -X -v ON_ERROR_STOP=1 -U bikes -d bikes_restore < validate.sql 2>&1 | tee "$OUT/recovery_validation.txt"
rm "$OUT/database.dump"
"$PYTHON_BIN" -c 'from pathlib import Path; import sys; Path("evidence/latest_postgres.txt").write_text(sys.argv[1]+"\n")' "$OUT"
echo 'ALL PART 4 POSTGRESQL, BROWSER AND RECOVERY CHECKS PASSED'
echo "Evidence directory: $OUT"
echo "Demo container: $NAME"
if [[ "${KEEP_PART4_DB:-0}" == 1 ]]; then
  echo 'Application is available at http://127.0.0.1:'"$PORT"' until Ctrl-C. Database is retained; remove it using docker rm -f after reviewing.'
  wait "$SERVER_PID"
fi
