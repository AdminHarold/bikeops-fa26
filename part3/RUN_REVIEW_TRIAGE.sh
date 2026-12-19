set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
PYTHON_BIN="${PYTHON_BIN:-python3}"
OUT="Evidence/Reproduction/review-$(date -u +%Y%m%d-%H%M%S)-$$"
mkdir -p "$OUT"
"$PYTHON_BIN" ML/review_triage.py --out "$OUT" | tee "$OUT/run.txt"
"$PYTHON_BIN" ML/test_review_triage.py 2>&1 | tee "$OUT/tests.txt"
"$PYTHON_BIN" - "$OUT" <<'PY'
import json, math, sys
from pathlib import Path
p = Path(sys.argv[1])
expected = json.loads(Path('Evidence/Review_Triage/triage_metrics.json').read_text())
actual = json.loads((p/'triage_metrics.json').read_text())
for key in ('policy_version','model_sha256','cloud_model_sha256','challenge_sha256',
            'challenge','original_heldout','thresholds','cloud_artifact_local_replay_matches'):
    assert actual[key] == expected[key], key
for key in ('priority','reason','review_required'):
    assert actual['attachment_601'][key] == expected['attachment_601'][key], key
for key in ('safety_score','word_coverage'):
    assert math.isclose(actual['attachment_601'][key], expected['attachment_601'][key], abs_tol=1e-8), key
print('[PASS] Reproduced archived review metrics and queue decision.')
PY
# Optional read-only audit of the exact existing Part III database.
if [[ $# -gt 0 ]]; then
    if [[ $# -ne 2 || "$1" != '--db-container' ]]; then
        echo 'Usage: RUN_REVIEW_TRIAGE.sh [--db-container EXISTING_CONTAINER]' >&2
        exit 2
    fi
    DB="$2"
    [[ "$DB" == bike-part3-db || "$DB" == bike-part3-db-* ]] || { echo 'Refusing a non-Part-III container.' >&2; exit 2; }
    RUNNING=$(docker inspect --format '{{.State.Running}}' "$DB")
    if [[ "$RUNNING" != true ]]; then
        docker start "$DB" >/dev/null
        trap 'docker stop "$DB" >/dev/null || true' EXIT
    fi
    for i in $(seq 1 30); do
        docker exec "$DB" pg_isready -U bikes -d bikes >/dev/null 2>&1 && break
        sleep 1
    done
    docker exec "$DB" pg_isready -U bikes -d bikes >/dev/null
    docker exec -i "$DB" psql -X -q -A -t -F '|' -v ON_ERROR_STOP=1 -U bikes -d bikes \
        < "$OUT/attachment_601_db_audit.sql" | tee "$OUT/db_audit.txt"
    "$PYTHON_BIN" - "$OUT/db_audit.txt" <<'PY'
import sys
from pathlib import Path
rows = [line for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
assert len(rows) == 1, rows
fields = rows[0].split('|')
assert fields[:3] == ['601','501','maintenance_tfidf_lr_v1'], fields
assert abs(float(fields[3]) - .70596565) < 1e-7, fields
assert fields[4] in ('pending','confirmed','dismissed'), fields
assert fields[5] == 'urgent' and abs(float(fields[6]) - 6/7) < 1e-7, fields
assert fields[7] == 'review_triage_v1', fields
print('[PASS] Exact source/model provenance matched the existing PostgreSQL prediction.')
PY
fi
printf '\nReview replay complete: %s\n' "$OUT"
