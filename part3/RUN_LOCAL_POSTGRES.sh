set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-python3}"
STAMP="$(date -u +%Y%m%d-%H%M%S)-$$"
NAME="bike-part3-db-$STAMP"
OUT="Evidence/Reproduction/postgres-$STAMP"

export PYTHONDONTWRITEBYTECODE=1

command -v docker >/dev/null
command -v "$PYTHON_BIN" >/dev/null
docker info >/dev/null

mkdir -p "$OUT"

LOG="$OUT/postgresql_run.txt"
IMPORT="$OUT/prediction_import.sql"

# Recreate SQL from the verified archived model output.
"$PYTHON_BIN" Physical_Model/import_prediction.py > "$IMPORT"

if docker container inspect "$NAME" >/dev/null 2>&1; then
    echo "Container already exists: $NAME"
    exit 1
fi

echo "Container: $NAME" | tee "$LOG"

docker run \
    --name "$NAME" \
    -d \
    -e POSTGRES_USER=bikes \
    -e POSTGRES_PASSWORD=local-demo-only \
    -e POSTGRES_DB=bikes \
    postgres:16 | tee -a "$LOG"

# Stop only the container created by this run.
trap 'docker stop "$NAME" >/dev/null 2>&1 || true' EXIT

for i in $(seq 1 120); do
    if docker exec "$NAME" \
        pg_isready -U bikes -d bikes >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

docker exec "$NAME" \
    pg_isready -U bikes -d bikes | tee -a "$LOG"

docker exec "$NAME" \
    psql -X -U bikes -d bikes \
    -c 'SELECT version();' | tee -a "$LOG"

for file in \
    Physical_Model/01_postgresql_schema.sql \
    Physical_Model/02_postgresql_optimization_and_rules.sql \
    Physical_Model/03_synthetic_seed.sql \
    Physical_Model/04_validation_queries.sql \
    Physical_Model/05_import_real_public.sql \
    Physical_Model/06_physical_design.sql \
    "$IMPORT" \
    Physical_Model/07_validate_physical.sql \
    Physical_Model/08_benchmark.sql
do
    printf '\n===== %s =====\n' "$file" | tee -a "$LOG"

    docker exec -i "$NAME" \
        psql -X -v ON_ERROR_STOP=1 -U bikes -d bikes \
        < "$file" 2>&1 | tee -a "$LOG"

    echo "[PASS] $file" | tee -a "$LOG"
done

echo "[PASS] PostgreSQL reproduction completed." | tee -a "$LOG"
echo "Evidence: $OUT"
echo "Container retained for optional inspection: $NAME"