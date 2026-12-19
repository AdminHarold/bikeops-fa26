-- Zhijia Liu | Part III physical model. PostgreSQL 16+.
-- Apply after the unchanged Part II scripts 01-05.
\set ON_ERROR_STOP on
BEGIN;
SET search_path=bikeshare,public;
-- Existing indexes on (dataset_id,raw_start_code,started_at) remain useful for a known station.
-- Add an access path for time windows that do not specify a station.
CREATE INDEX trip_dataset_time_cover_idx ON public_trip_observation(dataset_id,started_at)
    INCLUDE(raw_start_code,batch_id);
CREATE INDEX ticket_open_queue_idx ON maintenance_ticket(opened_at,ticket_id)
    INCLUDE(bicycle_id,technician_id,fault_type) WHERE status IN ('open','in_progress');
CREATE INDEX attachment_ticket_idx ON ticket_attachment(ticket_id,captured_at DESC);
-- Model output is distinct from a human decision and traces a particular attachment checksum.
CREATE TABLE maintenance_note_prediction (
    prediction_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    attachment_id BIGINT NOT NULL REFERENCES ticket_attachment(attachment_id),
    model_version VARCHAR(80) NOT NULL,
    source_sha256 CHAR(64) NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'),
    model_sha256 CHAR(64) NOT NULL CHECK(model_sha256 ~ '^[0-9a-f]{64}$'),
    predicted_label VARCHAR(10) NOT NULL CHECK(predicted_label IN ('safety','routine')),
    safety_score NUMERIC(9,8) NOT NULL CHECK(safety_score BETWEEN 0 AND 1),
    scored_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    review_status VARCHAR(12) NOT NULL DEFAULT 'pending' CHECK(review_status IN ('pending','confirmed','dismissed')),
    reviewer_id BIGINT REFERENCES technician(technician_id),
    reviewed_at TIMESTAMPTZ,
    CHECK((review_status='pending' AND reviewer_id IS NULL AND reviewed_at IS NULL) OR
          (review_status IN ('confirmed','dismissed') AND reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_at >= scored_at)),
    UNIQUE(attachment_id,model_version,source_sha256,model_sha256)
);
CREATE INDEX prediction_pending_idx ON maintenance_note_prediction(safety_score DESC,scored_at)
    WHERE review_status='pending';
CREATE FUNCTION validate_prediction_source() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM ticket_attachment a WHERE a.attachment_id=NEW.attachment_id AND a.checksum=NEW.source_sha256) THEN
       RAISE EXCEPTION 'Prediction source checksum does not match attachment';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER prediction_source_guard BEFORE INSERT OR UPDATE OF attachment_id,source_sha256
ON maintenance_note_prediction FOR EACH ROW EXECUTE FUNCTION validate_prediction_source();
-- Create an analytical read model from validated source batches; no fake mapping to internal stations.
CREATE VIEW public_station_day_live AS
WITH events AS (
    SELECT p.dataset_id,p.batch_id,(p.started_at AT TIME ZONE 'America/New_York')::date AS service_day,
           p.raw_start_code AS station_code,1 AS departures,0 AS arrivals
    FROM public_trip_observation p JOIN ingestion_batch b USING(batch_id,dataset_id)
    WHERE b.status='validated' AND p.raw_start_code IS NOT NULL
    UNION ALL
    SELECT p.dataset_id,p.batch_id,(p.ended_at AT TIME ZONE 'America/New_York')::date,
           p.raw_end_code,0,1
    FROM public_trip_observation p JOIN ingestion_batch b USING(batch_id,dataset_id)
    WHERE b.status='validated' AND p.ended_at IS NOT NULL AND p.raw_end_code IS NOT NULL
)
SELECT dataset_id,batch_id,service_day,station_code,sum(departures) AS sample_departures,
       sum(arrivals) AS sample_arrivals,sum(departures-arrivals) AS net_departures
FROM events GROUP BY dataset_id,batch_id,service_day,station_code;
CREATE MATERIALIZED VIEW public_station_day_mv AS SELECT * FROM public_station_day_live;
CREATE UNIQUE INDEX station_day_mv_key ON public_station_day_mv(dataset_id,batch_id,service_day,station_code);
CREATE INDEX station_day_mv_station_idx ON public_station_day_mv(dataset_id,station_code,service_day);
COMMENT ON MATERIALIZED VIEW public_station_day_mv IS 'Validated sampled public events only; refresh after successful batch ingest; no zero-filled missing days.';
COMMIT;
ANALYZE bikeshare.public_trip_observation;
ANALYZE bikeshare.maintenance_ticket;
ANALYZE bikeshare.public_station_day_mv;
