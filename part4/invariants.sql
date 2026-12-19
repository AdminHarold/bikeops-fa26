\set ON_ERROR_STOP on
BEGIN;
SET search_path=bikeshare,public;

-- Application and ordinary SQL writers use the same transaction lock.
-- The prototype's cross-table checks use READ COMMITTED snapshots.
CREATE FUNCTION p4_serialize_write() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF current_setting('transaction_isolation') <> 'read committed' THEN
   RAISE EXCEPTION 'Part IV writes require READ COMMITTED' USING ERRCODE='23514';
 END IF;
 PERFORM pg_advisory_xact_lock(2433004);
 RETURN NULL;
END $$;
CREATE FUNCTION p4_no_truncate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Part IV history cannot be truncated' USING ERRCODE='23514';
END $$;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['p4_model','p4_note','p4_review','maintenance_note_prediction','ticket_attachment'] LOOP
   EXECUTE format('CREATE TRIGGER p4_write_lock BEFORE INSERT OR UPDATE OR DELETE ON bikeshare.%I FOR EACH STATEMENT EXECUTE FUNCTION bikeshare.p4_serialize_write()',t);
   EXECUTE format('CREATE TRIGGER p4_truncate_guard BEFORE TRUNCATE ON bikeshare.%I FOR EACH STATEMENT EXECUTE FUNCTION bikeshare.p4_no_truncate()',t);
 END LOOP;
END $$;
CREATE FUNCTION p4_no_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Part IV note/model history cannot be deleted' USING ERRCODE='23514';
END $$;
CREATE TRIGGER p4_model_no_delete BEFORE DELETE ON p4_model FOR EACH ROW EXECUTE FUNCTION p4_no_delete();
CREATE TRIGGER p4_note_no_delete BEFORE DELETE ON p4_note FOR EACH ROW EXECUTE FUNCTION p4_no_delete();

-- Keep inherited, unregistered attachments/predictions compatible with Part III.
CREATE FUNCTION p4_protect_attachment() RETURNS trigger LANGUAGE plpgsql SET search_path=bikeshare,pg_catalog AS $$
BEGIN
 IF EXISTS (SELECT 1 FROM p4_note WHERE attachment_id=OLD.attachment_id) THEN
   IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Registered attachment is immutable' USING ERRCODE='23514'; END IF;
   IF NEW IS DISTINCT FROM OLD THEN RAISE EXCEPTION 'Registered attachment is immutable' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER p4_attachment_history BEFORE UPDATE OR DELETE ON ticket_attachment FOR EACH ROW EXECUTE FUNCTION p4_protect_attachment();
CREATE FUNCTION p4_protect_prediction() RETURNS trigger LANGUAGE plpgsql SET search_path=bikeshare,pg_catalog AS $$
BEGIN
 IF EXISTS (SELECT 1 FROM p4_note WHERE attachment_id=OLD.attachment_id) THEN
   IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Registered prediction history is immutable' USING ERRCODE='23514'; END IF;
   IF ROW(NEW.prediction_id,NEW.attachment_id,NEW.model_version,NEW.source_sha256,NEW.model_sha256,NEW.predicted_label,NEW.safety_score,NEW.scored_at)
      IS DISTINCT FROM ROW(OLD.prediction_id,OLD.attachment_id,OLD.model_version,OLD.source_sha256,OLD.model_sha256,OLD.predicted_label,OLD.safety_score,OLD.scored_at)
      OR (OLD.review_status <> 'pending' AND NEW IS DISTINCT FROM OLD) THEN
     RAISE EXCEPTION 'Registered prediction history is immutable' USING ERRCODE='23514';
   END IF;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER p4_prediction_history BEFORE UPDATE OR DELETE ON maintenance_note_prediction FOR EACH ROW EXECUTE FUNCTION p4_protect_prediction();

-- Check committed states, not temporary states during bootstrap, review or promotion.
CREATE FUNCTION p4_assert_invariants() RETURNS void LANGUAGE plpgsql SET search_path=bikeshare,pg_catalog AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM p4_model) AND (SELECT count(*) FROM p4_model WHERE state='active')<>1 THEN
   RAISE EXCEPTION 'Part IV requires exactly one active model after bootstrap' USING ERRCODE='23514';
 END IF;
 IF EXISTS (
   SELECT 1 FROM p4_note n
   LEFT JOIN ticket_attachment a ON a.attachment_id=n.attachment_id
   LEFT JOIN maintenance_note_prediction p ON p.prediction_id=n.current_prediction_id
   LEFT JOIN p4_model m ON m.version=p.model_version
   LEFT JOIN p4_review r ON r.attachment_id=n.attachment_id
   WHERE a.attachment_id IS NULL OR p.prediction_id IS NULL OR m.version IS NULL
      OR p.attachment_id<>n.attachment_id OR a.checksum<>encode(sha256(n.payload),'hex')
      OR p.source_sha256<>a.checksum OR p.model_sha256<>m.artifact_hash
      OR n.reviewed IS DISTINCT FROM (r.attachment_id IS NOT NULL)
      OR (NOT n.reviewed AND (m.state<>'active' OR p.review_status<>'pending'))
      OR (n.reviewed AND (r.prediction_id IS DISTINCT FROM n.current_prediction_id
            OR p.reviewer_id IS DISTINCT FROM r.technician_id
            OR p.review_status<>CASE WHEN p.predicted_label=r.label THEN 'confirmed' ELSE 'dismissed' END))
 ) THEN RAISE EXCEPTION 'Part IV current note/review/model invariant violated' USING ERRCODE='23514'; END IF;
 IF EXISTS (
   SELECT 1 FROM maintenance_note_prediction p JOIN p4_note n USING(attachment_id)
   JOIN ticket_attachment a USING(attachment_id)
   LEFT JOIN p4_model m ON m.version=p.model_version
   LEFT JOIN p4_review r ON r.prediction_id=p.prediction_id
   WHERE m.version IS NULL OR p.model_sha256<>m.artifact_hash OR p.source_sha256<>a.checksum
      OR (p.review_status<>'pending' AND (r.attachment_id IS DISTINCT FROM p.attachment_id
          OR r.prediction_id IS DISTINCT FROM n.current_prediction_id OR NOT n.reviewed
          OR p.reviewer_id IS DISTINCT FROM r.technician_id
          OR p.review_status<>CASE WHEN p.predicted_label=r.label THEN 'confirmed' ELSE 'dismissed' END))
 ) THEN RAISE EXCEPTION 'Part IV prediction history invariant violated' USING ERRCODE='23514'; END IF;
END $$;
CREATE FUNCTION p4_check_commit() RETURNS trigger LANGUAGE plpgsql SET search_path=bikeshare,pg_catalog AS $$
BEGIN
 PERFORM p4_assert_invariants();
 RETURN NULL;
END $$;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['p4_model','p4_note','p4_review','maintenance_note_prediction','ticket_attachment'] LOOP
   EXECUTE format('CREATE CONSTRAINT TRIGGER p4_commit_guard AFTER INSERT OR UPDATE OR DELETE ON bikeshare.%I DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION bikeshare.p4_check_commit()',t);
 END LOOP;
END $$;
SELECT p4_assert_invariants();
COMMIT;
