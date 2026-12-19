\set ON_ERROR_STOP on
BEGIN;
SET search_path=bikeshare,public;
CREATE TABLE p4_model (
 version varchar(80) PRIMARY KEY,
 training_hash char(64) NOT NULL UNIQUE CHECK(training_hash ~ '^[0-9a-f]{64}$'),
 artifact_hash char(64) NOT NULL CHECK(artifact_hash ~ '^[0-9a-f]{64}$'),
 artifact bytea NOT NULL,
 state varchar(12) NOT NULL CHECK(state IN ('active','retired','rejected')),
 metrics text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION p4_check_model() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF encode(sha256(NEW.artifact),'hex') <> NEW.artifact_hash THEN RAISE EXCEPTION 'Model artifact checksum mismatch'; END IF;
 IF TG_OP='UPDATE' AND ROW(NEW.version,NEW.training_hash,NEW.artifact_hash,NEW.artifact,NEW.metrics,NEW.created_at) IS DISTINCT FROM ROW(OLD.version,OLD.training_hash,OLD.artifact_hash,OLD.artifact,OLD.metrics,OLD.created_at) THEN
   RAISE EXCEPTION 'Model provenance is immutable';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER p4_model_guard BEFORE INSERT OR UPDATE ON p4_model FOR EACH ROW EXECUTE FUNCTION p4_check_model();
CREATE UNIQUE INDEX p4_one_active ON p4_model ((1)) WHERE state='active';
CREATE TABLE p4_note (
 attachment_id bigint PRIMARY KEY REFERENCES ticket_attachment(attachment_id),
 request_key varchar(80) NOT NULL UNIQUE,
 payload bytea NOT NULL CHECK(octet_length(payload) BETWEEN 1 AND 16384),
 observed_text text NOT NULL CHECK(length(observed_text) BETWEEN 1 AND 4000),
 current_prediction_id bigint UNIQUE REFERENCES maintenance_note_prediction(prediction_id),
 coverage numeric(9,8) CHECK(coverage BETWEEN 0 AND 1),
 priority_rank integer CHECK(priority_rank BETWEEN 0 AND 2),
 reason text,
 reviewed boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK ((current_prediction_id IS NULL AND coverage IS NULL AND priority_rank IS NULL AND reason IS NULL) OR
        (current_prediction_id IS NOT NULL AND coverage IS NOT NULL AND priority_rank IS NOT NULL AND reason IS NOT NULL))
);
CREATE INDEX p4_pending_queue ON p4_note(priority_rank,attachment_id) WHERE reviewed IS FALSE;
CREATE TABLE p4_review (
 attachment_id bigint PRIMARY KEY REFERENCES p4_note(attachment_id),
 prediction_id bigint NOT NULL UNIQUE REFERENCES maintenance_note_prediction(prediction_id),
 technician_id bigint NOT NULL REFERENCES technician(technician_id),
 label varchar(10) NOT NULL CHECK(label IN ('safety','routine')),
 rationale text NOT NULL CHECK(length(rationale) BETWEEN 1 AND 1000),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION p4_check_note() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
   IF ROW(NEW.attachment_id,NEW.request_key,NEW.payload,NEW.observed_text,NEW.created_at) IS DISTINCT FROM ROW(OLD.attachment_id,OLD.request_key,OLD.payload,OLD.observed_text,OLD.created_at) THEN
     RAISE EXCEPTION 'Raw note is immutable';
   END IF;
   IF OLD.reviewed AND ROW(NEW.reviewed,NEW.current_prediction_id,NEW.coverage,NEW.priority_rank,NEW.reason) IS DISTINCT FROM ROW(OLD.reviewed,OLD.current_prediction_id,OLD.coverage,OLD.priority_rank,OLD.reason) THEN
     RAISE EXCEPTION 'Reviewed note is immutable';
   END IF;
 END IF;
 IF NOT EXISTS(SELECT 1 FROM ticket_attachment a WHERE a.attachment_id=NEW.attachment_id AND a.checksum=encode(sha256(NEW.payload),'hex')) THEN
   RAISE EXCEPTION 'Raw payload checksum mismatch';
 END IF;
 IF NEW.request_key <> 'inherited-601' AND convert_from(NEW.payload,'UTF8') IS DISTINCT FROM NEW.observed_text THEN
   RAISE EXCEPTION 'Observed text differs from raw payload';
 END IF;
 IF NEW.current_prediction_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM maintenance_note_prediction p JOIN p4_model m ON m.version=p.model_version AND m.artifact_hash=p.model_sha256 WHERE p.prediction_id=NEW.current_prediction_id AND p.attachment_id=NEW.attachment_id) THEN
   RAISE EXCEPTION 'Current prediction provenance mismatch';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER p4_note_guard BEFORE INSERT OR UPDATE ON p4_note FOR EACH ROW EXECUTE FUNCTION p4_check_note();
CREATE FUNCTION p4_check_review() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM p4_note n JOIN maintenance_note_prediction p ON p.prediction_id=n.current_prediction_id JOIN technician t ON t.technician_id=NEW.technician_id WHERE n.attachment_id=NEW.attachment_id AND NOT n.reviewed AND p.prediction_id=NEW.prediction_id AND p.review_status='pending' AND t.active_status) THEN
   RAISE EXCEPTION 'Review is not for a current pending prediction and active technician';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER p4_review_guard BEFORE INSERT ON p4_review FOR EACH ROW EXECUTE FUNCTION p4_check_review();
CREATE FUNCTION p4_immutable_review() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Review history is append-only'; END $$;
CREATE TRIGGER p4_review_immutable BEFORE UPDATE OR DELETE ON p4_review FOR EACH ROW EXECUTE FUNCTION p4_immutable_review();
COMMIT;
