-- Additive upgrade. Existing issues, payload hashes and trial registrations remain untouched.
ALTER TABLE nifds.api_tokens ADD CHECK(revoked_at IS NULL OR revoked_at>=created_at);
ALTER TABLE nifds.news_versions ADD CHECK(supersedes_id IS NULL OR supersedes_id<>id);
ALTER TABLE nifds.audit_events ADD CHECK(record_sha256 ~ '^[a-f0-9]{64}$');
ALTER TABLE nifds.forecasts ADD CHECK(payload_sha256 ~ '^[a-f0-9]{64}$');
ALTER TABLE nifds.feature_snapshots ADD CHECK(payload_sha256 ~ '^[a-f0-9]{64}$');
DROP INDEX nifds.forecasts_latest_idx;
CREATE INDEX forecasts_latest_idx ON nifds.forecasts(instrument_id,horizon_minutes,issued_at DESC,id DESC);
CREATE INDEX expiry_idx ON nifds.idempotency_records(expires_at);
CREATE FUNCTION nifds.signal_revision() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_notify('nifds_revision','');
 RETURN NULL;
END $$;
CREATE TRIGGER notify_revision AFTER UPDATE ON nifds.stream_versions FOR EACH STATEMENT EXECUTE FUNCTION nifds.signal_revision();
CREATE TRIGGER change_worker AFTER UPDATE ON nifds.worker_health FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('health');

CREATE FUNCTION nifds.freeze_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Immutable record' USING ERRCODE='23514';
END $$;
DO $$
DECLARE tbl text;
BEGIN
 FOREACH tbl IN ARRAY ARRAY['forecasts','forecast_evidence','issue_documents','feature_snapshots',
 'decisions','paper_fills','paper_ledger','risk_checks','results','audit_events','retired_periods'] LOOP
 EXECUTE format('CREATE TRIGGER preserve_record BEFORE UPDATE OR DELETE ON nifds.%I FOR EACH ROW EXECUTE FUNCTION nifds.freeze_row()',tbl);
 END LOOP;
END $$;

-- A separate chain also covers legacy events without rewriting their immutable payloads.
CREATE TABLE nifds.audit_chain (
 ordinal bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 event_id uuid UNIQUE NOT NULL REFERENCES nifds.audit_events(id),
 prev_sha256 text NOT NULL, chain_sha256 text NOT NULL
);
CREATE FUNCTION nifds.chain_event(event nifds.audit_events) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog SET timezone='UTC' AS $$
DECLARE prev text;
BEGIN
 PERFORM pg_advisory_xact_lock(942820);
 SELECT chain_sha256 INTO prev FROM nifds.audit_chain ORDER BY ordinal DESC LIMIT 1;
 prev:=coalesce(prev,repeat('0',64));
 INSERT INTO nifds.audit_chain(event_id,prev_sha256,chain_sha256)
 VALUES (event.id,prev,encode(sha256(convert_to(prev||to_jsonb(event)::text,'UTF8')),'hex'));
END $$;
REVOKE ALL ON FUNCTION nifds.chain_event(nifds.audit_events) FROM PUBLIC;
DO $$ DECLARE e nifds.audit_events; BEGIN
 FOR e IN SELECT * FROM nifds.audit_events ORDER BY occurred_at,id LOOP
 PERFORM nifds.chain_event(e);
 END LOOP;
END $$;
CREATE FUNCTION nifds.append_chain() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN PERFORM nifds.chain_event(NEW); RETURN NEW; END $$;
CREATE TRIGGER append_chain AFTER INSERT ON nifds.audit_events FOR EACH ROW EXECUTE FUNCTION nifds.append_chain();
CREATE TRIGGER freeze_chain BEFORE UPDATE OR DELETE ON nifds.audit_chain FOR EACH ROW EXECUTE FUNCTION nifds.freeze_row();

CREATE FUNCTION nifds.no_overlap() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended(NEW.dataset_id::text,942821));
 IF EXISTS (SELECT FROM nifds.retired_periods p WHERE p.dataset_id=NEW.dataset_id
     AND p.start_at<NEW.end_at AND NEW.start_at<p.end_at) THEN
    RAISE EXCEPTION 'A final evaluation period has already been used' USING ERRCODE='23505';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER no_overlap BEFORE INSERT ON nifds.retired_periods FOR EACH ROW EXECUTE FUNCTION nifds.no_overlap();
ALTER TABLE nifds.trial_registry ADD CONSTRAINT support_bounds CHECK (support_policy IS NULL OR (
 jsonb_typeof(support_policy->'days')='number' AND jsonb_typeof(support_policy->'clusters')='number'
 AND jsonb_typeof(support_policy->'paired_coverage')='number'
 AND (support_policy->>'days') ~ '^[1-9][0-9]*$' AND (support_policy->>'clusters') ~ '^[1-9][0-9]*$'
 AND (support_policy->>'paired_coverage')::numeric>0 AND (support_policy->>'paired_coverage')::numeric<=1
));

-- Grant only a locked lookup, never model or instrument UPDATE privileges.
CREATE FUNCTION nifds.lock_candidate(candidate uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(942819);
 PERFORM id FROM nifds.model_versions WHERE id=candidate FOR UPDATE;
END $$;
CREATE FUNCTION nifds.lock_instruments(ids uuid[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM id FROM nifds.instruments WHERE id=ANY(ids) ORDER BY id FOR SHARE;
 PERFORM instrument_id FROM nifds.instrument_aliases WHERE instrument_id=ANY(ids) ORDER BY instrument_id FOR SHARE;
END $$;
CREATE FUNCTION nifds.expire_requests() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
 DELETE FROM nifds.idempotency_records WHERE id IN
   (SELECT id FROM nifds.idempotency_records WHERE expires_at<=now() ORDER BY expires_at LIMIT 500 FOR UPDATE SKIP LOCKED)
 AND expires_at<=now()
$$;
REVOKE ALL ON FUNCTION nifds.lock_candidate(uuid),nifds.lock_instruments(uuid[]),nifds.expire_requests() FROM PUBLIC;

CREATE OR REPLACE FUNCTION nifds.review(candidate uuid, expected bigint, champion uuid, evaluation uuid, actor uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE m nifds.model_versions%ROWTYPE; current_model nifds.model_versions%ROWTYPE;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM nifds.principals WHERE id=actor AND active AND 'owner'=ANY(roles)) THEN RETURN false; END IF;
 PERFORM pg_advisory_xact_lock(942819);
 SELECT * INTO m FROM nifds.model_versions WHERE id=candidate FOR UPDATE;
 IF NOT FOUND OR m.version<>expected OR m.reference_kind<>'CANDLE_CLOSE'
     OR m.status NOT IN ('VALIDATED','RETIRED') OR NOT m.horizons_minutes <@ ARRAY[5,15] THEN RETURN false; END IF;
 SELECT * INTO current_model FROM nifds.model_versions WHERE deployment_scope=m.deployment_scope AND status='CHAMPION' FOR UPDATE;
 IF current_model.id IS DISTINCT FROM champion OR (current_model.id IS NOT NULL AND
    (current_model.reference_kind<>m.reference_kind OR NOT (current_model.horizons_minutes <@ m.horizons_minutes AND m.horizons_minutes <@ current_model.horizons_minutes))) THEN RETURN false; END IF;
 IF NOT EXISTS(SELECT 1 FROM nifds.model_evaluations e JOIN nifds.research_runs r ON r.id=e.research_run_id
    JOIN nifds.results b ON b.run_id=r.id
    WHERE e.id=evaluation AND e.model_id=m.id AND e.dataset_id=r.dataset_id AND r.status='COMPLETED'
    AND r.id=m.trained_run_id AND e.outcome='PASS' AND e.purpose='FINAL_TEST'
    AND e.report_sha256=r.artifact_sha256 AND e.gate_results @> '{"approved":true,"compatible":true}'
    AND e.id=(SELECT id FROM nifds.model_evaluations WHERE model_id=m.id ORDER BY evaluated_at DESC,id DESC LIMIT 1))
 THEN RETURN false; END IF;
 UPDATE nifds.model_versions SET status='RETIRED',version=version+1 WHERE id=champion;
 UPDATE nifds.model_versions SET status='CHAMPION',version=version+1,promoted_at=now() WHERE id=candidate;
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION nifds.review(uuid,bigint,uuid,uuid,uuid) FROM PUBLIC;
