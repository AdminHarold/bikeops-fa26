-- Zhijia Liu | Controlled scale test, only in disposable database.
-- Never mix scaled synthetic rows with real source IDs. A temporary clone preserves
-- the baseline index definitions, then adds the proposed time-window index.
\set ON_ERROR_STOP on
SET search_path=bikeshare,public;
CREATE TEMP TABLE bench_trip AS SELECT (g*1000+p.observation_id)::bigint AS observation_id,
    900::bigint AS dataset_id,p.raw_start_code, p.batch_id,
    p.started_at + g*INTERVAL '1 day' AS started_at
FROM public_trip_observation p CROSS JOIN generate_series(1,400) AS g WHERE p.dataset_id=3;
CREATE INDEX bench_baseline ON bench_trip(dataset_id,raw_start_code,started_at);
VACUUM ANALYZE bench_trip;
\echo BASELINE: station-unspecified selective window, repeat same query twice
EXPLAIN (ANALYZE,BUFFERS) SELECT raw_start_code,batch_id FROM bench_trip WHERE dataset_id=900 AND started_at >= TIMESTAMPTZ '2026-08-01 00:00-04' AND started_at < TIMESTAMPTZ '2026-08-02 00:00-04';
EXPLAIN (ANALYZE,BUFFERS) SELECT raw_start_code,batch_id FROM bench_trip WHERE dataset_id=900 AND started_at >= TIMESTAMPTZ '2026-08-01 00:00-04' AND started_at < TIMESTAMPTZ '2026-08-02 00:00-04';
CREATE INDEX bench_optimized ON bench_trip(dataset_id,started_at) INCLUDE(raw_start_code,batch_id);
VACUUM ANALYZE bench_trip;
\echo OPTIMIZED: same data, same query, repeat twice
EXPLAIN (ANALYZE,BUFFERS) SELECT raw_start_code,batch_id FROM bench_trip WHERE dataset_id=900 AND started_at >= TIMESTAMPTZ '2026-08-01 00:00-04' AND started_at < TIMESTAMPTZ '2026-08-02 00:00-04';
EXPLAIN (ANALYZE,BUFFERS) SELECT raw_start_code,batch_id FROM bench_trip WHERE dataset_id=900 AND started_at >= TIMESTAMPTZ '2026-08-01 00:00-04' AND started_at < TIMESTAMPTZ '2026-08-02 00:00-04';
SELECT count(*) AS synthetic_benchmark_rows FROM bench_trip;
SELECT pg_size_pretty(pg_relation_size('bench_baseline')) AS baseline_index_size,pg_size_pretty(pg_relation_size('bench_optimized')) AS added_index_size;
DROP TABLE bench_trip;
