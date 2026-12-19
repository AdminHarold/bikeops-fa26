-- Zhijia Liu | Run after 06 and model prediction import.
\set ON_ERROR_STOP on
SET search_path=bikeshare,public;
REFRESH MATERIALIZED VIEW public_station_day_mv;
ANALYZE public_station_day_mv;
DO $$ DECLARE d bigint; a bigint; BEGIN
  SELECT sum(sample_departures),sum(sample_arrivals) INTO d,a FROM public_station_day_mv WHERE dataset_id=3;
  IF d IS DISTINCT FROM 300 OR a IS DISTINCT FROM 300 THEN RAISE EXCEPTION 'Sample conservation failed: %, %',d,a; END IF;
  IF EXISTS ((SELECT * FROM public_station_day_live EXCEPT ALL SELECT * FROM public_station_day_mv)
             UNION ALL (SELECT * FROM public_station_day_mv EXCEPT ALL SELECT * FROM public_station_day_live)) THEN
    RAISE EXCEPTION 'Materialized result differs from live query'; END IF;
  IF (SELECT count(*) FROM public_station_day_mv WHERE dataset_id=3) <> 496 THEN RAISE EXCEPTION 'Unexpected sample groups'; END IF;
  IF NOT EXISTS (SELECT 1 FROM maintenance_note_prediction p JOIN ticket_attachment t USING(attachment_id) WHERE t.ticket_id=501 AND p.source_sha256=t.checksum AND p.review_status='pending') THEN
    RAISE EXCEPTION 'Prediction lineage or pending review missing'; END IF;
  BEGIN
    INSERT INTO maintenance_note_prediction(attachment_id,model_version,source_sha256,model_sha256,predicted_label,safety_score)
    VALUES(601,'negative_checksum_test',repeat('a',64),repeat('b',64),'safety',0.5);
    RAISE EXCEPTION 'Bad checksum was accepted';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'Prediction source checksum does not match attachment' THEN RAISE; END IF;
  END;
  RAISE NOTICE 'PASS: sample totals, MV equality, prediction provenance and bad-checksum guard';
END $$;
SELECT dataset_id,count(*) AS station_day_groups,sum(sample_departures) AS departures,sum(sample_arrivals) AS arrivals FROM public_station_day_mv GROUP BY dataset_id ORDER BY dataset_id;
SELECT t.ticket_id,p.model_version,p.predicted_label,p.safety_score,p.review_status FROM maintenance_note_prediction p JOIN ticket_attachment t USING(attachment_id);
SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='bikeshare' AND indexname IN ('trip_dataset_time_cover_idx','ticket_open_queue_idx','attachment_ticket_idx','prediction_pending_idx','station_day_mv_key','station_day_mv_station_idx') ORDER BY indexname;
EXPLAIN (ANALYZE,BUFFERS) SELECT * FROM public_station_day_live WHERE dataset_id=3 AND service_day BETWEEN DATE '2026-01-01' AND DATE '2026-01-14';
EXPLAIN (ANALYZE,BUFFERS) SELECT * FROM public_station_day_mv WHERE dataset_id=3 AND service_day BETWEEN DATE '2026-01-01' AND DATE '2026-01-14';
