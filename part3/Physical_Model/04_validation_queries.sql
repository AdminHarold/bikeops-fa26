-- Part II - verification after 01_postgresql_schema.sql, 02_postgresql_optimization_and_rules.sql
-- and 03_synthetic_seed.sql have successfully completed.
-- All intentional invalid writes run in PL/pgSQL exception blocks and roll back.
\set ON_ERROR_STOP on
SET search_path = bikeshare, public;

SELECT 'base_tables' AS check_name, count(*) AS actual,
       count(*) = 19 AS passed
FROM information_schema.tables
WHERE table_schema = 'bikeshare' AND table_type = 'BASE TABLE';

DO $$
DECLARE n INTEGER;
BEGIN
    SELECT count(*) INTO n FROM information_schema.tables
     WHERE table_schema = 'bikeshare' AND table_type = 'BASE TABLE';
    IF n <> 19 THEN RAISE EXCEPTION 'FAIL expected 19 tables; found %', n; END IF;
    RAISE NOTICE 'PASS exactly 19 base tables exist';
END $$;

SELECT 'foreign_key_constraints' AS check_name, count(*) AS actual
FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace
WHERE n.nspname = 'bikeshare' AND c.contype = 'f';

SELECT 'station_capacity' AS check_name, station_id, display_name,
       usable_docks, docked_bikes
FROM station_current_capacity ORDER BY station_id;

SELECT 'synthetic_trip' AS check_name, observation_id, dataset_id,
       external_ride_id, raw_start_code, raw_end_code
FROM public_trip_observation WHERE dataset_id = 1;

SELECT 'evidence_lineage' AS check_name, a.assessment_id,
       count(e.evidence_id) AS evidence_rows,
       count(DISTINCT b.dataset_id) AS source_datasets
FROM demand_assessment a
JOIN assessment_evidence e ON e.assessment_id = a.assessment_id
JOIN ingestion_batch b ON b.batch_id = e.batch_id
GROUP BY a.assessment_id ORDER BY a.assessment_id;

SELECT 'recommendation' AS check_name, r.recommendation_id,
       source.station_id AS source_station, target.station_id AS target_station,
       r.review_status
FROM rebalancing_recommendation r
JOIN demand_assessment source ON source.assessment_id = r.source_assessment_id
JOIN demand_assessment target ON target.assessment_id = r.target_assessment_id;

-- This is a valid negative-case demonstration: an externally sourced trip
-- with an unmapped station can exist without inventing an internal Station ID.
BEGIN;
INSERT INTO public_trip_observation
 (batch_id, dataset_id, external_ride_id, raw_start_code, raw_end_code, started_at)
VALUES (1, 1, 'TEMP-UNMATCHED-VALIDATION', 'UNKNOWN-STATION', 'UNKNOWN-END', now());
SELECT 'unresolved_external_station_allowed' AS check_name,
       count(*) AS actual
FROM public_trip_observation
WHERE external_ride_id = 'TEMP-UNMATCHED-VALIDATION'
  AND origin_reference_id IS NULL AND destination_reference_id IS NULL;
ROLLBACK;

DO $$
BEGIN
    BEGIN
        INSERT INTO dock(station_id, slot_number, operational_status)
        VALUES (1, 1, 'available');
        RAISE EXCEPTION 'FAIL: duplicate station slot was accepted';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS duplicate station slot rejected';
    END;

    BEGIN
        INSERT INTO public_trip_observation(batch_id, dataset_id, external_ride_id, started_at)
        VALUES (1, 1, 'SIM-TRIP-001', now());
        RAISE EXCEPTION 'FAIL: duplicate external ride was accepted';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS duplicate source-scoped ride rejected';
    END;

    BEGIN
        INSERT INTO payment(ride_id, original_payment_id, amount, payment_kind, status)
        VALUES (201, 302, 9.00, 'refund', 'settled');
        RAISE EXCEPTION 'FAIL: excessive refund was accepted';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Refund total exceeds original charge' THEN RAISE; END IF;
        RAISE NOTICE 'PASS excessive refund rejected';
    END;

    BEGIN
        INSERT INTO rebalancing_recommendation(
          source_assessment_id, target_assessment_id, suggested_bike_count, rationale)
        VALUES (1, 1, 1, 'invalid same-source recommendation');
        RAISE EXCEPTION 'FAIL: identical source/target assessment was accepted';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Source and target assessments must refer to different stations'
           THEN RAISE; END IF;
        RAISE NOTICE 'PASS same assessment rejected';
    END;

    BEGIN
        INSERT INTO demand_assessment(station_id, assessment_day,
            observed_departures, observed_arrivals, method_version, reviewed_at)
        VALUES (1, '2026-11-13', 1, 1, 'temp_invalid_no_evidence', now());
        RAISE EXCEPTION 'FAIL: review with no evidence was accepted';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Review requires evidence backed only by validated batches'
           THEN RAISE; END IF;
        RAISE NOTICE 'PASS review without evidence rejected';
    END;

    BEGIN
        UPDATE ingestion_batch SET status = 'rejected' WHERE batch_id = 1;
        RAISE EXCEPTION 'FAIL: reviewed source batch was invalidated';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Cannot invalidate batch cited by a reviewed assessment'
           THEN RAISE; END IF;
        RAISE NOTICE 'PASS reviewed source batch protected';
    END;
END $$;

SELECT 'FINAL RESULT: ALL VALIDATION STATEMENTS COMPLETED' AS result;
