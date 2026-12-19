NYC Bike-Share Operations and Demand Planning System Part 3

Files
Physical_Model/01-05: inherited Part II schema, rules, seed, tests and real import.
Physical_Model/06-08: new physical design, validation, controlled benchmark.
ML/: clearly marked synthetic training/test labels, runnable training/analytics.
Data_Lake/: Part II raw/curated files and provenance (unchanged source files).
Evidence/Analytics/: actual local Python results, model, charts, predictions and SQL import.
Workflow/ and Architecture/: editable Graphviz DOT and rendered SVG/PNG.
Cloud/: Azure ML configuration and reproduction script.
Evidence/Verified_Cloud_Results/: eight actual Azure ML output artifacts.
Evidence/Part3_Azure_Training_Stdout.txt: cloud program output.
Evidence/Part3_Final_Summary.txt: completed implementation checks.

Local analytics (Python 3.11 recommended):
  python3 -m venv .venv
  source .venv/bin/activate
  python -m pip install -r ML/requirements.txt
  python -m pip check

Run from the project root:
  OUT="Evidence/Reproduction/analytics-$(date -u +%Y%m%d-%H%M%S)"
  mkdir -p "$OUT"
  python ML/run.py --out "$OUT" | tee "$OUT/run.txt"

New results are saved separately. The original fitted model, predictions,
metrics and checksums in Evidence/Analytics/ remain unchanged.

Physical deployment (Docker running, from archive root):
  bash RUN_LOCAL_POSTGRES.sh

This creates an isolated PostgreSQL 16 container with a unique name and no
published host port. It executes the inherited schema and Part III SQL scripts,
imports the archived model prediction after verifying its checksums, and runs
the integrity checks and EXPLAIN ANALYZE experiments.

The new SQL import and execution log are saved under Evidence/Reproduction/.
The original November 30 experimental records remain unchanged. The container
is stopped after execution and retained for optional inspection. Query timings
may differ across environments, so compare execution plans and result counts
as well as measured execution times.

Azure (optional local PostgreSQL + cloud analytics combination permitted by the instructions):
Use the same private Blob container from Part II. Login with `az login`; require Azure Storage
Blob Data Reader and Azure ML job permissions. Install/update the Azure CLI ml extension:
  az extension add --name ml --upgrade
Use an existing Azure ML workspace and a CPU compute cluster named bike-p3-cpu.
If one does not exist, create it in Azure ML Studio after checking region quota and pricing;
choose min nodes 0, max nodes 1, and stop/delete unused compute when finished.
  export AZURE_ML_RESOURCE_GROUP='YOUR_WORKSPACE_RESOURCE_GROUP'
  export AZURE_ML_WORKSPACE='YOUR_WORKSPACE_NAME'
  bash Cloud/RUN_AZURE.sh
The reproduction script downloads five private Blob objects using Entra ID, compares bytes,
stages only data and code, submits a new job after confirmation, polls server status, and
downloads the named results output from workspaceblobstore. It saves new evidence separately.
The original completed run was bike-p3-20261130-172129 in bike-p3-ml, North Central US.
It used a user-assigned identity, Standard_DS2_v2 (0–1 nodes), and a 120-second idle timeout.
The workspace uses identity-based datastores; the compute identity needs workspace storage
data access and registry pull permission, and the signed-in user needs Blob read access
to the original lake and workspace storage access for staging and downloading. No keys
are required. Registry and other resources may incur charges even at zero compute nodes.
The included screenshots, logs, and output files record the completed November 30 run.
The reproduction script was adjusted after the run to avoid the observed stream/download
issue; it has been syntax-checked, not rerun in Azure.

No claims of real-world safety performance, customer-level risk estimation, or full
NYC demand are made. All sample notes and private operator data are synthetic. Only the
original public CSVs are real historical observations, and the 300-trip sample is not
representative. Never release a bicycle based solely on the classifier.

Maintenance review priority (local replay; no new cloud cost):
  bash RUN_REVIEW_TRIAGE.sh
Use the original Python dependencies (scikit-learn 1.8.0). The script loads the archived
local and Azure model artifacts after checking their hashes and training fixture. It evaluates
24 additional constructed notes, rechecks the original held-out set, and writes a sorted
review queue, provenance record, metrics and a read-only SQL audit into a separate
Evidence/Reproduction/ directory. It also runs six unit tests. The archived results are in
Evidence/Review_Triage/ and are not overwritten. A score >= 0.50 is urgent; 0.40 <= score < 0.50
or word coverage < 0.50 is priority review; other notes are routine review. Every note is
still reviewed by a technician. The thresholds are demonstration settings, not clinical or
operational safety limits. The challenge notes are not real operator data.

The two fitted models are verified project artifacts. Do not load joblib
files from untrusted sources.

To reproduce the database provenance audit, identify the existing Part III
container with:
  docker ps -a --format '{{.Names}}'

Then run the review script using that container name:
  bash RUN_REVIEW_TRIAGE.sh --db-container YOUR_PART3_CONTAINER

The audit uses a read-only transaction. It matches the prediction to its
attachment, source checksum and model checksum, without modifying the schema
or database rows.

On December 1, 2026, the model replay, all six unit tests and the PostgreSQL
provenance audit completed successfully. The actual reproduction records are
included in Evidence/Verified_Review_Replay/.

The archived Azure run is unchanged. No additional cloud training is needed
to reproduce the maintenance review policy.

Additional modeling deliverables:
Physical_Model/Inherited/ contains the Part II full logical diagrams and mappings. The added
physical model and deployed DDL remain the authoritative PostgreSQL design. Workflow/insurance_quote.*
models a proposed optional rental insurance quote/policy flow handled by a licensed insurer;
it does not implement or sell insurance. Workflow/operations.* includes review prioritization.
