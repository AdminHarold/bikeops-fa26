#!/usr/bin/env bash
# Reproduction only: submits a new paid job on an authorized existing workspace.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${AZURE_ML_RESOURCE_GROUP:?Set resource group}"
: "${AZURE_ML_WORKSPACE:?Set workspace}"
A=(--resource-group "$AZURE_ML_RESOURCE_GROUP" --workspace-name "$AZURE_ML_WORKSPACE")
ACCOUNT="${BIKE_STORAGE_ACCOUNT:-bikecoursemao26}"
CONTAINER="${BIKE_CONTAINER:-bikeshare-course-lake}"
az account show --query name -o tsv
az ml compute show "${A[@]}" --name bike-p3-cpu --query name -o tsv
printf 'Submit a new billable Azure ML job? Type RUN: '; read -r confirm </dev/tty
[[ "$confirm" == RUN ]] || exit 0
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
JOB="bike-p3-$(date -u +%Y%m%d-%H%M%S)"
OUT="Evidence/Reproduction/$JOB"; mkdir -p "$OUT" "$TMP/job/ML" "$TMP/job/Cloud" "$TMP/job/Data_Lake"
log="$OUT/run.txt"
for blob in curated/public_trip_sample.csv curated/weather_daily_sample.csv manifests/real_public_collection_manifest.json manifests/dataset_inventory.csv raw/synthetic_maintenance/ticket_501.txt; do
  target="$TMP/job/Data_Lake/$blob"; mkdir -p "$(dirname "$target")"
  az storage blob download --account-name "$ACCOUNT" --container-name "$CONTAINER" --name "$blob" --file "$target" --auth-mode login --only-show-errors -o none
  cmp "$target" "Data_Lake/$blob"
  printf 'Verified Azure download: %s\n' "$blob" | tee -a "$log"
done
cp ML/run.py ML/synthetic_notes.csv "$TMP/job/ML/"
cp Cloud/job.yml Cloud/conda.yml "$TMP/job/Cloud/"
printf 'Azure ML job: %s\n' "$JOB" | tee -a "$log"
az ml job create "${A[@]}" --name "$JOB" --file "$TMP/job/Cloud/job.yml" --query '{Name:name,Status:status}' -o json | tee -a "$log"
# Poll server state rather than stream(), which failed on the identity-based datastore.
for i in $(seq 1 120); do
  STATUS=$(az ml job show "${A[@]}" --name "$JOB" --query status -o tsv)
  printf 'Azure ML status: %s\n' "$STATUS" | tee -a "$log"
  case "$STATUS" in Completed) break;; Failed|Canceled|Cancelled) exit 1;; esac
  sleep 30
done
[[ "$STATUS" == Completed ]] || { echo "Job still active: $JOB; inspect Studio before resubmitting."; exit 1; }
az ml job show "${A[@]}" --name "$JOB" --query '{Name:name,Status:status,Experiment:experiment_name,Compute:compute}' -o json > "$OUT/job.json"
# The named results output uses workspaceblobstore, not workspaceartifactstore.
DS_ACCOUNT=$(az ml datastore show "${A[@]}" --name workspaceblobstore --query account_name -o tsv)
DS_CONTAINER=$(az ml datastore show "${A[@]}" --name workspaceblobstore --query container_name -o tsv)
mkdir -p "$OUT/results"
for name in metrics.json maintenance_model.joblib test_predictions.csv note_prediction.csv public_daily_summary.csv public_station_day.csv confusion_matrix.png sample_daily.png; do
  az storage blob download --account-name "$DS_ACCOUNT" --container-name "$DS_CONTAINER" --name "azureml/$JOB/results/$name" --file "$OUT/results/$name" --auth-mode login --only-show-errors -o none
  test -s "$OUT/results/$name"
done
printf 'Cloud results: %s/results\n' "$OUT" | tee -a "$log"
