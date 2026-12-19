# NYC Bike-Share Operations and Demand Planning System

Database Systems CSCI-GA.2433-001, Fall 2026 — Zhijia Liu. Individual project. Professor Jean-Claude Franchitti.

## Start here (grader)

The final report and its recorded evidence are in the Brightspace submission ZIP. This repository is the source and reproduction package. The complete local demonstration requires **Python 3.11, Docker with a running engine, and Chrome or Playwright Chromium**; no Azure subscription, database account, external dataset download, Graphviz, or additional paid service is needed. The initial dependency installation and PostgreSQL image pull require internet access. Use only the trusted submitted repository because it contains fitted joblib models.

From a terminal in the repository root (macOS or a supported Linux environment):

```bash
cd part4
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
if ! python -m tests.browser_runtime; then
    python -m playwright install chromium
    export P4_USE_BUNDLED_BROWSER=1
    python -m tests.browser_runtime
fi
bash RUN_PART4.sh
```

If the browser check fails, follow [Part IV setup and troubleshooting](part4/README.md) before running the demo. The direct Python dependencies are pinned; the runner records the actual resolved package versions. The demo creates and removes a dedicated PostgreSQL 16 container; it does not connect to an existing database or submit an Azure job. For interactive inspection, use `KEEP_PART4_DB=1 bash RUN_PART4.sh`; the script prints the local URL and the disposable container name. Stop the server with Ctrl-C and remove the printed container when finished.

A successful run prints `ALL PART 4 POSTGRESQL, BROWSER AND RECOVERY CHECKS PASSED`. The path in `part4/evidence/latest_postgres.txt` is relative to `part4/`; it points to freshly generated evidence including screenshots, query plans, concurrency tests, restore checks and dependency versions. The pointer is updated only after a successful run. The included historical SQLite evidence is not a substitute for PostgreSQL execution.

## Repository map

| Part | Key files |
|---|---|
| I — Conceptual model | `part1/Part1_Report.docx`, `part1/ER_Model/`, entity and relationship dictionaries |
| II — Logical model and lake | `part2/Part2_Report_final.docx`, `part2/Logical_Model/`, `part2/Data_Lake/`, `part2/Architecture/` |
| III — Physical model and analytics | `part3/Part3_Report.docx`, `part3/Physical_Model/`, `part3/ML/`, `part3/Evidence/Analytics/`, `part3/Evidence/Review_Triage/`, `part3/Evidence/Verified_Cloud_Results/`, `part3/Cloud/` |
| IV — End-to-end solution | `part4/README.md`, `part4/RUN_PART4.sh`, `part4/app/`, `part4/migration.sql`, `part4/invariants.sql`, `part4/tests/`, `part4/validate.sql`, `part4/diagrams/` |

Parts I–III retain the final design, source, data samples, model and verified output artifacts. Their original reports and historical README are preserved; some historical links describe archived logs, screenshots and cloud resources that are not included in this repository. Those historical references are not prerequisites. The Part IV runner replays all required inherited schema scripts, validates the public sample, imports the archived prediction, and reuses the trained model. See the Part IV README for precise instructions and evidence locations.

The operator and maintenance data are fictional; public trip and weather samples are historical observations, not complete demand statistics. This is a loopback-only teaching prototype; no real identity system, live Azure synchronization, or automated physical safety release is claimed. Do not enter real personal or sensitive information.
