-- Clearly labeled SYNTHETIC class test data, NOT actual Citi Bike or NOAA rows.
-- Run only in a disposable local development database after scripts 01 and 02.
BEGIN;
SET search_path=bikeshare,public;
INSERT INTO rider(rider_id,display_name,email,account_status)
 VALUES (1,'Demo Rider','demo-rider@example.invalid','active');
INSERT INTO membership_plan(plan_id,plan_name,billing_period,advertised_fee)
 VALUES (1,'Monthly Demo','month',15.00);
INSERT INTO subscription(subscription_id,rider_id,plan_id,started_at,status)
 VALUES (1,1,1,'2026-11-01 00:00-05','active');
INSERT INTO station(station_id,display_name,latitude,longitude,status)
 VALUES (1,'Demo Station S03',40.735100,-73.991100,'open'),
        (2,'Demo Station S08',40.738000,-73.983200,'open');
INSERT INTO dock(dock_id,station_id,slot_number,operational_status)
 VALUES (11,1,1,'available'),(12,1,2,'available'),
        (21,2,1,'available'),(22,2,2,'available');
INSERT INTO bicycle(bicycle_id,bicycle_type,operational_status,current_dock_id)
 VALUES (101,'classic','available',11),
        (102,'electric','maintenance',21);
INSERT INTO ride(ride_id,rider_id,bicycle_id,start_dock_id,end_dock_id,started_at,ended_at,status)
 VALUES (201,1,102,11,21,'2026-11-11 09:00-05','2026-11-11 09:26-05','completed');
INSERT INTO payment(payment_id,ride_id,amount,payment_kind,status,processed_at)
 VALUES (301,201,4.00,'charge','failed','2026-11-11 09:30-05'),
        (302,201,4.00,'charge','settled','2026-11-11 09:31-05');
INSERT INTO payment(payment_id,ride_id,original_payment_id,amount,payment_kind,status,processed_at)
 VALUES (303,201,302,1.00,'refund','settled','2026-11-11 09:35-05');
INSERT INTO technician(technician_id,display_name,active_status)
 VALUES (401,'Demo Technician',true);
INSERT INTO maintenance_ticket(ticket_id,bicycle_id,technician_id,opened_at,fault_type,status,description)
 VALUES (501,102,401,'2026-11-11 10:00-05','brake','open','Brake lever inspection required');
INSERT INTO ticket_attachment(attachment_id,ticket_id,object_uri,media_type,checksum,captured_at)
 VALUES (601,501,'lake://raw/synthetic_maintenance/ticket_501.txt','text/plain',
         '0d96cc96bfc527833f564cfc0cd51dd2cd9bbccdd6217d96167276770af34292','2026-11-11 10:00-05');

-- Synthetic datasets are kept distinct from REAL external sources.
INSERT INTO external_dataset(dataset_id,provider,dataset_name,source_url,usage_notes)
 VALUES (1,'SYNTHETIC_DEMO','simulated_trip_history','demo://trips','Synthetic for local SQL tests only'),
        (2,'SYNTHETIC_DEMO','simulated_weather_daily','demo://weather','Synthetic for local SQL tests only'),
        (3,'Citi Bike','Citi Bike Trip Histories','https://citibikenyc.com/system-data',
           'Real public source: not imported by this seed'),
        (4,'NOAA','Daily Summaries','https://www.ncei.noaa.gov/cdo-web/',
           'Real public source: not imported by this seed');
INSERT INTO ingestion_batch(batch_id,dataset_id,collected_at,range_start,range_end,checksum,status)
 VALUES (1,1,'2026-11-12 00:00-05','2026-11-11 00:00-05','2026-11-12 00:00-05',repeat('1',64),'validated'),
        (2,2,'2026-11-12 00:00-05','2026-11-11 00:00-05','2026-11-12 00:00-05',repeat('2',64),'validated');
INSERT INTO external_station_reference(reference_id,dataset_id,station_id,external_station_code,valid_from)
 VALUES (1,1,1,'SYN-S03','2026-01-01'),(2,1,2,'SYN-S08','2026-01-01');
INSERT INTO public_trip_observation(observation_id,batch_id,dataset_id,external_ride_id,
    raw_start_code,raw_end_code,origin_reference_id,destination_reference_id,started_at,ended_at)
 VALUES (1,1,1,'SIM-TRIP-001','SYN-S03','SYN-S08',1,2,
         '2026-11-11 09:00-05','2026-11-11 09:26-05');
INSERT INTO weather_observation(weather_id,batch_id,observation_date,weather_site,
    precipitation,mean_temperature,units)
 VALUES (1,2,'2026-11-11','SYN-NYC',1.2,9.0,'Celsius;millimeters');
INSERT INTO demand_assessment(assessment_id,station_id,assessment_day,
    observed_departures,observed_arrivals,method_version)
 VALUES (1,1,'2026-11-11',12,5,'simple_counts_v1'),
        (2,2,'2026-11-11',5,12,'simple_counts_v1');
INSERT INTO assessment_evidence(evidence_id,assessment_id,batch_id,contribution_role,transformation_note)
 VALUES (1,1,1,'trips','Synthetic counts, demonstration only'),
        (2,1,2,'weather','Synthetic weather context'),
        (3,2,1,'trips','Synthetic counts, demonstration only'),
        (4,2,2,'weather','Synthetic weather context');
UPDATE demand_assessment SET reviewed_at='2026-11-12 12:00-05' WHERE assessment_id IN (1,2);
INSERT INTO rebalancing_recommendation(recommendation_id,source_assessment_id,
    target_assessment_id,suggested_bike_count,rationale,review_status)
 VALUES (1,1,2,2,'Synthetic demonstration of a reviewed-evidence chain','pending');
-- NOTE: rows above use explicit identifiers for readable examples.
-- If adding generated IDs later, reset each IDENTITY sequence after the seed.
DO $$
DECLARE r RECORD; n BIGINT;
BEGIN
  FOR r IN SELECT * FROM (VALUES
   ('rider','rider_id'),('membership_plan','plan_id'),('subscription','subscription_id'),
   ('station','station_id'),('dock','dock_id'),('bicycle','bicycle_id'),
   ('ride','ride_id'),('payment','payment_id'),('technician','technician_id'),
   ('maintenance_ticket','ticket_id'),('ticket_attachment','attachment_id'),
   ('external_dataset','dataset_id'),('ingestion_batch','batch_id'),
   ('external_station_reference','reference_id'),
   ('public_trip_observation','observation_id'),('weather_observation','weather_id'),
   ('demand_assessment','assessment_id'),('assessment_evidence','evidence_id'),
   ('rebalancing_recommendation','recommendation_id')) AS v(tbl,col) LOOP
     EXECUTE format('SELECT max(%I) FROM bikeshare.%I',r.col,r.tbl) INTO n;
     IF n IS NOT NULL THEN
       PERFORM setval(pg_get_serial_sequence('bikeshare.'||r.tbl,r.col),n,true);
     END IF;
  END LOOP;
END $$;
COMMIT;
