NYC BIKE-SHARE | PART II DATA LAKE

PURPOSE
Keep synthetic operational data separate from REAL public Citi Bike/NOAA data.
Operational transactional records are designed for PostgreSQL. Raw maintenance
notes and public source files are file-backed; database metadata and batch IDs
provide traceability. Do not infer a real identity mapping from a Citi Bike station
or trip ID to a fictional operator's stations, riders, or bicycles.

LAYERS
raw/synthetic_operations/     Deliberately fabricated demo records.
raw/synthetic_maintenance/    Original, unstructured maintenance text (synthetic).
raw/public_citibike/          Sampled as-published rows from downloaded official ZIP.
raw/public_noaa/              Original NOAA API CSV response.
curated/                      Typed/selected public CSV samples; no fake joins.
manifests/                    Source URL, checksums, collection time, row counts.
scripts/                      Deterministic import and validation scripts.

ACTUAL DATA COLLECTION
I collected a verified sample of 300 Citi Bike trip records from the
official January 2026 trip archive and 31 NOAA daily weather records
for the same month. Raw samples, curated files, source information,
collection timestamps, and SHA-256 hashes are included in the lake.
Synthetic operational and maintenance records remain separately labeled.

DATA QUALITY AND SECURITY
- Preserve original external station code and unmatched mapping (NULL is valid).
- Do not merge public ride IDs with private fictional Rider/Bicycle identifiers.
- Validate original source checksums and retain collection timestamps.
- Use object storage for maintenance note/image content, SQL for their URI/hash.
- No secrets, access tokens, live financial data or real customer PII in ZIP.
- NOAA API response uses metric units; the curated temperature field is
  (TMAX+TMIN)/2, an approximate proxy, not an actual TAVG measurement.
- If a public data source is unavailable, record failure honestly.
