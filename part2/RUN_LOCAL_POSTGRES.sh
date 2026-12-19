#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
NAME="bike-part2-db"
mkdir -p Evidence
if ! command -v docker >/dev/null 2>&1; then echo 'ERROR: Install/start Docker Desktop first'; exit 1; fi
if docker ps -a --format '{{.Names}}' | grep -Fxq "$NAME"; then
  echo "ERROR: Docker container $NAME already exists."
  echo "If you are certain it is only this disposable demo, remove with: docker rm -f $NAME"
  echo 'The script will NOT delete a preexisting container automatically.'
  exit 1
fi
docker run -d --name "$NAME" -e POSTGRES_USER=bikes \
  -e POSTGRES_PASSWORD=local-demo-only -e POSTGRES_DB=bikes \
  -p 127.0.0.1:5433:5432 postgres:16
until docker exec "$NAME" pg_isready -U bikes -d bikes >/dev/null 2>&1; do sleep 1; done
: > Evidence/PostgreSQL_Validation_Log.txt
for file in \
  Logical_Model/01_postgresql_schema.sql \
  Logical_Model/02_postgresql_optimization_and_rules.sql \
  Logical_Model/03_synthetic_seed.sql \
  Logical_Model/04_validation_queries.sql; do
  echo "===== $file =====" | tee -a Evidence/PostgreSQL_Validation_Log.txt
  docker exec -i "$NAME" psql -v ON_ERROR_STOP=1 -U bikes -d bikes \
    < "$file" 2>&1 | tee -a Evidence/PostgreSQL_Validation_Log.txt
done
echo 'SQL run completed without a psql error. Inspect expected query results and notices.'
echo 'Log: Evidence/PostgreSQL_Validation_Log.txt'
