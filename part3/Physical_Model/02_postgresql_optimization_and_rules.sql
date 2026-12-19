-- Logical optimization and cross-row business rules.
BEGIN;
SET search_path=bikeshare,public;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Historical external codes cannot map to multiple internal stations at
-- overlapping dates within the same source dataset. Ranges are [start,end).
ALTER TABLE external_station_reference ADD CONSTRAINT external_station_no_overlap
EXCLUDE USING gist (
    dataset_id WITH =,
    external_station_code WITH =,
    daterange(valid_from, coalesce(valid_to, 'infinity'::date), '[)') WITH &&
);
CREATE INDEX subscription_rider_dates_idx ON subscription(rider_id, started_at DESC);
CREATE INDEX ride_rider_time_idx ON ride(rider_id, started_at DESC);
CREATE INDEX ride_bicycle_time_idx ON ride(bicycle_id, started_at DESC);
CREATE INDEX payment_ride_status_idx ON payment(ride_id, status);
CREATE INDEX ticket_bike_status_idx ON maintenance_ticket(bicycle_id, status);
CREATE INDEX trip_start_code_time_idx ON public_trip_observation(dataset_id, raw_start_code, started_at);
CREATE INDEX trip_end_code_time_idx ON public_trip_observation(dataset_id, raw_end_code, ended_at);
CREATE INDEX batch_dataset_status_idx ON ingestion_batch(dataset_id, status);
CREATE INDEX weather_day_site_idx ON weather_observation(observation_date, weather_site);
CREATE INDEX assessment_station_day_idx ON demand_assessment(station_id, assessment_day);
CREATE INDEX evidence_batch_idx ON assessment_evidence(batch_id);
CREATE INDEX recommendation_review_idx ON rebalancing_recommendation(review_status, created_at);

CREATE FUNCTION check_rebalancing_stations() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source_station BIGINT; target_station BIGINT;
BEGIN
    SELECT station_id INTO source_station FROM demand_assessment
      WHERE assessment_id=NEW.source_assessment_id;
    SELECT station_id INTO target_station FROM demand_assessment
      WHERE assessment_id=NEW.target_assessment_id;
    IF source_station = target_station THEN
        RAISE EXCEPTION 'Source and target assessments must refer to different stations';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER recommendation_station_guard BEFORE INSERT OR UPDATE
ON rebalancing_recommendation FOR EACH ROW EXECUTE FUNCTION check_rebalancing_stations();

-- Draft assessments may have no evidence. A transition to reviewed requires
-- at least one validated batch, and *all* cited batches must be validated.
CREATE FUNCTION check_assessment_review() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE total_count BIGINT; valid_count BIGINT;
BEGIN
    IF NEW.reviewed_at IS NOT NULL THEN
        SELECT count(*), count(*) FILTER (WHERE b.status='validated')
          INTO total_count, valid_count
          FROM assessment_evidence e
          JOIN ingestion_batch b ON b.batch_id=e.batch_id
          WHERE e.assessment_id=NEW.assessment_id;
        IF total_count=0 OR total_count <> valid_count THEN
            RAISE EXCEPTION 'Review requires evidence backed only by validated batches';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER demand_review_guard BEFORE INSERT OR UPDATE OF reviewed_at
ON demand_assessment FOR EACH ROW EXECUTE FUNCTION check_assessment_review();

CREATE FUNCTION preserve_reviewed_batch_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status='validated' AND NEW.status<>'validated'
       AND EXISTS (SELECT 1 FROM assessment_evidence e JOIN demand_assessment a
         ON a.assessment_id=e.assessment_id WHERE e.batch_id=NEW.batch_id
         AND a.reviewed_at IS NOT NULL) THEN
         RAISE EXCEPTION 'Cannot invalidate batch cited by a reviewed assessment';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER batch_status_guard BEFORE UPDATE OF status
ON ingestion_batch FOR EACH ROW EXECUTE FUNCTION preserve_reviewed_batch_status();

-- Two stored procedures maintain current dock occupancy when a ride is started
-- or returned. UI/app must use these procedures instead of independent writes.
CREATE FUNCTION start_bike_ride(p_rider BIGINT,p_bike BIGINT,p_dock BIGINT,p_started TIMESTAMPTZ)
RETURNS BIGINT LANGUAGE plpgsql AS $$
DECLARE new_id BIGINT;
BEGIN
    UPDATE bicycle SET current_dock_id=NULL, operational_status='in_use'
      WHERE bicycle_id=p_bike AND current_dock_id=p_dock
      AND operational_status='available';
    IF NOT FOUND THEN RAISE EXCEPTION 'Bike not available at requested start dock'; END IF;
    INSERT INTO ride(rider_id,bicycle_id,start_dock_id,started_at,status)
       VALUES (p_rider,p_bike,p_dock,p_started,'active') RETURNING ride_id INTO new_id;
    RETURN new_id;
END;
$$;
CREATE FUNCTION finish_bike_ride(p_ride BIGINT,p_end_dock BIGINT,p_ended TIMESTAMPTZ)
RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE bike BIGINT; started TIMESTAMPTZ;
BEGIN
    SELECT bicycle_id,started_at INTO bike,started FROM ride
       WHERE ride_id=p_ride AND status='active' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Ride must exist and be active'; END IF;
    IF p_ended<started THEN RAISE EXCEPTION 'End time before start time'; END IF;
    PERFORM 1 FROM dock WHERE dock_id=p_end_dock AND operational_status='available' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'End dock is offline or missing'; END IF;
    UPDATE bicycle SET current_dock_id=p_end_dock, operational_status='available'
       WHERE bicycle_id=bike AND current_dock_id IS NULL AND operational_status='in_use';
    IF NOT FOUND THEN RAISE EXCEPTION 'Bike state mismatch'; END IF;
    UPDATE ride SET end_dock_id=p_end_dock, ended_at=p_ended, status='completed'
       WHERE ride_id=p_ride;
END;
$$;

-- A charge and its refund must belong to the same ride. Parent charge must
-- be settled, and cumulative settled refunds may not exceed parent amount.
CREATE FUNCTION check_payment_refund() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent payment%ROWTYPE; refunded NUMERIC(10,2);
BEGIN
    IF NEW.payment_kind='refund' THEN
        SELECT * INTO parent FROM payment WHERE payment_id=NEW.original_payment_id FOR UPDATE;
        IF NOT FOUND OR parent.payment_kind <> 'charge' OR parent.status <> 'settled'
           OR parent.ride_id <> NEW.ride_id THEN
           RAISE EXCEPTION 'Refund requires settled charge for same ride';
        END IF;
        IF NEW.status='settled' THEN
            SELECT coalesce(sum(amount),0) INTO refunded FROM payment
             WHERE original_payment_id=NEW.original_payment_id AND status='settled'
               AND payment_id IS DISTINCT FROM NEW.payment_id;
            IF refunded+NEW.amount > parent.amount THEN
                RAISE EXCEPTION 'Refund total exceeds original charge';
            END IF;
        END IF;
    ELSE
        IF EXISTS (SELECT 1 FROM payment r WHERE r.original_payment_id=NEW.payment_id)
           AND (NEW.status <> 'settled' OR NEW.payment_kind <> 'charge') THEN
           RAISE EXCEPTION 'Referenced charge cannot become unsettled';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER payment_refund_guard BEFORE INSERT OR UPDATE ON payment
FOR EACH ROW EXECUTE FUNCTION check_payment_refund();

-- Station capacity and station-day aggregates are derived rather than stored
-- redundantly. This is reporting support, not a real demand prediction.
CREATE VIEW station_current_capacity AS
 SELECT s.station_id,s.display_name,
        count(d.dock_id) FILTER (WHERE d.operational_status='available') AS usable_docks,
        count(b.bicycle_id) AS docked_bikes
 FROM station s LEFT JOIN dock d ON d.station_id=s.station_id
 LEFT JOIN bicycle b ON b.current_dock_id=d.dock_id
 GROUP BY s.station_id,s.display_name;
CREATE VIEW station_day_observed_demand AS
 SELECT a.assessment_id,a.station_id,a.assessment_day,
        a.observed_departures,a.observed_arrivals,
        (a.observed_departures-a.observed_arrivals) AS net_departures,
        a.reviewed_at
 FROM demand_assessment a;
COMMIT;
