\set ON_ERROR_STOP on
SET search_path=bikeshare,public;
SELECT p4_assert_invariants();
DO $$ BEGIN
 IF (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='bikeshare' AND t.tgname='p4_commit_guard' AND t.tgdeferrable AND t.tginitdeferred AND t.tgenabled='O')<>5 THEN
   RAISE EXCEPTION 'Missing or disabled Part IV deferred constraints';
 END IF;
 RAISE NOTICE 'PASS: deferred cross-table invariants and trigger inventory';
END $$;
DO $$ BEGIN
 IF (SELECT count(*) FROM p4_note)<>3 OR (SELECT count(*) FROM p4_review)<>1 OR (SELECT count(*) FROM p4_model WHERE state='active')<>1 OR (SELECT count(*) FROM p4_model)<>2 THEN RAISE EXCEPTION 'Unexpected demonstration cardinalities'; END IF;
 IF (SELECT count(*) FROM p4_note WHERE NOT reviewed)<>2 THEN RAISE EXCEPTION 'Wrong pending count'; END IF;
 IF EXISTS(SELECT 1 FROM p4_note n JOIN ticket_attachment a USING(attachment_id) JOIN maintenance_note_prediction p ON p.prediction_id=n.current_prediction_id JOIN p4_model m ON p.model_version=m.version WHERE encode(sha256(n.payload),'hex')<>a.checksum OR p.source_sha256<>a.checksum OR p.model_sha256<>m.artifact_hash OR (NOT n.reviewed AND m.state<>'active')) THEN RAISE EXCEPTION 'Lineage or active model mismatch'; END IF;
 IF EXISTS(SELECT 1 FROM p4_review r JOIN p4_note n USING(attachment_id) JOIN maintenance_note_prediction p ON p.prediction_id=r.prediction_id WHERE NOT n.reviewed OR p.reviewer_id IS DISTINCT FROM r.technician_id OR p.review_status<>CASE WHEN p.predicted_label=r.label THEN 'confirmed' ELSE 'dismissed' END) THEN RAISE EXCEPTION 'Review audit mismatch'; END IF;
 IF (SELECT count(*) FROM bicycle WHERE bicycle_id=102 AND operational_status='maintenance')<>1 THEN RAISE EXCEPTION 'Model changed bicycle safety state'; END IF;
 BEGIN UPDATE p4_note SET payload=convert_to('tamper','UTF8') WHERE attachment_id=601; RAISE EXCEPTION 'Invalid update accepted'; EXCEPTION WHEN raise_exception THEN IF SQLERRM<>'Raw note is immutable' THEN RAISE; END IF; END;
 BEGIN UPDATE p4_review SET rationale='tamper'; RAISE EXCEPTION 'Invalid update accepted'; EXCEPTION WHEN raise_exception THEN IF SQLERRM<>'Review history is append-only' THEN RAISE; END IF; END;
 BEGIN UPDATE p4_model SET artifact=convert_to('tamper','UTF8') WHERE state='active'; RAISE EXCEPTION 'Invalid update accepted'; EXCEPTION WHEN raise_exception THEN IF SQLERRM<>'Model artifact checksum mismatch' THEN RAISE; END IF; END;
 RAISE NOTICE 'PASS: cardinality, checksum lineage, model consistency, review audit, bicycle state, immutable raw/review/model records';
END $$;
SELECT 'ALL POSTGRESQL PART 4 CHECKS PASSED' AS result;
SELECT n.attachment_id,p.prediction_id,p.model_version,p.predicted_label,p.safety_score,p.review_status,n.priority_rank,n.reviewed FROM p4_note n JOIN maintenance_note_prediction p ON p.prediction_id=n.current_prediction_id ORDER BY n.attachment_id;
SELECT version,state,training_hash,artifact_hash,metrics FROM p4_model ORDER BY created_at;
SELECT r.attachment_id,r.prediction_id,r.technician_id,r.label,r.rationale FROM p4_review r;
ANALYZE p4_note; ANALYZE maintenance_note_prediction;
\echo ACTUAL QUEUE QUERY (small fixture, sequential scans may be optimal)
EXPLAIN (ANALYZE,BUFFERS) SELECT n.attachment_id,a.ticket_id,n.observed_text,n.current_prediction_id,n.coverage,n.priority_rank,n.reason,p.predicted_label,p.safety_score,p.model_version,a.checksum FROM p4_note n JOIN ticket_attachment a USING(attachment_id) JOIN maintenance_note_prediction p ON p.prediction_id=n.current_prediction_id WHERE n.reviewed IS FALSE ORDER BY n.priority_rank,n.attachment_id LIMIT 100;
\echo CONTROLLED SCALE TEST (temporary synthetic queue, not real operational data)
CREATE TEMP TABLE queue_bench AS SELECT g::bigint AS attachment_id,(g%3)::integer AS priority_rank,(g%100<>0) AS reviewed FROM generate_series(1,100000) g;
ANALYZE queue_bench;
\pset format unaligned
\pset tuples_only on
\echo BASELINE
EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) SELECT attachment_id,priority_rank FROM queue_bench WHERE reviewed IS FALSE ORDER BY priority_rank,attachment_id LIMIT 100;
CREATE TEMP TABLE before_queue AS SELECT attachment_id,priority_rank FROM queue_bench WHERE reviewed IS FALSE ORDER BY priority_rank,attachment_id LIMIT 100;
CREATE INDEX queue_bench_pending ON queue_bench(priority_rank,attachment_id) WHERE reviewed IS FALSE;
VACUUM ANALYZE queue_bench;
\echo OPTIMIZED
EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) SELECT attachment_id,priority_rank FROM queue_bench WHERE reviewed IS FALSE ORDER BY priority_rank,attachment_id LIMIT 100;
\pset tuples_only off
\pset format aligned
DO $$ BEGIN IF EXISTS ((SELECT * FROM before_queue EXCEPT ALL SELECT * FROM (SELECT attachment_id,priority_rank FROM queue_bench WHERE reviewed IS FALSE ORDER BY priority_rank,attachment_id LIMIT 100) q) UNION ALL (SELECT * FROM (SELECT attachment_id,priority_rank FROM queue_bench WHERE reviewed IS FALSE ORDER BY priority_rank,attachment_id LIMIT 100) q EXCEPT ALL SELECT * FROM before_queue)) THEN RAISE EXCEPTION 'Queue results changed'; END IF; RAISE NOTICE 'PASS: queue benchmark result equivalence'; END $$;
