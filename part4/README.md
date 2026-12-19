# Part IV — integrated maintenance review

## 1. What to run

The final Brightspace ZIP contains the Word report and the observed results. To reproduce the application, use this directory from a clean clone or extracted GitHub ZIP. All commands below are shell commands for macOS/Linux, not PowerShell. Windows users need a Linux environment with Docker access and a compatible browser; that environment has not been tested.

Prerequisites:

- Python **3.11** (the original complete run used 3.11.5 on macOS 12.6.2 ARM64).
- A running Docker engine (Docker Desktop is suitable). `docker info` must succeed; PostgreSQL image `postgres:16` is pulled automatically if missing.
- Google Chrome or Chromium. The original complete run used Chrome 150.0.7871.125 and Playwright 1.50.0. Playwright 1.66.0 did not launch on macOS 12.6.2; the direct dependencies are pinned to the versions used in the successful run; transitive versions are recorded at runtime. This is a compatibility pin for a local demo, not a recommendation to browse the public web with an older bundled browser.
- Internet access during dependency/image installation. No cloud resources, secrets, Azure login, original coursework password or remote database credentials are needed.

From the repository root, run:

```bash
cd part4
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
docker info
python -m tests.verify_source
```

If Chrome/Chromium is installed in a standard macOS/Linux location, it is detected automatically. Otherwise, install Playwright's bundled browser:

```bash
python -m playwright install chromium
export P4_USE_BUNDLED_BROWSER=1
```

On a supported Linux installation where Chromium reports missing shared libraries, `python -m playwright install --with-deps chromium` may require administrator privileges. Unset `P4_USE_BUNDLED_BROWSER` to return to installed-browser detection. For a nonstandard installed browser, set `BROWSER_EXECUTABLE` to its executable (not an application directory). Verify the driver, DOM, JavaScript and screenshot generation before starting the application:

```bash
python -m tests.browser_runtime
bash RUN_PART4.sh
```

For example, on macOS with Chrome in Applications:

```bash
export BROWSER_EXECUTABLE="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
python -m tests.browser_runtime
```

The runner uses the active Python environment (`PYTHON_BIN` can override the interpreter), a unique container, a generated local DB credential, and a random available loopback PostgreSQL port. The application uses `127.0.0.1:8765`; if occupied, run `PART4_PORT=8766 bash RUN_PART4.sh` instead. On success, it prints `ALL PART 4 POSTGRESQL, BROWSER AND RECOVERY CHECKS PASSED`. Timing and artifact byte hashes may vary by environment; the assertions check behavior and integrity rather than requiring identical timings.

## 2. Inspect the running application

For a manual demonstration, use `KEEP_PART4_DB=1 bash RUN_PART4.sh` after activating `.venv`. The automated scenario runs first. After its checks succeed, open the printed URL (normally `http://127.0.0.1:8765`). You can inspect the pending queue, registry and review history, enter a fresh unique request key and synthetic note, and review the current prediction with an independent label/rationale. The worker checks training-set changes about every five seconds; only passing candidates replace the active model. Reviewed notes remain historical; pending notes are rescored. All browser test screenshots correspond to the initial automated scenario, before any additional manual actions.

Press Ctrl-C to stop the web server. `KEEP_PART4_DB=1` retains the demo container; remove **only the exact container printed by this run** with `docker rm -f CONTAINER_NAME`. The default run cleans up its own container automatically. Do not expose this application beyond loopback: the operator/technician identities are fixtures, not real authentication. The demo must not authorize a bicycle's release into service.

## 3. What is verified

1. All source files listed in the root `SHA256SUMS.txt`, the pinned Playwright driver, and the inherited data lake.
2. Fourteen SQLite fixture unit tests (not PostgreSQL tests).
3. The inherited PostgreSQL scripts 01–08, verified prediction import, and the Part IV `migration.sql` and `invariants.sql`.
4. On a **separate clone** named `bikes_concurrency`: distinct physical PostgreSQL connections, concurrent bootstrap and idempotency, a real blocked advisory lock waiter, competing trainers, stale review rejection and negative SQL transactions. This clone is dropped before the browser scenario.
5. The main browser scenario: two synthetic observations, duplicate retry, one independent human review, automatic retraining, promotion, pending rescoring, and eight real PNG screenshots (three full pages plus five detail views).
6. SQL validation: lineage/checksums, audit consistency, exactly one active model after bootstrap, no invalid committed intermediate state, and unchanged bicycle safety status. A 100,000-row temporary queue experiment compares equivalent query results and EXPLAIN plans before/after a partial index.
7. A `pg_dump`/`pg_restore` into a second database, repeating invariant and trigger-inventory checks and the query experiment. The temporary backup is removed after success.

The database guards permit temporary intermediate states inside a transaction but check the committed state using initially deferred PostgreSQL constraint triggers. Ordinary SQL writes on the five tracked tables acquire the same transaction advisory lock as the application; these writes require READ COMMITTED. Registered note/model and prediction/attachment history is protected from ordinary DML, and tracked tables reject TRUNCATE. Database owners/superusers can disable guards; no tamper-proof authorization claim is made. The checks scan a small demonstration dataset and trade throughput for simple correctness. The repeated gate is not an independent generalization estimate.

## 4. Evidence and troubleshooting

Run output is in a fresh `evidence/postgres-<timestamp>-<pid>/` directory. `evidence/latest_postgres.txt` points to the **last successful** run, relative to this directory. A failed run does not overwrite that pointer. To find it after a successful run:

```bash
EVIDENCE="$(cat evidence/latest_postgres.txt)"
ls -la "$EVIDENCE"
cat "$EVIDENCE/browser/summary.json"
cat "$EVIDENCE/postgres_concurrency.txt"
cat "$EVIDENCE/runtime_versions.txt"
```

| File | Purpose |
|---|---|
| `source_manifest_sha256.txt` | Identifies the verified source manifest used by the run |
| `runtime_versions.txt` | Actual Python, package and browser versions |
| `fixture_tests.txt`, `data_lake_validation.txt` | Fixture tests and inherited lake audit |
| `schema_replay.txt` | Inherited and additive database schema replay |
| `postgres_concurrency.txt` | Multi-connection and negative SQL checks |
| `browser/` | Eight screenshots and JSON state snapshots |
| `postgresql_validation.txt` | SQL checks and actual query plans |
| `recovery_validation.txt` | Same checks on restored data |
| `server.log` | Local troubleshooting only; excluded from submission |

If `docker info` fails, start Docker and wait until it succeeds. If a browser driver reports a missing macOS system symbol, reinstall the pinned version from `requirements.txt` in `.venv`; do not upgrade Playwright to the latest release. If port 8765 is in use, select another free port as above. If an application run fails, inspect the newest evidence directory's `server.log` and terminal output; do not use the old success pointer to claim the new run passed. No test failure is silently treated as success.

## 5. Submission and evidence

The final Word report is supplied with the Brightspace ZIP. The application and its evidence can be reproduced independently using the commands above. Use the evidence from a successful run and its source-manifest hash when documenting measured results.

## 6. Implementation map

- `app/models.py`: SQLAlchemy ORM mappings; inherited PostgreSQL DDL remains authoritative.
- `migration.sql`: additive tables, indexes, raw/model hash and review checks.
- `invariants.sql`: SQL write serialization, protected history and deferred cross-table checks.
- `app/ml.py`: inherited model, verified hashes, fixed train/test split, deduplication, candidate fit and gate.
- `app/service.py`: ORM transactions, idempotency, versioned queue, review history, promotion and repeatable-read snapshots.
- `app/main.py`, `app/index.html`: FastAPI API, local mutation token and browser workflow.
- `tests/test_workflow.py`, `tests/auto_fixture.py`: SQLite unit tests and in-process API demonstration; neither substitutes for PostgreSQL.
- `tests/postgres_concurrency.py`: two independent Service instances, backend/lock observation, negative direct SQL tests.
- `tests/browser_runtime.py`, `tests/capture.py`: browser preflight and real browser scenario.
- `validate.sql`: database invariant, restore and benchmark checks.
- `diagrams/`: rendered SVG/PNG; editable DOT files are in `part4/`.

The historical Azure lake is an archived source; new local observations are stored transactionally in PostgreSQL. The prototype has no production identity service, live Azure synchronization, or real-world safety validation. Synthetic reviewed labels, not predictions, drive retraining; every note requires human inspection.
